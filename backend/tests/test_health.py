import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.core.config import ROOT, Settings
from backend.app.main import create_app


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)


@pytest.fixture
def settings():
    return Settings(_env_file=None, frontend_url="https://frontend.example")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "dellivery-ndr-rescue",
        "version": "0.1.0",
    }


def test_version_matches_schema(client):
    schema = client.get("/openapi.json").json()
    assert schema["info"]["version"] == client.get("/health").json()["version"] == "0.1.0"


def test_unknown_endpoint(client):
    assert client.get("/unknown").status_code == 404


def test_no_credentials_required(settings, client):
    assert settings.database_url is settings.openai_api_key is settings.tms_api_key is None
    assert client.get("/health").is_success


def test_evaluation_disabled_by_default(settings):
    assert settings.eval_enabled is False


def test_empty_values(tmp_path):
    config = tmp_path / ".env"
    config.write_text(
        "DATABASE_URL=\nOPENAI_API_KEY=\nTMS_API_KEY=\nTMS_BASE_URL=\n"
        "REMINDER_DELAY_MINUTES=\nHANDOFF_DELAY_MINUTES=\nPILOT_DATA_DIR=pilot\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=config)
    assert settings.reminder_delay_minutes is settings.handoff_delay_minutes is None
    assert settings.database_url is settings.openai_api_key is settings.tms_api_key is None
    assert settings.tms_base_url == "https://d2fx6o52qv8n2b.cloudfront.net"
    assert settings.pilot_data_dir.name == "pilot"


def test_root_config_path_independent_of_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert Settings.model_config["env_file"] == ROOT / ".env"
    assert (ROOT / "backend" / "app" / "main.py").is_file()


def test_health_never_returns_private_settings():
    config = Settings(
        _env_file=None, database_url="private-db", openai_api_key="private-key",
        tms_api_key="private-token", pilot_data_dir="private-path",
    )
    assert "private-key" not in repr(config)
    with TestClient(create_app(config)) as client:
        response = client.get("/health")
        assert set(response.json()) == {"status", "service", "version"}
        assert "private" not in response.text


def test_configured_origin(client):
    origin = "https://frontend.example"
    response = client.get("/health", headers={"Origin": origin})
    assert response.headers["access-control-allow-origin"] == origin


def test_untrusted_origin(client):
    headers = {"Origin": "https://frontend.example.invalid"}
    response = client.get("/health", headers=headers)
    assert "access-control-allow-origin" not in response.headers
    headers["Access-Control-Request-Method"] = "GET"
    assert client.options("/health", headers=headers).status_code == 400


def test_wildcard_is_invalid():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, frontend_url="*")


def test_production_error_is_generic(caplog):
    api = create_app(Settings(_env_file=None, app_env="production"))

    @api.post("/failure")
    async def fail():
        raise RuntimeError("private-exception")

    with TestClient(api) as client, caplog.at_level(logging.ERROR):
        response = client.post("/failure", headers={"Authorization": "private-token"},
                               content="private-body")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "Unhandled API request failure" in caplog.text
    assert "private" not in caplog.text
