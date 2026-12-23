"""Merge local address candidates. Only the caller's encrypted draft retains values."""
import re

from ..services.privacy import extract_address

HOUSE = r"(?:flat|house|unit|door|plot|h\.?no|no\.?|घर|मकान|फ्लैट|வீடு|வீட்டு எண்|எண்)"
NEAR = r"(?:near(?:by)?|opposite|beside|next to|landmark|पास|निशानी|लैंडमार्क|அருகில்|அடையாளம்)"
CITY = r"(?:city|town|shehar|शहर|நகரம்|ஊர்)"
PIN = r"(?:pin(?:\s*code)?|पिन(?:कोड)?|அஞ்சல் குறியீடு)"


def merge_address(previous, text):
    data = dict(previous)
    waiting = data.pop("waiting", None)
    parts = extract_address(text)
    value = text.strip(" .,;")
    pin = re.search(rf"(?:{PIN}\s*[:=-]?\s*)?(?<!\d)(\d{{5,}})(?!\d)", value, re.I)
    if pin:
        data["pincode"] = (pin[1] if parts.pincode is None else parts.pincode.get_secret_value())
        value = value[:pin.start()] + value[pin.end():]
    elif re.search(rf"{PIN}\s*[:=-]?\s*\d", value, re.I) or (
            waiting == "pincode" and re.fullmatch(r"[\d -]+", value)):
        data["pincode"] = value
        value = ""
    value = re.sub(rf"\s+(?=(?:{NEAR}|{CITY})\s*[:=-]?\s+)", ",", value, flags=re.I)
    chunks = [s.strip(" .-") for s in re.split("[,;\\n]", value) if s.strip(" .-")]
    lines = []
    for chunk in chunks:
        marker = re.match(rf"({NEAR}|{CITY})(?:\s*[:=-]\s*|\s+)(.+)", chunk, re.I)
        if marker:
            field = "city" if re.fullmatch(CITY, marker[1], re.I) else "landmark"
            data[field] = marker[2].strip()
        elif re.search(r"அருகில்|के पास|ke paas|ke pas|ke samne|के सामने", chunk, re.I):
            data["landmark"] = chunk
        elif re.search(r"\d", chunk) or re.match(HOUSE, chunk, re.I):
            lines.append(re.sub(r"^(?:my |new )?(?:address|पता|முகவரி)(?: is)?\s*[:-]?\s*", "", chunk, flags=re.I))
        elif lines and "landmark" in data:
            data["city"] = chunk
        elif lines:
            lines.append(chunk)
        elif waiting == "line1" and "line1" in data and len(chunks) == 1:
            data["line1"] += ", " + chunk
        elif waiting in ("line1", "city", "landmark") and len(chunks) == 1:
            data[waiting] = chunk
    if lines:
        line = ", ".join(lines)
        if line.isdigit() and previous.get("line1") and not any(c.isdigit() for c in previous["line1"]):
            line += ", " + previous["line1"]
        data["line1"] = line
    for field in ("line1", "landmark", "city"):
        candidate = getattr(parts, field)
        if candidate and field not in data:
            data[field] = candidate.get_secret_value()
    return data


def missing(data):
    line = data.get("line1", "")
    street = re.sub(rf"\b{HOUSE}\s*(?:no\.?|number)?\s*\d+\w?", "", line, flags=re.I)
    if not re.search(r"\d", line) or not any(c.isalpha() for c in street):
        return "line1"
    for field in ("landmark", "pincode", "city"):
        if not data.get(field):
            return field
    return None
