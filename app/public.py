import os
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_admin_optional
from app.catalog import load_catalog
from app.database import get_db
from app.models import Group, Participant
from app.schemas import PublicRegisterRequest
from app.services import validate_contact_fields

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter()


class MemberLookupRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=256)


@router.get("/", response_class=HTMLResponse)
def public_home_page(request: Request, db: Session = Depends(get_db)):
    admin = get_current_admin_optional(request, db)
    groups = db.query(Group).order_by(Group.created_at.desc()).all()
    boys_count = sum(1 for g in groups if (getattr(g, "group_category", "") or "") == "boys")
    girls_count = sum(1 for g in groups if (getattr(g, "group_category", "") or "") == "girls")
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "total_gifts": len(load_catalog()),
            "is_admin": admin is not None,
            "admin_username": admin.username if admin else "",
            "boys_count": boys_count,
            "girls_count": girls_count,
            "groups": [{"id": g.id, "title": g.title} for g in groups],
        },
    )


@router.post("/api/public/register")
def api_public_self_register(payload: PublicRegisterRequest, db: Session = Depends(get_db)):
    """
    Allows any Salem Fellowship Youth member to register themselves directly from the home page
    without requiring Admin login. Mail ID is optional; Name, Age, and WhatsApp No. are required.
    """
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Please enter your Full Name.")

    clean_email, clean_whatsapp = validate_contact_fields(clean_name, payload.email, payload.whatsapp)
    wa_digits = "".join(ch for ch in clean_whatsapp if ch.isdigit())
    wa_last10 = wa_digits[-10:] if len(wa_digits) >= 10 else wa_digits

    group = None
    if payload.group_id is not None:
        group = db.query(Group).filter(Group.id == payload.group_id).first()
    if group is None:
        group = db.query(Group).order_by(Group.created_at.desc()).first()

    if group is None:
        group = Group(
            public_code=secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper(),
            organiser_token=secrets.token_urlsafe(24),
            group_category="general",
            celebration_type="Secret Santa",
            title="Salem Fellowship Youth Secret Santa",
            celebration_date="Thursday, 24 December 2026 (Christmas Eve Evening)",
            budget_inr=1000.0,
            invitation_message=(
                "✨ Welcome to Salem Fellowship Youth Secret Santa! "
                "Spin the Christmas wheel to draw your match and build your private wish list!"
            ),
            organiser_name=clean_name,
            organiser_age=payload.age,
            organiser_email=clean_email,
            organiser_whatsapp=clean_whatsapp,
            organiser_participates=True,
            is_drawn=False,
        )
        db.add(group)
        db.flush()

    for existing in group.participants:
        if existing.name.strip().lower() == clean_name.lower():
            raise HTTPException(
                status_code=400,
                detail=f"'{clean_name}' is already registered in this group. Add your surname/initial or open your portal below.",
            )
        ex_digits = "".join(ch for ch in (existing.whatsapp or "") if ch.isdigit())
        if wa_last10 and len(ex_digits) >= 10 and ex_digits[-10:] == wa_last10:
            raise HTTPException(
                status_code=400,
                detail="This WhatsApp number is already registered! Enter it in the Youth Member Portal below to open your link.",
            )

    member = Participant(
        group_id=group.id,
        name=clean_name,
        age=payload.age,
        email=clean_email,
        whatsapp=clean_whatsapp,
        is_organiser=len(group.participants) == 0,
        participates=True,
        access_token=secrets.token_urlsafe(24),
    )
    db.add(member)

    if group.is_drawn:
        group.is_drawn = False
        for p in group.participants:
            p.assigned_recipient_id = None
            p.has_viewed_draw = False

    db.commit()
    db.refresh(member)

    return {
        "ok": True,
        "participant_id": member.id,
        "member_name": member.name,
        "group_title": group.title,
        "portal_url": f"/member/{member.access_token}",
    }


@router.post("/api/public/member-lookup")
def api_member_portal_lookup(payload: MemberLookupRequest, db: Session = Depends(get_db)):
    """
    Allows a registered Salem Fellowship Youth member to open their personal
    Secret Santa Spinning Wheel & Private Wish List by entering their registered
    Mail ID, 10-digit WhatsApp Number, or Private Invite Link/Token.
    """
    raw = payload.identifier.strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Enter your registered Mail ID, WhatsApp number, or Invite Link.")

    # Case 1: Pasted full invite URL or direct access token
    token_candidate = raw.rstrip("/").split("/member/")[-1].strip() if "/member/" in raw else raw
    by_token = db.query(Participant).filter(Participant.access_token == token_candidate).first()
    if by_token:
        return {
            "matches": [
                {
                    "member_name": by_token.name,
                    "group_title": by_token.group.title,
                    "group_category": getattr(by_token.group, "group_category", "general") or "general",
                    "portal_url": f"/member/{by_token.access_token}",
                }
            ]
        }

    # Case 2: Match by registered Mail ID (case-insensitive) or last-10 digits of WhatsApp number
    low = raw.lower()
    digits = "".join(ch for ch in raw if ch.isdigit())
    last10 = digits[-10:] if len(digits) >= 10 else ""

    matches = []
    all_participants = db.query(Participant).filter(Participant.participates.is_(True)).all()
    for p in all_participants:
        email_match = bool(p.email and p.email.strip().lower() == low)
        p_digits = "".join(ch for ch in (p.whatsapp or "") if ch.isdigit())
        wa_match = bool(last10 and len(p_digits) >= 10 and p_digits[-10:] == last10)
        if email_match or wa_match:
            matches.append(
                {
                    "member_name": p.name,
                    "group_title": p.group.title,
                    "group_category": getattr(p.group, "group_category", "general") or "general",
                    "portal_url": f"/member/{p.access_token}",
                }
            )

    if not matches:
        raise HTTPException(
            status_code=404,
            detail="No Secret Santa registration found with that Mail ID or WhatsApp number. Please check with the Salem Fellowship Youth Admin.",
        )

    return {"matches": matches}
