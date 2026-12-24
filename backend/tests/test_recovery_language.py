"""Synthetic variations for suppression, indirect requests and corrections."""
import pytest
from sqlalchemy import select

from backend.app.agents.address_parser import merge_address
from backend.app.agents.intents import stop_requested
from backend.app.agents.turns import Reminders
from backend.app.models import Operation
from scripts.demo_conversations import demo


@pytest.mark.parametrize("text", [
    "Discontinue future delivery notifications!", "Please cease contacting me",
    "Ab calls bilkul mat karna", "संपर्क करना बंद करें", "இனி மெசேஜ் அனுப்பாதீர்கள்",
])
@pytest.mark.parametrize("human", [False, True])
def test_opt_out_supersedes_pending_and_takeover(text, human, monkeypatch):
    with demo() as run:
        run.start()
        run.send("Tomorrow morning")
        assert run.chat().pending_confirmation_id
        if human:
            run.bot.take_over(run.identifier)
        monkeypatch.setattr("backend.app.agents.orchestrator.eligible",
                            lambda *_: pytest.fail("reached AI gate"))
        for turn in (text, text, "yes"):
            assert run.send(turn) == {"messages": []}
        assert not run.chat().pending_confirmation_id
        assert run.chat().resolution_outcome == "opt_out"
        run.advance(7200)
        assert not Reminders(run.intake).process()
        with run.sessions() as db:
            assert db.scalars(select(Operation.action_type)).all() == ["opt_out"]


@pytest.mark.parametrize("text", [
    "Please discontinue delivery", "Do not discontinue notifications",
    "SMS karna, parcel wapas mat bhejna", "संदेश भेजो, सामान मत लौटाना",
    "செய்தி அனுப்பவும், காலை வேண்டாம்", "Stop by after lunch",
    "Don't stop calling", "Don't disable delivery updates",
])
def test_keep_contact(text):
    assert not stop_requested(text)


@pytest.mark.parametrize("text,slot", [
    ("Do come the next day after sunset", "evening"),
    ("Agley din sawere delivery", "morning"),
    ("अगले दिन लंच के बाद", "afternoon"),
    ("அடுத்த நாள் சாயங்காலம் வரலாமா", "evening"),
])
def test_new_timing(text, slot):
    with demo() as run:
        run.start()
        run.send(text)
        assert run.chat().pending_confirmation_id and not run.writes
        run.send("yes")
        assert run.details["next_attempt"]["slot"] == slot


@pytest.mark.parametrize("text", ["Please return or cancel, not sure", "I cannot pay digitally",
                                 "I can't make tomorrow evening", "Parcel vapas mat bhejna",
                                 "Not available tomorrow morning", "Kal subah available nahi hai",
                                 "कल शाम खाली नहीं है", "நாளை காலை முடியாது", "Mat wapas bhejo"])
def test_uncertainty_clears_proposal(text):
    with demo() as run:
        run.start()
        run.send("Return the order")
        run.send(text)
        run.send("yes")
        assert not run.writes


def test_address_boundaries():
    fields = merge_address({}, "Unit 7 North Lane across from Demo Park, postal code 123456")
    assert fields == dict(line1="Unit 7 North Lane", landmark="Demo Park", pincode="123456")
    assert merge_address(fields, "PIN 9 123456")["pincode"] == "invalid"
