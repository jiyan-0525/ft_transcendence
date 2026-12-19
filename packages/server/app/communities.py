"""Community lifecycle. This file grows step by step: create/read now,
then list, join/leave, members, owner actions."""
import re
import unicodedata
from datetime import datetime
from secrets import token_hex
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.models import Community, CommunityMember, User

router = APIRouter(prefix="/api/communities", tags=["communities"])
CurrentUser = Annotated[User, Depends(get_current_user)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class CommunityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    description: Description = ""
    visibility: Literal["PUBLIC"] = "PUBLIC"


class CommunityResponse(BaseModel):
    id: int
    owner_id: int
    owner_username: str
    name: str
    slug: str
    description: str
    visibility: str
    member_count: int
    viewer_role: Literal["OWNER", "MEMBER"] | None
    created_at: datetime


def make_slug(name: str) -> str:
    """Lowercase ASCII letters, digits and hyphens. 75 chars max so a suffix fits."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:75].strip("-")
    return slug if len(slug) >= 3 else "community"


def insert_community(db: DbSession, user: User, body: CommunityInput) -> Community:
    base = make_slug(body.name)
    for attempt in range(5):
        slug = base if attempt == 0 else f"{base}-{token_hex(2)}"
        community = Community(
            owner_id=user.id, slug=slug, name=body.name, description=body.description
        )
        try:
            with db.begin_nested():  # a failed insert must not spoil the outer transaction
                db.add(community)
                db.flush()
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint != "communities_slug_key":
                raise
            continue
        return community
    raise HTTPException(409, "Could not create a unique address. Try again.")


def find_community(db: DbSession, slug: str, *, lock: bool = False) -> Community:
    """Unknown and archived communities both look like 404."""
    stmt = select(Community).where(Community.slug == slug, Community.archived_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    community = db.scalar(stmt)
    if community is None:
        raise HTTPException(404, "Community not found.")
    return community


def community_query(viewer_id: int):
    """Community + owner name + active member count + the viewer's own role."""
    member_count = (
        select(func.count()).select_from(CommunityMember)
        .where(CommunityMember.community_id == Community.id, CommunityMember.status == "ACTIVE")
        .correlate(Community).scalar_subquery()
    )
    viewer_role = (
        select(CommunityMember.role)
        .where(
            CommunityMember.community_id == Community.id,
            CommunityMember.user_id == viewer_id,
            CommunityMember.status == "ACTIVE",
        )
        .correlate(Community).scalar_subquery()
    )
    return select(Community, User.username, member_count, viewer_role).join(
        User, User.id == Community.owner_id
    )


def to_response(row) -> CommunityResponse:
    community, owner_username, member_count, viewer_role = row
    return CommunityResponse(
        id=community.id, owner_id=community.owner_id, owner_username=owner_username,
        name=community.name, slug=community.slug, description=community.description,
        visibility=community.visibility, member_count=member_count,
        viewer_role=viewer_role, created_at=community.created_at,
    )


def fetch_response(db: DbSession, viewer_id: int, community_id: int) -> CommunityResponse:
    row = db.execute(community_query(viewer_id).where(Community.id == community_id)).one()
    return to_response(row)


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_community(body: CommunityInput, db: DbSession, user: CurrentUser) -> CommunityResponse:
    community = insert_community(db, user, body)
    community_id = community.id
    db.add(CommunityMember(community_id=community_id, user_id=user.id, role="OWNER", status="ACTIVE"))
    db.commit()
    return fetch_response(db, user.id, community_id)


@router.get("/{slug}")
def get_community(slug: str, db: DbSession, user: CurrentUser) -> CommunityResponse:
    community = find_community(db, slug)
    return fetch_response(db, user.id, community.id)