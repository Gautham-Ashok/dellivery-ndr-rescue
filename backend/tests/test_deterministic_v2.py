"""Invented paraphrases and addresses. No pilot examples or network access."""
from datetime import UTC, datetime

import pytest

from backend.app.agents.address_parser import merge_address, missing
from backend.app.agents.intents import Intent, interpret, stop_requested
from backend.app.agents.turns import Reminders
from scripts.demo_conversations import demo


def intent(text):
    return interpret(text, "en", datetime(2026, 2, 2, tzinfo=UTC)).intent


@pytest.mark.parametrize("text", [
    "ＳｔＯＰ…", "please stop contacting us", "Unsubscribe my account!",
    "Ab notifications bhejna band kijiye", "STOP ab bhejna band karo please",
    "कृपया संदेश भेजना बंद करें", "இனி தொடர்பு கொள்ளாதீர்கள்",
    "SMS அனுப்பாதீர்கள்", "Idiots! Stop texting me.",
])
def test_silent_even_with_operator(text):
    with demo() as run:
        run.start()
        run.bot.take_over(run.identifier)
        assert not run.send(text)["messages"]
        assert run.chat().resolution_outcome == "opt_out"
        assert not run.send("hello again")["messages"]
        run.advance(8000)
        assert not Reminders(run.intake).process()


@pytest.mark.parametrize("text", [
    "Could you stop wasting my time", "stop the delivery", "don't stop delivery",
    "Stop by tomorrow please", "Cancel my reschedule", "do not unsubscribe me",
    "Don't stop sending me updates", "stop at the yellow gate", "Stop delivery tomorrow",
    "SMS band mat karo", "संदेश बंद मत करो", "செய்தி நிறுத்த வேண்டாம்",
])
def test_not_suppression(text):
    assert not stop_requested(text)


@pytest.mark.parametrize("text,expected", [
    ("Correct address: Flat 8, Zephyr Apartments, Sector 7, behind Grey Arch, city: Arbor, PIN 123456",
     ("Flat 8, Zephyr Apartments, Sector 7", "Grey Arch", "Arbor")),
    ("City: Vale; Deliver to 28 North Road; next to The Mill; PIN: 123456",
     ("28 North Road", "The Mill", "Vale")),
    ("Mera address hai 9, Kite Colony, Blue Tower ke saamne, shehar Oak, 123456",
     ("9, Kite Colony", "Blue Tower", "Oak")),
    ("मेरा पता है मकान ९, फूल गली, पुस्तकालय के पीछे, शहर कमल, पिन कोड 123456",
     ("मकान ९, फूल गली", "पुस्तकालय", "कमल")),
    ("என் முகவரி: வீடு 4, மலர் தெரு, பள்ளி எதிரில், ஊர் மலர், பின்கோடு 123456",
     ("வீடு 4, மலர் தெரு", "பள்ளி", "மலர்")),
    ("Landmark: Blue Fountain, City: Pine, House 3, Lark Street, 123456",
     ("House 3, Lark Street", "Blue Fountain", "Pine")),
])
def test_components(text, expected):
    data = merge_address({}, text)
    assert (data["line1"], data["landmark"], data["city"]) == expected
    assert data["pincode"] == "123456" and not missing(data)


def test_change_pin_does_not_change_other_fields():
    with demo("ADDRESS_ISSUE") as run:
        run.start()
        run.send("House 34")
        run.send("Quill Avenue")
        run.send("opposite Glass Bridge, city: Northvale")
        run.send("000000")
        assert not run.chat().pending_confirmation_id
        run.send("Sorry, PIN is 123456")
        prior = run.chat().pending_confirmation_id
        assert prior
        run.send("Actually, PIN: 123457")
        assert prior != run.chat().pending_confirmation_id and not run.writes
        run.send("yes")
        assert run.details["address"] == dict(line1="House 34, Quill Avenue", city="Northvale",
                                               landmark="Glass Bridge", pincode="123457")


def test_names_and_conflicting_landmarks():
    fields = merge_address({}, "Flat 18, Near Road, opposite City Mall, city: Ash, 123456")
    assert fields["line1"] == "Flat 18, Near Road"
    assert fields["landmark"] == "City Mall"
    assert missing(merge_address(fields, "near Gate A, behind Gate B")) == "landmark"


