from tests.mailbox import verify_account
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from app.config import settings
from app.main import app
from app.models import MediaFile
from tests.test_auth import auth, account, credentials  # noqa: F401


@pytest.fixture(autouse=True)
def image_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'media_root', tmp_path / 'uploads')


def image_bytes(fmt='PNG'):
    out = BytesIO()
    Image.new('RGB', (4, 3), 'red').save(out, format=fmt)
    return out.getvalue()


def sign_in(client, account):
    assert client.post('/api/auth/register', json=account).status_code == 201
    verify_account(client, account["email"])
    assert client.post('/api/auth/login', json=credentials(account)).status_code == 200


@pytest.mark.parametrize('fmt,mime', [('PNG', 'image/png'), ('JPEG', 'image/jpeg'), ('WEBP', 'image/webp')])
def test_upload_read_and_isolation(auth, account, fmt, mime):
    client, db = auth
    sign_in(client, account)
    response = client.post('/api/media', files={'file': ('../../unsafe.svg', image_bytes(fmt), 'text/plain')})
    assert response.status_code == 201
    item = response.json()
    assert item['content_type'] == mime
    assert (item['width'], item['height']) == (4, 3)
    assert 'storage_key' not in item
    row = db.get(MediaFile, item['id'])
    assert '/' not in row.storage_key and 'unsafe' not in row.storage_key
    disk = settings.media_root / row.storage_key
    assert disk.is_file()
    result = client.get(item['url'])
    assert result.status_code == 200
    assert result.content == disk.read_bytes()
    assert result.headers['content-type'] == mime
    assert result.headers['x-content-type-options'] == 'nosniff'
    assert 'no-store' in result.headers['cache-control']
    # A new connection/session for the owner can read persisted bytes.
    with TestClient(app, base_url='https://testserver') as other:
        assert other.get(item['url']).status_code == 401
        assert other.post('/api/media', files={'file': ('a.png', image_bytes())}).status_code == 401
        assert other.post('/api/auth/login', json=credentials(account)).status_code == 200
        assert other.get(item['url']).content == result.content
        other.post('/api/auth/logout')
        suffix = uuid4().hex
        sign_in(other, {**account, 'email': suffix+'@example.com', 'username': 'u_'+suffix})
        assert other.get(item['url']).status_code == 404
    disk.unlink()
    assert client.get(item['url']).status_code == 404


def test_reject_bad_files_and_limits(auth, account, monkeypatch):
    client, db = auth
    sign_in(client, account)
    before_count = db.scalar(select(func.count()).select_from(MediaFile))
    for payload in (b'', b'<svg onload="alert(1)"/>', b'not an image', image_bytes()[:25]):
        result = client.post('/api/media', files={'file': ('fake.png', payload, 'image/png')})
        assert result.status_code == 415
        assert result.json()['error']['code'] == 'UNSUPPORTED_MEDIA_TYPE'
    assert client.post('/api/media', files={'file': ('a.gif', image_bytes('GIF'))}).status_code == 415
    monkeypatch.setattr(settings, 'media_max_pixels', 5)
    assert client.post('/api/media', files={'file': ('a.png', image_bytes())}).status_code == 413
    monkeypatch.setattr(settings, 'media_max_pixels', 20_000_000)
    monkeypatch.setattr(settings, 'media_max_bytes', 10)
    assert client.post('/api/media', files={'file': ('a.png', image_bytes())}).status_code == 413
    assert db.scalar(select(func.count()).select_from(MediaFile)) == before_count
    assert not settings.media_root.exists()


def test_origin_metadata_and_rollback_cleanup(auth, account):
    client, db = auth
    sign_in(client, account)
    payload = image_bytes() + b'TRAILING_PRIVATE_PAYLOAD'
    assert client.post('/api/media', headers={'Origin': 'https://evil.example'},
                       files={'file': ('a.png', payload)}).status_code == 403
    response = client.post('/api/media', files={'file': ('a.png', payload)})
    assert response.status_code == 201
    assert b'TRAILING_PRIVATE_PAYLOAD' not in client.get(response.json()['url']).content
    before = set(settings.media_root.iterdir())
    # Storage succeeded but DB commit failed: do not leave an orphan file.
    with patch.object(db, 'commit', side_effect=RuntimeError('test commit failure')):
        with pytest.raises(RuntimeError, match='test commit failure'):
            client.post('/api/media', files={'file': ('a.png', image_bytes())})
    assert set(settings.media_root.iterdir()) == before
