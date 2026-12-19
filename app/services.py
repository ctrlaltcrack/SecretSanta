from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.derangement import DrawImpossibleError, solve_secret_santa_draw
from app.models import AnonymousMessage, Group, Participant, WishlistItem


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


def validate_contact_fields(label: str, email: Optional[str], whatsapp: str) -> Tuple[Optional[str], str]:
    clean_email = (email or "").strip()
    if clean_email and ("@" not in clean_email or "." not in clean_email.split("@")[-1]):
        raise HTTPException(status_code=400, detail=f"Please enter a valid Mail ID for {label}.")
    digits = "".join(ch for ch in (whatsapp or "") if ch.isdigit())
    if len(digits) < 10 or len(digits) > 15:
        raise HTTPException(
            status_code=400,
            detail=f"Please enter a valid 10-digit WhatsApp number for {label}.",
        )
    return (clean_email or None), (whatsapp or "").strip()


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

    db.query(AnonymousMessage).filter(AnonymousMessage.group_id == group.id).delete()
    for p in group.participants:
        for item in p.wishlist_items:
            item.santa_private_reserved = False

    group.is_drawn = True
    db.commit()


def build_draw_chains(participants: List[Participant]) -> List[str]:
    """Builds readable Secret Santa cycle strings like 'A → B → C → A' for Admin oversight."""
    active = [p for p in participants if p.participates and p.assigned_recipient_id]
    by_id = {p.id: p for p in active}
    visited = set()
    chains: List[str] = []

    for p in active:
        if p.id in visited:
            continue
        names = []
        curr = p
        while curr and curr.id not in visited:
            visited.add(curr.id)
            names.append(curr.name)
            curr = by_id.get(curr.assigned_recipient_id)
        if curr and names:
            names.append(curr.name)
        if len(names) >= 2:
            chains.append(" ➔ ".join(names))
    return chains


def build_admin_group_summary(group: Group) -> Dict[str, Any]:
    active = [p for p in group.participants if p.participates]
    total_gifts = sum(len(p.wishlist_items) for p in group.participants)
    return {
        "id": group.id,
        "public_code": group.public_code,
        "organiser_token": group.organiser_token,
        "group_category": getattr(group, "group_category", None) or "general",
        "title": group.title,
        "celebration_type": group.celebration_type,
        "celebration_date": group.celebration_date,
        "budget_inr": group.budget_inr,
        "budget_formatted": format_inr(group.budget_inr),
        "invitation_message": group.invitation_message,
        "organiser_name": group.organiser_name,
        "is_drawn": group.is_drawn,
        "member_count": len(active),
        "revealed_count": sum(1 for p in active if p.has_viewed_draw),
        "total_wishlist_items": total_gifts,
        "created_at": group.created_at.isoformat() if group.created_at else None,
    }


def build_admin_group_detail(group: Group) -> Dict[str, Any]:
    """
    SUPER-ADMIN MASTER VIEW:
    Shows every participant's registration info (Age, Mail ID, WhatsApp, Private Login Link),
    EXACT Drawer -> Picker mapping (`picked_recipient` AND `picked_by`),
    and ALL opted wishlist gifts for every participant!
    """
    participants = sorted(group.participants, key=lambda p: (not p.is_organiser, p.id))
    by_id = {p.id: p for p in participants}

    # Reverse lookup: recipient_id -> santa Participant (who picked them!)
    picked_by_map: Dict[int, Participant] = {}
    for p in participants:
        if p.participates and p.assigned_recipient_id:
            picked_by_map[p.assigned_recipient_id] = p

    detailed_participants = []
    for p in participants:
        picked = by_id.get(p.assigned_recipient_id) if (group.is_drawn and p.assigned_recipient_id) else None
        santa = picked_by_map.get(p.id) if group.is_drawn else None

        detailed_participants.append(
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
                "picked_recipient": (
                    {"id": picked.id, "name": picked.name, "age": picked.age} if picked else None
                ),
                "picked_by": (
                    {"id": santa.id, "name": santa.name, "age": santa.age} if santa else None
                ),
                "wishlist_items": [
                    serialize_wishlist_item(item, include_santa_reserved=True)
                    for item in p.wishlist_items
                ],
            }
        )

    return {
        "group": build_admin_group_summary(group),
        "draw_chains": build_draw_chains(participants) if group.is_drawn else [],
        "participants": detailed_participants,
        "exclusions": [
            {
                "id": ex.id,
                "giver_id": ex.giver_id,
                "excluded_receiver_id": ex.excluded_receiver_id,
            }
            for ex in group.exclusions
        ],
    }
