"""Community lifecycle. This file grows step by step: create/read now,
then list, join/leave, members, owner actions."""
import re
import unicodedata
from datetime import datetime
from secrets import token_hex
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.comment_counts import comment_counts
from app.models import Community, CommunityMember, Post, User
from app.notifications import notify
from app.permissions import active_membership, require_community_member, require_community_owner
from app.posts import PostResponse, post_response
from app.visibility import post_read_condition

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

class CommunityPage(BaseModel):
    items: list[CommunityResponse]
    total: int
    page: int
    limit: int
    has_more: bool


def like_pattern(search: str) -> str:
    """Make %, _ and backslash in the search text count as plain characters."""
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("")
def list_communities(
    db: DbSession,
    user: CurrentUser,
    q: Annotated[str | None, Query(max_length=120)] = None,
    scope: Literal["all", "joined", "owned"] = "all",
    sort: Literal["newest", "name"] = "newest",
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> CommunityPage:
    conditions = [Community.archived_at.is_(None)]

    search = (q or "").strip()
    if search:
        matches = [Community.name.ilike(like_pattern(search), escape="\\")]
        # Only a plain positive 32-bit number also matches the exact ID.
        if search.isascii() and search.isdigit() and 1 <= int(search) <= 2_147_483_647:
            matches.append(Community.id == int(search))
        conditions.append(or_(*matches))

    if scope == "owned":
        conditions.append(Community.owner_id == user.id)
    elif scope == "joined":
        conditions.append(
            select(CommunityMember.id).where(
                CommunityMember.community_id == Community.id,
                CommunityMember.user_id == user.id,
                CommunityMember.status == "ACTIVE",
            ).exists()
        )

    if sort == "newest":
        order = [Community.created_at.desc(), Community.id.desc()]
    else:
        order = [func.lower(Community.name), Community.id]

    total = db.scalar(select(func.count()).select_from(Community).where(*conditions))
    rows = db.execute(
        community_query(user.id).where(*conditions).order_by(*order)
        .offset((page - 1) * limit).limit(limit)
    ).all()
    return CommunityPage(
        items=[to_response(row) for row in rows],
        total=total, page=page, limit=limit, has_more=page * limit < total,
    )

class MemberResponse(BaseModel):
    user_id: int
    public_id: str
    username: str
    avatar_url: str | None
    role: Literal["OWNER", "MEMBER"]
    joined_at: datetime


class MemberPage(BaseModel):
    items: list[MemberResponse]
    total: int
    page: int
    limit: int
    has_more: bool


@router.post("/{slug}/join", dependencies=[Depends(require_trusted_origin)])
def join_community(slug: str, db: DbSession, user: CurrentUser) -> CommunityResponse:
    community = find_community(db, slug, lock=True)
    membership = db.scalar(
        select(CommunityMember).where(
            CommunityMember.community_id == community.id,
            CommunityMember.user_id == user.id,
        )
    )
    if membership is None:
        db.add(CommunityMember(community_id=community.id, user_id=user.id, role="MEMBER", status="ACTIVE"))
        notify(db, community.owner_id, user.id, "community_joined", community.id)
    elif membership.status == "REMOVED":
        raise HTTPException(403, "You were removed from this community and cannot rejoin.")
    elif membership.status == "LEFT":
        membership.status = "ACTIVE"
        membership.role = "MEMBER"
        membership.joined_at = func.now()
        notify(db, community.owner_id, user.id, "community_joined", community.id)
    # Already ACTIVE: nothing to change, no second notice.
    db.commit()
    return fetch_response(db, user.id, community.id)


@router.post("/{slug}/leave", status_code=204, dependencies=[Depends(require_trusted_origin)])
def leave_community(slug: str, db: DbSession, user: CurrentUser) -> None:
    community = find_community(db, slug, lock=True)
    membership = active_membership(db, community.id, user.id)
    if membership is None:
        return  # never joined, already left, or removed: nothing to do
    if membership.role == "OWNER":
        raise HTTPException(409, "Transfer ownership before leaving this community.")
    membership.status = "LEFT"
    db.commit()


@router.get("/{slug}/members")
def list_members(
    slug: str,
    db: DbSession,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MemberPage:
    community = find_community(db, slug)
    require_community_member(db, community, user)
    conditions = (CommunityMember.community_id == community.id, CommunityMember.status == "ACTIVE")
    total = db.scalar(select(func.count()).select_from(CommunityMember).where(*conditions))
    rows = db.execute(
        select(CommunityMember, User)
        .join(User, User.id == CommunityMember.user_id)
        .where(*conditions)
        .order_by(CommunityMember.role != "OWNER", CommunityMember.joined_at, CommunityMember.id)
        .offset((page - 1) * limit).limit(limit)
    ).all()
    return MemberPage(
        items=[
            MemberResponse(
                user_id=u.id, public_id=u.public_id, username=u.username,
                avatar_url=u.avatar_url, role=m.role, joined_at=m.joined_at,
            )
            for m, u in rows
        ],
        total=total, page=page, limit=limit, has_more=page * limit < total,
    )
    
    
class CommunityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Left out = unchanged. An explicit null fails the type check.
    name: Name = Field(default=None)
    description: Description = Field(default=None)


@router.patch("/{slug}", dependencies=[Depends(require_trusted_origin)])
def update_community(
    slug: str, body: CommunityPatch, db: DbSession, user: CurrentUser
) -> CommunityResponse:
    community = find_community(db, slug, lock=True)
    require_community_owner(db, community, user)
    if not body.model_fields_set:
        raise HTTPException(422, "Send at least one field to change.")
    if "name" in body.model_fields_set:
        community.name = body.name  # the slug stays the same
    if "description" in body.model_fields_set:
        community.description = body.description
    db.commit()
    return fetch_response(db, user.id, community.id)


@router.delete("/{slug}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def archive_community(slug: str, db: DbSession, user: CurrentUser) -> None:
    # Not find_community: the owner repeating the request must still find it.
    community = db.scalar(select(Community).where(Community.slug == slug).with_for_update())
    if community is None or (community.archived_at is not None and community.owner_id != user.id):
        raise HTTPException(404, "Community not found.")
    require_community_owner(db, community, user)
    if community.archived_at is not None:
        return  # already archived: nothing to do, no second notice
    member_ids = db.scalars(
        select(CommunityMember.user_id).where(
            CommunityMember.community_id == community.id,
            CommunityMember.status == "ACTIVE",
            CommunityMember.user_id != user.id,
        )
    ).all()
    community.archived_at = func.now()
    for member_id in member_ids:
        notify(db, member_id, user.id, "community_archived", community.id)
    db.commit()
    

class TransferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]


@router.delete(
    "/{slug}/members/{user_id}", status_code=204, dependencies=[Depends(require_trusted_origin)]
)
def remove_member(
    slug: str,
    user_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    db: DbSession,
    user: CurrentUser,
) -> None:
    community = find_community(db, slug, lock=True)
    require_community_owner(db, community, user)
    if user_id == user.id:
        raise HTTPException(409, "The owner cannot be removed. Transfer ownership first.")
    membership = db.scalar(
        select(CommunityMember).where(
            CommunityMember.community_id == community.id,
            CommunityMember.user_id == user_id,
        )
    )
    if membership is None or membership.status == "LEFT":
        raise HTTPException(404, "Member not found.")
    if membership.status == "ACTIVE":
        membership.status = "REMOVED"
        notify(db, user_id, user.id, "community_removed", community.id)
        db.commit()
    # Already REMOVED: nothing to do, no second notice.


@router.post("/{slug}/transfer-ownership", dependencies=[Depends(require_trusted_origin)])
def transfer_ownership(
    slug: str, body: TransferInput, db: DbSession, user: CurrentUser
) -> CommunityResponse:
    community = find_community(db, slug, lock=True)
    current = require_community_owner(db, community, user)
    if body.user_id == user.id:
        raise HTTPException(409, "You already own this community.")
    target_user = db.get(User, body.user_id)
    if target_user is None:
        raise HTTPException(404, "User not found.")
    target = active_membership(db, community.id, body.user_id)
    if target is None or not target_user.is_active:
        raise HTTPException(409, "The new owner must be an active member of this community.")
    current.role = "MEMBER"
    db.flush()  # free the single owner slot before taking it again
    target.role = "OWNER"
    community.owner_id = body.user_id
    notify(db, body.user_id, user.id, "community_owner_transferred", community.id)
    db.commit()
    return fetch_response(db, user.id, community.id)


def release_deleted_account(db: DbSession, user_id: int, actor_id: int) -> None:
    """Logical account deletion: end the user's memberships.

    An owned community passes to its longest-standing active member. With no
    such member it is archived, and the OWNER row stays (an OWNER must be ACTIVE).
    """
    community_ids = select(CommunityMember.community_id).where(
        CommunityMember.user_id == user_id, CommunityMember.status == "ACTIVE",
    )
    communities = db.scalars(
        select(Community).where(Community.id.in_(community_ids))
        .order_by(Community.id).with_for_update()
    ).all()
    for community in communities:
        membership = active_membership(db, community.id, user_id)
        if membership is None:
            continue  # changed before we got the lock
        if membership.role == "OWNER":
            successor = db.scalar(
                select(CommunityMember)
                .join(User, User.id == CommunityMember.user_id)
                .where(
                    CommunityMember.community_id == community.id,
                    CommunityMember.status == "ACTIVE",
                    CommunityMember.user_id != user_id,
                    User.is_active.is_(True),
                )
                .order_by(CommunityMember.joined_at, CommunityMember.id)
                .limit(1)
            )
            if successor is None:
                if community.archived_at is None:
                    community.archived_at = func.now()
                continue
            membership.role = "MEMBER"
            db.flush()  # free the single owner slot first
            successor.role = "OWNER"
            community.owner_id = successor.user_id
            notify(db, successor.user_id, actor_id, "community_owner_transferred", community.id)
        membership.status = "LEFT"


class PostPage(BaseModel):
    items: list[PostResponse]
    total: int
    page: int
    limit: int
    has_more: bool


@router.get("/{slug}/posts")
def list_community_posts(
    slug: str,
    db: DbSession,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PostPage:
    community = find_community(db, slug)
    require_community_member(db, community, user)
    conditions = (Post.community_id == community.id, post_read_condition(user.id))
    total = db.scalar(select(func.count()).select_from(Post).where(*conditions))
    rows = db.execute(
        select(Post, User)
        .join(User, Post.author_id == User.id)
        .where(*conditions)
        .order_by(Post.created_at.desc(), Post.id.desc())
        .offset((page - 1) * limit).limit(limit)
    ).all()
    counts = comment_counts(db, "post", [post.id for post, _ in rows])
    return PostPage(
        items=[
            post_response(post, author, db, user.id, comment_count=counts.get(post.id, 0))
            for post, author in rows
        ],
        total=total, page=page, limit=limit, has_more=page * limit < total,
    )