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
