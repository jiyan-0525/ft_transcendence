from datetime import UTC, datetime, timedelta
from hashlib import sha256
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import mailer
from app.auth import COOKIE_NAME
from app.config import settings
from app.main import app
from app.models import AccountLimit, AccountToken, AuthSession, User
from tests.test_auth import auth, account, credentials  # noqa: F401
from tests.test_friends import login, new_account
from tests.mailbox import MESSAGES, token_for, verify_account

NEW_PASSWORD = 'Bb2!a-secure-new-password'


def test_verification_required_expiry_replay_and_hash_only(auth, account):
    a, db = auth
    registered = a.post('/api/auth/register', json=account)
    assert registered.status_code == 201 and registered.json()['email_verified'] is False
    assert a.post('/api/auth/login', json=credentials(account)).status_code == 403
    token = token_for(account['email'])
    assert token not in registered.text
    row = db.scalar(select(AccountToken).where(AccountToken.token_hash == sha256(token.encode()).hexdigest()))
    assert row and row.purpose == 'verify' and row.token_hash != token
    assert a.post('/api/auth/verify-email', json={'token': token}, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert a.post('/api/auth/reset-password', json={'token': token, 'new_password': NEW_PASSWORD}).status_code == 400
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1); db.commit()
    assert a.post('/api/auth/verify-email', json={'token': token}).status_code == 400
    assert a.post('/api/auth/verification-email', json={'email': account['email']}).status_code == 202
    fresh = token_for(account['email'])
    assert fresh != token
    assert a.post('/api/auth/verify-email', json={'token': fresh}).status_code == 204
    assert a.post('/api/auth/verify-email', json={'token': fresh}).status_code == 400
    assert a.post('/api/auth/login', json=credentials(account)).status_code == 200


def test_remember_cookie_and_server_expiry(auth, account):
    a, db = auth
    login(a, account)
    normal = db.scalar(select(AuthSession).order_by(AuthSession.id.desc()).limit(1))
    assert timedelta(hours=23) < normal.expires_at - datetime.now(UTC) <= timedelta(hours=settings.auth_session_hours)
    ordinary = a.post('/api/auth/login', json=credentials(account))
    assert 'max-age' not in ordinary.headers['set-cookie'].lower()
    remembered = a.post('/api/auth/login', json={**credentials(account), 'remember_me': True})
    assert f'max-age={settings.auth_remember_days * 86400}' in remembered.headers['set-cookie'].lower()
    token = a.cookies[COOKIE_NAME]
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == sha256(token.encode()).hexdigest()))
    assert timedelta(days=settings.auth_remember_days - 1) < row.expires_at - datetime.now(UTC) <= timedelta(days=settings.auth_remember_days)
    assert a.post('/api/auth/logout').status_code == 204
    assert a.get('/api/auth/me', headers={'Cookie': f'{COOKIE_NAME}={token}'}).status_code == 401


def test_change_password_revokes_all_devices_and_reset_tokens(auth, account):
    a, db = auth
    login(a, account)
    with TestClient(app, base_url='https://testserver') as b:
        b.post('/api/auth/login', json=credentials(account))
        a.post('/api/auth/forgot-password', json={'email': account['email']})
        token = token_for(account['email'], 'reset-password')
        assert a.post('/api/auth/change-password', json={'current_password': 'wrong', 'new_password': NEW_PASSWORD}).status_code == 403
        assert a.post('/api/auth/change-password', json={'current_password': account['password'], 'new_password': 'short'}).status_code == 422
        result = a.post('/api/auth/change-password', json={'current_password': account['password'], 'new_password': NEW_PASSWORD})
        assert result.status_code == 204
        assert a.get('/api/auth/me').status_code == b.get('/api/auth/me').status_code == 401
        assert a.post('/api/auth/reset-password', json={'token': token, 'new_password': account['password']}).status_code == 400
        assert a.post('/api/auth/login', json=credentials(account)).status_code == 401
        assert a.post('/api/auth/login', json={'email': account['email'], 'password': NEW_PASSWORD}).status_code == 200


