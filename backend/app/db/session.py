import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from fastapi import Depends, Request
from sqlalchemy import Engine, URL, create_engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import Settings

# Driver and pool diagnostics can contain connection details even with echo off.
for name in ("psycopg", "sqlalchemy.pool", "sqlalchemy.engine"):
    logging.getLogger(name).setLevel(logging.CRITICAL + 1)


def database_url(settings: Settings) -> URL:
    if not settings.database_url:
        raise ValueError("Database configuration missing")
    try:
        url = make_url(settings.database_url.get_secret_value())
        if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.host:
            raise ValueError
        return url.set(drivername="postgresql+psycopg")
    except Exception:
        raise ValueError("Invalid database configuration") from None


def build_engine(settings: Settings) -> Engine:
    url = database_url(settings)
    # Preserve a bounded provider timeout and reject invalid or unbounded values.
    try:
        timeout = int(url.query.get("connect_timeout", "5"))
        if timeout <= 0:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Invalid database timeout") from None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=1,
        pool_timeout=5,
        connect_args={"connect_timeout": timeout},
        echo=False,
        hide_parameters=True,
    )


class Database:
    """One pool per application. Only the first session initializes it."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._lock = Lock()
        self._engine: Engine | None = None
        self._factory: sessionmaker[Session] | None = None

    def session_factory(self) -> sessionmaker[Session]:
        # Concurrent first requests must not create competing pools.
        with self._lock:
            if self._factory is None:
                self._engine = build_engine(self._settings)
                self._factory = sessionmaker(bind=self._engine)
        return self._factory

    def new_session(self) -> Session:
        return self.session_factory()()

    @contextmanager
    def session(self) -> Iterator[Session]:
        # Callers own commits. Closing a session discards uncommitted work.
        session = self.new_session()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        with self._lock:
            if self._engine is not None:
                self._engine.dispose()
                self._engine = None
                self._factory = None


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_session(database: Database = Depends(get_database)) -> Iterator[Session]:
    """Inject a fresh session into a synchronous database route."""
    with database.session() as session:
        yield session
