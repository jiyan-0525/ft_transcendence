import re
from fastapi.testclient import TestClient
from app.main import app
from tests.test_auth import auth, account, credentials  # noqa: F401
from tests.test_friends import new_account, login


def test_public_id_unique_stable_lookup_and_not_editable(auth, account):
    a,_=auth
    aid=login(a,account)
    me=a.get('/api/auth/me').json()
    public_id=me['public_id']
    assert re.fullmatch(r'SN-[0-9A-F]{16}',public_id)
    assert a.get('/api/users/by-public-id/'+public_id.lower()).json()['id']==aid
    assert a.get('/api/users/by-username/'+account['username']).json()['public_id']==public_id
    assert a.patch('/api/users/me',json={'public_id':'SN-0000000000000000'}).status_code==422
    a.post('/api/auth/logout')
    a.post('/api/auth/login',json=credentials(account))
    assert a.get('/api/auth/me').json()['public_id']==public_id
    with TestClient(app,base_url='https://testserver') as b:
        login(b,new_account())
        assert b.get('/api/auth/me').json()['public_id']!=public_id
        assert b.get('/api/users/by-public-id/'+public_id).json()['is_me'] is False
    with TestClient(app,base_url='https://testserver') as guest:
        assert guest.get('/api/users/by-public-id/'+public_id).status_code==401


def test_request_by_public_id_rejected_status_and_retry(auth,account):
    a,_=auth
    aid=login(a,account)
    with TestClient(app,base_url='https://testserver') as b, TestClient(app,base_url='https://testserver') as c:
        bid=login(b,new_account());login(c,new_account())
        public_id=b.get('/api/auth/me').json()['public_id']
        response=a.post('/api/friends/requests',json={'public_id':public_id.lower()})
        assert response.status_code==201
        req=response.json()
        assert req['addressee_id']==bid and req['addressee_public_id']==public_id
        assert a.get('/api/friends/requests').json()['outgoing'][0]['status']=='PENDING'
        assert b.post(f"/api/friends/requests/{req['id']}/reject").status_code==200
        outgoing=a.get('/api/friends/requests').json()['outgoing']
        assert len(outgoing)==1 and outgoing[0]['status']=='REJECTED'
        assert b.get('/api/friends/requests').json()['incoming']==[]
        assert c.get('/api/friends/requests').json()=={'incoming':[],'outgoing':[]}
        again=a.post('/api/friends/requests',json={'public_id':public_id}).json()
        assert again['id']==req['id'] and again['status']=='PENDING'
        assert b.post(f"/api/friends/requests/{req['id']}/accept").status_code==200
        assert a.get('/api/friends/requests').json()['outgoing'][0]['status']=='ACCEPTED'
        assert a.get('/api/friends').json()[0]['public_id']==public_id
        assert a.delete(f'/api/friends/{bid}').status_code==204
        assert a.get('/api/friends').json()==[] and b.get('/api/friends').json()==[]
        assert a.get('/api/friends/requests').json()['outgoing'][0]['status']=='ACCEPTED'
        assert a.post('/api/friends/requests',json={'user_id':bid,'public_id':public_id}).status_code==422
        assert a.post('/api/friends/requests',json={}).status_code==422
        assert a.post('/api/friends/requests',json={'public_id':'invalid'}).status_code==422
        assert a.post('/api/friends/requests',json={'public_id':'SN-0000000000000000'}).status_code==404
        assert a.post('/api/friends/requests',json={'public_id':a.get('/api/auth/me').json()['public_id']}).status_code==422
