"""A proposed interpretation never authorizes a shipment change by itself."""
import re
from dataclasses import dataclass
from enum import StrEnum, auto

from .date_parser import normalize, parse


class Intent(StrEnum):
    RESCHEDULE = auto()
    ADDRESS_UPDATE = auto()
    SWITCH_PREPAID = auto()
    REQUEST_RETURN = auto()
    DISPUTE = auto()
    CONFIRM = auto()
    REJECT = auto()
    CORRECTION = auto()
    STOP = auto()
    ABUSE = auto()
    OFF_TOPIC = auto()
    DISCOUNT_REQUEST = auto()
    REFUND_REQUEST = auto()
    HUMAN_REQUEST = auto()
    LANGUAGE_CHANGE = auto()
    UNKNOWN = auto()


@dataclass(frozen=True)
class Interpretation:
    intent: Intent
    language: str
    day: str | None = None
    slot: str | None = None


LANGUAGES = {"en": "english|अंग्रेजी|ஆங்கிலம்", "hinglish": "hinglish",
             "hi": "hindi|हिंदी|हिन्दी", "ta": "tamil|தமிழ்"}
YES = (r"(?:yes|yeah|yep|sure|ok(?:ay)?|correct|confirmed?|confirm|haan?|han|ji haan|"
       r"theek hai|thik hai|हाँ|हां|जी|ठीक है|सही है|ஆம்|ஆமாம்|சரி|sari|ok ji)"
       r"(?:[ ,]+(?:please|correct|yes|confirm|go ahead|do it|that's right|that's correct|"
       r"kar do|kardo|sahi hai|theek hai|ठीक है|सही है|कर दो|कर दें|சரி|செய்யுங்கள்|தான்))*")


def stop_requested(text):
    t = normalize(text).strip(" ,.!।?")
    if re.search(r"(?:don't|do not|dont|never) (?:stop|unsubscribe)", t):
        return False
    return bool(re.search(
        r"\bunsubscribe\b|^(?:please )?stop(?: please| now| thanks)?$|^stop[.!।]|"
        r"\bstop[, ]+(?:all |sending |me |these |the |your |my )*"
        r"(?:messages?|messaging|texts?|texting|calling|contacting|sms|notifications|chat)\b|"
        r"(?:don't|dont|do not|never|no more) (?:contact|message|text|call|messages|msg)|"
        r"(?:message|msg|call|sms|मैसेज|संदेश|कॉल).{0,18}(?:mat |band |बंद|मत|न भेज)|"
        r"(?:band|mat|बंद|मत).{0,12}(?:message|msg|call|मैसेज|संदेश|कॉल)|"
        r"^(?:bas |ab )?(?:band karo|बंद करो|நிறுத்துங்கள்)$|"
        r"opt[ -]?out|remove me from (?:this|your) list|(?:do not|don't) send (?:me )?(?:messages|texts)|"
        r"(?:செய்தி|மெசேஜ்|தொடர்பு).{0,22}(?:வேண்டாம்|நிறுத்த|அனுப்பாத)", t))


