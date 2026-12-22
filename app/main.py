import os
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import admin as admin_routes
from app import public as public_routes
from app.catalog import get_gift_by_id, load_catalog, parse_amazon_url, search_catalog
from app.database import Base, engine, ensure_schema_columns, get_db
from app.models import AnonymousMessage, Participant, WishlistItem
from app.schemas import (
    AnonymousMessageRequest,
    CreateWishlistItemRequest,
    ParseAmazonUrlRequest,
    ToggleSantaReserveRequest,
    UpdateWishlistItemRequest,
)
from app.services import format_inr, serialize_wishlist_item

Base.metadata.create_all(bind=engine)
ensure_schema_columns()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)

app = FastAPI(
    title="Salem Fellowship Youth Secret Santa",
    description="Salem Fellowship Youth Secret Santa Generator with strict Santa-only Wish List Privacy & 920+ Amazon.in Gifts.",
    version="2.0.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(public_routes.router)
app.include_router(admin_routes.router)
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def get_participant_by_token(db: Session, access_token: str) -> Participant:
    participant = db.query(Participant).filter(Participant.access_token == access_token).first()
    if not participant:
        raise HTTPException(status_code=404, detail="Invalid or expired member invitation link.")
    return participant


# ============================================================================
# HTML PAGE ROUTES
# ============================================================================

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
            "group_category": getattr(group, "group_category", "general") or "general",
            "organiser_dashboard_url": None,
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


def _get_owned_anonymous_message(
    db: Session,
    me: Participant,
    message_id: int,
    action: str,
) -> AnonymousMessage:
    msg = (
        db.query(AnonymousMessage)
        .filter(
            AnonymousMessage.id == message_id,
            AnonymousMessage.group_id == me.group_id,
        )
        .first()
    )
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found.")

    is_sender = (
        (msg.sender_role == "santa" and msg.santa_id == me.id)
        or (msg.sender_role == "recipient" and msg.recipient_id == me.id)
    )
    if not is_sender:
        raise HTTPException(
            status_code=403,
            detail=f"You can only {action} messages that you sent.",
        )
    return msg


@app.patch("/api/member/{access_token}/messages/{message_id}")
def api_edit_anonymous_message(
    access_token: str,
    message_id: int,
    payload: AnonymousMessageRequest,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    msg = _get_owned_anonymous_message(db, me, message_id, "edit")
    new_content = payload.content.strip()
    if not new_content:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    msg.content = new_content
    db.commit()
    db.refresh(msg)
    return {"ok": True, "id": msg.id, "content": msg.content}


@app.delete("/api/member/{access_token}/messages/{message_id}")
def api_delete_anonymous_message(
    access_token: str,
    message_id: int,
    db: Session = Depends(get_db),
):
    me = get_participant_by_token(db, access_token)
    msg = _get_owned_anonymous_message(db, me, message_id, "delete")
    db.delete(msg)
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
    limit: int = Query(default=48, ge=1, le=1000),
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
