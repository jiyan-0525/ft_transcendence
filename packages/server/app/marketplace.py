from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import delete, func, or_, select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.media_lifecycle import bind_media, release_media, storage_lock
from app.models import Listing, ListingMedia, MediaFile, User
from app.permissions import require_owner, require_role

router = APIRouter(prefix="/api/listings", tags=["marketplace"])
CurrentUser = Annotated[User, Depends(get_current_user)]

ListingCategory = Literal[
    "electronics",
    "books",
    "furniture",
    "clothing",
    "sports",
    "musical_instruments",
    "other",
]
ListingCondition = Literal["new", "like_new", "good", "fair"]
ListingStatus = Literal["AVAILABLE", "RESERVED", "SOLD"]
ListingCurrency = Literal["EUR", "USD", "GBP"]
ListingSort = Literal["newest", "oldest", "price_asc", "price_desc"]

ListingTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
ListingDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
PriceCents = Annotated[int, Field(ge=0, le=100_000_000)]
PositiveMediaId = Annotated[int, Field(gt=0)]

MAX_LISTING_IMAGES = 4
NON_NULL_UPDATE_FIELDS = (
    "title",
    "description",
    "price_cents",
    "currency",
    "category",
    "condition",
    "status",
)
SORT_ORDER = {
    "newest": (Listing.created_at.desc(), Listing.id.desc()),
    "oldest": (Listing.created_at.asc(), Listing.id.asc()),
    "price_asc": (Listing.price_cents.asc(), Listing.created_at.desc(), Listing.id.desc()),
    "price_desc": (Listing.price_cents.desc(), Listing.created_at.desc(), Listing.id.desc()),
}


def _normalize_location(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    if len(trimmed) > 120:
        raise ValueError("Location must be at most 120 characters.")
    return trimmed or None


class ListingCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: ListingTitle
    description: ListingDescription
    price_cents: PriceCents
    currency: ListingCurrency = "EUR"
    category: ListingCategory
    condition: ListingCondition
    location: str | None = None
    media_ids: list[PositiveMediaId] = Field(default_factory=list, max_length=MAX_LISTING_IMAGES)

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str | None) -> str | None:
        return _normalize_location(value)


class ListingUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: ListingTitle | None = None
    description: ListingDescription | None = None
    price_cents: PriceCents | None = None
    currency: ListingCurrency | None = None
    category: ListingCategory | None = None
    condition: ListingCondition | None = None
    location: str | None = None
    status: ListingStatus | None = None
    media_ids: list[PositiveMediaId] | None = Field(default=None, max_length=MAX_LISTING_IMAGES)

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str | None) -> str | None:
        return _normalize_location(value)


class ListingStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ListingStatus


class ListingMediaItem(BaseModel):
    id: int
    url: str
    content_type: str
    width: int
    height: int


class ListingResponse(BaseModel):
    id: int
    seller_id: int
    seller_username: str
    seller_public_id: str
    seller_avatar_url: str | None
    title: str
    description: str
    price_cents: int
    currency: str
    category: str
    condition: str
    location: str | None
    status: str
    media: list[ListingMediaItem]
    is_mine: bool
    created_at: datetime
    updated_at: datetime


class ListingListResponse(BaseModel):
    items: list[ListingResponse]
    total: int
    page: int
    limit: int
    has_more: bool


def _resolve_owned_media(db: DbSession, user: User, media_ids: list[int]) -> list[MediaFile]:
    if len(set(media_ids)) != len(media_ids):
        raise HTTPException(422, "Duplicate images are not allowed.")
    resolved: list[MediaFile] = []
    for media_id in media_ids:
        media = db.get(MediaFile, media_id)
        if media is None or media.owner_id != user.id:
            raise HTTPException(404, "Image not found.")
        resolved.append(media)
    return resolved


