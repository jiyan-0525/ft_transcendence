from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.main import app
from app.models import Article, Comment, User
from tests.test_auth import account, auth  # noqa: F401
from tests.test_friends import login, new_account


def article(client, *, publish=True):
    response = client.post('/api/articles', json={
        'title': 'Discussion ' + uuid4().hex, 'body_markdown': 'An article.', 'publish': publish,
    })
    assert response.status_code == 201
    return response.json()


def test_article_comments_require_session(auth):
    client, _ = auth
    assert client.get('/api/articles/1/comments').status_code == 401
    assert client.post('/api/articles/1/comments', json={'body': 'Hi'}).status_code == 401


def test_article_discussion_counts_permissions_notifications_and_deletion(auth, account):
    owner, db = auth
    login(owner, account)
    source = article(owner)
    endpoint = f"/api/articles/{source['id']}/comments"
    assert source['comment_count'] == 0
    assert owner.get(endpoint).json() == []

    with TestClient(app, base_url='https://testserver') as reader:
        reader_id = login(reader, new_account())  # No friendship required for a published article.
        created = reader.post(endpoint, json={'body': '  Useful article!  '})
        assert created.status_code == 201
        comment = created.json()
        assert comment['article_id'] == source['id']
        assert comment['post_id'] is None
        assert comment['author_id'] == reader_id
        assert comment['body'] == 'Useful article!'
        assert owner.get(endpoint).json() == [comment]
        assert owner.get(f"/api/articles/{source['slug']}").json()['comment_count'] == 1
        listed = next(a for a in reader.get('/api/articles').json() if a['id'] == source['id'])
        assert listed['comment_count'] == 1
        notices = owner.get('/api/notifications').json()
        assert any(n['kind'] == 'article_commented' and n['resource_id'] == source['id'] for n in notices)

        # Owning the article alone does not grant moderation over another user's comment.
        assert owner.delete(f"/api/comments/{comment['id']}").status_code == 403
        assert reader.delete(f"/api/comments/{comment['id']}").status_code == 204
        assert owner.get(f"/api/articles/{source['slug']}").json()['comment_count'] == 0

        own = owner.post(endpoint, json={'body': 'Author reply'}).json()
        assert not any(n['kind'] == 'article_commented' for n in reader.get('/api/notifications').json())
        db.get(User, reader_id).role = 'MODERATOR'
        db.commit()
        assert reader.delete(f"/api/comments/{own['id']}").status_code == 204

        # Article deletion cascades discussion rows while preserving other discussions.
        owner.post(endpoint, json={'body': 'Removed with the source'})
        assert owner.delete(f"/api/articles/{source['id']}").status_code == 204
        assert reader.get(endpoint).status_code == 404
        assert db.scalar(select(Comment.id).where(Comment.article_id == source['id'])) is None


def test_draft_hidden_owner_validation_and_origin(auth, account):
    owner, db = auth
    owner_id = login(owner, account)
    draft = article(owner, publish=False)
    endpoint = f"/api/articles/{draft['id']}/comments"
    # Draft discussions are closed, even for the author.
    assert owner.get(endpoint).status_code == 404
    assert owner.post(endpoint, json={'body': 'Not yet'}).status_code == 404
    with TestClient(app, base_url='https://testserver') as reader:
        login(reader, new_account())
        assert reader.get(endpoint).status_code == 404
        owner.post(f"/api/articles/{draft['id']}/publish")
        for payload in ({'body': '   '}, {'body': 'x' * 501}, {'body': 'Hi', 'author_id': owner_id}):
            assert reader.post(endpoint, json=payload).status_code == 422
        assert reader.post(endpoint, json={'body': 'Hi'}, headers={'Origin': 'https://evil.example'}).status_code == 403
        assert reader.get('/api/articles/2147483648/comments').status_code == 422
        assert reader.get(endpoint + '?after=2147483648').status_code == 422
        db.get(User, owner_id).is_active = False
        db.commit()
        assert reader.get(endpoint).status_code == 404
        assert reader.post(endpoint, json={'body': 'Hidden'}).status_code == 404


def test_totals_exceed_loaded_page_and_deleted_cursor_still_advances(auth, account):
    owner, db = auth
    uid = login(owner, account)
    source = article(owner)
    post = owner.post('/api/posts', json={'body': 'Personal post'}).json()
    db.add_all([Comment(article_id=source['id'], author_id=uid, body=f'Article {i}') for i in range(53)])
    db.add_all([Comment(post_id=post['id'], author_id=uid, body=f'Post {i}') for i in range(52)])
    db.commit()
    for kind, target, total in [('articles', source['id'], 53), ('posts', post['id'], 52)]:
        endpoint = f'/api/{kind}/{target}/comments'
        first = owner.get(endpoint).json()
        assert len(first) == 50
        cursor = first[-1]['id']
        assert owner.delete(f'/api/comments/{cursor}').status_code == 204
        second = owner.get(endpoint + f'?after={cursor}').json()
        assert len(second) == total - 50
        assert not set(c['id'] for c in first) & set(c['id'] for c in second)
        listed = next(item for item in owner.get(f'/api/{kind}').json() if item['id'] == target)
        assert listed['comment_count'] == total - 1


def test_inactive_comment_authors_are_hidden_from_lists_and_counts(auth, account):
    owner, db = auth
    login(owner, account)
    source = article(owner)
    with TestClient(app, base_url='https://testserver') as reader:
        rid = login(reader, new_account())
        reader.post(f"/api/articles/{source['id']}/comments", json={'body': 'Hidden after disabling'})
        db.get(User, rid).is_active = False
        db.commit()
        assert owner.get(f"/api/articles/{source['id']}/comments").json() == []
        assert owner.get(f"/api/articles/{source['slug']}").json()['comment_count'] == 0


def test_database_requires_exactly_one_comment_target(auth, account):
    owner, db = auth
    uid = login(owner, account)
    source = article(owner)
    post = owner.post('/api/posts', json={'body': 'A post'}).json()
    for targets in ({}, {'post_id': post['id'], 'article_id': source['id']}):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(Comment(author_id=uid, body='Invalid target', **targets))
            db.flush()


def test_notification_failure_rolls_back_article_comment(monkeypatch):
    # Use the real get_db dependency, so rollback is tested at the request boundary.
    with TestClient(app, base_url='https://testserver', raise_server_exceptions=False) as owner:
        login(owner, new_account())
        source = article(owner)
        def broken(*args, **kwargs):
            raise RuntimeError('notification unavailable')
        monkeypatch.setattr('app.comments.notify', broken)
        assert owner.post(f"/api/articles/{source['id']}/comments", json={'body': 'Must roll back'}).status_code == 500
        with SessionLocal() as db:
            assert db.scalar(select(Comment.id).where(Comment.article_id == source['id'])) is None
            assert db.get(Article, source['id']) is not None
