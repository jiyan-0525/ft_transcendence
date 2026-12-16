from fastapi.testclient import TestClient
from tests.test_realtime import browser, friends, ORIGIN # noqa: F401
from app.main import app

def test_read_all_marks_only_my_notifications(friends):
    anna, anna_id, ben, ben_id, conv_id = friends
    
    assert ben.get('/api/notifications/unread-count').json() == {'unread_count': 1}
    res = ben.post('/api/notifications/read-all', headers=ORIGIN)
    assert res.status_code == 204
    assert ben.get('/api/notifications/unread-count').json() == {'unread_count': 0}
    assert anna.get('/api/notifications/unread-count').json() == {'unread_count': 1}

def test_read_all_requires_login():
    with TestClient(app) as client:
        res = client.post('/api/notifications/read-all', headers=ORIGIN)
        assert res.status_code == 401