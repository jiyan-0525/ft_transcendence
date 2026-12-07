from pathlib import Path
from tempfile import gettempdir

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.config import settings
from app.database import engine, SessionLocal


def test_engine_and_independent_sessions_share_only_the_test_schema():
    with engine.connect() as connection:
        schema = connection.scalar(text('SELECT current_schema()'))
        search_path = connection.scalar(text('SHOW search_path'))
    assert schema.startswith('test_transcendence_')
    assert search_path == schema
    with SessionLocal() as db:
        assert db.scalar(text('SELECT current_schema()')) == schema
        applied = set(db.scalars(text('SELECT version_num FROM alembic_version')))
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    assert applied == set(ScriptDirectory.from_config(config).get_heads())


def test_default_media_storage_is_also_isolated():
    # Per-test storage fixtures may narrow this further; the default must never
    # point at the application's persistent data/uploads directory.
    root = settings.media_root.resolve()
    assert root.parent == Path(gettempdir()).resolve()
    assert root.name.startswith('transcendence-tests-')
