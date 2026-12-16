from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(80), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Group(Base):
    __tablename__ = "groups"

    id = Column(Integer, primary_key=True, index=True)
    public_code = Column(String(24), unique=True, index=True, nullable=False)
    organiser_token = Column(String(64), unique=True, index=True, nullable=False)
    group_category = Column(String(32), nullable=False, default="general")  # "boys", "girls", "general"

    celebration_type = Column(String(64), nullable=False, default="Secret Santa")
    title = Column(String(140), nullable=False, default="Salem Fellowship Youth Secret Santa")
    celebration_date = Column(String(64), nullable=False)
    budget_inr = Column(Float, nullable=False, default=1000.0)
    invitation_message = Column(Text, nullable=False, default="")

    organiser_name = Column(String(80), nullable=False)
    organiser_age = Column(Integer, nullable=True)
    organiser_email = Column(String(256), nullable=True)
    organiser_whatsapp = Column(String(32), nullable=True)
    organiser_participates = Column(Boolean, nullable=False, default=True)

    is_drawn = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    participants = relationship(
        "Participant",
        back_populates="group",
        cascade="all, delete-orphan",
        foreign_keys="Participant.group_id",
    )
    exclusions = relationship(
        "Exclusion",
        back_populates="group",
        cascade="all, delete-orphan",
    )
    messages = relationship(
        "AnonymousMessage",
        back_populates="group",
        cascade="all, delete-orphan",
    )


class Participant(Base):
    __tablename__ = "participants"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    age = Column(Integer, nullable=True)
    email = Column(String(256), nullable=True)
    whatsapp = Column(String(32), nullable=True)
    is_organiser = Column(Boolean, nullable=False, default=False)
    participates = Column(Boolean, nullable=False, default=True)

    access_token = Column(String(64), unique=True, index=True, nullable=False)
    assigned_recipient_id = Column(
        Integer,
        ForeignKey("participants.id", ondelete="SET NULL"),
        nullable=True,
    )
    has_viewed_draw = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    group = relationship("Group", back_populates="participants", foreign_keys=[group_id])
    assigned_recipient = relationship(
        "Participant",
        remote_side=[id],
        foreign_keys=[assigned_recipient_id],
        post_update=True,
    )
    wishlist_items = relationship(
        "WishlistItem",
        back_populates="owner",
        cascade="all, delete-orphan",
        order_by="WishlistItem.created_at.desc()",
    )


class Exclusion(Base):
    __tablename__ = "exclusions"
    __table_args__ = (
        UniqueConstraint("group_id", "giver_id", "excluded_receiver_id", name="uq_group_exclusion"),
    )

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    giver_id = Column(Integer, ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    excluded_receiver_id = Column(Integer, ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)

    group = relationship("Group", back_populates="exclusions")


class WishlistItem(Base):
    """
    Wish list item owned by `participant_id` (Person B).
    STRICT PRIVACY INVARIANT:
    Only viewable by:
      1. Person B themselves (`viewer.id == participant_id`), OR
      2. Person A who picked Person B (`viewer.assigned_recipient_id == participant_id`).
    Hidden from all other group members and even the organiser (unless the organiser drew B).
    """

    __tablename__ = "wishlist_items"

    id = Column(Integer, primary_key=True, index=True)
    participant_id = Column(
        Integer,
        ForeignKey("participants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    catalog_gift_id = Column(Integer, nullable=True)
    title = Column(String(500), nullable=False)
    price_inr = Column(Float, nullable=True)
    price_formatted = Column(String(64), nullable=True)
    category = Column(String(120), nullable=True)
    variant = Column(String(120), nullable=True)
    image_url = Column(String(1000), nullable=True)
    amazon_url = Column(String(1000), nullable=True)
    priority = Column(String(32), nullable=False, default="would_love")
    note = Column(Text, nullable=True)

    # Visible ONLY to the Secret Santa (Person A), never exposed to the owner (Person B)
    santa_private_reserved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    owner = relationship("Participant", back_populates="wishlist_items")


class AnonymousMessage(Base):
    """
    Private 1-to-1 anonymous Q&A thread between a Secret Santa (Person A) and their Giftee (Person B).
    Person B sees messages as coming from 'Your Secret Santa' without revealing Person A's name.
    """

    __tablename__ = "anonymous_messages"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    santa_id = Column(Integer, ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    recipient_id = Column(Integer, ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    sender_role = Column(String(16), nullable=False)  # "santa" or "recipient"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    group = relationship("Group", back_populates="messages")