def test_reset_generic_throttled_one_use_and_revoke(auth, account):
    a, db = auth
    login(a, account)
    with TestClient(app, base_url='https://testserver') as b:
        b.post('/api/auth/login', json=credentials(account))
        count = len(MESSAGES)
        known = a.post('/api/auth/forgot-password', json={'email': account['email']})
        token = token_for(account['email'], 'reset-password')
        assert known.status_code == 202
        unknown = a.post('/api/auth/forgot-password', json={'email': 'not-an-account@example.com'})
        assert known.json() == unknown.json()
        assert a.post('/api/auth/forgot-password', json={'email': account['email']}).json() == known.json()
        assert len(MESSAGES) == count + 1
        assert a.get('/api/auth/me').status_code == 200  # Request does not log the user out.
        assert a.post('/api/auth/reset-password', json={'token': token, 'new_password': NEW_PASSWORD}).status_code == 204
        assert a.get('/api/auth/me').status_code == b.get('/api/auth/me').status_code == 401
        assert a.post('/api/auth/reset-password', json={'token': token, 'new_password': NEW_PASSWORD}).status_code == 400
        assert a.post('/api/auth/login', json={'email': account['email'], 'password': NEW_PASSWORD}).status_code == 200


def test_email_change_keeps_old_until_verified_then_revokes(auth, account):
    a, db = auth
    uid = login(a, account)
    with TestClient(app, base_url='https://testserver') as b:
        b.post('/api/auth/login', json=credentials(account))
        new_email = 'new_' + account['email']
        assert a.post('/api/auth/change-email', json={'email': new_email, 'current_password': 'wrong'}).status_code == 403
        requested = a.post('/api/auth/change-email', json={'email': new_email, 'current_password': account['password']})
        assert requested.status_code == 202
        assert a.get('/api/auth/me').json()['email'] == account['email']
        token = token_for(new_email, 'confirm-email-change')
        assert a.post('/api/auth/confirm-email-change', json={'token': token}).status_code == 204
        assert a.get('/api/auth/me').status_code == b.get('/api/auth/me').status_code == 401
        assert a.post('/api/auth/login', json=credentials(account)).status_code == 401
        assert a.post('/api/auth/login', json={'email': new_email, 'password': account['password']}).status_code == 200
        assert a.get('/api/auth/me').json()['id'] == uid
        assert a.post('/api/auth/confirm-email-change', json={'token': token}).status_code == 400


def test_email_change_conflict_at_request_and_confirmation(auth, account):
    a, db = auth
    login(a, account)
    other = new_account()
    with TestClient(app, base_url='https://testserver') as b:
        login(b, other)
        assert a.post('/api/auth/change-email', json={'email': other['email'], 'current_password': account['password']}).status_code == 409
        future = 'future_' + account['email']
        assert a.post('/api/auth/change-email', json={'email': future, 'current_password': account['password']}).status_code == 202
        token = token_for(future, 'confirm-email-change')
        b.post('/api/auth/register', json={**new_account(), 'email': future})
        assert a.post('/api/auth/confirm-email-change', json={'token': token}).status_code == 409
        assert a.get('/api/auth/me').json()['email'] == account['email']


def test_delivery_failure_rolls_back_registration_and_preserves_generic_reset(auth, account, monkeypatch):
    a, db = auth
    def fail(*args): raise mailer.MailDeliveryError('SMTP unavailable')
    monkeypatch.setattr(mailer, 'deliver_email', fail)
    assert a.post('/api/auth/register', json=account).status_code == 503
    assert db.scalar(select(User.id).where(User.email == account['email'])) is None
    assert a.post('/api/auth/forgot-password', json={'email': account['email']}).status_code == 202


def test_login_rate_limit_survives_failed_requests(auth, account):
    a, db = auth
    # Lower the persisted remaining allowance without making 30 costly hash checks.
    assert a.post('/api/auth/login', json=credentials(account)).status_code == 401
    bucket = sha256(f'login:{account["email"]}'.encode()).hexdigest()
    row = db.get(AccountLimit, bucket); row.attempts = 30; db.commit()
    assert a.post('/api/auth/login', json=credentials(account)).status_code == 429


def test_verification_resend_invalidates_previous_token_and_does_not_verify_by_request(auth, account):
    a, db = auth
    a.post('/api/auth/register', json=account)
    old = token_for(account['email'])
    a.post('/api/auth/verification-email', json={'email': account['email']})
    new = token_for(account['email'])
    assert new != old
    assert a.post('/api/auth/login', json=credentials(account)).status_code == 403
    assert a.post('/api/auth/verify-email', json={'token': old}).status_code == 400
    assert a.post('/api/auth/verify-email', json={'token': new}).status_code == 204


def test_request_origin_fallback_and_production_cookie_flags(auth, account, monkeypatch):
    a, db = auth
    assert a.post('/api/auth/register', json=account, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
    login(a, account)
    monkeypatch.setattr(settings, 'app_env', 'production')
    result = a.post('/api/auth/login', json={**credentials(account), 'remember_me': True})
    cookie = result.headers['set-cookie'].lower()
    assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
    assert result.headers['cache-control'] == 'no-store'
