from datetime import datetime, timedelta, UTC
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import os

import pytest
from sqlalchemy import select, func

from app.config import settings
from app.media_lifecycle import collect_unused
from app.models import MediaFile, MediaUploadWindow
from tests.test_auth import auth, account  # noqa: F401
from tests.test_media import image_bytes, image_storage, sign_in  # noqa: F401


def upload(client):
    return client.post('/api/media', files={'file': ('photo.png', image_bytes())})


def age(db, row):
    row.unreferenced_since = datetime.now(UTC) - timedelta(hours=settings.media_unused_hours + 1)
    db.commit()


def test_collision_preserves_preexisting_bytes_and_metadata(auth, account):
    client, db = auth
    sign_in(client, account)
    item = upload(client).json()
    row = db.get(MediaFile, item['id'])
    path = settings.media_root / row.storage_key
    before = path.read_bytes()
    with patch('app.media.uuid4', return_value=SimpleNamespace(hex=row.storage_key[:-4])):
        with pytest.raises(FileExistsError):
            upload(client)
    assert path.read_bytes() == before
    assert db.get(MediaFile, item['id']) is not None
    assert db.scalar(select(func.count()).select_from(MediaFile)) == 1
    assert client.get(item['url']).status_code == 200


@pytest.mark.parametrize('budget', ['media_user_max_files', 'media_user_max_bytes', 'media_total_max_bytes'])
def test_storage_budgets_are_enforced_without_extra_files(auth, account, monkeypatch, budget):
    client, db = auth
    sign_in(client, account)
    item = upload(client).json()
    before = set(settings.media_root.iterdir())
    monkeypatch.setattr(settings, budget, 1 if budget.endswith('files') else item['size_bytes'])
    response = upload(client)
    assert response.status_code == (503 if budget == 'media_total_max_bytes' else 409)
    assert set(settings.media_root.iterdir()) == before
    assert db.scalar(select(func.count()).select_from(MediaFile)) == 1


def test_invalid_uploads_count_toward_persistent_rate_window(auth, account, monkeypatch):
    client, db = auth
    sign_in(client, account)
    monkeypatch.setattr(settings, 'media_upload_attempts', 2)
    for _ in range(2):
        assert client.post('/api/media', files={'file': ('x.png', b'invalid')}).status_code == 415
    response = upload(client)
    assert response.status_code == 429
    assert response.json()['error']['code'] == 'RATE_LIMITED'
    assert int(response.headers['Retry-After']) > 0
    window = db.scalar(select(MediaUploadWindow))
    assert window.attempts == 2
    window.started_at = datetime.now(UTC) - timedelta(seconds=settings.media_rate_seconds + 1)
    db.commit()
    assert upload(client).status_code == 201


def test_low_free_disk_space_rejects_upload_before_file_creation(auth, account):
    client, db = auth
    sign_in(client, account)
    with patch('app.media_lifecycle.shutil.disk_usage', return_value=SimpleNamespace(free=0)):
        assert upload(client).status_code == 503
    assert not list(settings.media_root.iterdir())
    assert db.scalar(select(func.count()).select_from(MediaFile)) == 0


def test_unused_upload_is_retained_then_collected_and_quota_released(auth, account, monkeypatch):
    client, db = auth
    sign_in(client, account)
    monkeypatch.setattr(settings, 'media_user_max_files', 1)
    item = upload(client).json()
    row = db.get(MediaFile, item['id'])
    path = settings.media_root / row.storage_key
    assert collect_unused(db)['deleted_media'] == 0
    assert path.is_file()
    assert upload(client).status_code == 409
    age(db, row)
    assert collect_unused(db)['deleted_media'] == 1
    assert not path.exists()
    assert db.get(MediaFile, item['id']) is None
    assert client.get(item['url']).status_code == 404
    assert upload(client).status_code == 201


