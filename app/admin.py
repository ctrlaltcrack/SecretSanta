import os
import secrets
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.auth import (
    ADMIN_SESSION_COOKIE,
    SESSION_MAX_AGE_SECONDS,
    create_admin_session_token,
    ensure_default_admin,
    get_current_admin_optional,
    hash_password,
    require_admin,
    verify_password,
)
from app.database import get_db
from app.derangement import DrawImpossibleError, solve_secret_santa_draw
from app.excel_export import build_registrations_xlsx
from app.models import AdminUser, Exclusion, Group, Participant
from app.schemas import (
    AddParticipantRequest,
    AdminChangePasswordRequest,
    AdminLoginRequest,
    CreateGroupRequest,
    UpdateExclusionsRequest,
    UpdateGroupDetailsRequest,
)
from app.services import (
    build_admin_group_detail,
    build_admin_group_summary,
    perform_group_draw,
    validate_contact_fields,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter()


# ============================================================================
# ADMIN HTML PAGES
# ============================================================================

@router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request, db: Session = Depends(get_db)):
    ensure_default_admin(db)
    if get_current_admin_optional(request, db):
        return RedirectResponse(url="/admin", status_code=302)
    return templates.TemplateResponse(request, "admin_login.html", {})


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard_page(request: Request, db: Session = Depends(get_db)):
    ensure_default_admin(db)
    admin = get_current_admin_optional(request, db)
    if not admin:
        return RedirectResponse(url="/admin/login", status_code=302)
    return templates.TemplateResponse(
        request,
        "admin.html",
        {"admin_username": admin.username},
    )


# ============================================================================
# ADMIN AUTH API
# ============================================================================

@router.post("/api/admin/login")
def api_admin_login(payload: AdminLoginRequest, response: Response, db: Session = Depends(get_db)):
    ensure_default_admin(db)
    admin = db.query(AdminUser).filter(AdminUser.username == payload.username.strip()).first()
    if not admin or not verify_password(payload.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="Invalid admin username or password.")

    token = create_admin_session_token(admin.id, admin.username)
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )
    return {"ok": True, "username": admin.username, "redirect_url": "/admin"}


