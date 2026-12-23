from contextlib import contextmanager
from runpy import run_path
from unittest.mock import MagicMock, Mock, patch

import pytest
from alembic.util import CommandError
from fastapi.testclient import TestClient
from sqlalchemy import URL, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.core.config import ROOT, Settings
from backend.app.db.base import Base
from backend.app.db.session import Database, build_engine, database_url, get_database, get_session
from backend.app.main import create_app


@pytest.fixture
def settings(monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)
    return Settings(_env_file=None)


@pytest.fixture
def synthetic(settings):
    # Build a test-only URL from an SQLAlchemy object. Never read local credentials.
    url = URL.create(
        "postgresql", username="test", password="test%:@/+", host="example.invalid",
        database="test", query={"sslmode": "require", "channel_binding": "require"},
    )
    return Settings(_env_file=None, database_url=url.render_as_string(hide_password=False))


def test_driver_and_parameters(synthetic):
    original = make_url(synthetic.database_url.get_secret_value())
    parsed = database_url(synthetic)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed == original.set(drivername="postgresql+psycopg")
    assert parsed.password == "test%:@/+"


def test_engine_configuration(synthetic):
    with patch("backend.app.db.session.create_engine") as create:
        build_engine(synthetic)
    options = create.call_args.kwargs
    assert options["pool_pre_ping"] and options["hide_parameters"]
    assert options["echo"] is False
    assert options["pool_size"] + options["max_overflow"] == 3
    assert options["connect_args"]["connect_timeout"] == 5
    assert options["pool_timeout"] == 5


def test_missing_database_keeps_health_live(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {
            "status": "ok", "service": "dellivery-ndr-rescue", "version": "0.1.0"
        }
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready", "database": "unavailable"}


def test_invalid_configuration_is_private(settings, caplog):
    app = create_app(Settings(_env_file=None, database_url="synthetic-invalid"))
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert "synthetic-invalid" not in response.text + caplog.text


@pytest.fixture
def probe(settings):
    app = create_app(settings)
    database = Mock()
    session = Mock(spec=Session)
    database.session.return_value = MagicMock()
    database.session.return_value.__enter__.return_value = session
    app.dependency_overrides[get_database] = lambda: database
    with TestClient(app) as client:
        yield client, session


def test_ready(probe):
    client, session = probe
    session.scalar.return_value = 1
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}
    session.scalar.assert_called_once()
    assert str(session.scalar.call_args.args[0]) == "SELECT 1"


def test_unavailable_is_private(probe, caplog):
    client, session = probe
    session.scalar.side_effect = OperationalError(None, None, Exception("synthetic-private"))
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
    assert "synthetic-private" not in response.text + caplog.text


def test_reuse_and_shutdown(synthetic):
    with patch("backend.app.db.session.build_engine") as build:
        app = create_app(synthetic)
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            build.assert_not_called()
            db = app.state.database
            with db.session() as first, db.session() as second:
                assert first is not second
                assert first.bind is second.bind is build.return_value
            build.assert_called_once()
        build.return_value.dispose.assert_called_once()


def test_session_closes_without_implicit_commit(settings):
    db = Database(settings)
    with patch.object(db, "new_session") as factory:
        with contextmanager(get_session)(db) as session:
            assert session is factory.return_value
        session.commit.assert_not_called()
        session.close.assert_called_once()


def test_session_rolls_back_and_closes(settings):
    db = Database(settings)
    with patch.object(db, "new_session") as factory:
        with pytest.raises(RuntimeError):
            with contextmanager(get_session)(db):
                raise RuntimeError("synthetic failure")
        factory.return_value.rollback.assert_called_once()
        factory.return_value.close.assert_called_once()


def test_online_alembic_setup(synthetic):
    with (
        patch("backend.app.core.config.Settings", return_value=synthetic),
        patch("backend.app.db.session.build_engine") as build,
        patch("alembic.context") as context,
    ):
        context.is_offline_mode.return_value = False
        run_path(str(ROOT / "backend/alembic/env.py"))
        build.assert_called_once_with(synthetic)
        options = context.configure.call_args.kwargs
        assert options["target_metadata"] is Base.metadata
        assert not options["include_object"](None, "unmanaged", "table", True, None)
        context.run_migrations.assert_called_once()
        build.return_value.dispose.assert_called_once()


def test_alembic_connection_error_is_private(synthetic):
    with (
        patch("backend.app.core.config.Settings", return_value=synthetic),
        patch("backend.app.db.session.build_engine") as build,
        patch("alembic.context") as context,
    ):
        context.is_offline_mode.return_value = False
        build.return_value.connect.side_effect = RuntimeError("synthetic-private")
        with pytest.raises(CommandError) as error:
            run_path(str(ROOT / "backend/alembic/env.py"))
        assert "synthetic-private" not in str(error.value)
        build.return_value.dispose.assert_called_once()
