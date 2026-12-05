from fastapi.testclient import TestClient
from app.main import app
from tests.test_auth import auth, account  # noqa: F401
from tests.test_friends import new_account, login
from tests.test_media import image_bytes, image_storage  # noqa: F401


def test_friends_only_feed_pending_accepted_and_removed(auth, account):
    a,_=auth
    aid=login(a,account)
    media=a.post('/api/media',files={'file':('friends.png',image_bytes())}).json()
    apost=a.post('/api/posts',json={'body':'A private update','media_ids':[media['id']]}).json()
    with TestClient(app,base_url='https://testserver') as b, TestClient(app,base_url='https://testserver') as c:
        bid=login(b,new_account())
        login(c,new_account())
        bpost=b.post('/api/posts',json={'body':'B private update'}).json()
        cpost=c.post('/api/posts',json={'body':'Stranger newest'}).json()
        def ids(client): return {post['id'] for post in client.get('/api/posts').json()}
        assert apost['id'] in ids(a) and bpost['id'] not in ids(a)
        assert bpost['id'] in ids(b) and apost['id'] not in ids(b)
        assert cpost['id'] not in ids(a) and cpost['id'] not in ids(b)
        assert b.get(media['url']).status_code==404
        assert b.get('/api/posts?limit=1').json()[0]['id']==bpost['id']
        req=a.post('/api/friends/requests',json={'user_id':bid}).json()
        assert apost['id'] not in ids(b)
        assert b.get(media['url']).status_code==404
        assert b.post(f"/api/friends/requests/{req['id']}/reject").status_code==200
        assert apost['id'] not in ids(b)
        req=a.post('/api/friends/requests',json={'user_id':bid}).json()
        assert b.post(f"/api/friends/requests/{req['id']}/accept").status_code==200
        assert {apost['id'],bpost['id']} <= ids(a)
        assert {apost['id'],bpost['id']} <= ids(b)
        assert cpost['id'] not in ids(a) and cpost['id'] not in ids(b)
        assert b.get(media['url']).status_code==200
        assert c.get(media['url']).status_code==404
        assert a.delete(f'/api/friends/{bid}').status_code==204
        assert apost['id'] not in ids(b) and bpost['id'] not in ids(a)
        assert b.get(media['url']).status_code==404
        assert a.get(media['url']).status_code==200
        assert b.get(f'/api/users/{aid}').status_code==200  # Profiles are a separate policy.
