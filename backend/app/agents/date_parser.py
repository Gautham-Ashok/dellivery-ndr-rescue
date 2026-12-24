"""Calendar interpretation only. The write service remains the final validator."""
import re
import unicodedata
from calendar import month_name
from datetime import date, timedelta

from ..integrations.tms.writes import IST, Reattempt, validate_proposal
from ..integrations.tms.exceptions import InvalidRequestError

DAYS = (
    "monday|somvar|somvaar|सोमवार|திங்கள்",
    "tuesday|mangalvar|mangalwar|मंगलवार|செவ்வாய்",
    "wednesday|budhwar|बुधवार|புதன்",
    "thursday|guruwar|गुरुवार|வியாழன்",
    "friday|shukrawar|शुक्रवार|வெள்ளி",
    "saturday|shanivar|शनिवार|சனி",
    "sunday|ravivar|रविवार|ஞாயிறு",
)
RELATIVE = (
    (-1, "yesterday|बीता कल|நேற்று"),
    (2, "day after tomorrow|day after next|parso[n]?|परसों|நாளை மறுநாள்|நாளை மறுதினம்"),
    (1, "tomorrow|tmrw|kal|कल|நாளை"),
    (0, "today|aaj|आज|இன்று|இன்னைக்கு"),
)
SLOTS = {
    "morning": "morning|subah|subha|सुबह|காலை",
    "afternoon": "afternoon|noon|dopahar|dophar|दोपहर|மதியம்",
    "evening": "evening|after sunset|sunset ke baad|suraj dhalne ke baad|सूर्यास्त के बाद|சாயங்கால|shaam|sham|शाम|மாலை",
}


def normalize(text):
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                   for c in " ".join(text.casefold().split())).replace("’", "'")


def pattern(words):
    return rf"(?<![a-z])(?:{words})(?![a-z])"


def parse(text, now, *, indirect=False):
    today = now.astimezone(IST).date()
    text = normalize(text)
    dates = set()
    for offset, words in RELATIVE:
        if indirect and offset == 1:
            words += "|next day|agle din|agley din|अगले दिन|அடுத்த நாள்"
        if re.search(pattern(words), text):
            dates.add(today + timedelta(days=offset))
            text = re.sub(pattern(words), " ", text)
    for weekday, words in enumerate(DAYS):
        if re.search(pattern(words), text):
            delta = (weekday - today.weekday()) % 7
            if not delta and "next" in text:
                delta = 7
            dates.add(today + timedelta(days=delta))
    try:
        for item in re.findall(r"(?<!\d)(?:\d{4}-\d\d-\d\d|\d{1,2}[/-]\d{1,2}(?:[/-]\d{4})?)(?![\d/-])", text):
            numbers = list(map(int, re.split("[/-]", item)))
            if len(item.split("-")[0]) == 4 and "-" in item:
                dates.add(date(*numbers))
            else:
                day, month, *year = numbers
                dates.add(date(year[0] if year else today.year, month, day))
        for month in range(1, 13):
            name = month_name[month].lower()
            label = rf"(?:{name}|{name[:3]})"
            expression = rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)? {label}|{label} (\d{{1,2}}))(?:,? (\d{{4}}))?\b"
            for match in re.finditer(expression, text):
                dates.add(date(int(match[3] or today.year), month, int(match[1] or match[2])))
    except (ValueError, OverflowError):
        return "invalid", None
    options = SLOTS.copy()
    if indirect:
        options["morning"] += "|before lunch|savere|sawere|सवेरे|सवेरा|முற்பகல்|முற்பகலில்"
        options["afternoon"] += "|after lunch|lunch ke baad|लंच के बाद|மதிய உணவுக்குப் பிறகு"
    slots = [s for s, words in options.items() if re.search(pattern(words), text)]
    day = next(iter(dates)).isoformat() if len(dates) == 1 else "invalid" if dates else None
    slot = slots[0] if len(slots) == 1 else "invalid" if slots else None
    return day, slot


def date_problem(day, now):
    try:
        request = Reattempt(date=day, slot="morning", note="")
        validate_proposal(request, now)
    except (InvalidRequestError, ValueError):
        if day != "invalid" and date.fromisoformat(day).weekday() == 6:
            return "sunday"
        return "invalid_date"
    return None


def alternatives(now):
    today = now.astimezone(IST).date()
    days = [today + timedelta(days=n) for n in range(4)]
    return ", ".join(d.isoformat() for d in days if d.weekday() != 6)
