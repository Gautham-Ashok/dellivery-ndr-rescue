"""Browser and API fixture. Keep all shipment traffic inside HTTPX MockTransport."""
import json
from contextlib import contextmanager
from uuid import uuid4

import httpx

from backend.app.api.customer import get_bot
from backend.app.main import create_app
from backend.app.services.customer import demos
from scripts.demo_conversations import demo


@contextmanager
def customer_app():
    with demo() as run:
        run.settings.openai_enabled = run.settings.eval_enabled = False
        run.settings.polling_enabled = run.settings.recovery_enabled = run.settings.reminders_enabled = False
        run.settings.frontend_url = "http://localhost:5173"
        run.settings.app_env = "test"
        run.settings.payment_link_host = "example.invalid"
        run.settings.database_url = None
        demos.create(run.sessions.kw["bind"])
        run.created = 0
        run.uncertain = False
        original = run.respond

        def respond(request):
            if request.url.path == "/v1/sandbox/ndr":
                run.created += 1
                if run.uncertain:
                    raise httpx.ReadTimeout("synthetic")
                data = json.loads(request.content)
                run.reason, run.language = data["reason_code"], data["language"]
                run.details.update(awb="demo-" + uuid4().hex, brand="Parcel & Pine",
                                   status="NDR", payment_mode="COD", next_attempt=None,
                                   timeline=[], opted_out=False, payment_link=None)
                event = original(httpx.Request("GET", "https://example.invalid/v1/ndr")).json()["data"][0]
                event.update(ndr_id=uuid4().hex, brand=run.details["brand"], awb=run.details["awb"])
                event["customer"].update(name=data["customer_name"], phone=str(run.created).zfill(10))
                return httpx.Response(201, json=event)
            return original(request)

        run.respond = respond
        app = create_app(run.settings)
        app.dependency_overrides[get_bot] = lambda: run.bot
        yield app, run


if __name__ == "__main__":
    import uvicorn

    with customer_app() as (api, _):
        uvicorn.run(api, host="127.0.0.1", port=8765, access_log=False)
