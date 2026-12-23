"""Offline checks. Actual database enforcement is exercised in integration/."""

from datetime import UTC, datetime, timedelta, timezone
from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import configure_mappers

from backend.app import models
from backend.app.core.config import ROOT
from backend.app.db.base import Base
from backend.app.models.common import UTCDateTime


def test_model_registry():
    configure_mappers()
    assert set(Base.metadata.tables) == {
        "tenants", "brand_configs", "shipments", "ndr_events", "conversations",
        "messages", "operations", "timeline_events", "opt_outs",
    }
    assert models.Conversation.__mapper__.version_id_col is models.Conversation.__table__.c.version
    for table in Base.metadata.tables.values():
        assert all(key.ondelete == "RESTRICT" for key in table.foreign_key_constraints)


def test_utc_conversion_rejects_naive_values():
    column = UTCDateTime()
    with pytest.raises(ValueError):
        column.process_bind_param(datetime(2026, 1, 1), None)
    local = datetime(2026, 1, 1, 6, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert column.process_bind_param(local, None).tzinfo is UTC
    assert column.process_result_value(local, None).hour == 0


def test_initial_upgrade_preview():
    output = StringIO()
    config = Config(str(ROOT / "backend/alembic.ini"), output_buffer=output)
    command.upgrade(config, "ad50850ad985", sql=True)
    sql = output.getvalue()
    for table in Base.metadata.tables:
        assert f"CREATE TABLE {table} (" in sql
    assert "CREATE TRIGGER guard_confirmation" in sql
    assert "DROP TABLE" not in sql
    assert "TIMESTAMP WITHOUT TIME ZONE" not in sql
