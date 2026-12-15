from tests.test_auth import account, auth  # noqa: F401
from tests.test_friends import login


def test_feed_and_profile_share_the_comment_totals(auth, account):
    owner, _ = auth
    uid = login(owner, account)
    post = owner.post('/api/posts', json={'body': 'A post'}).json()
    article = owner.post('/api/articles', json={
        'title': 'A counted article', 'body_markdown': 'Body', 'publish': True,
    }).json()
    owner.post(f"/api/posts/{post['id']}/comments", json={'body': 'Post comment'})
    discussion = owner.post(f"/api/articles/{article['id']}/comments", json={'body': 'Blog comment'}).json()
    share = owner.post('/api/shares', json={'target_type': 'ARTICLE', 'target_id': article['id']})
    assert share.status_code == 201
    assert share.json()['target']['comment_count'] == 1
    feed = owner.get('/api/feed').json()['items']
    assert next(item for item in feed if item['kind'] == 'POST')['post']['comment_count'] == 1
    assert next(item for item in feed if item['kind'] == 'SHARE')['target']['comment_count'] == 1
    profile = owner.get(f'/api/users/{uid}/content').json()['items']
    assert next(item for item in profile if item['kind'] == 'ARTICLE')['target']['comment_count'] == 1
    assert owner.get(f"/api/posts/{post['id']}").json()['comment_count'] == 1
    assert owner.delete(f"/api/comments/{discussion['id']}").status_code == 204
    feed = owner.get('/api/feed').json()['items']
    assert next(item for item in feed if item['kind'] == 'SHARE')['target']['comment_count'] == 0