@router.post("/api/admin/logout")
def api_admin_logout(response: Response):
    response.delete_cookie(key=ADMIN_SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/api/admin/me")
def api_admin_me(admin: AdminUser = Depends(require_admin)):
    return {"authenticated": True, "username": admin.username}


@router.post("/api/admin/change-password")
def api_admin_change_password(
    payload: AdminChangePasswordRequest,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, admin.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    admin.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True}


# ============================================================================
# ADMIN BOYS & GIRLS SANTA GROUPS + SUPER-ADMIN MASTER OVERSIGHT API
# ============================================================================

@router.get("/api/admin/groups")
def api_admin_list_groups(
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    groups = db.query(Group).order_by(Group.created_at.desc()).all()
    summaries = [build_admin_group_summary(g) for g in groups]
    return {
        "admin_username": admin.username,
        "total_groups": len(summaries),
        "boys_groups": [s for s in summaries if s["group_category"] == "boys"],
        "girls_groups": [s for s in summaries if s["group_category"] == "girls"],
        "other_groups": [s for s in summaries if s["group_category"] not in ("boys", "girls")],
        "groups": summaries,
    }


@router.post("/api/admin/groups")
def api_admin_create_group(
    payload: CreateGroupRequest,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    org_name = payload.organiser_name.strip()
    if not org_name:
        raise HTTPException(status_code=400, detail="Leader / first member name is required.")
    org_email, org_whatsapp = validate_contact_fields(org_name, payload.organiser_email, payload.organiser_whatsapp)

    cleaned_others = []
    for p in payload.participants:
        if p.name and p.name.strip():
            p_name = p.name.strip()
            p_email, p_whatsapp = validate_contact_fields(p_name, p.email, p.whatsapp)
            cleaned_others.append(
                {
                    "name": p_name,
                    "age": p.age,
                    "email": p_email,
                    "whatsapp": p_whatsapp,
                }
            )

    total_participating = (1 if payload.organiser_participates else 0) + len(cleaned_others)
    if total_participating < 2:
        raise HTTPException(
            status_code=400,
            detail="Please register at least 2 participating members (3+ recommended).",
        )

    all_names = [org_name] + [p["name"] for p in cleaned_others]
    seen_lower = set()
    for nm in all_names:
        low = nm.lower()
        if low in seen_lower:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate member name '{nm}'. Please add an initial or surname.",
            )
        seen_lower.add(low)

    cat = payload.group_category or "general"
    if cat == "boys":
        default_title = "Salem Fellowship Youth — Boys Secret Santa"
    elif cat == "girls":
        default_title = "Salem Fellowship Youth — Girls Secret Santa"
    else:
        default_title = "Salem Fellowship Youth Secret Santa"

    title = (payload.title or "").strip() or default_title
    default_msg = (
        payload.invitation_message.strip()
        or f"✨ Welcome to {title}! Spin the Christmas wheel to draw your Secret Santa match and build your private wish list!"
    )

    group = Group(
        public_code=secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper(),
        organiser_token=secrets.token_urlsafe(24),
        group_category=cat,
        celebration_type=payload.celebration_type.strip() or "Secret Santa",
        title=title,
        celebration_date=payload.celebration_date.strip(),
        budget_inr=payload.budget_inr,
        invitation_message=default_msg,
        organiser_name=org_name,
        organiser_age=payload.organiser_age,
        organiser_email=org_email,
        organiser_whatsapp=org_whatsapp,
        organiser_participates=payload.organiser_participates,
        is_drawn=False,
    )
    db.add(group)
    db.flush()

    created_participants: List[Participant] = []
    org_participant = Participant(
        group_id=group.id,
        name=org_name,
        age=payload.organiser_age,
        email=org_email,
        whatsapp=org_whatsapp,
        is_organiser=True,
        participates=payload.organiser_participates,
        access_token=secrets.token_urlsafe(24),
    )
    db.add(org_participant)
    created_participants.append(org_participant)

    for other in cleaned_others:
        member = Participant(
            group_id=group.id,
            name=other["name"],
            age=other["age"],
            email=other["email"],
            whatsapp=other["whatsapp"],
            is_organiser=False,
            participates=True,
            access_token=secrets.token_urlsafe(24),
        )
        db.add(member)
        created_participants.append(member)

    db.flush()

    seen_excl = set()
    for pair in payload.exclusions:
        if (
            0 <= pair.giver_index < len(created_participants)
            and 0 <= pair.excluded_index < len(created_participants)
            and pair.giver_index != pair.excluded_index
        ):
            giver_p = created_participants[pair.giver_index]
            excl_p = created_participants[pair.excluded_index]
            key = (giver_p.id, excl_p.id)
            if key not in seen_excl:
                seen_excl.add(key)
                db.add(
                    Exclusion(
                        group_id=group.id,
                        giver_id=giver_p.id,
                        excluded_receiver_id=excl_p.id,
                    )
                )

    db.commit()
    db.refresh(group)

    if payload.auto_draw:
        perform_group_draw(db, group)

    return build_admin_group_detail(group)


@router.get("/api/admin/groups/{group_id}")
def api_admin_get_group_detail(
    group_id: int,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    return build_admin_group_detail(group)


@router.patch("/api/admin/groups/{group_id}")
def api_admin_update_group(
    group_id: int,
    payload: UpdateGroupDetailsRequest,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    if payload.title is not None and payload.title.strip():
        group.title = payload.title.strip()
    if payload.celebration_date is not None and payload.celebration_date.strip():
        group.celebration_date = payload.celebration_date.strip()
    if payload.budget_inr is not None:
        group.budget_inr = payload.budget_inr
    if payload.invitation_message is not None:
        group.invitation_message = payload.invitation_message.strip()
    db.commit()
    return {"ok": True}


@router.delete("/api/admin/groups/{group_id}")
def api_admin_delete_group(
    group_id: int,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    db.delete(group)
    db.commit()
    return {"ok": True}


@router.post("/api/admin/groups/{group_id}/participants")
def api_admin_add_participant(
    group_id: int,
    payload: AddParticipantRequest,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    new_name = payload.name.strip()
    if any(p.name.lower() == new_name.lower() for p in group.participants):
        raise HTTPException(status_code=400, detail=f"A member named '{new_name}' is already in this group.")
    clean_email, clean_whatsapp = validate_contact_fields(new_name, payload.email, payload.whatsapp)

    member = Participant(
        group_id=group.id,
        name=new_name,
        age=payload.age,
        email=clean_email,
        whatsapp=clean_whatsapp,
        is_organiser=False,
        participates=True,
        access_token=secrets.token_urlsafe(24),
    )
    db.add(member)
    group.is_drawn = False
    for p in group.participants:
        p.assigned_recipient_id = None
        p.has_viewed_draw = False
    db.commit()
    return {"ok": True, "participant_id": member.id, "needs_redraw": True}


@router.delete("/api/admin/groups/{group_id}/participants/{participant_id}")
def api_admin_remove_participant(
    group_id: int,
    participant_id: int,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    target = (
        db.query(Participant)
        .filter(Participant.id == participant_id, Participant.group_id == group.id)
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail="Participant not found.")
    db.delete(target)
    group.is_drawn = False
    for p in group.participants:
        if p.id != participant_id:
            p.assigned_recipient_id = None
            p.has_viewed_draw = False
    db.commit()
    return {"ok": True, "needs_redraw": True}


@router.put("/api/admin/groups/{group_id}/exclusions")
def api_admin_update_exclusions(
    group_id: int,
    payload: UpdateExclusionsRequest,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    active_ids = [p.id for p in group.participants if p.participates]
    active_set = set(active_ids)
    pairs = [
        (pair.giver_id, pair.excluded_receiver_id)
        for pair in payload.exclusions
        if pair.giver_id in active_set
        and pair.excluded_receiver_id in active_set
        and pair.giver_id != pair.excluded_receiver_id
    ]
    try:
        solve_secret_santa_draw(active_ids, pairs)
    except DrawImpossibleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.query(Exclusion).filter(Exclusion.group_id == group.id).delete()
    seen = set()
    for g_id, r_id in pairs:
        if (g_id, r_id) not in seen:
            seen.add((g_id, r_id))
            db.add(Exclusion(group_id=group.id, giver_id=g_id, excluded_receiver_id=r_id))
    db.commit()
    return {"ok": True}


@router.post("/api/admin/groups/{group_id}/draw")
def api_admin_draw_group(
    group_id: int,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Secret Santa group not found.")
    perform_group_draw(db, group)
    return build_admin_group_detail(group)


def _collect_all_registrations(db: Session, group_id: Optional[int] = None):
    q = db.query(Group).order_by(Group.created_at.desc())
    if group_id is not None:
        q = q.filter(Group.id == group_id)
    groups = q.all()

    records = []
    total_spun = 0
    total_gifts = 0

    for g in groups:
        by_id = {p.id: p for p in g.participants}
        santa_for = {
            p.assigned_recipient_id: p
            for p in g.participants
            if p.assigned_recipient_id is not None
        }
        for p in sorted(g.participants, key=lambda x: x.created_at, reverse=True):
            picked = by_id.get(p.assigned_recipient_id) if p.assigned_recipient_id else None
            santa = santa_for.get(p.id)
            if p.has_viewed_draw:
                total_spun += 1
            gifts = list(p.wishlist_items or [])
            total_gifts += len(gifts)
            records.append(
                {
                    "id": p.id,
                    "group_id": g.id,
                    "group_title": g.title,
                    "name": p.name,
                    "age": p.age,
                    "whatsapp": p.whatsapp or "",
                    "email": p.email or "",
                    "has_viewed_draw": bool(p.has_viewed_draw),
                    "picked_recipient_name": picked.name if picked else "",
                    "picked_by_name": santa.name if santa else "",
                    "wishlist_count": len(gifts),
                    "wishlist_titles": ", ".join(it.title for it in gifts),
                    "invite_path": f"/member/{p.access_token}",
                    "created_at": p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
                }
            )

    return {
        "total_registered": len(records),
        "total_groups": len(groups),
        "total_spun": total_spun,
        "total_gifts": total_gifts,
        "registrations": records,
    }


@router.get("/api/admin/registrations")
def api_admin_registrations_dashboard(
    group_id: Optional[int] = None,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _collect_all_registrations(db, group_id=group_id)


@router.get("/api/admin/registrations/export.xlsx")
def api_admin_export_registrations_xlsx(
    request: Request,
    group_id: Optional[int] = None,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    data = _collect_all_registrations(db, group_id=group_id)
    origin = str(request.base_url).rstrip("/")

    headers = [
        "S.No",
        "Full Name",
        "Age",
        "WhatsApp Number",
        "Mail ID",
        "Group",
        "Wheel Status",
        "Picked Recipient",
        "Secret Santa (Picked By)",
        "Opted Gifts Count",
        "Opted Gifts",
        "Registered On",
        "Personal Portal Link",
    ]
    rows = []
    for idx, r in enumerate(data["registrations"], start=1):
        rows.append(
            [
                idx,
                r["name"],
                r["age"] if r["age"] is not None else "",
                r["whatsapp"],
                r["email"] or "—",
                r["group_title"],
                "Spun & Revealed" if r["has_viewed_draw"] else "Pending Spin",
                r["picked_recipient_name"] or "Not drawn yet",
                r["picked_by_name"] or "Not drawn yet",
                r["wishlist_count"],
                r["wishlist_titles"] or "None",
                r["created_at"],
                f"{origin}{r['invite_path']}",
            ]
        )

    xlsx_bytes = build_registrations_xlsx(headers, rows, sheet_name="Registrations")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="salem_secret_santa_registrations.xlsx"'
        },
    )
