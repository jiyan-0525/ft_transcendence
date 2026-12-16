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
from app.models import User, AuthSession, Conversation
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

@pytest.fixture
def friends(browser):
    anna, anna_id = browser
    suffix = uuid4().hex
    account = {'username': 'ws_'+suffix, 'email': suffix+'@example.com', 'password': 'Aa1!aaaa'}
    with TestClient(app, base_url='http://localhost:8000') as ben:
        ben_id = ben.post('/api/auth/register', json=account).json()['id']
        verify_account(ben, account['email'])
        ben.post('/api/auth/login', json={'email': account['email'], 'password': account['password']})
        try:
            req = anna.post('/api/friends/requests', json={'user_id': ben_id}, headers=ORIGIN).json()
            ben.post(f"/api/friends/requests/{req['id']}/accept", headers=ORIGIN)
            conv_id = anna.post('/api/conversations', json={'user_id': ben_id}, headers=ORIGIN).json()['id']
            yield anna, anna_id, ben, ben_id, conv_id
        finally:
            with SessionLocal() as db:
                db.execute(delete(Conversation).where(Conversation.id == conv_id))
                db.execute(delete(AuthSession).where(AuthSession.user_id == ben_id))
                db.execute(delete(User).where(User.id == ben_id))
                db.commit()

def test_chat_message_is_pushed_to_both_members(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    with anna.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as anna_ws, \
         ben.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ben_ws:
        for ws in (anna_ws, ben_ws):
            assert ws.receive_json()['type'] == 'ws:ready'
            assert ws.receive_json()['type'] == 'presence:update'
        sent = anna.post(f'/api/conversations/{conv_id}/messages', json={'body': 'live!'}, headers=ORIGIN).json()
        for ws in (anna_ws, ben_ws):
            assert ws.receive_json() == {'type': 'chat:message', 'payload': {'conversationId': conv_id, 'message': sent}}


def test_typing_is_forwarded_to_the_friend_only(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    with anna.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as anna_ws, \
         ben.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ben_ws:
        for ws in (anna_ws, ben_ws):
            assert ws.receive_json()['type'] == 'ws:ready'
            assert ws.receive_json()['type'] == 'presence:update'
        anna_ws.send_json({'type': 'typing:start', 'payload': {'conversationId': conv_id}})
        assert ben_ws.receive_json() == {'type': 'typing:start', 'payload': {'conversationId': conv_id, 'userId': anna_id}}
        anna_ws.send_json({'type': 'typing:start', 'payload': {'conversationId': 'x'}})
        assert anna_ws.receive_json()['payload']['code'] == 'INVALID_PAYLOAD'
        anna.delete(f'/api/friends/{ben_id}', headers=ORIGIN)
        anna_ws.send_json({'type': 'typing:stop', 'payload': {'conversationId': conv_id}})
        assert anna_ws.receive_json()['payload']['code'] == 'FORBIDDEN'

def test_notification_is_pushed_after_commit(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    with anna.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as anna_ws:
        anna_ws.receive_json()
        ben.delete(f'/api/friends/{anna_id}', headers=ORIGIN)
        req = ben.post('/api/friends/requests', json={'user_id': anna_id}, headers=ORIGIN)
        assert req.status_code == 201, req.text
        frame = anna_ws.receive_json()
        assert frame['type'] == 'notification:new'
        assert frame['payload']['kind'] == 'friend_requested'
        assert frame['payload']['actorId'] == ben_id
        newest = anna.get('/api/notifications').json()[0]
        assert newest['id'] == frame['payload']['id']

def test_presence_counts_tabs_per_user(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    with anna.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as anna_ws:
        anna_ws.receive_json()
        with ben.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ben_tab1:
            ben_tab1.receive_json()
            assert ben_tab1.receive_json() == {'type': 'presence:update', 'payload': {'userId': anna_id, 'online': True}}
            assert anna_ws.receive_json() == {'type': 'presence:update', 'payload': {'userId': ben_id, 'online': True}}
            with ben.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as ben_tab2:
                ben_tab2.receive_json()
            assert hub.connection_count(ben_id) == 1
            anna_ws.send_json({'type': 'ping'})
            assert anna_ws.receive_json() == {'type': 'pong'}
        assert anna_ws.receive_json() == {'type': 'presence:update', 'payload': {'userId': ben_id, 'online': False}}



def test_notifications_follow_the_outer_transaction(friends, monkeypatch):
    from app.notifications import notify
    anna, anna_id, ben, ben_id, conv_id = friends
    sent = []
    monkeypatch.setattr(hub, 'publish', lambda user_id, event_type, payload: sent.append(payload['kind']))
    with SessionLocal() as db:
        with db.begin_nested():
            notify(db, anna_id, ben_id, 'savepoint', 1)
        db.rollback()
        assert sent == []

        notify(db, anna_id, ben_id, 'outer', 1)
        savepoint = db.begin_nested()
        notify(db, anna_id, ben_id, 'rolled_back', 1)
        savepoint.rollback()
        db.commit()
        assert sent == ['outer']

        sent.clear()
        with db.begin_nested():
            notify(db, anna_id, ben_id, 'savepoint', 1)
        assert sent == []
        db.commit()
        assert sent == ['savepoint']


def test_failed_push_keeps_the_request_successful(friends, monkeypatch):
    anna, anna_id, ben, ben_id, conv_id = friends
    def broken(*args):
        raise RuntimeError('socket gone')
    monkeypatch.setattr(hub, 'publish', broken)
    ben.delete(f'/api/friends/{anna_id}', headers=ORIGIN)
    assert ben.post('/api/friends/requests', json={'user_id': anna_id}, headers=ORIGIN).status_code == 201
    assert anna.get('/api/notifications').json()[0]['kind'] == 'friend_requested'

def test_typing_out_of_range_conversation_id_keeps_socket_alive(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    with anna.websocket_connect('ws://localhost:8000/ws', headers=ORIGIN) as anna_ws:
        anna_ws.receive_json()
        # 2**31 is past the SERIAL (int4) id range, 2**63 past int8: both must
        # be rejected before any database query instead of breaking the socket.
        for huge in (2**31, 2**63):
            anna_ws.send_json({'type': 'typing:start', 'payload': {'conversationId': huge}})
            assert anna_ws.receive_json()['payload']['code'] == 'INVALID_PAYLOAD'
        anna_ws.send_json({'type': 'ping'})
        assert anna_ws.receive_json() == {'type': 'pong'}
