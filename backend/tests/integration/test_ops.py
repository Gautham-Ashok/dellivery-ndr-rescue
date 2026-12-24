"""Exercise scoped SQL and operator writes in a rollback-only PostgreSQL schema."""
import os

import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.api.ops import control, detail, stats
from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.schemas.ops import Period, Revision
from backend.app.api.ops import Scope
from backend.app.core.identity import tenant_code
from scripts.demo_conversations import Demo
from scripts.verify_durable import create_verification_schema


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="PostgreSQL opt-in")
def test_ops_postgres():
    engine = build_engine(Settings())
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            try:
                create_verification_schema(conn)
                run = Demo(sessionmaker(conn, join_transaction_mode="create_savepoint"))
                run.start()
                scope = Scope(tenant_code(run.settings, run.key), None)
                summary = stats(Period(), scope, run.bot)
                assert summary.contacted == 1
                identifier = summary.recent.items[0].id
                state = detail(identifier, scope, run.bot)
                control(run.bot, scope, identifier, Revision(version=state.version), "takeover")
                assert stats(Period(), scope, run.bot).human == 1
                state = detail(identifier, scope, run.bot)
                control(run.bot, scope, identifier, Revision(version=state.version), "release")
                run.send("Tomorrow morning")
                run.send("yes")
                final = stats(Period(), scope, run.bot)
                assert final.median_minutes == 60 and final.rescue_rate == 100
            finally:
                outer.rollback()
    finally:
        engine.dispose()
