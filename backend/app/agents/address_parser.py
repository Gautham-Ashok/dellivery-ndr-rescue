"""Merge local address candidates. Only the caller's encrypted draft retains values."""
import re

HOUSE = r"(?:flat|house|unit|door|plot|h\.?no|no\.?|घर|मकान|फ्लैट|வீடு|வீட்டு எண்|எண்)"
NEAR = (r"(?:near(?:by)?|opposite(?: to)?|across from|in front of|behind|beside|next to|landmark|पास|निशानी|"
        r"लैंडमार्क|அருகில்|அடையாளம்)")
SUFFIX = (r"(?:ke (?:bagal mein|paas|pas|samne|saamne|peeche)|के (?:पास|सामने|पीछे)|"
          r"அருகே|அருகில்|எதிரில்|பின்னால்)")
CITY = r"(?:city|town|shehar|शहर|நகரம்|ஊர்)"
PIN = r"(?:pin(?:[ -]*code)?|postal code|पिन(?:\s*कोड)?|பின்கோடு|அஞ்சல் குறியீடு)"
STREET = r"\b(?:road|street|lane|sector|apartments?|avenue|block|nagar|tower|colony|layout)\b|गली|தெரு"
INTRO = (r"^(?:please\s+)?(?:(?:(?:my|the|correct|new|full|mera|sahi|मेरा|सही|என்|புதிய)\s+)*"
         r"(?:address|line1|pata|पता|முகவரி)|deliver to|send to|it is)"
         r"(?:\s+(?:is|hai|है))?(?:\s*[:=-]\s*|\s+)")


def strip_intro(value):
    # Discard a problem description only before the first numeric component.
    value = re.sub(r"^[^\d,;]*?(?:wrong|incorrect|missing|galat|गलत|தவறு)"
                   r"(?:\s+(?:hai|tha|है|था))?[.!।,:;-]*\s*", "", value, flags=re.I)
    return re.sub(INTRO, "", value, flags=re.I)


def merge_address(previous, text):
    data = dict(previous)
    waiting = data.pop("waiting", None)
    value = strip_intro(text.strip(" .,;"))
    pins = list(re.finditer(rf"(?:{PIN}\s*(?:is|hai|है)?\s*[:=-]?\s*)?"
                            r"(?<!\d)(\d{5,})(?!\d)", value, re.I))
    if pins:
        pin = pins[0]
        data["pincode"] = pin[1] if len(pins) == 1 else "ambiguous"
        for match in reversed(pins):
            value = value[:match.start()] + value[match.end():]
        if re.search(r"\d[ -]+\d", text) and re.fullmatch(
                rf"(?:{PIN}\s*[:=-]?\s*)?[\d -]+", text.strip(), re.I):
            data["pincode"] = "invalid"
            return data
        # A PIN correction with an apology or filler must not replace the city.
        if waiting == "pincode" and not re.search(rf"\d|{CITY}|{NEAR}|{SUFFIX}", value, re.I):
            return data
    elif re.search(rf"{PIN}\s*[:=-]?\s*\d", value, re.I) or (
            waiting == "pincode" and re.fullmatch(r"[\d -]+", value)):
        data["pincode"] = "invalid"
        return data

    # Read suffixes on intact chunks first, before splitting inline labels.
    lines = []
    ambiguous = set()
    fields = {}
    def assign(field, candidate):
        if field in fields and fields[field] != candidate:
            ambiguous.add(field)
        fields[field] = candidate

    for part in re.split(r"[,;\n|]", value):
        part = part.strip(" .-।")
        suffix = re.fullmatch(rf"(.+?)\s+{SUFFIX}", part, re.I)
        if suffix:
            assign("landmark", suffix[1])
            continue
        # A name such as "City Mall" can itself be a landmark.
        chunks = re.split(rf"\s+(?=(?:{NEAR}\s+|(?:{NEAR}|{CITY})\s*[:=-]))", part, flags=re.I)
        for chunk in chunks:
            if not chunk:
                continue
            marker = re.match(rf"({NEAR}|{CITY})(?:\s*[:=-]\s*|\s+)(.+)", chunk, re.I)
            if marker and not re.fullmatch(rf"(?:near|city) (?:{STREET})", chunk, re.I):
                field = "city" if re.fullmatch(CITY, marker[1], re.I) else "landmark"
                assign(field, marker[2].strip())
            elif re.search(r"\d", chunk) or re.match(HOUSE, chunk, re.I):
                lines.append(strip_intro(chunk))
            elif lines and "landmark" in fields and "city" not in fields and not re.search(STREET, chunk, re.I):
                fields["city"] = chunk
            elif lines or (waiting not in ("city", "landmark") and re.search(STREET, chunk, re.I)):
                lines.append(chunk)
            elif waiting in ("line1", "city", "landmark") and not pins:
                fields[waiting] = chunk
    if lines:
        fields["line1"] = ", ".join(lines)
    if waiting == "line1" and data.get("line1") and fields.get("line1"):
        old, new = data["line1"], fields["line1"]
        if not re.search(r"\d", new):
            fields["line1"] = f"{old}, {new}"
        elif not re.search(r"\d", old):
            fields["line1"] = f"{new}, {old}"
    data.update(fields)
    for field in ambiguous:
        data.pop(field, None)
    if "city" in ambiguous or re.search(
            r"\b(?:new|different|another|change) city\b|दूसरे शहर|வேறு ஊர்", text, re.I):
        data["require_city"] = True
    if fields.get("city") and "city" not in ambiguous:
        data.pop("require_city", None)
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
