from logging.config import fileConfig

from alembic import context
from alembic.script import ScriptDirectory
from sqlalchemy import engine_from_config, inspect, pool, text

from app.core.config import settings
from app.db.base import Base
import app.db.models  # noqa: F401


config = context.config
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))
if config.config_file_name:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    if connectable.dialect.name == "sqlite":
        _prepare_sqlite_application_schema(connectable)
        return
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


def _prepare_sqlite_application_schema(connectable) -> None:
    """Prepare the SQLite schema used by tests without replaying Postgres history.

    Revision 0001 creates the current ORM schema, so replaying later historical
    revisions against SQLite would attempt to add columns that already exist.
    PostgreSQL remains the migration source of truth; SQLite is deliberately an
    application-test dialect and is accepted only when empty or already at head.
    """
    head = ScriptDirectory.from_config(config).get_current_head()
    with connectable.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "alembic_version" in tables:
            current = connection.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            if current and current != head:
                raise RuntimeError(
                    "SQLite schema is not at the current application head; use PostgreSQL for Alembic upgrades"
                )
        Base.metadata.create_all(bind=connection, checkfirst=True)
        if "alembic_version" not in tables:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("DELETE FROM alembic_version"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES (:head)"), {"head": head})


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
