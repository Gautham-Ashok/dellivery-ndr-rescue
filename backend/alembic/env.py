"""Run Alembic with the same model metadata and connection factory as the API."""

from alembic import context
from alembic.util import CommandError

from backend.app import models  # Future model imports belong in models/__init__.py.
from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import build_engine


def include_object(obj, name, type_, reflected, compare_to):
    # Never suggest dropping a database table absent from our model registry.
    return not (type_ == "table" and reflected and compare_to is None)


def run_offline():
    # Generating SQL needs the dialect only, never a live connection.
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online():
    engine = build_engine(Settings())
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                include_object=include_object,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


try:
    if context.is_offline_mode():
        run_offline()
    else:
        run_online()
except Exception:
    raise CommandError("Migration failed. Check database access and revision files.") from None
