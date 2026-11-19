"""Stops the API at startup when the database is behind the code.

After a `git pull` that adds a migration, an API started without
`alembic upgrade head` answers every login and page with a 500 (a column
is missing). Failing at startup shows the cause and the command to run.
"""

import logging
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

logger = logging.getLogger("app")

_ALEMBIC_DIR = Path(__file__).resolve().parents[2] / "alembic"


class DatabaseBehindError(RuntimeError):
    pass


def check_database_is_current(engine: Engine) -> None:
    """Raises DatabaseBehindError when the database is older than the latest migration.

    Skipped for a database that Alembic does not manage (no alembic_version table,
    e.g. the one the tests create) and for one that is ahead of this code.
    """
    with engine.connect() as connection:
        if not inspect(connection).has_table("alembic_version"):
            return
        current = {row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version"))}

    config = Config()
    config.set_main_option("script_location", str(_ALEMBIC_DIR))
    script = ScriptDirectory.from_config(config)
    heads = set(script.get_heads())
    if current == heads:
        return

    known = {revision.revision for revision in script.walk_revisions()}
    if not current <= known:
        logger.warning(
            "The database is at %s, which this code does not know (another branch?).",
            ", ".join(sorted(current)),
        )
        return

    raise DatabaseBehindError(
        "The database is not up to date: it is at "
        f"{', '.join(sorted(current)) or 'nothing'} and the code expects {', '.join(sorted(heads))}. "
        "Run `alembic upgrade head` from the backend folder, then start the API again."
    )
