"""Create the SQLAlchemy engine shared by the initializer and the agent."""

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.pool import StaticPool


def create_database_engine(database_uri: str) -> Engine:
    """
    Build an engine for any SQLAlchemy URI (sqlite, mysql, postgresql...).

    For SQLite this also creates the parent folder of the database file
    and enables transactional DDL (see below).
    """

    url = make_url(database_uri)
    is_sqlite = url.get_backend_name() == "sqlite"
    in_memory = is_sqlite and url.database in (None, "", ":memory:")

    if in_memory:
        # One shared connection, otherwise every thread (e.g. FastAPI's
        # worker threads) would get its own empty in-memory database.
        engine = create_engine(
            url, poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
    else:
        engine = create_engine(url)

    if is_sqlite:
        if not in_memory:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        _enable_sqlite_transactional_ddl(engine)

    return engine


def _enable_sqlite_transactional_ddl(engine: Engine) -> None:
    """
    Python's sqlite3 driver does not open a transaction before
    CREATE/DROP TABLE, so a failed load could leave a dropped or empty
    table behind. This is SQLAlchemy's documented fix: let SQLAlchemy
    emit BEGIN itself so DDL and inserts commit or roll back together.
    """

    @event.listens_for(engine, "connect")
    def _disable_driver_transactions(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _emit_begin(connection):
        connection.exec_driver_sql("BEGIN")
