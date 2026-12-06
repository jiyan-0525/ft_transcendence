"""Run API tests in a migrated, disposable PostgreSQL schema and media directory.

The configured database may contain real local accounts. Savepoints isolate most
individual tests, but do not hide pre-existing rows and cannot isolate concurrent
transactions. Provision the run's schema before test modules import the app.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import warnings

import pytest
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app import mailer
from tests.mailbox import MESSAGES


def pytest_configure(config):
    from alembic import command
    from alembic.config import Config
    from app import database
    from app.config import settings

    schema = 'test_transcendence_' + uuid4().hex
    original_engine = database.engine
    original_media_root = settings.media_root
    # No public fallback: every app connection, including concurrent sessions and
    # WebSocket checks, sees only this run's tables and sequences.
    test_engine = create_engine(
        original_engine.url,
        pool_pre_ping=True,
        connect_args={'connect_timeout': 5, 'options': f'-csearch_path={schema}'},
    )
    media_directory = TemporaryDirectory(prefix='transcendence-tests-')
    try:
        with original_engine.begin() as connection:
            connection.execute(CreateSchema(schema))
    except Exception as exc:
        test_engine.dispose()
        media_directory.cleanup()
        raise pytest.UsageError(
            'Cannot create an isolated PostgreSQL test schema. Start the database '
            'and use a database role with CREATE permission; existing data was not modified.'
        ) from exc

    def cleanup():
        test_engine.dispose()
        database.engine = original_engine
        database.SessionLocal.configure(bind=original_engine)
        settings.media_root = original_media_root
        try:
            # This exact random schema was created above by this test process.
            with original_engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
        except Exception:
            warnings.warn(f'Could not remove temporary test schema {schema}.', RuntimeWarning)
        finally:
            media_directory.cleanup()

    config.add_cleanup(cleanup)
    database.engine = test_engine
    database.SessionLocal.configure(bind=test_engine)
    settings.media_root = Path(media_directory.name)
    alembic_config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(alembic_config, 'head')


@pytest.fixture(autouse=True)
def captured_mail(monkeypatch):
    MESSAGES.clear()
    monkeypatch.setattr(mailer, 'deliver_email', lambda recipient, subject, body: MESSAGES.append((recipient, subject, body)))
    yield MESSAGES
    MESSAGES.clear()
