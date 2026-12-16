import os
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
        },
    )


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
