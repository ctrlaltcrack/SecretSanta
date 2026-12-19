from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=128)


class AdminChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class ParticipantInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    age: int = Field(..., ge=1, le=120)
    email: Optional[str] = Field(default=None, max_length=256)
    whatsapp: str = Field(..., min_length=7, max_length=32)


class ExclusionIndexPair(BaseModel):
    giver_index: int
    excluded_index: int


class ValidateExclusionsRequest(BaseModel):
    participant_names: List[str]
    organiser_participates: bool = True
    exclusions: List[ExclusionIndexPair] = Field(default_factory=list)


class CreateGroupRequest(BaseModel):
    organiser_name: str = Field(..., min_length=1, max_length=80)
    organiser_age: int = Field(..., ge=1, le=120)
    organiser_email: Optional[str] = Field(default=None, max_length=256)
    organiser_whatsapp: str = Field(..., min_length=7, max_length=32)
    organiser_participates: bool = True
    participants: List[ParticipantInput] = Field(default_factory=list)
    exclusions: List[ExclusionIndexPair] = Field(default_factory=list)
    celebration_type: str = Field(default="Secret Santa", max_length=64)
    group_category: Literal["boys", "girls", "general"] = "general"
    title: Optional[str] = Field(default=None, max_length=140)
    celebration_date: str = Field(..., min_length=1, max_length=64)
    budget_inr: float = Field(default=1000.0, ge=0)
    invitation_message: str = Field(default="", max_length=2048)
    auto_draw: bool = True
    reuse_group_code: Optional[str] = None


class UpdateGroupDetailsRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=140)
    celebration_date: Optional[str] = Field(default=None, max_length=64)
    budget_inr: Optional[float] = Field(default=None, ge=0)
    invitation_message: Optional[str] = Field(default=None, max_length=2048)


class AddParticipantRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    age: int = Field(..., ge=1, le=120)
    email: Optional[str] = Field(default=None, max_length=256)
    whatsapp: str = Field(..., min_length=7, max_length=32)


class PublicRegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    age: int = Field(..., ge=5, le=120)
    whatsapp: str = Field(..., min_length=7, max_length=32)
    email: Optional[str] = Field(default=None, max_length=256)
    group_id: Optional[int] = None


class ExclusionIdPair(BaseModel):
    giver_id: int
    excluded_receiver_id: int


class UpdateExclusionsRequest(BaseModel):
    exclusions: List[ExclusionIdPair]


class CreateWishlistItemRequest(BaseModel):
    catalog_gift_id: Optional[int] = None
    title: Optional[str] = Field(default=None, max_length=500)
    price_inr: Optional[float] = Field(default=None, ge=0)
    category: Optional[str] = Field(default=None, max_length=120)
    variant: Optional[str] = Field(default=None, max_length=120)
    image_url: Optional[str] = Field(default=None, max_length=350000)
    amazon_url: Optional[str] = Field(default=None, max_length=1000)
    priority: Literal["must_have", "would_love", "nice_to_have"] = "would_love"
    note: Optional[str] = Field(default=None, max_length=500)


class UpdateWishlistItemRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=500)
    price_inr: Optional[float] = Field(default=None, ge=0)
    amazon_url: Optional[str] = Field(default=None, max_length=1000)
    image_url: Optional[str] = Field(default=None, max_length=350000)
    priority: Optional[Literal["must_have", "would_love", "nice_to_have"]] = None
    note: Optional[str] = Field(default=None, max_length=500)


class ToggleSantaReserveRequest(BaseModel):
    reserved: bool


class AnonymousMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)


class ParseAmazonUrlRequest(BaseModel):
    url: str = Field(..., min_length=5, max_length=1500)
