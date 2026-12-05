from fastapi.testclient import TestClient
from app.main import app
from tests.test_auth import auth, account  # noqa: F401
from tests.test_friends import new_account, login, befriend
from tests.test_media import image_bytes, image_storage  # noqa: F401


def test_image_post_access_ownership_update_and_deletion(auth, account):
    owner, _ = auth
    login(owner, account)
    media = owner.post('/api/media', files={'file': ('post.png', image_bytes())}).json()
    private = owner.post('/api/media', files={'file': ('private.png', image_bytes())}).json()
    with TestClient(app, base_url='https://testserver') as other:
        other_id = login(other, new_account())
        assert other.get(media['url']).status_code == 404
        assert other.post('/api/posts', json={'body':'stolen', 'media_ids':[media['id']]}).status_code == 404
        assert owner.post('/api/posts', json={'body':'too many','media_ids':[media['id'],private['id']]}).status_code == 422
        assert owner.post('/api/posts', json={'body':'  '}).status_code == 422
        created=owner.post('/api/posts',json={'body':'', 'media_ids':[media['id']]})
        assert created.status_code == 201
        post=created.json()
        assert post['media']==[{'id':media['id'],'url':media['url'],'content_type':'image/png'}]
        assert other.get(media['url']).status_code==404
        assert all(p['id'] != post['id'] for p in other.get('/api/posts').json())
        befriend(owner, other, other_id)
        assert other.get(media['url']).status_code==200
        assert other.get(private['url']).status_code==404
        assert any(p['id']==post['id'] and p['media'] for p in other.get('/api/posts').json())
        path=f"/api/posts/{post['id']}"
        assert other.patch(path,json={'body':'changed'}).status_code==403
        assert other.delete(path).status_code==403
        assert owner.patch(path,json={'body':'caption'}).json()['media']==post['media']
        assert owner.patch(path,json={'body':'caption','media_ids':[]}).json()['media']==[]
        assert other.get(media['url']).status_code==404
        assert owner.patch(path,json={'body':'caption','media_ids':[media['id']]}).status_code==200
        assert other.get(media['url']).status_code==200
        assert owner.delete(path).status_code==204
        assert other.get(media['url']).status_code==404
        assert owner.get(media['url']).status_code==200
    with TestClient(app,base_url='https://testserver') as guest:
        assert guest.get(media['url']).status_code==401


def test_avatar_remains_readable_when_post_is_deleted(auth, account):
    owner,_=auth
    login(owner,account)
    media=owner.post('/api/media',files={'file':('a.png',image_bytes())}).json()
    owner.put('/api/users/me/avatar',json={'media_id':media['id']})
    post=owner.post('/api/posts',json={'body':'same image','media_ids':[media['id']]}).json()
    assert post['author_avatar_url']==media['url']
    assert owner.get('/api/auth/me').json()['avatar_url']==media['url']
    owner.delete(f"/api/posts/{post['id']}")
    with TestClient(app,base_url='https://testserver') as other:
        login(other,new_account())
        assert other.get(media['url']).status_code==200
        owner.delete('/api/users/me/avatar')
        assert other.get(media['url']).status_code==404
