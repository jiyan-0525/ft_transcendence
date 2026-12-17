from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import NotificationMute
from app.notifications import NOTIFICATION_KINDS
from tests.test_realtime import browser, friends, ORIGIN  # noqa: F401


def test_new_user_has_all_kinds_enabled(browser):
    client, uid = browser
    res = client.get('/api/notifications/settings')
    assert res.status_code == 200
    assert res.json() == {kind: True for kind in NOTIFICATION_KINDS}


def test_notification_settings_require_login():
    with TestClient(app) as client:
        res = client.get('/api/notifications/settings')
        assert res.status_code == 401


def test_muted_kind_is_reported_and_not_delivered(friends):
    anna, anna_id, ben, ben_id, conv_id = friends

    # 1. Ben schaltet post_liked aus (direkt in der DB)
    with SessionLocal() as db:
        db.add(NotificationMute(user_id=ben_id, kind='post_liked'))
        db.commit()

    # 2. GET zeigt post_liked = False bei Ben
    assert ben.get('/api/notifications/settings').json()['post_liked'] is False

    # 3. Anna ist nicht betroffen
    assert anna.get('/api/notifications/settings').json()['post_liked'] is True

    # 4. Anna liked Bens Post → Ben bekommt KEINE neue Notification
    #    (Ben braucht dafür erst einen Post)
    post = ben.post('/api/posts', json={'body': 'hello'}, headers=ORIGIN).json()
    try:
        before = ben.get('/api/notifications/unread-count').json()['unread_count']
        anna.put(f"/api/posts/{post['id']}/like", headers=ORIGIN)
        after = ben.get('/api/notifications/unread-count').json()['unread_count']
        assert after == before
        anna.post(f"/api/posts/{post['id']}/comments", json={'body': '...'}, headers=ORIGIN)
        after = ben.get('/api/notifications/unread-count').json()['unread_count']
        assert after == before + 1
    finally:
        ben.delete(f"/api/posts/{post['id']}", headers=ORIGIN)
