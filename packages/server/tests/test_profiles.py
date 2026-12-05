from fastapi.testclient import TestClient
from app.main import app
from tests.test_auth import auth, account  # noqa: F401
from tests.test_friends import new_account, login
from tests.test_media import image_bytes, image_storage  # noqa: F401


def test_avatar_sharing_and_replacement(auth, account):
    client, _ = auth
    uid = login(client, account)
    first = client.post('/api/media', files={'file': ('a.png', image_bytes())}).json()
    second = client.post('/api/media', files={'file': ('a.png', image_bytes())}).json()
    path='/api/users/me/avatar'
    with TestClient(app, base_url='https://testserver') as other:
        login(other, new_account())
        assert other.get(first['url']).status_code == 404
        assert other.put(path,json={'media_id':first['id']}).status_code == 404
        assert client.put(path,json={'media_id':first['id']},headers={'Origin':'https://evil.example'}).status_code == 403
        result=client.put(path,json={'media_id':first['id']})
        assert result.status_code == 200
        assert set(result.json()) == {'id','username','avatar_url','bio','created_at','is_me','public_id'}
        assert other.get(f'/api/users/{uid}').json()['avatar_url']==first['url']
        assert other.get(first['url']).status_code == 200
        assert other.get(second['url']).status_code == 404
        assert client.put(path,json={'media_id':second['id']}).status_code==200
        assert other.get(first['url']).status_code == 404
        assert other.get(second['url']).status_code == 200
        assert client.get('/api/users/by-username/'+account['username']).json()['avatar_url']==second['url']
        assert client.delete(path).json()['avatar_url'] is None
        assert other.get(second['url']).status_code == 404
        assert client.get(second['url']).status_code == 200
    with TestClient(app,base_url='https://testserver') as guest:
        assert guest.get(f'/api/users/{uid}').status_code == 401
        assert guest.get(second['url']).status_code == 401


def test_profile_read_edit_and_session_avatar(auth, account):
    client, _ = auth
    uid=login(client,account)
    initial=client.get('/api/users/by-username/'+account['username']).json()
    assert initial['is_me'] is True and initial['bio'] is None
    assert initial['created_at'] and initial['id']==uid
    assert client.patch('/api/users/me',json={'bio':'  Hello Cooper  '}).json()['bio']=='Hello Cooper'
    assert client.patch('/api/users/me',json={'bio':'x'*501}).status_code==422
    assert client.patch('/api/users/me',json={'id':uid+1,'bio':'bad'}).status_code==422
    assert client.patch('/api/users/me',json={'bio':'bad'},headers={'Origin':'https://evil.example'}).status_code==403
    with TestClient(app,base_url='https://testserver') as other:
        login(other,new_account())
        viewed=other.get(f'/api/users/{uid}').json()
        assert viewed['is_me'] is False and viewed['bio']=='Hello Cooper'
        assert 'email' not in viewed
    assert client.patch('/api/users/me',json={'bio':None}).json()['bio'] is None