def test_missing_city_and_conflicting_pins():
    fields = merge_address({}, "Door 81 West Lane, beside South Gate, 123456")
    assert missing(fields) == "city"
    with demo("ADDRESS_ISSUE") as run:
        run.start()
        run.send("Door 81 West Lane, beside South Gate, PIN 123456 or 234567")
        run.send("yes")
        assert not run.writes
        run.send("234567")
        assert run.chat().pending_confirmation_id


@pytest.mark.parametrize("city", ["different city", "city: Oak, city: Pine"])
def test_ask_instead_of_guessing_city(city):
    with demo("ADDRESS_ISSUE") as run:
        run.start()
        reply = run.send(f"{city}, Flat 7 Pine Road, beside Arch, 123456")
        assert "Which city" in reply["messages"][0]["text"]
        run.send("Alder")
        assert run.chat().pending_confirmation_id
        assert not run.writes


@pytest.mark.parametrize("text", [
    "This isn't my order, send the parcel back", "Maine order nahi kiya, vapas bhejo",
    "मैंने ऑर्डर नहीं किया, इसे रद्द करें", "இது என் ஆர்டர் இல்லை, திருப்பி அனுப்பவும்",
    "I don't need this any longer. Please return the parcel.",
])
def test_dispute_with_return_instruction(text):
    with demo("CUSTOMER_REFUSED") as run:
        run.start()
        run.send(text)
        assert run.chat().pending_confirmation_id and not run.writes
        run.send("yes")
        assert run.chat().resolution_outcome == "rto" and len(run.writes) == 1


@pytest.mark.parametrize("change", [
    "Don't return the parcel", "Cancel my appointment", "Please cancel", "My family ordered this",
    "I still want this", "Return mat karo", "रद्द मत करो", "ரத்து செய்யாதீர்கள்",
    "Change the delivery time please", "What is the return policy?",
])
def test_no_stale_return(change):
    with demo("CUSTOMER_REFUSED") as run:
        run.start()
        run.send("Please send the parcel back")
        assert run.chat().pending_confirmation_id
        run.send(change)
        run.send("OK")
        assert not run.writes


def test_dispute_without_instruction():
    with demo("CUSTOMER_REFUSED") as run:
        run.start()
        run.send("This is not my parcel")
        assert not run.chat().pending_confirmation_id
        run.send("yes")
        assert not run.writes


@pytest.mark.parametrize("text", ["You absolute morons!", "Aap bekaar ho!", "तुम पागल हो", "மடையர்கள்!"])
def test_hostile(text):
    assert intent(text) == Intent.ABUSE


@pytest.mark.parametrize("text", ["This service is useless", "late again", "डिलीवरी खराब थी", "மோசமான சேவை"])
def test_criticism(text):
    assert intent(text) != Intent.ABUSE


@pytest.mark.parametrize("text", ["Recommend a laptop", "Kal match kaun jeeta", "कल मैच था?", "மேட்ச் எப்போது?"])
def test_unrelated_date(text):
    assert intent(text) == Intent.OFF_TOPIC


@pytest.mark.parametrize("text", ["Slot?", "My parcel?", "Cash?", "Delivery date?"])
def test_incomplete_delivery(text):
    assert intent(text) != Intent.OFF_TOPIC


@pytest.mark.parametrize("text", [
    "I did not bring cash. May I pay online?", "UPI se kar sakte hain?", "Payment link bhej do please",
    "क्या यूपीआई चलेगा?", "ஆன்லைனில் பணம் செலுத்த வேண்டும்",
])
def test_online_requires_confirmation(text):
    with demo("COD_NOT_READY") as run:
        run.start()
        run.send(text)
        assert run.chat().pending_confirmation_id and not run.writes
        run.send("I cannot pay online")
        run.send("yes")
        assert not run.writes


@pytest.mark.parametrize("text", ["No cash on me", "Paise nahi hain", "नकद नहीं है", "பணம் இல்லை"])
def test_no_cash_is_not_permission(text):
    with demo("COD_NOT_READY") as run:
        run.start()
        run.send(text)
        assert not run.chat().pending_confirmation_id
        run.send("yes")
        assert not run.writes