def test_all_avatar_and_post_references_must_be_removed_before_collection(auth, account):
    client, db = auth
    sign_in(client, account)
    first = upload(client).json()
    second = upload(client).json()
    one = client.post('/api/posts', json={'media_ids': [first['id']]}).json()
    two = client.post('/api/posts', json={'media_ids': [first['id']]}).json()
    assert client.put('/api/users/me/avatar', json={'media_id': first['id']}).status_code == 200
    row = db.get(MediaFile, first['id'])
    assert row.unreferenced_since is None
    assert client.put('/api/users/me/avatar', json={'media_id': second['id']}).status_code == 200
    assert row.unreferenced_since is None
    assert client.delete('/api/posts/' + str(one['id'])).status_code == 204
    assert row.unreferenced_since is None
    # Editing away the final reference starts a fresh retention period.
    assert client.patch('/api/posts/' + str(two['id']), json={'body': 'text', 'media_ids': []}).status_code == 200
    assert row.unreferenced_since is not None
    assert collect_unused(db)['deleted_media'] == 0
    # Rebinding cancels eligibility, including when a stale marker exists.
    assert client.put('/api/users/me/avatar', json={'media_id': first['id']}).status_code == 200
    age(db, row)
    assert collect_unused(db)['deleted_media'] == 0
    assert row.unreferenced_since is None
    assert client.delete('/api/users/me/avatar').status_code == 200
    age(db, row)
    assert collect_unused(db)['deleted_media'] == 1
    assert client.get(first['url']).status_code == 404
    assert client.get(second['url']).status_code == 200


def test_deleting_final_post_schedules_retention(auth, account):
    client, db = auth
    sign_in(client, account)
    item = upload(client).json()
    post = client.post('/api/posts', json={'media_ids': [item['id']]}).json()
    row = db.get(MediaFile, item['id'])
    assert row.unreferenced_since is None
    assert client.delete('/api/posts/' + str(post['id'])).status_code == 204
    assert row.unreferenced_since is not None
    age(db, row)
    assert collect_unused(db)['deleted_media'] == 1


def test_collector_retries_unlink_failure_and_only_removes_old_managed_loose_files(auth, account):
    client, db = auth
    sign_in(client, account)
    item = upload(client).json()
    row = db.get(MediaFile, item['id'])
    age(db, row)
    with patch.object(Path, 'unlink', side_effect=PermissionError('locked')):
        assert collect_unused(db)['failed'] == 1
    assert db.get(MediaFile, item['id']) is not None
    assert (settings.media_root / row.storage_key).is_file()
    root = settings.media_root
    old = root / ('a' * 32 + '.png')
    fresh = root / ('b' * 32 + '.png')
    other = root / 'do-not-delete.txt'
    for path in (old, fresh, other):
        path.write_bytes(b'local bytes')
    stamp = (datetime.now(UTC) - timedelta(hours=settings.media_unused_hours + 1)).timestamp()
    os.utime(old, (stamp, stamp))
    os.utime(other, (stamp, stamp))
    result = collect_unused(db)
    assert result == {'deleted_media': 1, 'deleted_loose_files': 1, 'failed': 0}
    assert fresh.is_file() and other.is_file() and not old.exists()


def test_concurrent_uploads_cannot_both_pass_one_file_quota(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from io import BytesIO
    from uuid import uuid4
    from fastapi import HTTPException, UploadFile
    from app.database import SessionLocal
    from app.media import upload_image
    from app.models import User

    suffix = uuid4().hex
    with SessionLocal() as db:
        owner = User(email=suffix + '@example.com', username='concurrent_' + suffix, password_hash='unused', email_verified=True)
        db.add(owner)
        db.commit()
        user_id = owner.id
    monkeypatch.setattr(settings, 'media_user_max_files', 1)

    def attempt():
        with SessionLocal() as db:
            try:
                upload_image(UploadFile(filename='x.png', file=BytesIO(image_bytes())), db, db.get(User, user_id))
                return 201
            except HTTPException as error:
                return error.status_code
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: attempt(), range(2)))
        assert sorted(results) == [201, 409]
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(MediaFile).where(MediaFile.owner_id == user_id)) == 1
    finally:
        with SessionLocal() as db:
            for row in db.scalars(select(MediaFile).where(MediaFile.owner_id == user_id)):
                (settings.media_root / row.storage_key).unlink(missing_ok=True)
                db.delete(row)
            db.flush()
            db.delete(db.get(User, user_id))
            db.commit()
