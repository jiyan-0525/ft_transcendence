from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from app.database import SessionLocal
from app.main import app
from app.models import AdminAudit, User
from tests.test_auth import auth, account, credentials  # noqa: F401
from tests.test_friends import login, new_account, befriend


def promote(db, uid, role='ADMIN'):
    db.get(User, uid).role = role
    db.commit()


def test_admin_routes_enforce_platform_role_and_forbid_registration_escalation(auth, account):
    a, db = auth
    assert a.get('/api/admin/users').status_code == 401
    assert a.post('/api/auth/register', json={**account, 'role': 'ADMIN'}).status_code == 422
    uid = login(a, account)
    for role in ('USER', 'MODERATOR'):
        promote(db, uid, role)
        assert a.get('/api/admin/users').status_code == 403
        assert a.patch(f'/api/admin/users/{uid}', json={'role': 'ADMIN', 'current_password': account['password']}).status_code == 403
        assert a.get('/api/admin/audit').status_code == 403


def test_admin_list_search_update_and_audit(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    with TestClient(app, base_url='https://testserver') as b:
        other = new_account(); bid = login(b, other)
        rows = a.get('/api/admin/users', params={'q': other['username']}).json()
        assert len(rows) == 1 and rows[0]['email'] == other['email']
        assert a.get('/api/admin/users?limit=101').status_code == 422
        assert a.patch(f'/api/admin/users/{bid}', json={'role': 'MODERATOR', 'current_password': 'wrong'}).status_code == 403
        assert a.patch(f'/api/admin/users/{bid}', json={'role': 'OWNER', 'current_password': account['password']}).status_code == 422
        changed = a.patch(f'/api/admin/users/{bid}', json={'role': 'MODERATOR', 'current_password': account['password']})
        assert changed.status_code == 200 and changed.json()['role'] == 'MODERATOR'
        assert b.get('/api/auth/me').status_code == 401
        assert b.post('/api/auth/login', json=credentials(other)).status_code == 200
        assert b.get('/api/admin/users').status_code == 403
        audit = a.get('/api/admin/audit').json()
        assert audit[0]['target_id'] == bid
        assert 'current_password' not in str(audit) and account['password'] not in str(audit)


def test_last_active_admin_and_non_admin_moderation_scope(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    assert a.patch(f'/api/admin/users/{aid}', json={'role': 'USER', 'current_password': account['password']}).status_code == 409
    assert a.patch(f'/api/admin/users/{aid}', json={'is_active': False, 'current_password': account['password']}).status_code == 409
    assert a.get('/api/auth/me').json()['role'] == 'ADMIN'
    with TestClient(app, base_url='https://testserver') as b:
        other = new_account(); bid = login(b, other)
        assert a.patch(f'/api/admin/users/{bid}', json={'role': 'ADMIN', 'current_password': account['password']}).status_code == 200
        assert a.patch(f'/api/admin/users/{aid}', json={'role': 'USER', 'current_password': account['password']}).status_code == 200
        assert a.get('/api/auth/me').status_code == 401


def test_disabled_user_login_and_restore_blocked_then_reactivation(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    with TestClient(app, base_url='https://testserver') as b:
        other = new_account(); bid = login(b, other)
        assert a.patch(f'/api/admin/users/{bid}', json={'is_active': False, 'current_password': account['password']}).status_code == 200
        assert b.get('/api/auth/me').status_code == 401
        assert b.post('/api/auth/login', json=credentials(other)).status_code == 401
        assert a.patch(f'/api/admin/users/{bid}', json={'is_active': True, 'current_password': account['password']}).status_code == 200
        assert b.post('/api/auth/login', json=credentials(other)).status_code == 200
        assert a.post(f'/api/admin/users/{bid}/revoke-sessions', json={'current_password': account['password']}).status_code == 204
        assert b.get('/api/auth/me').status_code == 401


def test_administrator_cannot_read_other_peoples_conversation(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    with TestClient(app, base_url='https://testserver') as b, TestClient(app, base_url='https://testserver') as c:
        bid = login(b, new_account()); cid = login(c, new_account()); befriend(b, c, cid)
        conv = b.post('/api/conversations', json={'user_id': cid}).json()['id']
        assert a.get(f'/api/conversations/{conv}/messages').status_code == 404
        assert a.post(f'/api/conversations/{conv}/messages', json={'body': 'Staff override'}).status_code == 404


def test_concurrent_admin_demotion_retains_one_active_admin():
    # Real independent transactions; fixture savepoints would hide users from peers.
    accounts = [new_account(), new_account()]
    clients = [TestClient(app, base_url='https://testserver') for _ in accounts]
    ids = []
    try:
        for client, acc in zip(clients, accounts):
            client.__enter__(); ids.append(login(client, acc))
        with SessionLocal() as db:
            for uid in ids: db.get(User, uid).role = 'ADMIN'
            db.commit()
        barrier = Barrier(2)
        def demote(index):
            barrier.wait(timeout=10)
            return clients[index].patch(f'/api/admin/users/{ids[index]}', json={'role': 'USER', 'current_password': accounts[index]['password']}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(demote, range(2)))
        assert sorted(results) == [200, 409]
        with SessionLocal() as db:
            assert len(list(db.scalars(select(User.id).where(User.id.in_(ids), User.role == 'ADMIN', User.is_active.is_(True))))) == 1
    finally:
        for client in clients: client.__exit__(None, None, None)
        if ids:
            with SessionLocal() as db:
                db.execute(delete(AdminAudit).where(AdminAudit.target_id.in_(ids)))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()


def test_cannot_make_unverified_user_the_only_effective_administrator(auth, account):
    a, db = auth
    aid = login(a, account); promote(db, aid)
    other = new_account()
    uid = a.post('/api/auth/register', json=other).json()['id']
    assert a.patch(f'/api/admin/users/{uid}', json={'role': 'ADMIN', 'current_password': account['password']}).status_code == 422
    assert a.patch(f'/api/admin/users/{aid}', json={'role': 'USER', 'current_password': account['password']}).status_code == 409
