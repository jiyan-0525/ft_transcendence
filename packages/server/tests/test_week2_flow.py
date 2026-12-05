"""Cross-module acceptance with isolated authenticated users and actual image bytes."""
from fastapi.testclient import TestClient
from app.main import app
from tests.test_auth import auth, account  # noqa: F401
from tests.test_friends import login, new_account
from tests.test_media import image_bytes, image_storage  # noqa: F401


def test_friends_image_interactions_chat_notifications_and_revocation(auth, account):
    a, _ = auth
    aid = login(a, account)
    with TestClient(app, base_url='https://testserver') as b, TestClient(app, base_url='https://testserver') as c:
        bid = login(b, new_account()); login(c, new_account())
        media = a.post('/api/media', files={'file': ('post.png', image_bytes())}).json()
        post = a.post('/api/posts', json={'body': 'Friends only', 'media_ids': [media['id']]}).json()
        path = f"/api/posts/{post['id']}"
        for stranger in (b, c):
            assert stranger.get(media['url']).status_code == 404
            assert stranger.get(path + '/comments').status_code == 404
            assert stranger.post(path + '/comments', json={'body': 'hidden'}).status_code == 404
            assert stranger.put(path + '/like').status_code == 404
        request = a.post('/api/friends/requests', json={'user_id': bid}).json()
        assert b.get('/api/notifications').json()[0]['kind'] == 'friend_requested'
        assert b.post(f"/api/friends/requests/{request['id']}/accept").status_code == 200
        assert b.get(media['url']).status_code == 200
        assert b.post(path + '/comments', json={'body': 'Nice photo'}).status_code == 201
        assert b.put(path + '/like').json()['like_count'] == 1
        assert b.put(path + '/like').json()['like_count'] == 1
        notifications = a.get('/api/notifications').json()
        assert [n['kind'] for n in notifications].count('post_liked') == 1
        assert {n['kind'] for n in notifications} == {'friend_accepted', 'post_commented', 'post_liked'}
        assert a.get('/api/notifications/unread-count').json()['unread_count'] == 3
        nid = notifications[0]['id']
        assert c.post(f'/api/notifications/{nid}/read').status_code == 404
        assert a.post(f'/api/notifications/{nid}/read').status_code == 204
        assert a.post(f'/api/notifications/{nid}/read').status_code == 204
        assert a.get('/api/notifications/unread-count').json()['unread_count'] == 2
        assert c.get('/api/notifications').json() == []
        assert b.delete(path + '/like').json()['like_count'] == 0
        assert b.get(path + '/comments').json()[0]['body'] == 'Nice photo'
        conv = a.post('/api/conversations', json={'user_id': bid}).json()['id']
        assert a.post(f'/api/conversations/{conv}/messages', json={'body': 'Hello friend'}).status_code == 201
        assert b.get('/api/conversations').json()[0]['unread_count'] == 1
        assert b.get(f'/api/conversations/{conv}/messages').json()[0]['body'] == 'Hello friend'
        assert b.post(f'/api/conversations/{conv}/read').status_code == 204
        assert b.get('/api/conversations').json()[0]['unread_count'] == 0
        assert c.get(f'/api/conversations/{conv}/messages').status_code == 404
        assert a.delete(f'/api/friends/{bid}').status_code == 204
        assert b.get(media['url']).status_code == 404
        assert b.get(path + '/comments').status_code == 404
        assert b.put(path + '/like').status_code == 404
        assert b.get(f'/api/conversations/{conv}/messages').status_code == 200
        assert b.post(f'/api/conversations/{conv}/messages', json={'body': 'Blocked'}).status_code == 403
        # No unfriend notification; historical notification stays recipient-only.
        assert a.get('/api/notifications/unread-count').json()['unread_count'] == 2


def test_notification_requires_session_and_self_interactions_do_not_notify(auth, account):
    a, _ = auth
    assert a.get('/api/notifications').status_code == 401
    assert a.get('/api/notifications/unread-count').status_code == 401
    login(a, account)
    post = a.post('/api/posts', json={'body': 'My own post'}).json()
    path = f"/api/posts/{post['id']}"
    assert a.post(path + '/comments', json={'body': 'My own comment'}).status_code == 201
    assert a.put(path + '/like').status_code == 200
    assert a.get('/api/notifications').json() == []
    assert a.get('/api/notifications/unread-count').json() == {'unread_count': 0}
