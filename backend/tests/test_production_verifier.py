"""Exercise the public verifier against an isolated HTTP application and synthetic TMS."""
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest

from backend.app.integrations.tms.writes import ACTIONS
from backend.tests.test_eval import server
from scripts.demo_conversations import demo
from scripts import verify_production as verification


def test_disabled_by_default(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["verify_production"])
    assert verification.main() == 2


@pytest.mark.parametrize("case", [*verification.LANGUAGES, *verification.NO_WRITE,
                                  "address", "prepaid", "rto", "stop"])
def test_synthetic_verifier(case):
    with demo() as run, server(run) as http, run.client(settings=run.settings) as tms:
        def create(reason, language):
            run.reason, run.language = reason, language
            return SimpleNamespace(awb=run.details["awb"])

        tms.create_demo = create
        original = run.respond

        def respond(request):
            result = original(request)
            if request.method == "POST":
                endpoint = request.url.path.split("/")[-1]
                event = next(cls.event for cls in ACTIONS.values() if cls.endpoint == endpoint)
                run.details["timeline"].append(dict(event=event, at=run.now.isoformat()))
            return result

        run.respond = respond
        verification.verify_case(http, tms, run.settings, case, run.now.date() + timedelta(days=1))
        assert len(run.writes) == int(case not in verification.NO_WRITE)
