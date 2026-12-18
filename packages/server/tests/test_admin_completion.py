from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
import pytest
from io import BytesIO
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import delete, or_, select, text
from app.main import app
from app.database import SessionLocal
from app.models import AccountToken, AdminAudit, Event, EventParticipant, Notification, User
from tests.test_auth import auth, account, credentials  # noqa: F401
from tests.test_admin import promote
from tests.test_friends import login, new_account, befriend
from tests.mailbox import token_for


def patch(client, uid, password, **changes):
    return client.patch(f'/api/admin/users/{uid}', json={'current_password': password, **changes})


def image(client):
    out = BytesIO(); Image.new('RGB', (4, 4), 'red').save(out, format='PNG')
    response = client.post('/api/media', files={'file': ('image.png', out.getvalue(), 'image/png')})
    assert response.status_code == 201, response.text
    return response.json()['id']


def event(client):
    start = datetime.now(UTC) + timedelta(days=3)
    response = client.post('/api/events', json={'title': 'Moderation event', 'description': 'Details', 'location': 'Augsburg',
        'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=2)).isoformat(), 'capacity': 2})
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_admin_profile_edit_email_confirmation_and_constraints(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    with TestClient(app, base_url='https://testserver') as b:
        acc = new_account(); bid = login(b, acc)
        mid = image(b)
        assert b.put('/api/users/me/avatar', json={'media_id': mid}).status_code == 200
        new_email = 'pending_' + acc['email']
        response = patch(a, bid, account['password'], username='renamed_' + str(bid), bio='New bio', email=new_email, reset_avatar=True)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['username'] == 'renamed_' + str(bid) and body['bio'] == 'New bio'
        assert body['avatar_url'] is None
        assert body['email'] == acc['email'] and body['email_verified'] is True
        assert b.get('/api/auth/me').status_code == 200
        assert b.post('/api/auth/confirm-email-change', json={'token': token_for(new_email, 'confirm-email-change')}).status_code == 204
        assert b.get('/api/auth/me').status_code == 401
        assert b.post('/api/auth/login', json={**credentials(acc), 'email': new_email}).status_code == 200
        for changes in ({'username': None}, {'email': None}, {'is_active': None}, {'username': '!bad'}, {'email_verified': True}, {'password_hash': 'x'}):
            assert patch(a, bid, account['password'], **changes).status_code == 422
        assert patch(a, bid, account['password'], username=account['username']).status_code == 409
        assert patch(a, bid, account['password'], email=account['email']).status_code == 409
        assert a.patch(f'/api/admin/users/{bid}', headers={'origin': 'https://evil.example'}, json={'bio': 'x', 'current_password': account['password']}).status_code == 403


def test_logical_delete_revokes_hides_retains_chat_and_cancels_events(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    with TestClient(app, base_url='https://testserver') as b, TestClient(app, base_url='https://testserver') as c:
        acc = new_account(); bid = login(b, acc); cid = login(c, new_account()); befriend(b, c, cid)
        conv = b.post('/api/conversations', json={'user_id': cid}).json()['id']
        assert b.post(f'/api/conversations/{conv}/messages', json={'body': 'Keep private history'}).status_code == 201
        mid = image(b)
        assert b.put('/api/users/me/avatar', json={'media_id': mid}).status_code == 200
        post = b.post('/api/posts', json={'body': 'Hidden after deletion', 'media_ids': [mid]}).json()['id']
        eid = event(b)
        assert c.post(f'/api/events/{eid}/rsvp').status_code == 201
        own_event = event(c)
        assert b.post(f'/api/events/{own_event}/rsvp').status_code == 201
        assert c.get(f'/api/posts/{post}').status_code == 200
        response = a.request('DELETE', f'/api/admin/users/{bid}', json={'current_password': account['password']})
        assert response.status_code == 204, response.text
        assert b.get('/api/auth/me').status_code == 401
        assert b.post('/api/auth/login', json=credentials(acc)).status_code == 401
        assert c.get(f'/api/users/by-id/{bid}').status_code == 404
        assert c.get(f'/api/posts/{post}').status_code == 404
        assert c.get(f'/api/media/{mid}').status_code == 404
        assert c.get(f'/api/events/{eid}').status_code == 404
        assert c.get('/api/friends').json() == []
        assert c.get(f'/api/conversations/{conv}/messages').json()[0]['body'] == 'Keep private history'
        assert a.get(f'/api/conversations/{conv}/messages').status_code == 404
        assert c.post(f'/api/conversations/{conv}/messages', json={'body': 'No longer friends'}).status_code == 403
        assert patch(a, bid, account['password'], is_active=True).status_code == 409
        assert a.get(f'/api/admin/users/{bid}').json()['deleted_at'] is not None
        assert db.get(User, bid) is not None
        assert db.scalar(select(EventParticipant).where(EventParticipant.event_id == own_event, EventParticipant.user_id == bid)).status == 'CANCELLED'
        assert any(n['kind'] == 'event_cancelled' and n['resource_id'] == eid for n in c.get('/api/notifications').json())
        assert all(t.used_at is not None for t in db.scalars(select(AccountToken).where(AccountToken.user_id == bid)))
        assert a.request('DELETE', f'/api/admin/users/{bid}', json={'current_password': account['password']}).status_code == 204
        assert a.request('DELETE', f'/api/admin/users/{aid}', json={'current_password': account['password']}).status_code == 409
        assert len(list(db.scalars(select(AdminAudit).where(AdminAudit.target_id == bid, AdminAudit.action == 'user_deleted')))) == 1


def test_moderator_content_scope_images_audit_and_event_cancel(auth, account):
    a, db = auth
    aid = login(a, account)
    assert a.get('/api/admin/content').status_code == 403
    with TestClient(app, base_url='https://testserver') as b:
        bid = login(b, new_account())
        mid = image(b); spare = image(b)
        post = b.post('/api/posts', json={'body': 'Unique moderation text', 'media_ids': [mid]}).json()['id']
        draft = b.post('/api/articles', json={'title': 'Private draft', 'body_markdown': 'Secret draft'}).json()
        eid = event(b)
        promote(db, aid, 'MODERATOR')
        for path in ('/api/admin/users', '/api/admin/audit'):
            assert a.get(path).status_code == 403
        assert patch(a, bid, account['password'], bio='intrusion').status_code == 403
        assert a.request('DELETE', f'/api/admin/users/{bid}', json={'current_password': account['password']}).status_code == 403
        result = a.get('/api/admin/content?type=post&q=Unique&limit=1').json()
        assert result['total'] == 1 and not result['has_more']
        assert result['items'][0]['id'] == post
        assert 'email' not in str(result) and 'Secret draft' not in str(a.get('/api/admin/content').json())
        assert a.get('/api/admin/content?type=message').status_code == 422
        assert a.get('/api/admin/content?limit=101').status_code == 422
        assert a.get('/api/admin/content?type=post&q=Unique&page=2').json()['items'] == []
        assert a.get(f'/api/media/{mid}').status_code == 404
        assert a.get(f'/api/admin/content/post/{post}/media/{mid}').status_code == 200
        assert a.get(f'/api/admin/content/post/{post}/media/{spare}').status_code == 404
        article = b.post('/api/articles', json={
            'title': 'Published moderation example', 'body_markdown': 'Article body', 'publish': True,
        }).json()
        for path in (f'/api/posts/{post}/comments', f"/api/articles/{article['id']}/comments"):
            created = b.post(path, json={'body': 'Moderation comment'})
            assert created.status_code == 201, created.text
            comment_id = created.json()['id']
            assert a.delete(f'/api/comments/{comment_id}').status_code == 204
            assert b.get(path).json() == []
            audit = list(db.scalars(select(AdminAudit).where(
                AdminAudit.actor_id == aid, AdminAudit.target_id == bid,
                AdminAudit.action == 'content_removed',
            )))
            assert any(row.changes == {'type': 'comment', 'resource_id': comment_id} for row in audit)
        assert a.get(f"/api/admin/content/article/{draft.get('id', 0)}/media/{mid}").status_code == 404
        assert a.patch(f'/api/events/{eid}', json={'title': 'Not organizer'}).status_code == 403
        assert a.get(f'/api/events/{eid}/participants').status_code == 403
        assert a.post(f'/api/events/{eid}/cancel', json={}).status_code == 422
        cancelled = a.post(f'/api/events/{eid}/cancel', json={'reason': 'Unsafe content'})
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()['organizer_id'] == bid
        assert any(n['kind'] == 'event_cancelled' for n in b.get('/api/notifications').json())
        assert a.delete(f'/api/posts/{post}').status_code == 204
        assert any(row.changes == {'type': 'post', 'resource_id': post} for row in db.scalars(select(AdminAudit).where(
            AdminAudit.action == 'content_removed', AdminAudit.target_id == bid)))
        assert a.get(f'/api/admin/content/post/{post}/media/{mid}').status_code == 404


def test_failed_delete_rolls_back_account_event_and_notifications(monkeypatch):
    # Independent sessions: a fixture savepoint would not prove API rollback.
    from contextlib import ExitStack
    from sqlalchemy import delete, or_
    from app import admin_users
    from app.database import SessionLocal
    from app.models import Event, Notification
    accounts = [new_account() for _ in range(3)]
    ids = []; eid = None
    try:
        with ExitStack() as stack:
            clients = [stack.enter_context(TestClient(app, base_url='https://testserver')) for _ in accounts]
            for client, acc in zip(clients, accounts): ids.append(login(client, acc))
            with SessionLocal() as db: promote(db, ids[0])
            eid = event(clients[1])
            assert clients[2].post(f'/api/events/{eid}/rsvp').status_code == 201
            def fail(*args): raise RuntimeError('notification unavailable')
            monkeypatch.setattr(admin_users, 'notify', fail)
            with TestClient(app, base_url='https://testserver', raise_server_exceptions=False) as failing:
                failing.cookies.update(clients[0].cookies)
                result = failing.request('DELETE', f'/api/admin/users/{ids[1]}', json={'current_password': accounts[0]['password']})
            assert result.status_code == 500
            with SessionLocal() as db:
                target = db.get(User, ids[1])
                assert target.is_active and target.deleted_at is None
                assert db.get(Event, eid).status == 'SCHEDULED'
                assert db.scalar(select(EventParticipant).where(EventParticipant.event_id == eid, EventParticipant.user_id == ids[2])).status == 'GOING'
                assert not list(db.scalars(select(AdminAudit).where(AdminAudit.target_id == ids[1], AdminAudit.action == 'user_deleted')))
            assert clients[1].get('/api/auth/me').status_code == 200
    finally:
        with SessionLocal() as db:
            if eid: db.execute(delete(Event).where(Event.id == eid))
            if ids:
                db.execute(delete(Notification).where(or_(Notification.recipient_id.in_(ids), Notification.actor_id.in_(ids))))
                db.execute(delete(AdminAudit).where(or_(AdminAudit.target_id.in_(ids), AdminAudit.actor_id.in_(ids))))
                db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


def test_two_admins_cannot_delete_the_last_active_admin():
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack
    from threading import Barrier
    from sqlalchemy import delete, or_
    from app.database import SessionLocal
    accounts = [new_account(), new_account()]; ids = []
    try:
        with ExitStack() as stack:
            clients = [stack.enter_context(TestClient(app, base_url='https://testserver')) for _ in accounts]
            for client, acc in zip(clients, accounts): ids.append(login(client, acc))
            with SessionLocal() as db:
                for uid in ids: db.get(User, uid).role = 'ADMIN'
                db.commit()
            barrier = Barrier(2)
            def remove(index):
                barrier.wait(timeout=10)
                return clients[index].request('DELETE', f'/api/admin/users/{ids[index]}', json={'current_password': accounts[index]['password']}).status_code
            with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(remove, range(2)))
            assert sorted(results) == [204, 409]
            with SessionLocal() as db:
                assert len(list(db.scalars(select(User.id).where(User.id.in_(ids), User.role == 'ADMIN', User.is_active.is_(True))))) == 1
    finally:
        with SessionLocal() as db:
            if ids:
                db.execute(delete(AdminAudit).where(or_(AdminAudit.target_id.in_(ids), AdminAudit.actor_id.in_(ids))))
                db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


@pytest.fixture
def real_admin_people():
    accounts = [new_account() for _ in range(3)]; ids = []
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app, base_url='https://testserver')) for _ in accounts]
        try:
            for client, acc in zip(clients, accounts): ids.append(login(client, acc))
            with SessionLocal() as db: promote(db, ids[0])
            yield clients, accounts, ids
        finally:
            with SessionLocal() as db:
                if ids:
                    db.execute(delete(Event).where(Event.organizer_id.in_(ids)))
                    db.execute(delete(Notification).where(or_(Notification.recipient_id.in_(ids), Notification.actor_id.in_(ids))))
                    db.execute(delete(AdminAudit).where(or_(AdminAudit.target_id.in_(ids), AdminAudit.actor_id.in_(ids))))
                    db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()


