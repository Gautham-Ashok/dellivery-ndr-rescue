import os

import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from scripts.demo_conversations import Demo
from scripts.verify_durable import create_verification_schema


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="PostgreSQL opt-in")
def test_postgres_mock_chat():
    engine = build_engine(Settings())
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            try:
                create_verification_schema(conn)
                run = Demo(sessionmaker(conn, join_transaction_mode="create_savepoint"))
                run.start()
                run.send("कल सुबह")
                run.send("हाँ")
                assert run.chat().resolution_outcome == "reattempt"
                assert not run.send("yes")["messages"] and len(run.writes) == 1
            finally:
                outer.rollback()
    finally:
        engine.dispose()
