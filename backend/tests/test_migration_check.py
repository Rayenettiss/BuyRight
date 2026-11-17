"""The API refuses to start on a database that is behind the code."""

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.core.migration_check import (
    _ALEMBIC_DIR,
    DatabaseBehindError,
    check_database_is_current,
)


def _engine(version: str | None):
    engine = create_engine("sqlite://", poolclass=StaticPool)
    if version is not None:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
            connection.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": version})
    return engine


def _head_and_parent() -> tuple[str, str]:
    config = Config()
    config.set_main_option("script_location", str(_ALEMBIC_DIR))
    script = ScriptDirectory.from_config(config)
    head = script.get_current_head()
    parent = script.get_revision(head).down_revision
    return head, parent if isinstance(parent, str) else parent[0]


def test_a_database_that_alembic_does_not_manage_is_accepted():
    check_database_is_current(_engine(None))


def test_a_database_at_the_latest_migration_is_accepted():
    check_database_is_current(_engine(_head_and_parent()[0]))


def test_a_database_behind_the_code_stops_the_api_with_the_command_to_run():
    with pytest.raises(DatabaseBehindError, match="alembic upgrade head"):
        check_database_is_current(_engine(_head_and_parent()[1]))


def test_a_database_ahead_of_this_code_only_warns(caplog):
    check_database_is_current(_engine("ffffffffffff"))

    assert "does not know" in caplog.text