def _sync_listing_media(db: DbSession, listing_id: int, media_rows: list[MediaFile]) -> None:
    previous_ids = list(
        db.scalars(select(ListingMedia.media_id).where(ListingMedia.listing_id == listing_id))
    )
    if previous_ids:
        db.execute(delete(ListingMedia).where(ListingMedia.listing_id == listing_id))
        db.flush()
    for pos, media in enumerate(media_rows):
        db.add(ListingMedia(listing_id=listing_id, media_id=media.id, position=pos))
        bind_media(db, media)
    db.flush()
    kept_ids = {m.id for m in media_rows}
    for old_id in previous_ids:
        if old_id not in kept_ids:
            release_media(db, old_id)


def _load_media_map(db: DbSession, listing_ids: list[int]) -> dict[int, list[ListingMediaItem]]:
    if not listing_ids:
        return {}
    rows = db.execute(
        select(ListingMedia.listing_id, MediaFile)
        .join(MediaFile, ListingMedia.media_id == MediaFile.id)
        .where(ListingMedia.listing_id.in_(listing_ids))
        .order_by(ListingMedia.listing_id.asc(), ListingMedia.position.asc())
    )
    grouped: dict[int, list[ListingMediaItem]] = {lid: [] for lid in listing_ids}
    for listing_id, media in rows:
        grouped[listing_id].append(
            ListingMediaItem(
                id=media.id,
                url=f"/api/media/{media.id}",
                content_type=media.content_type,
                width=media.width,
                height=media.height,
            )
        )
    return grouped


def _to_response(
    listing: Listing,
    seller: User,
    viewer_id: int,
    media_items: list[ListingMediaItem],
) -> ListingResponse:
    return ListingResponse(
        id=listing.id,
        seller_id=listing.seller_id,
        seller_username=seller.username,
        seller_public_id=seller.public_id,
        seller_avatar_url=seller.avatar_url,
        title=listing.title,
        description=listing.description,
        price_cents=listing.price_cents,
        currency=listing.currency,
        category=listing.category,
        condition=listing.condition,
        location=listing.location,
        status=listing.status,
        media=media_items,
        is_mine=listing.seller_id == viewer_id,
        created_at=listing.created_at,
        updated_at=listing.updated_at,
    )


def _single_response(db: DbSession, listing: Listing, seller: User, viewer_id: int) -> ListingResponse:
    media_map = _load_media_map(db, [listing.id])
    return _to_response(listing, seller, viewer_id, media_map.get(listing.id, []))


def find_listing_with_seller(db: DbSession, listing_id: int) -> tuple[Listing, User]:
    row = db.execute(
        select(Listing, User)
        .join(User, Listing.seller_id == User.id)
        .where(Listing.id == listing_id, User.is_active.is_(True))
    ).first()
    if row is None:
        raise HTTPException(404, "Listing not found.")
    return row[0], row[1]


