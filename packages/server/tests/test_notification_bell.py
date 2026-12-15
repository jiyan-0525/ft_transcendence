from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Notification
from tests.test_auth import account, auth  # noqa: F401
from tests.test_friends import login, new_account


def seed(db, recipient, actor, count):
    rows = [Notification(recipient_id=recipient, actor_id=actor, kind='post_liked', resource_id=i + 1)
            for i in range(count)]
    db.add_all(rows)
    db.commit()
    return [row.id for row in rows]


def test_batch_read_acknowledges_only_selected_owned_notifications(auth, account):
    owner, db = auth
    uid = login(owner, account)
    with TestClient(app, base_url='https://testserver') as other:
        other_uid = login(other, new_account())
        mine = seed(db, uid, other_uid, 3)
        theirs = seed(db, other_uid, uid, 1)[0]
        result = owner.post('/api/notifications/read', json={'ids': [mine[0], mine[0], theirs, 2147483647]})
        assert result.status_code == 200
        assert result.json() == {'read_ids': [mine[0]], 'unread_count': 2}
        assert db.get(Notification, theirs).read_at is None
        assert db.get(Notification, mine[1]).read_at is None
        first_read = db.get(Notification, mine[0]).read_at
        assert first_read is not None
        # Repeated observations acknowledge the same row without changing its timestamp.
        assert owner.post('/api/notifications/read', json={'ids': [mine[0]]}).json() == result.json()
        db.expire_all()
        assert db.get(Notification, mine[0]).read_at == first_read
        # A newly arriving, unobserved notification stays unread.
        newest = seed(db, uid, other_uid, 1)[0]
        assert owner.post('/api/notifications/read', json={'ids': [mine[1], mine[2]]}).json()['unread_count'] == 1
        assert db.get(Notification, newest).read_at is None
        assert other.get('/api/notifications/unread-count').json()['unread_count'] == 1


def test_batch_read_requires_auth_and_trusted_origin_and_valid_ids(auth, account):
    owner, db = auth
    assert owner.post('/api/notifications/read', json={'ids': [1]}).status_code == 401
    uid = login(owner, account)
    ids = seed(db, uid, uid, 1)
    assert owner.post('/api/notifications/read', json={'ids': ids}, headers={'Origin': 'https://evil.example'}).status_code == 403
    for payload in ({'ids': []}, {'ids': [True]}, {'ids': ['1']}, {'ids': [0]},
                    {'ids': [2147483648]}, {'ids': [1] * 101}, {'ids': ids, 'recipient_id': uid}):
        assert owner.post('/api/notifications/read', json=payload).status_code == 422
    assert db.get(Notification, ids[0]).read_at is None


def test_notification_history_paginates_without_marking_anything_read(auth, account):
    owner, db = auth
    uid = login(owner, account)
    ids = seed(db, uid, uid, 23)
    first = owner.get('/api/notifications?limit=20').json()
    assert [row['id'] for row in first] == list(reversed(ids))[:20]
    second = owner.get(f"/api/notifications?limit=20&before={first[-1]['id']}").json()
    assert [row['id'] for row in second] == list(reversed(ids))[-3:]
    assert owner.get('/api/notifications/unread-count').json()['unread_count'] == 23
    assert all(value is None for value in db.scalars(select(Notification.read_at).where(Notification.id.in_(ids))))
    assert owner.get('/api/notifications?before=2147483648').status_code == 422
