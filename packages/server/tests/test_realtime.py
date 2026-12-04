import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from tests.test_auth import auth, account
from tests.test_friends import new_account, login, befriend

def test_ws_requires_login(auth):
    client, _ = auth
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass

def test_ws_ping(auth, account):
    anna, _ = auth
    login(anna, account)
    with anna.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        ws.send_json({"type": "nonsense"})
        assert ws.receive_json()["type"] == "ws:error"