@router.get("")
def list_listings(
    db: DbSession,
    user: CurrentUser,
    q: Annotated[str | None, Query(max_length=120)] = None,
    category: ListingCategory | None = None,
    condition: ListingCondition | None = None,
    status: ListingStatus | None = None,
    seller_username: Annotated[str | None, Query(max_length=50)] = None,
    min_price_cents: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    max_price_cents: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    sort: ListingSort = "newest",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 12,
) -> ListingListResponse:
    if min_price_cents is not None and max_price_cents is not None and min_price_cents > max_price_cents:
        raise HTTPException(422, "Minimum price cannot exceed maximum price.")

    conditions = [User.is_active.is_(True)]
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                Listing.title.ilike(pattern, escape="\\"),
                Listing.description.ilike(pattern, escape="\\"),
                Listing.location.ilike(pattern, escape="\\"),
            )
        )
    if category is not None:
        conditions.append(Listing.category == category)
    if condition is not None:
        conditions.append(Listing.condition == condition)
    if status is not None:
        conditions.append(Listing.status == status)
    if seller_username and seller_username.strip():
        conditions.append(User.username == seller_username.strip())
    if min_price_cents is not None:
        conditions.append(Listing.price_cents >= min_price_cents)
    if max_price_cents is not None:
        conditions.append(Listing.price_cents <= max_price_cents)

    total = (
        db.scalar(
            select(func.count())
            .select_from(Listing)
            .join(User, Listing.seller_id == User.id)
            .where(*conditions)
        )
        or 0
    )

    offset = (page - 1) * limit
    rows = db.execute(
        select(Listing, User)
        .join(User, Listing.seller_id == User.id)
        .where(*conditions)
        .order_by(*SORT_ORDER[sort])
        .offset(offset)
        .limit(limit)
    ).all()

    media_map = _load_media_map(db, [listing.id for listing, _ in rows])
    items = [
        _to_response(listing, seller, user.id, media_map.get(listing.id, []))
        for listing, seller in rows
    ]
    return ListingListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        has_more=offset + len(items) < total,
    )


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_listing(body: ListingCreateInput, db: DbSession, user: CurrentUser) -> ListingResponse:
    if body.media_ids:
        storage_lock(db)
    media_rows = _resolve_owned_media(db, user, body.media_ids)
    listing = Listing(
        seller_id=user.id,
        title=body.title,
        description=body.description,
        price_cents=body.price_cents,
        currency=body.currency,
        category=body.category,
        condition=body.condition,
        location=body.location,
        status="AVAILABLE",
    )
    db.add(listing)
    db.flush()
    if media_rows:
        _sync_listing_media(db, listing.id, media_rows)
    db.commit()
    db.refresh(listing)
    return _single_response(db, listing, user, user.id)


@router.get("/{listing_id}")
def get_listing(listing_id: int, db: DbSession, user: CurrentUser) -> ListingResponse:
    listing, seller = find_listing_with_seller(db, listing_id)
    return _single_response(db, listing, seller, user.id)


@router.patch("/{listing_id}", dependencies=[Depends(require_trusted_origin)])
def update_listing(
    listing_id: int, body: ListingUpdateInput, db: DbSession, user: CurrentUser
) -> ListingResponse:
    fields = body.model_fields_set
    if "media_ids" in fields:
        storage_lock(db)
    listing, seller = find_listing_with_seller(db, listing_id)
    require_owner(user, listing.seller_id)

    for field in NON_NULL_UPDATE_FIELDS:
        if field in fields:
            value = getattr(body, field)
            if value is None:
                raise HTTPException(422, f"{field} cannot be null.")
            setattr(listing, field, value)

    if "location" in fields:
        listing.location = body.location

    if "media_ids" in fields:
        if body.media_ids is None:
            raise HTTPException(422, "media_ids must be a list of image IDs.")
        new_media_rows = _resolve_owned_media(db, user, body.media_ids)
        _sync_listing_media(db, listing.id, new_media_rows)

    listing.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(listing)
    return _single_response(db, listing, seller, user.id)


@router.post("/{listing_id}/status", dependencies=[Depends(require_trusted_origin)])
def update_listing_status(
    listing_id: int, body: ListingStatusInput, db: DbSession, user: CurrentUser
) -> ListingResponse:
    listing, seller = find_listing_with_seller(db, listing_id)
    require_owner(user, listing.seller_id)
    listing.status = body.status
    listing.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(listing)
    return _single_response(db, listing, seller, user.id)


@router.delete("/{listing_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_listing(listing_id: int, db: DbSession, user: CurrentUser) -> None:
    storage_lock(db)
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(404, "Listing not found.")
    if user.id != listing.seller_id:
        require_role(user, "MODERATOR", "ADMIN")
    attached_ids = list(
        db.scalars(select(ListingMedia.media_id).where(ListingMedia.listing_id == listing.id))
    )
    from app.permissions import audit_content_removal
    audit_content_removal(db, user, listing.seller_id, "listing", listing.id)
    db.delete(listing)
    db.flush()
    for media_id in attached_ids:
        release_media(db, media_id)
    db.commit()
