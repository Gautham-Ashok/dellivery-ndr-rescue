"""Synthetic TMS with real PostgreSQL constraints and a rollback-only transaction."""

import os

import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.tests.test_ingestion import check_duplicate, environment
from scripts.verify_durable import create_verification_schema
from scripts import verify_ingestion


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="PostgreSQL opt-in")
def test_postgres_intake(monkeypatch):
    engine = build_engine(Settings())
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            try:
                create_verification_schema(conn)
                env = environment(sessionmaker(conn, join_transaction_mode="create_savepoint"))
                monkeypatch.setattr(verify_ingestion, "TMSClient", env.server.client)
                monkeypatch.setattr(verify_ingestion, "IngestionService", lambda *_: env.intake)
                verify_ingestion.verify(env.sessions, env.settings)
                case = check_duplicate(env)
                key = env.intake.identity.credential(case.tenant_id, case.conversation_id)
                assert key.get_secret_value() == "eval-test"
            finally:
                outer.rollback()
    finally:
        engine.dispose()
