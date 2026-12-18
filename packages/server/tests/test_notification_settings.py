from fastapi.testclient import TestClient
from app.main import app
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

    ben.patch('/api/notifications/settings', json={'post_liked': False}, headers=ORIGIN)

    assert ben.get('/api/notifications/settings').json()['post_liked'] is False

    assert anna.get('/api/notifications/settings').json()['post_liked'] is True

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


def test_patch_mutes_and_unmutes_a_kind(browser):
    client, uid = browser
    url = '/api/notifications/settings'

    res = client.patch(url, json={'post_liked': False}, headers=ORIGIN)
    assert res.status_code == 200
    assert res.json()['post_liked'] is False

    res = client.patch(url, json={'post_liked': True}, headers=ORIGIN)
    assert res.json()['post_liked'] is True


def test_patch_rejects_unknown_kind_and_changes_nothing(browser):
    client, uid = browser
    url = '/api/notifications/settings'

    res = client.patch(url, json={'pizza': False, 'post_liked': False}, headers=ORIGIN)
    assert res.status_code == 422
    assert res.json()['error']['code'] == 'INVALID_PAYLOAD'

    assert client.get(url).json()['post_liked'] is True


def test_patch_rejects_foreign_origin(browser):
    client, uid = browser
    res = client.patch('/api/notifications/settings', json={'post_liked': False},
                       headers={'Origin': 'https://evil.example'})
    assert res.status_code == 403