@pytest.mark.parametrize('delete_first', [False, True])
def test_account_deletion_races_real_rsvp_without_leaving_a_place_reserved(real_admin_people, monkeypatch, delete_first):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event as ThreadEvent
    from time import monotonic, sleep
    from app import admin_users, events
    clients, accounts, ids = real_admin_people
    eid = event(clients[2])
    entered, release = ThreadEvent(), ThreadEvent(); holder = {}
    module = admin_users if delete_first else events
    original = module.serialize_event_registration
    def paused(db, user_id):
        original(db, user_id)
        holder['pid'] = db.scalar(text('SELECT pg_backend_pid()'))
        entered.set()
        if not release.wait(10): raise RuntimeError('Test did not release first request')
    monkeypatch.setattr(module, 'serialize_event_registration', paused)
    def remove():
        return clients[0].request('DELETE', f'/api/admin/users/{ids[1]}', json={'current_password': accounts[0]['password']})
    def register(): return clients[1].post(f'/api/events/{eid}/rsvp')
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(remove if delete_first else register)
        try:
            assert entered.wait(5)
            second = pool.submit(register if delete_first else remove)
            blocked = False; deadline = monotonic() + 5
            while monotonic() < deadline:
                with SessionLocal() as db:
                    blocked = db.scalar(text('SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid)))'), {'pid': holder['pid']})
                if blocked: break
                sleep(.02)
            assert blocked and not second.done()
        finally: release.set()
        first_result = first.result(timeout=10); second_result = second.result(timeout=10)
    assert first_result.status_code == (204 if delete_first else 201), first_result.text
    assert second_result.status_code == (401 if delete_first else 204), second_result.text
    with SessionLocal() as db:
        assert db.get(User, ids[1]).deleted_at is not None
        assert not list(db.scalars(select(EventParticipant).where(EventParticipant.event_id == eid, EventParticipant.user_id == ids[1], EventParticipant.status == 'GOING')))


def test_mail_failure_does_not_save_partial_admin_profile_changes(real_admin_people, monkeypatch):
    from app import mailer
    clients, accounts, ids = real_admin_people
    def fail(*args): raise mailer.MailDeliveryError('Unavailable')
    monkeypatch.setattr(mailer, 'deliver_email', fail)
    response = patch(clients[0], ids[1], accounts[0]['password'], bio='Must roll back', email='new_' + accounts[1]['email'])
    assert response.status_code == 503
    with SessionLocal() as db:
        target = db.get(User, ids[1])
        assert target.bio is None and target.email == accounts[1]['email']
        assert db.scalar(select(AccountToken.id).where(AccountToken.user_id == ids[1], AccountToken.purpose == 'email_change')) is None
