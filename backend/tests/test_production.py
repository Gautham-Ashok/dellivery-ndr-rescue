"""Production routing with synthetic sessions and no live providers."""
import re

import pytest
from fastapi.testclient import TestClient

from backend.app.api.customer import get_bot
from backend.app.core.config import ROOT, Settings
from backend.app.main import create_app
from backend.tests.customer_fixture import customer_app
from backend.tests.test_eval import begin, send, server
from scripts.demo_conversations import demo

ORIGIN = "https://rescuedesk-test.onrender.com"


def test_production_frontend():
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        pytest.skip("Build frontend before testing compiled assets")
    api = create_app(Settings(_env_file=None, app_env="production", frontend_url=ORIGIN,
                              eval_enabled=False, polling_enabled=False, recovery_enabled=False,
                              reminders_enabled=False, database_url=None))
    with TestClient(api, base_url=ORIGIN) as client:
        home = client.get("/")
        assert home.status_code == 200 and "RescueDesk" in home.text
        for route in ("chat", "ops", "ops/shipments", "ops/conversations", "ops/analytics",
                      "ops/settings", "ops/review"):
            assert client.get("/" + route).content == home.content
        assets = re.findall(r'"/assets/([^"]+)"', home.text)
        assert any(name.endswith(".js") for name in assets)
        assert any(name.endswith(".css") for name in assets)
        for name in assets:
            asset = client.get("/assets/" + name)
            assert asset.status_code == 200 and asset.content == (dist / "assets" / name).read_bytes()
            assert "html" not in asset.headers["content-type"]
            assert b"TMS_API_KEY" not in asset.content and b"DATABASE_URL" not in asset.content
        for path in ("/assets/missing.js", "/api/missing", "/ops/missing", "/.env", "/docs",
                     "/api/eval/conversations", "/health/"):
            response = client.get(path, follow_redirects=False)
            assert response.status_code == 404 and "html" not in response.headers["content-type"]
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/health/ready").status_code == 503


@pytest.mark.parametrize("base", ["http://internal", ORIGIN])
def test_proxy_and_cookie_boundaries(base):
    with customer_app() as (_, run):
        settings = run.settings.model_copy(update={"app_env": "production", "frontend_url": ORIGIN})
        api = create_app(settings)
        api.dependency_overrides[get_bot] = lambda: run.bot
        with TestClient(api, base_url=base) as client:
            session = client.get("/api/customer/session")
            cookie = session.headers["set-cookie"]
            assert all(flag in cookie for flag in ("__Host-rescuedesk=", "HttpOnly", "Secure", "SameSite=strict"))
            assert session.headers["cache-control"] == "no-store"
            for route in ("/api/ops/session", "/api/customer/demo"):
                headers = {"X-RescueDesk": "1", "X-Forwarded-Host": "other.example"}
                for origin in (None, "http://internal", "https://other.example", "null",
                               "https://other.onrender.com", "http://rescuedesk-test.onrender.com"):
                    if origin:
                        headers["Origin"] = origin
                    assert client.post(route, headers=headers, json={}).status_code == 403
                headers["Origin"] = ORIGIN
                # A browser withholds the Secure cookie over plain HTTP.
                expected = 401 if base != ORIGIN and route == "/api/customer/demo" else 422
                assert client.post(route, headers=headers, json={}).status_code == expected
                headers["Sec-Fetch-Site"] = "cross-site"
                assert client.post(route, headers=headers, json={}).status_code == 403
            assert run.created == 0


def test_public_eval_in_production():
    with demo() as run:
        run.settings.app_env = "production"
        run.settings.frontend_url = ORIGIN
        with server(run) as client:
            path = begin(client)
            assert send(client, path, "Please discontinue future calls") == []
            assert send(client, path, "yes") == []
