from tests.mailbox import verify_account
from datetime import UTC, datetime, timedelta
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy import delete, select
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import User, AuthSession
from app.realtime import hub

ORIGIN = {'Origin': 'http://localhost:5173'}

@pytest.fixture
def browser():
    suffix = uuid4().hex
    account = {'username': 'ws_'+suffix, 'email': suffix+'@example.com', 'password': 'Aa1!aaaa'}
    with TestClient(app, base_url='http://localhost:8000') as client:
        uid = client.post('/api/auth/register', json=account).json()['id']
        verify_account(client, account["email"])
        client.post('/api/auth/login', json={'email': account['email'], 'password': account['password']})
        try:
            yield client, uid
        finally:
            with SessionLocal() as db:
                db.execute(delete(AuthSession).where(AuthSession.user_id == uid))
                db.execute(delete(User).where(User.id == uid))
                db.commit()


def test_bad_handshake():
    with TestClient(app) as client:
        for headers in ({}, {'Origin': 'https://evil.example'}, ORIGIN):
            with pytest.raises(WebSocketDisconnect) as error:
                with client.websocket_connect('ws://localhost:8000/ws', headers=headers):
                    pytest.fail('Handshake accepted')
            assert error.value.code in (4401, 4403)


def test_frames_multitab_and_cleanup(browser):
    client, uid = browser
    with client.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as a:
        assert a.receive_json() == {'type':'ws:ready', 'payload':{'userId':uid}}
        for text in ('null', '[]', 'bad json', '{"type":1}'):
            a.send_text(text)
            assert a.receive_json()['type'] == 'ws:error'
        a.send_json({'type':'chat:send', 'payload':{'userId':999}})
        assert a.receive_json()['payload']['code'] == 'UNSUPPORTED_EVENT'
        with client.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as b:
            b.receive_json()
            assert hub.connection_count(uid) == 2
            client.portal.call(hub.send_user, uid, 'notification:new', {'id':42})
            for ws in (a,b):
                assert ws.receive_json() == {'type':'notification:new','payload':{'id':42}}
            client.portal.call(hub.send_user, uid+99999, 'notification:new', {'id':43})
            a.send_json({'type':'ping'})
            assert a.receive_json() == {'type':'pong'}
        assert hub.connection_count(uid) == 1
    assert hub.connection_count(uid) == 0


@pytest.mark.parametrize('state', ['logout','expired','disabled'])
def test_idle_session_invalidation(browser, monkeypatch, state):
    client, uid = browser
    monkeypatch.setattr(settings, 'ws_session_check_seconds', .02)
    with client.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ws:
        ws.receive_json()
        if state == 'logout':
            client.post('/api/auth/logout')
        else:
            with SessionLocal() as db:
                if state == 'expired':
                    db.scalar(select(AuthSession).where(AuthSession.user_id == uid)).expires_at = datetime.now(UTC)-timedelta(seconds=1)
                else:
                    db.get(User, uid).is_active = False
                db.commit()
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 4401
    assert hub.connection_count(uid) == 0


def test_limits_and_idle(browser, monkeypatch):
    client, _ = browser
    for binary in (True,False):
        with client.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ws:
            ws.receive_json()
            if binary: ws.send_bytes(b'data')
            else: ws.send_text('a' * (settings.ws_max_message_bytes+1))
            with pytest.raises(WebSocketDisconnect) as error: ws.receive_json()
            assert error.value.code == (1003 if binary else 1009)
    monkeypatch.setattr(settings,'ws_idle_seconds',.02)
    with client.websocket_connect('ws://localhost:8000/ws',headers=ORIGIN) as ws:
        ws.receive_json()
        with pytest.raises(WebSocketDisconnect) as error: ws.receive_json()
        assert error.value.code == 1001


def test_production_origin(browser,monkeypatch):
    client,_=browser
    monkeypatch.setattr(settings,'app_env','production')
    monkeypatch.setattr(settings,'auth_allowed_origin','https://social.example')
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('ws://localhost:8000/ws',headers=ORIGIN): pytest.fail('Bad Origin')
    with client.websocket_connect('ws://localhost:8000/ws',headers={'Origin':'https://social.example'}) as ws:
        assert ws.receive_json()['type']=='ws:ready'


def test_password_reset_closes_existing_socket(browser, monkeypatch):
    from tests.mailbox import token_for
    client, uid = browser
    email = client.get('/api/auth/me').json()['email']
    monkeypatch.setattr(settings, 'ws_session_check_seconds', .02)
    with client.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ws:
        assert ws.receive_json()['type'] == 'ws:ready'
        assert client.post('/api/auth/forgot-password', json={'email': email}).status_code == 202
        token = token_for(email, 'reset-password')
        assert client.post('/api/auth/reset-password', json={'token': token, 'new_password': 'Bb2!a-secure-new-password'}).status_code == 204
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 4401
    assert hub.connection_count(uid) == 0
