"""Staff moderation is scoped to site content, never conversations or drafts."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, literal, select, union_all
from pydantic import BaseModel
from app.auth import DbSession, get_current_user
from app.models import Article, Comment, Event, Listing, ListingMedia, MediaFile, Post, User
from app.permissions import require_role
from app.media import media_path

router = APIRouter(prefix='/api/admin/content', tags=['administration'])
Kind = Literal['post', 'comment', 'article', 'listing', 'event']

class ContentAuthor(BaseModel):
    id: int
    username: str
    public_id: str

class ModerationAction(BaseModel):
    method: Literal['DELETE', 'POST']
    path: str
    enabled: bool

class ContentItem(BaseModel):
    type: Kind
    id: int
    text: str
    author: ContentAuthor
    author_deleted: bool
    created_at: datetime
    action: ModerationAction
    media_urls: list[str]

class ContentPage(BaseModel):
    items: list[ContentItem]
    total: int
    page: int
    limit: int
    has_more: bool


def require_staff(user: Annotated[User, Depends(get_current_user)]):
    require_role(user, 'ADMIN', 'MODERATOR')
    return user
Staff = Annotated[User, Depends(require_staff)]

# Closed allowlist: adding a table requires a deliberate permission decision.
MODELS = {'post': (Post, Post.author_id, Post.body),
          'comment': (Comment, Comment.author_id, Comment.body),
          'article': (Article, Article.author_id, Article.title + literal('\n') + Article.body_markdown),
          'listing': (Listing, Listing.seller_id, Listing.title + literal('\n') + Listing.description),
          'event': (Event, Event.organizer_id, Event.title + literal('\n') + Event.description)}


def attachments(db, kind, item):
    if kind == 'post': return [item.media_id] if item.media_id else []
    if kind in ('article', 'event'): return [item.cover_media_id] if item.cover_media_id else []
    if kind == 'listing':
        return list(db.scalars(select(ListingMedia.media_id).where(ListingMedia.listing_id == item.id)))
    return []


@router.get('', response_model=ContentPage)
def list_content(db: DbSession, actor: Staff, type: Literal['all', 'post', 'comment', 'article', 'listing', 'event'] = 'all',
                 q: Annotated[str, Query(max_length=100)] = '',
                 author_id: Annotated[int | None, Query(ge=1)] = None,
                 page: Annotated[int, Query(ge=1, le=1000000)] = 1,
                 limit: Annotated[int, Query(ge=1, le=100)] = 20):
    statements = []
    term = '%' + q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    for kind, (model, owner, text) in MODELS.items():
        if type != 'all' and kind != type: continue
        stmt = select(literal(kind).label('kind'), model.id.label('id'), owner.label('author_id'),
                      text.label('text'), model.created_at.label('created_at'))
        if kind == 'article': stmt = stmt.where(Article.published_at.is_not(None))
        if q.strip(): stmt = stmt.where(text.ilike(term, escape='\\'))
        if author_id is not None: stmt = stmt.where(owner == author_id)
        statements.append(stmt)
    merged = union_all(*statements).subquery()
    total = db.scalar(select(func.count()).select_from(merged))
    offset = (page - 1) * limit
    rows = db.execute(select(merged).order_by(merged.c.created_at.desc(), merged.c.kind, merged.c.id.desc())
                      .offset(offset).limit(limit)).all()
    items = []
    for row in rows:
        model = MODELS[row.kind][0]
        item = db.get(model, row.id)
        if item is None:
            continue  # Another moderator may have removed it after the list query.
        owner = db.get(User, row.author_id)
        event = row.kind == 'event'
        enabled = not event or (item.status == 'SCHEDULED' and item.starts_at > datetime.now(UTC))
        path = f'/events/{item.id}/cancel' if event else f'/{row.kind}s/{item.id}'
        items.append({'type': row.kind, 'id': row.id, 'text': row.text,
                      'author': {'id': owner.id, 'username': owner.username, 'public_id': owner.public_id},
                      'author_deleted': owner.deleted_at is not None, 'created_at': row.created_at,
                      'action': {'method': 'POST' if event else 'DELETE', 'path': path, 'enabled': enabled},
                      'media_urls': [f'/api/admin/content/{row.kind}/{row.id}/media/{mid}' for mid in attachments(db, row.kind, item)]})
    return {'items': items, 'total': total, 'page': page, 'limit': limit, 'has_more': offset + len(items) < total}


@router.get('/{kind}/{content_id}/media/{media_id}')
def read_content_image(kind: Kind, content_id: int, media_id: int, db: DbSession, actor: Staff):
    item = db.get(MODELS[kind][0], content_id)
    if item is None or (kind == 'article' and item.published_at is None) or media_id not in attachments(db, kind, item):
        raise HTTPException(404, 'Attached image not found.')
    media = db.get(MediaFile, media_id)
    if media is None or not media_path(media.storage_key).is_file():
        raise HTTPException(404, 'Attached image not found.')
    return FileResponse(media_path(media.storage_key), media_type=media.content_type,
        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff', 'Content-Disposition': 'inline'})
