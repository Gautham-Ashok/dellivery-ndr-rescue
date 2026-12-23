"""Untrusted text never crosses the display or model boundary verbatim."""

import re
from dataclasses import dataclass

from pydantic import SecretStr


@dataclass(frozen=True)
class AddressParts:
    line1: SecretStr | None = None
    landmark: SecretStr | None = None
    city: SecretStr | None = None
    pincode: SecretStr | None = None


@dataclass(frozen=True)
class SafeMessage:
    display: str
    timeline: str
    llm_input: str | None


def extract_address(text: str) -> AddressParts:
    """Local candidates only. Confirm and validate separately before encrypted persistence."""
    fields = {}
    for part in re.split(r"[,;\n]", text):
        for field, labels in (
            ("line1", "address|line1|pata|पता|முகவரி"),
            ("city", "city|शहर|நகரம்"),
            ("landmark", "landmark|near|पास|அருகில்"),
        ):
            found = re.fullmatch(rf"\s*(?:{labels})\s*[:=-]\s*(.+)", part, re.I)
            if found:
                fields[field] = SecretStr(found[1].strip())
        if re.match(r"\s*(flat|house|unit|मकान|வீடு)\b", part, re.I):
            fields.setdefault("line1", SecretStr(part.strip()))
    pin = re.search(r"(?<!\d)\d{6}(?!\d)", text)
    if pin:
        fields["pincode"] = SecretStr(pin[0])
    return AddressParts(**fields)


def redact(text: str, names=()) -> SafeMessage:
    # Only vetted phrases can produce a canonical model token. Unknown text is withheld.
    labels = []
    for label, pattern in (
        ("phone", r"(?:\+?91[\s-]*)?(?:\d[\s-]*){10}"),
        ("email", r"\S+@\S+"),
        ("link", r"https?://|www\.|upi://"),
        ("credential", r"bearer|api[_ -]?key|password|token|sk-"),
        ("address", r"\d{6}|flat|house|road|street|address|landmark|gali|pata|nagar|"
                    r"पता|मकान|गली|रोड|வீடு|தெரு|முகவரி|சாலை"),
    ):
        if re.search(pattern, text, re.I):
            labels.append(label)
    normalized = text.strip().casefold()
    for name in names:
        value = name.get_secret_value() if isinstance(name, SecretStr) else name
        if value and value.casefold() in normalized:
            labels.append("name")
    safe = {"yes": "YES", "हाँ": "YES", "haan": "YES", "ஆம்": "YES",
            "no": "NO", "नहीं": "NO", "இல்லை": "NO", "stop": "STOP"}
    token = None if labels else safe.get(normalized)
    display = token or " ".join(f"[{label}]" for label in labels) or "[withheld]"
    return SafeMessage(display, "Customer message received", token)


# Closed vocabulary. Only the left-hand labels can leave the process.
# Preserve ordering, alternatives and negation instead of passing free text.
_CUES = {
    "POLITE": "please kindly can could would may zara kripya कृपया क्या தயவு",
    "SELF": "i me my us we main mujhe मैं मुझे நான் எனக்கு",
    "NEED": "need prefer like wish want chahiye चाहिए வேண்டும் விருப்பம்",
    "ARRIVE": "come visit swing drop bring try reach aana aao ana आ आना आइए வந்து வாருங்கள் வரவும்",
    "AGAIN": "again retry another dobara फिर दोबारा மீண்டும்",
    "TIME": "time window waqt samay समय நேரம்",
    "NEXT": "next following agle अगला अगले அடுத்த",
    "DAY": "day din दिन நாள்",
    "EARLY": "early sunrise dawn savere सवेरे सुबह முற்பகலில் விடியல்",
    "LATE": "late sunset dusk shaam शाम सूर्यास्त சாயங்காலம்",
    "LUNCH": "lunch noon dopahar दोपहर மதியம்",
    "BEFORE": "before pehle पहले முன்",
    "AFTER": "after baad बाद பிறகு",
    "OTHER": "else other later lateron phir बादमें",
    "NEGATE": "not never no nahi mat नहीं मत வேண்டாம் இல்லை",
    "OR": "or ya या அல்லது",
    "CHANGE": "instead rather actually change switch better badal बदल बदलकर மாற்றி",
    "UNSURE": "maybe unsure perhaps shayad शायद ஒருவேளை",
    "PAY": "pay paying settle payment paisa dena भुगतान செலுத்த கட்டணம்",
    "ELECTRONIC": "digitally digital cashless electronically card डिजिटल டிஜிட்டல்",
    "CASH": "cash coins paise पैसे नकद பணம்",
    "SUPPORT": "support desk सहायता केंद्र உதவி மையம்",
    "STAFF": "staff person executive",
    "TALK": "speak talk connect baat बात பேச",
    "METHOD_OR_SOURCE": "by se से முறையில்",
    "TO": "to",
    "ONLY": "only",
    "LINKER": "the a an at on for in it is am round of take over hai ke kar do ka के है में",
}
_WORDS = {word: label for label, words in _CUES.items() for word in words.split()}
APPROVED_LABELS = frozenset(_CUES) - {"LINKER"}


def approved_cues(text: str) -> tuple[str, ...]:
    if len(text) > 180 or redact(text).display != "[withheld]":
        return ()
    words = text.casefold().strip(" .,!।").split()
    if not 1 <= len(words) <= 18 or any(word not in _WORDS for word in words):
        return ()
    return tuple(_WORDS[word] for word in words if _WORDS[word] != "LINKER")
