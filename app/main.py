import os
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.catalog import get_gift_by_id, load_catalog, parse_amazon_url, search_catalog
from app.database import Base, engine, ensure_schema_columns, get_db
from app.derangement import DrawImpossibleError, solve_secret_santa_draw, validate_exclusions_by_index
from app.models import AnonymousMessage, Exclusion, Group, Participant, WishlistItem
from app.schemas import (
    AddParticipantRequest,
    AnonymousMessageRequest,
    CreateGroupRequest,
    CreateWishlistItemRequest,
    ParseAmazonUrlRequest,
    ToggleSantaReserveRequest,
    UpdateExclusionsRequest,
    UpdateGroupDetailsRequest,
    UpdateWishlistItemRequest,
    ValidateExclusionsRequest,
)

Base.metadata.create_all(bind=engine)
ensure_schema_columns()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)

app = FastAPI(
    title="Salem Fellowship Youth Secret Santa",
    description="Salem Fellowship Youth Secret Santa Generator with strict Santa-only Wish List Privacy & 360+ Amazon.in Gifts.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def format_inr(amount: Optional[float]) -> Optional[str]:
    if amount is None:
        return None
    if float(amount).is_integer():
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


def serialize_wishlist_item(item: WishlistItem, include_santa_reserved: bool = False) -> Dict[str, Any]:
    data = {
        "id": item.id,
        "participant_id": item.participant_id,
        "catalog_gift_id": item.catalog_gift_id,
        "title": item.title,
        "price_inr": item.price_inr,
        "price_formatted": item.price_formatted or format_inr(item.price_inr),
        "category": item.category,
        "variant": item.variant,
        "image_url": item.image_url,
        "amazon_url": item.amazon_url,
        "priority": item.priority,
        "note": item.note,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }
    if include_santa_reserved:
        data["santa_private_reserved"] = bool(item.santa_private_reserved)
    return data


def get_group_by_organiser_token(db: Session, organiser_token: str) -> Group:
    group = db.query(Group).filter(Group.organiser_token == organiser_token).first()
    if not group:
        raise HTTPException(status_code=404, detail="Celebration group not found.")
    return group


def get_participant_by_token(db: Session, access_token: str) -> Participant:
    participant = db.query(Participant).filter(Participant.access_token == access_token).first()
    if not participant:
        raise HTTPException(status_code=404, detail="Invalid or expired member invitation link.")
    return participant


def perform_group_draw(db: Session, group: Group) -> None:
    active_members = [p for p in group.participants if p.participates]
    if len(active_members) < 2:
        raise HTTPException(
            status_code=400,
            detail="At least 2 participating members are required to draw names.",
        )

    active_ids = [p.id for p in active_members]
    active_set = set(active_ids)
    exclusion_pairs = [
        (ex.giver_id, ex.excluded_receiver_id)
        for ex in group.exclusions
        if ex.giver_id in active_set and ex.excluded_receiver_id in active_set
    ]

    try:
        mapping = solve_secret_santa_draw(active_ids, exclusion_pairs)
    except DrawImpossibleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    for p in group.participants:
        if p.participates:
            p.assigned_recipient_id = mapping[p.id]
            p.has_viewed_draw = False
        else:
            p.assigned_recipient_id = None
            p.has_viewed_draw = False

    # Reset any old anonymous threads or santa reservations on redraw
    db.query(AnonymousMessage).filter(AnonymousMessage.group_id == group.id).delete()
    for p in group.participants:
        for item in p.wishlist_items:
            item.santa_private_reserved = False

    group.is_drawn = True
    db.commit()


# ============================================================================
# HTML PAGE ROUTES
# ============================================================================

@app.get("/", response_class=HTMLResponse)
def index_page(request: Request):
    return templates.TemplateResponse(request, "index.html", {"total_gifts": len(load_catalog())})


@app.get("/organiser/{organiser_token}", response_class=HTMLResponse)
def organiser_page(request: Request, organiser_token: str, db: Session = Depends(get_db)):
    group = get_group_by_organiser_token(db, organiser_token)
    return templates.TemplateResponse(
        request,
        "organiser.html",
        {
            "organiser_token": organiser_token,
            "group_title": group.title,
        },
    )


@app.get("/member/{access_token}", response_class=HTMLResponse)
def member_page(request: Request, access_token: str, db: Session = Depends(get_db)):
    member = get_participant_by_token(db, access_token)
    return templates.TemplateResponse(
        request,
        "member.html",
        {
            "access_token": access_token,
            "member_name": member.name,
            "group_title": member.group.title,
        },
    )


@app.get("/gift-finder", response_class=HTMLResponse)
def gift_finder_page(
    request: Request,
    member: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    member_obj = None
    budget_inr = None
    if member:
        member_obj = db.query(Participant).filter(Participant.access_token == member).first()
        if member_obj:
            budget_inr = member_obj.group.budget_inr
    return templates.TemplateResponse(
        request,
        "gift_finder.html",
        {
            "member_token": member if member_obj else "",
            "member_name": member_obj.name if member_obj else "",
            "budget_inr": budget_inr,
            "total_gifts": len(load_catalog()),
        },
    )


# ============================================================================
# WIZARD & GROUP CREATION API
# ============================================================================

@app.post("/api/exclusions/validate")
def api_validate_exclusions(payload: ValidateExclusionsRequest):
    active_indices = [
        idx
        for idx, name in enumerate(payload.participant_names)
        if name.strip() and (idx != 0 or payload.organiser_participates)
    ]
    if len(active_indices) < 2:
        return {"valid": False, "error": "At least 2 participating members are required."}

    remap = {orig_idx: compact_idx for compact_idx, orig_idx in enumerate(active_indices)}
    pairs: List[Tuple[int, int]] = []
    for pair in payload.exclusions:
        if pair.giver_index in remap and pair.excluded_index in remap:
            pairs.append((remap[pair.giver_index], remap[pair.excluded_index]))

    valid, error = validate_exclusions_by_index(len(active_indices), pairs)
    return {"valid": valid, "error": error}


@app.get("/api/groups/by-code/{public_code}")
def api_lookup_previous_group(public_code: str, db: Session = Depends(get_db)):
    """
    Allows reusing a previous celebration group (like DrawNames 'Reuse your 2025 group')
    without exposing any secret tokens or private wishlists.
    """
    group = db.query(Group).filter(Group.public_code == public_code.strip()).first()
    if not group:
        raise HTTPException(status_code=404, detail="No celebration found with that group code.")

    ordered = sorted(group.participants, key=lambda p: (not p.is_organiser, p.id))
    idx_map = {p.id: idx for idx, p in enumerate(ordered)}
    previous_draw_exclusions = []
    for p in ordered:
        if p.assigned_recipient_id and p.assigned_recipient_id in idx_map:
            previous_draw_exclusions.append(
                {
                    "giver_index": idx_map[p.id],
                    "excluded_index": idx_map[p.assigned_recipient_id],
                }
            )

    return {
        "public_code": group.public_code,
        "title": group.title,
        "celebration_type": group.celebration_type,
        "budget_inr": group.budget_inr,
        "organiser_name": group.organiser_name,
        "organiser_age": group.organiser_age,
        "organiser_email": group.organiser_email,
        "organiser_whatsapp": group.organiser_whatsapp,
        "organiser_participates": group.organiser_participates,
        "participants": [
            {
                "name": p.name,
                "age": p.age,
                "email": p.email,
                "whatsapp": p.whatsapp,
                "is_organiser": p.is_organiser,
            }
            for p in ordered
        ],
        "previous_draw_exclusions": previous_draw_exclusions,
    }


def _validate_contact_fields(label: str, email: str, whatsapp: str) -> Tuple[str, str]:
    clean_email = (email or "").strip()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail=f"Please enter a valid Mail ID for {label}.")
    digits = "".join(ch for ch in (whatsapp or "") if ch.isdigit())
    if len(digits) < 10 or len(digits) > 15:
        raise HTTPException(
            status_code=400,
            detail=f"Please enter a valid 10-digit WhatsApp number for {label}.",
        )
    return clean_email, (whatsapp or "").strip()


@app.post("/api/groups")
def api_create_group(payload: CreateGroupRequest, db: Session = Depends(get_db)):
    org_name = payload.organiser_name.strip()
    if not org_name:
        raise HTTPException(status_code=400, detail="Organiser name is required.")
    org_email, org_whatsapp = _validate_contact_fields(org_name, payload.organiser_email, payload.organiser_whatsapp)

    cleaned_others = []
    for p in payload.participants:
        if p.name and p.name.strip():
            p_name = p.name.strip()
            p_email, p_whatsapp = _validate_contact_fields(p_name, p.email, p.whatsapp)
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
            detail="Please enter at least 2 participating members (3+ recommended for full secrecy).",
        )

    # Check for duplicate names (case-insensitive) to avoid confusion during draws
    all_names = [org_name] + [p["name"] for p in cleaned_others]
    seen_lower = set()
    for nm in all_names:
        low = nm.lower()
        if low in seen_lower:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate member name '{nm}'. Please add an initial or last name to distinguish members.",
            )
        seen_lower.add(low)

    public_code = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper()
    organiser_token = secrets.token_urlsafe(24)
    default_title = (
        "Salem Fellowship Youth Secret Santa"
        if payload.celebration_type.strip().lower() == "secret santa"
        else f"Salem Fellowship Youth — {payload.celebration_type.strip()} 2026"
    )
    title = (payload.title or "").strip() or default_title
    default_msg = (
        payload.invitation_message.strip()
        or f"✨ Welcome to {title}! Add your favorite gifts to your private wish list and draw a name — your wish list is visible ONLY to the Secret Santa who picks you!"
    )

    group = Group(
        public_code=public_code,
        organiser_token=organiser_token,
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

    # Save exclusions mapped from wizard indices (0 = organiser, 1..N = cleaned_others)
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

    return {
        "public_code": group.public_code,
        "organiser_token": group.organiser_token,
        "organiser_url": f"/organiser/{group.organiser_token}",
        "organiser_member_url": f"/member/{org_participant.access_token}" if org_participant.participates else None,
        "is_drawn": group.is_drawn,
    }


# ============================================================================
# ORGANISER MANAGEMENT API (ZERO LEAKAGE OF DRAWS OR WISHLISTS)
# ============================================================================

@app.get("/api/organiser/{organiser_token}")
def api_get_organiser_dashboard(organiser_token: str, db: Session = Depends(get_db)):
    group = get_group_by_organiser_token(db, organiser_token)
    participants = sorted(group.participants, key=lambda p: (not p.is_organiser, p.id))

    # IMPORTANT PRIVACY INVARIANT:
    # Even the organiser dashboard NEVER includes `assigned_recipient_id` or `wishlist_items`.
    return {
        "group": {
            "id": group.id,
            "public_code": group.public_code,
            "title": group.title,
            "celebration_type": group.celebration_type,
            "celebration_date": group.celebration_date,
            "budget_inr": group.budget_inr,
            "budget_formatted": format_inr(group.budget_inr),
            "invitation_message": group.invitation_message,
            "organiser_name": group.organiser_name,
            "organiser_age": group.organiser_age,
            "organiser_email": group.organiser_email,
            "organiser_whatsapp": group.organiser_whatsapp,
            "organiser_participates": group.organiser_participates,
            "is_drawn": group.is_drawn,
        },
        "participants": [
            {
                "id": p.id,
                "name": p.name,
                "age": p.age,
                "email": p.email,
                "whatsapp": p.whatsapp,
                "is_organiser": p.is_organiser,
                "participates": p.participates,
                "has_viewed_draw": p.has_viewed_draw,
                "access_token": p.access_token,
                "invite_path": f"/member/{p.access_token}",
            }
            for p in participants
        ],
        "exclusions": [
            {
                "id": ex.id,
                "giver_id": ex.giver_id,
                "excluded_receiver_id": ex.excluded_receiver_id,
            }
            for ex in group.exclusions
        ],
    }


@app.patch("/api/organiser/{organiser_token}")
def api_update_group_details(
    organiser_token: str,
    payload: UpdateGroupDetailsRequest,
    db: Session = Depends(get_db),
):
    group = get_group_by_organiser_token(db, organiser_token)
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


@app.post("/api/organiser/{organiser_token}/participants")
def api_organiser_add_participant(
    organiser_token: str,
    payload: AddParticipantRequest,
    db: Session = Depends(get_db),
):
    group = get_group_by_organiser_token(db, organiser_token)
    new_name = payload.name.strip()
    if any(p.name.lower() == new_name.lower() for p in group.participants):
        raise HTTPException(status_code=400, detail=f"A member named '{new_name}' is already in the group.")
    clean_email, clean_whatsapp = _validate_contact_fields(new_name, payload.email, payload.whatsapp)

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
    # Adding a new member requires redrawing names so everyone is included
    group.is_drawn = False
    for p in group.participants:
        p.assigned_recipient_id = None
        p.has_viewed_draw = False
    db.commit()
    db.refresh(member)
    return {"ok": True, "participant_id": member.id, "needs_redraw": True}


@app.delete("/api/organiser/{organiser_token}/participants/{participant_id}")
def api_organiser_remove_participant(
    organiser_token: str,
    participant_id: int,
    db: Session = Depends(get_db),
):
    group = get_group_by_organiser_token(db, organiser_token)
    target = (
        db.query(Participant)
        .filter(Participant.id == participant_id, Participant.group_id == group.id)
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail="Participant not found.")
    if target.is_organiser:
        raise HTTPException(status_code=400, detail="Cannot delete the group organiser.")

    db.delete(target)
    group.is_drawn = False
    for p in group.participants:
        if p.id != participant_id:
            p.assigned_recipient_id = None
            p.has_viewed_draw = False
    db.commit()
    return {"ok": True, "needs_redraw": True}


@app.put("/api/organiser/{organiser_token}/exclusions")
def api_organiser_update_exclusions(
    organiser_token: str,
    payload: UpdateExclusionsRequest,
    db: Session = Depends(get_db),
):
    group = get_group_by_organiser_token(db, organiser_token)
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


@app.post("/api/organiser/{organiser_token}/draw")
def api_organiser_trigger_draw(organiser_token: str, db: Session = Depends(get_db)):
    group = get_group_by_organiser_token(db, organiser_token)
    perform_group_draw(db, group)
    return {"ok": True, "is_drawn": True}


# ============================================================================
# PARTICIPANT PORTAL & STRICT WISHLIST PRIVACY API
# ============================================================================

@app.get("/api/member/{access_token}")
def api_get_member_portal(access_token: str, db: Session = Depends(get_db)):
    me = get_participant_by_token(db, access_token)
    group = me.group
    participants = sorted(group.participants, key=lambda p: (not p.is_organiser, p.id))

    my_recipient = me.assigned_recipient if (group.is_drawn and me.participates) else None

    # STRICT WISHLIST PRIVACY:
    # 1. `my_wishlist` -> Me editing my own wish list (without exposing `santa_private_reserved`).
    # 2. `recipient_wishlist` -> ONLY exposed if `me` picked `my_recipient` AND `me` has revealed the draw!
    # 3. `roster` -> Lists member names ONLY; every other member's wishlist is strictly `"locked"` with ZERO items exposed.
    recipient_payload = None
    recipient_wishlist_payload = None
    if my_recipient and me.has_viewed_draw:
        recipient_payload = {
            "id": my_recipient.id,
            "name": my_recipient.name,
            "age": my_recipient.age,
        }
        recipient_wishlist_payload = [
            serialize_wishlist_item(item, include_santa_reserved=True)
            for item in my_recipient.wishlist_items
        ]

    roster = []
    for p in participants:
        if not p.participates:
            continue
        is_me = p.id == me.id
        is_my_recipient = bool(my_recipient and me.has_viewed_draw and p.id == my_recipient.id)
        if is_me:
            access_level = "owner"
        elif is_my_recipient:
            access_level = "secret_santa"
        else:
            access_level = "locked"
        roster.append(
            {
                "id": p.id,
                "name": p.name,
                "is_me": is_me,
                "is_my_recipient": is_my_recipient,
                "has_viewed_draw": p.has_viewed_draw,
                "wishlist_access": access_level,
            }
        )

    return {
        "me": {
            "id": me.id,
            "name": me.name,
            "email": me.email,
            "is_organiser": me.is_organiser,
            "participates": me.participates,
            "has_viewed_draw": me.has_viewed_draw,
            "can_draw_now": bool(group.is_drawn and me.participates and my_recipient is not None),
        },
        "group": {
            "public_code": group.public_code,
            "title": group.title,
            "celebration_type": group.celebration_type,
            "celebration_date": group.celebration_date,
            "budget_inr": group.budget_inr,
            "budget_formatted": format_inr(group.budget_inr),
            "invitation_message": group.invitation_message,
            "organiser_name": group.organiser_name,
            "is_drawn": group.is_drawn,
            "organiser_dashboard_url": f"/organiser/{group.organiser_token}" if me.is_organiser else None,
        },
        "assigned_recipient": recipient_payload,
        "recipient_wishlist": recipient_wishlist_payload,
        "my_wishlist": [
            serialize_wishlist_item(item, include_santa_reserved=False)
            for item in me.wishlist_items
        ],
        "roster": roster,
    }


@app.post("/api/member/{access_token}/reveal")
def api_reveal_drawn_name(access_token: str, db: Session = Depends(get_db)):
    me = get_participant_by_token(db, access_token)
    group = me.group
    if not group.is_drawn or not me.participates or not me.assigned_recipient:
        raise HTTPException(status_code=400, detail="Names have not been drawn for this celebration yet.")

    me.has_viewed_draw = True
    db.commit()
    db.refresh(me)

    recipient = me.assigned_recipient
    return {
        "ok": True,
        "assigned_recipient": {
            "id": recipient.id,
            "name": recipient.name,
            "age": recipient.age,
        },
        "recipient_wishlist": [
            serialize_wishlist_item(item, include_santa_reserved=True)
            for item in recipient.wishlist_items
        ],
    }


@app.get("/api/participants/{target_id}/wishlist")
def api_get_participant_wishlist(
    target_id: int,
    viewer_token: Optional[str] = Query(default=None),
    x_participant_token: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """
    CORE PRIVACY ENFORCEMENT ENDPOINT:
    Person B's wish list is ONLY accessible to:
      1. Person B themselves (`viewer.id == target.id`) -> role: "owner"
      2. Person A who picked Person B (`viewer.assigned_recipient_id == target.id`) -> role: "secret_santa"
    ALL other participants (C, D, E, unauthenticated users, and even the Organiser if the Organiser
    did not pick Person B) receive HTTP 403 Forbidden.
    """
    token = (x_participant_token or viewer_token or "").strip()
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required: provide your private participant token to access a wish list.",
        )

    viewer = get_participant_by_token(db, token)
    target = db.query(Participant).filter(Participant.id == target_id).first()
    if not target or target.group_id != viewer.group_id:
        raise HTTPException(status_code=404, detail="Participant not found in this celebration group.")

    # Case 1: Owner (Person B viewing their own wishlist)
    if viewer.id == target.id:
        return {
            "participant_id": target.id,
            "participant_name": target.name,
            "access_role": "owner",
            "items": [
                serialize_wishlist_item(item, include_santa_reserved=False)
                for item in target.wishlist_items
            ],
        }

    # Case 2: Secret Santa (Person A who picked Person B!)
    if viewer.group.is_drawn and viewer.assigned_recipient_id == target.id:
        return {
            "participant_id": target.id,
            "participant_name": target.name,
            "access_role": "secret_santa",
            "items": [
                serialize_wishlist_item(item, include_santa_reserved=True)
                for item in target.wishlist_items
            ],
        }

    # Case 3: Everyone else -> STRICTLY FORBIDDEN!
    raise HTTPException(
        status_code=403,
        detail=(
            f"Private Wish List: {target.name}'s wish list is hidden from the group and visible "
            f"ONLY to the Secret Santa who picked {target.name}."
        ),
    )


@app.post("/api/member/{access_token}/wishlist")
def api_add_wishlist_item(
    access_token: str,
    payload: CreateWishlistItemRequest,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)

    title = (payload.title or "").strip()
    price_inr = payload.price_inr
    category = (payload.category or "").strip() or None
    variant = (payload.variant or "").strip() or None
    image_url = (payload.image_url or "").strip() or None
    amazon_url = (payload.amazon_url or "").strip() or None
    catalog_gift_id = payload.catalog_gift_id

    if catalog_gift_id is not None:
        gift = get_gift_by_id(catalog_gift_id)
        if not gift:
            raise HTTPException(status_code=404, detail="Catalog gift not found.")
        # Prevent duplicate catalog gift on same wishlist
        existing = (
            db.query(WishlistItem)
            .filter(
                WishlistItem.participant_id == me.id,
                WishlistItem.catalog_gift_id == catalog_gift_id,
            )
            .first()
        )
        if existing:
            return {
                "ok": True,
                "duplicate": True,
                "item": serialize_wishlist_item(existing, include_santa_reserved=False),
            }
        title = title or gift["title"]
        price_inr = price_inr if price_inr is not None else gift["price_inr"]
        category = category or gift["category"]
        variant = variant or gift.get("variant")
        image_url = image_url or gift["image_url"]
        amazon_url = amazon_url or gift["amazon_url"]
    elif amazon_url and not title:
        parsed = parse_amazon_url(amazon_url)
        title = parsed["title"]
        price_inr = price_inr if price_inr is not None else parsed["price_inr"]
        category = category or parsed["category"]
        image_url = image_url or parsed["image_url"]
        amazon_url = parsed["amazon_url"]
        catalog_gift_id = parsed["catalog_gift_id"]

    if not title:
        raise HTTPException(status_code=400, detail="Please provide a gift title or select an Amazon gift.")

    item = WishlistItem(
        participant_id=me.id,
        catalog_gift_id=catalog_gift_id,
        title=title,
        price_inr=price_inr,
        price_formatted=format_inr(price_inr),
        category=category or "Custom Gift",
        variant=variant,
        image_url=image_url,
        amazon_url=amazon_url,
        priority=payload.priority,
        note=(payload.note or "").strip() or None,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {
        "ok": True,
        "duplicate": False,
        "item": serialize_wishlist_item(item, include_santa_reserved=False),
    }


@app.patch("/api/member/{access_token}/wishlist/{item_id}")
def api_update_wishlist_item(
    access_token: str,
    item_id: int,
    payload: UpdateWishlistItemRequest,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    item = (
        db.query(WishlistItem)
        .filter(WishlistItem.id == item_id, WishlistItem.participant_id == me.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Wish list item not found.")

    if payload.title is not None and payload.title.strip():
        item.title = payload.title.strip()
    if payload.price_inr is not None:
        item.price_inr = payload.price_inr
        item.price_formatted = format_inr(payload.price_inr)
    if payload.amazon_url is not None:
        item.amazon_url = payload.amazon_url.strip() or None
    if payload.image_url is not None:
        item.image_url = payload.image_url.strip() or None
    if payload.priority is not None:
        item.priority = payload.priority
    if payload.note is not None:
        item.note = payload.note.strip() or None

    db.commit()
    db.refresh(item)
    return {"ok": True, "item": serialize_wishlist_item(item, include_santa_reserved=False)}


@app.delete("/api/member/{access_token}/wishlist/{item_id}")
def api_delete_wishlist_item(
    access_token: str,
    item_id: int,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    item = (
        db.query(WishlistItem)
        .filter(WishlistItem.id == item_id, WishlistItem.participant_id == me.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Wish list item not found.")

    db.delete(item)
    db.commit()
    return {"ok": True}


@app.post("/api/member/{access_token}/recipient-wishlist/{item_id}/reserve")
def api_santa_reserve_gift(
    access_token: str,
    item_id: int,
    payload: ToggleSantaReserveRequest,
    db: Session = Depends(get_db),
):
    """
    Allows ONLY Person A (who drew Person B) to privately mark an item on B's wish list
    as their chosen gift. Person B NEVER sees this reservation flag.
    """
    santa = get_participant_by_token(db, access_token)
    if not santa.group.is_drawn or not santa.assigned_recipient_id:
        raise HTTPException(status_code=403, detail="You do not have an assigned recipient yet.")

    item = db.query(WishlistItem).filter(WishlistItem.id == item_id).first()
    if not item or item.participant_id != santa.assigned_recipient_id:
        raise HTTPException(
            status_code=403,
            detail="Only the assigned Secret Santa can mark items on this wish list.",
        )

    item.santa_private_reserved = payload.reserved
    db.commit()
    db.refresh(item)
    return {"ok": True, "item": serialize_wishlist_item(item, include_santa_reserved=True)}


# ============================================================================
# ANONYMOUS SECRET SANTA Q&A API
# ============================================================================

@app.get("/api/member/{access_token}/messages")
def api_get_anonymous_messages(access_token: str, db: Session = Depends(get_db)):
    me = get_participant_by_token(db, access_token)
    if not me.group.is_drawn:
        return {"to_my_recipient": [], "from_my_santa": []}

    # Thread 1: Me as Secret Santa (A) talking to my Giftee (B)
    to_recipient_msgs = []
    if me.assigned_recipient_id:
        rows = (
            db.query(AnonymousMessage)
            .filter(
                AnonymousMessage.group_id == me.group_id,
                AnonymousMessage.santa_id == me.id,
                AnonymousMessage.recipient_id == me.assigned_recipient_id,
            )
            .order_by(AnonymousMessage.created_at.asc())
            .all()
        )
        recipient_name = me.assigned_recipient.name if me.assigned_recipient else "Your Giftee"
        to_recipient_msgs = [
            {
                "id": m.id,
                "sender_role": m.sender_role,
                "sender_label": "You (anonymously as Secret Santa 🎅)" if m.sender_role == "santa" else recipient_name,
                "is_mine": m.sender_role == "santa",
                "content": m.content,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ]

    # Thread 2: Whoever drew Me talking to Me (sender identity strictly anonymized!)
    my_santa = (
        db.query(Participant)
        .filter(
            Participant.group_id == me.group_id,
            Participant.assigned_recipient_id == me.id,
        )
        .first()
    )
    from_santa_msgs = []
    if my_santa:
        rows = (
            db.query(AnonymousMessage)
            .filter(
                AnonymousMessage.group_id == me.group_id,
                AnonymousMessage.santa_id == my_santa.id,
                AnonymousMessage.recipient_id == me.id,
            )
            .order_by(AnonymousMessage.created_at.asc())
            .all()
        )
        from_santa_msgs = [
            {
                "id": m.id,
                "sender_role": m.sender_role,
                "sender_label": "Your Secret Santa 🎅" if m.sender_role == "santa" else "You",
                "is_mine": m.sender_role == "recipient",
                "content": m.content,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ]

    return {
        "to_my_recipient": to_recipient_msgs,
        "from_my_santa": from_santa_msgs,
    }


@app.post("/api/member/{access_token}/messages/to-recipient")
def api_send_message_to_recipient(
    access_token: str,
    payload: AnonymousMessageRequest,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    if not me.group.is_drawn or not me.assigned_recipient_id:
        raise HTTPException(status_code=400, detail="Draw is not active or no recipient assigned.")

    msg = AnonymousMessage(
        group_id=me.group_id,
        santa_id=me.id,
        recipient_id=me.assigned_recipient_id,
        sender_role="santa",
        content=payload.content.strip(),
    )
    db.add(msg)
    db.commit()
    return {"ok": True}


@app.post("/api/member/{access_token}/messages/to-santa")
def api_reply_to_secret_santa(
    access_token: str,
    payload: AnonymousMessageRequest,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    if not me.group.is_drawn:
        raise HTTPException(status_code=400, detail="Names have not been drawn yet.")

    my_santa = (
        db.query(Participant)
        .filter(
            Participant.group_id == me.group_id,
            Participant.assigned_recipient_id == me.id,
        )
        .first()
    )
    if not my_santa:
        raise HTTPException(status_code=400, detail="No Secret Santa assigned to you yet.")

    msg = AnonymousMessage(
        group_id=me.group_id,
        santa_id=my_santa.id,
        recipient_id=me.id,
        sender_role="recipient",
        content=payload.content.strip(),
    )
    db.add(msg)
    db.commit()
    return {"ok": True}


# ============================================================================
# AMAZON INDIA GIFT FINDER API (360 REAL PRODUCTS + CUSTOM AMAZON URL PARSER)
# ============================================================================

@app.get("/api/gifts")
def api_search_gifts(
    q: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    gender: Optional[str] = Query(default=None),
    age: Optional[str] = Query(default=None),
    min_price: Optional[float] = Query(default=None),
    max_price: Optional[float] = Query(default=None),
    sort: str = Query(default="popular"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=48, ge=1, le=360),
):
    return search_catalog(
        q=q,
        category=category,
        gender=gender,
        age=age,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
        offset=offset,
        limit=limit,
    )


@app.post("/api/gifts/parse-amazon-url")
def api_parse_amazon_url(payload: ParseAmazonUrlRequest):
    return parse_amazon_url(payload.url)