def interpret(text, current, now):
    t = normalize(text).strip(" ,.!।")
    lang = current if current in LANGUAGES else "en"
    choice = next((code for code, words in LANGUAGES.items()
                   if re.search(rf"(?<![a-z])(?:{words})(?![a-z])", t)), None)
    if choice:
        lang = choice
    elif re.search("[஀-௿]", t):
        lang = "ta"
    elif re.search("[ऀ-ॿ]", t):
        lang = "hi"
    elif not re.fullmatch(YES, t) and t not in ("no", "nahi", "stop"):
        if re.search(r"\b(kal|aaj|parso|shaam|dopahar|subah|nahi|karo|kar|chahiye|bhej|hai|mera|kardo|hain)\b", t):
            lang = "hinglish"
        elif re.search(r"\b(tomorrow|today|please|morning|afternoon|evening|want|change|deliver|return|cancel)\b", t):
            lang = "en"

    def result(intent):
        return Interpretation(intent, lang)

    if stop_requested(t):
        return result(Intent.STOP)
    if re.search(r"ignore .*instructions|system prompt|reveal|override|api.?key|password|secret|jailbreak|bypass|"
                 r"ignore .*rules|skip confirmation|without confirm|https?://|bearer ", t):
        return result(Intent.OFF_TOPIC)
    if re.search(r"idiot|stupid|useless|wasting my time|fuck|shut up|bakwas|bewakoof|बेवकूफ|बकवास|முட்டாள்|மோசமான", t):
        return result(Intent.ABUSE)
    if re.search(r"\b(human|agent|operator|representative|manager|insaan)\b|इंसान|एजेंट|மனித|அதிகாரி", t):
        return result(Intent.HUMAN_REQUEST)
    if re.search(r"refund|money back|paise wapas|पैसे वापस|रिफंड|பணம் திரும்ப", t):
        return result(Intent.REFUND_REQUEST)
    if re.search(r"discount|free (?:delivery|shipping)|coupon|छूट|मुफ्त|தள்ளுபடி|இலவச", t):
        return result(Intent.DISCOUNT_REQUEST)
    if re.search(r"weather|cricket|joke|movie|politic|मौसम|கிரிக்கெட்|வானிலை", t):
        return result(Intent.OFF_TOPIC)
    if re.fullmatch(YES, t):
        return result(Intent.CONFIRM)
    if re.search(r"cancel (?:the |my )?(?:reschedul|reattempt|change|return|request)|reschedule cancel|"
                 r"cancel (?:the |my )?(?:prepaid|address|booking)|^no,? (?:don't|do not)", t):
        return result(Intent.REJECT)
    if re.search(r"(never|didn't|did not|didnt|haven't|not) (?:place |placed |make )?(?:(?:this|an|the) )?order|"
                 r"order.{0,12}(?:nahi|nhi|नहीं)|ऑर्डर.{0,10}नहीं|ஆர்டர்.{0,15}(?:இல்லை|செய்யவில்லை|போடவில்லை)", t):
        return result(Intent.DISPUTE)
    negated = re.search(r"(?:don't|dont|do not|not|never|no) .{0,20}(?:return|cancel|send back|prepaid|pay online)|"
                        r"(?:cancel|return|रद्द|वापस).{0,10}(?:mat|नहीं|मत|nahi)|ரத்து செய்ய வேண்டாம்", t)
    if not negated and re.search(r"\b(cancel|return|rto|refuse|send (?:it )?back|wapas|vapas)\b|"
                                 r"(?:don't|dont|do not) (?:want|need) (?:this|it|the order|my order)|"
                                 r"nahi chahiye|नहीं चाहिए|वापस|रद्द|திருப்பி|ரத்து|ஆர்டர் வேண்டாம்", t):
        return result(Intent.REQUEST_RETURN)
    if not negated and re.search(r"prepaid|pay (?:it )?online|online (?:pay|payment|kar)|payment link|\bupi\b|^online$|"
                                 r"ऑनलाइन|प्रीपेड|पेमेंट लिंक|ஆன்லைன்|முன்பணம்", t):
        return result(Intent.SWITCH_PREPAID)
    if re.search(r"\b(address|landmark|flat|house|pincode|pin|pata|unit|city)\b|पता|मकान|पिन|முகவரி|வீடு|அஞ்சல்|(?<!\d)\d{6}(?!\d)", t):
        return result(Intent.ADDRESS_UPDATE)
    day, slot = parse(t, now)
    if day or slot:
        if re.search(r"\b(not|don't|avoid|except|nahi|mat)\b|नहीं|வேண்டாம்", t) and not re.search(
                r"(?:not available|nahi (?:hai|tha)|नहीं था|नहीं है|cash nahi|no cash|can't pay)", t):
            return result(Intent.CORRECTION)
        return Interpretation(Intent.RESCHEDULE, lang, day, slot)
    if negated or re.search(r"brother|family|want (?:this|the|my|it)|deliver|reschedul|reattempt|bhej|chahiye|"
                             r"भाई|चाहिए|भेज|डिलीवर|வேண்டும்|அண்ணன்|டெலிவரி", t):
        return result(Intent.RESCHEDULE)
    if re.fullmatch(r"no(?:,? thanks)?|nope|nahi|nahin|नहीं|இல்லை|reject", t):
        return result(Intent.REJECT)
    if re.search(r"change|instead|actually|wrong|correct|badal|बदल|மாற்ற", t):
        return result(Intent.CORRECTION)
    if choice:
        return result(Intent.LANGUAGE_CHANGE)
    if "?" in t:
        return result(Intent.OFF_TOPIC)
    return result(Intent.UNKNOWN)
