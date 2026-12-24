"""A proposed interpretation never authorizes a shipment change by itself."""
import re
import unicodedata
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
       r"(?:[ ,]+(?:please|ji|correct|yes|confirm|go ahead|do it|that's right|that's correct|"
       r"kar do|kardo|sahi hai|theek hai|ठीक है|सही है|कर दो|कर दें|சரி|செய்யுங்கள்|தான்))*")


def stop_requested(text):
    # Normalize command text only. Keep address data in its original script.
    t = normalize(unicodedata.normalize("NFKC", text)).strip(" ,.!।?:;…-")
    t = re.sub(r"\b(?:don't|do not|dont|never)\s+(?:please )?(?:stop|discontinue|cease|end|disable|unsubscribe|opt[ -]?out)\b", "", t)
    t = re.sub(r"band mat (?:karo|karna|kijiye)|बंद मत (?:करो|करें)|நிறுத்த வேண்டாம்", "", t)
    channel = (r"(?:communications?|messages?|messaging|msgs?|texts?|texting|calls?|calling|contact(?:ing)?|"
               r"sms|notifications?|updates?|chat|whatsapp|मैसेज|संदेश|कॉल|संपर्क|"
               r"செய்தி|மெசேஜ்|தொடர்பு|அழைப்பு)(?![a-z])")
    return bool(re.search(
        r"\bunsubscribe\b|\bopt[ -]?out\b|remove me from (?:this|your) list|"
        r"^(?:please )?stop(?: please| now| thanks)?$|^stop[.!।;:]|"
        rf"\b(?:stop|discontinue|cease|end|disable)\s+(?:(?:all|sending|me|these|future|such|order|the|your|my|delivery|further|any|more) )*{channel}|"
        rf"(?:don't|dont|do not|never|no more) (?:ever |send |me |any |more |these )*{channel}|"
        rf"(?<![a-z]){channel}\s*(?:bilkul |ab |aur |karna |bhejna |बिल्कुल |भेजना |करना |எதுவும் |அனுப்புவது )*"
        r"(?:mat (?:bhej|kar|kij)|band\b|बंद|मत (?:भेज|कर|कीज)|न भेज|வேண்டாம்|நிறுத்த|அனுப்பாத|கொள்ளாத)|"
        rf"(?:band karo|mat bhejo|बंद करें|मत भेजो)\s+{channel}|"
        r"\bstop\b.{0,24}bhej\w* band|^(?:bas |ab )?(?:band karo|बंद करो|நிறுத்துங்கள்)$|"
        r"(?:मैसेज|संदेश|कॉल) न करें|அழைக்காத", t))


def abusive(t):
    return bool(re.search(
        r"\b(?:idi+o+ts?|stupid|morons?|fuck\w*|shut up|go to hell|bakwa+s|be+wako+f)\b|wasting my time|"
        r"(?:you|tum|aap)\b.{0,16}\b(?:useless|pagal|beka+r|paagal)\b|"
        r"(?:pa+gal|beka+r) ho|dima+g mat kha|बेवकूफ|बकवास|मूर्ख|"
        r"(?:तुम|आप).{0,16}(?:बेकार|पागल)|முட்டாள்|பயனற்றவர்|மடைய", t))


def unrelated(t):
    # A date in a sporting question is not a delivery request.
    if re.search(r"weather|cricket|joke|movie|politic|मौसम|கிரிக்கெட்|வானிலை|"
                 r"\bmatch\b.{0,25}(?:jeet|won|score|kaun)|(?:score|won).*match|"
                 r"मैच|மேட்ச்|போட்டி.{0,20}யார்|फिल्म|recipe|stock price", t):
        return True
    return bool(re.search(r"recommend|suggest|ac+c?h+a+|best|सुझा|பரிந்துரை", t)
                and re.search(r"\b(phone|laptop|restaurant|book|hotel|mobile)\b|फोन|போன்", t))


def return_intent(t):
    """Scope negation to the action. Disputing ownership alone needs clarification."""
    if re.search(r"(?:don't|dont|do not|not|never|no) (?:want to |please |ever |wish to |to )*"
                 r"(?:return|cancel|send (?:it )?back)|"
                 r"(?:cancel|return|wapas|vapas|रद्द|वापस).{0,10}(?:mat|नहीं|मत|nahi)|"
                 r"(?:mat|मत) (?:cancel|return|wapas|vapas|रद्द|वापस)|"
                 r"(?:திருப்பி|ரத்து).{0,16}(?:வேண்டாம்|செய்யாத|அனுப்பாத)|"
                 r"(?:still want|keep my order|change (?:the )?delivery time)|"
                 r"(?:cancel|return).*(?:deliver (?:it )?instead|reschedule|change (?:the )?slot)", t):
        return Intent.RESCHEDULE
    if re.search(r"\b(?:cancel|return) (?:policy|window|fee|charges|deadline|my call|to work)|"
                 r"(?:cancel|return).*(?:i want (?:my|this|the) order|i want it)|"
                 r"\b(?:i want (?:my|this|the) order|i want it).*(?:cancel|return)|"
                 r"\b(?:can i|how (?:can|do) i|what if i) (?:cancel|return)", t):
        return Intent.UNKNOWN
    if re.search(r"\b(?:cancel|return|rto|refuse|send (?:it |the parcel |the order )?back|wapas|vapas)\b|"
                 r"(?:don't|dont|do not) (?:want|need) (?:this|it|the order|my order)|"
                 r"nahi chahiye|नहीं चाहिए|वापस|रद्द|திருப்பி|ரத்து|ஆர்டர் வேண்டாம்", t):
        return Intent.REQUEST_RETURN
    if re.search(r"(?:belongs? to|for) (?:someone|somebody) else|(?:isn't|isnt|not) mine|"
                 r"mera (?:parcel|order|samaan) (?:hi )?nah[iy]|किसी (?:और|दूसरे) का|"
                 r"வேறு (?:ஒருவர|யார)|என்னுடையது அல்ல", t):
        return Intent.DISPUTE
    if re.search(r"(never|didn't|did not|didnt|haven't|not) (?:place |placed |make )?(?:(?:this|an|the) )?order|"
                 r"(?:isn't|isnt|not) my (?:order|parcel)|order.{0,12}(?:nahi|nhi|नहीं)|"
                 r"(?:ऑर्डर|आर्डर).{0,12}नहीं|मेरा ऑर्डर नहीं|"
                 r"ஆர்டர்.{0,15}(?:இல்லை|செய்யவில்லை|போடவில்லை)", t):
        return Intent.DISPUTE
    return None


def payment_intent(t):
    if re.search(r"(?:don't|dont|do not|can't|cannot|never|not|no) (?:want (?:to )?|use |pay (?:by |via )?)*"
                 r"(?:prepaid|upi|pay online|online|payment link)|"
                 r"(?:online|upi|prepaid|ऑनलाइन|ஆன்லை).{0,12}(?:nahi|नहीं|வேண்டாம்|முடியாது)", t):
        return Intent.REJECT
    if re.search(r"prepaid|pay (?:it )?online|online (?:pay|payment|kar)|payment link|\bupi\b|^online$|"
                 r"(?:switch|convert|change) (?:from )?cod|link (?:to pay|bhej)|"
                 r"ऑनलाइन|प्रीपेड|पेमेंट लिंक|भुगतान लिंक|यूपीआई|ஆன்லை(?:ன்|னி)|முன்பணம்|கட்டண இணைப்பு", t):
        return Intent.SWITCH_PREPAID
    return None


def excludes_time(t):
    # Past absence or cash shortage can explain a failed attempt. Neither
    # cancels a separate exclusion such as "but not tomorrow".
    timing = re.sub(r"\b(?:cash nahi|no cash|can't pay|nahi tha|was not available)\b|नहीं था", "", t)
    return bool(re.search(r"\b(?:not|never|don't|dont|can't|cannot|avoid|except|nahi|mat|unavailable)\b|"
                          r"नहीं|मत |வேண்டாம்|முடியாது", timing))


def indirect(parsed, text, now):
    """Local fallback for indirect phrasing when no AI context is available."""
    if parsed.intent not in (Intent.UNKNOWN, Intent.CORRECTION, Intent.RESCHEDULE):
        return parsed
    t = normalize(text)
    if excludes_time(t) or re.search(r"\b(?:no|or)\b", t):
        return parsed
    if re.search(r"\b(?:pay|settle|payment|paisa|paise)\b.*\bdigital(?:ly)?\b|"
                 r"\bdigital(?:ly)?\b.*\b(?:pay|payment|paisa|paise)\b|"
                 r"डिजिटल (?:पेमेंट|भुगतान)|டிஜிட்டல்.*(?:செலுத்த|கட்டணம்)", t):
        return Interpretation(Intent.SWITCH_PREPAID, parsed.language)
    day, slot = parse(t, now, indirect=True)
    if day or slot:
        return Interpretation(Intent.RESCHEDULE, parsed.language, day, slot)
    return parsed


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
        if re.search(r"\b(kal|aaj|parso|shaam|dopahar|subah|nahi|karo|kar|chahiye|bhej|hai|mera|kardo|hain|se)\b", t):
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
    if abusive(t):
        return result(Intent.ABUSE)
    if re.search(r"\b(human|agent|operator|representative|manager|insaan)\b|support (?:desk|team|wale|se)|"
                 r"सहायता (?:केंद्र|टीम)|உதவி மைய|इंसान|एजेंट|மனித|அதிகாரி", t):
        return result(Intent.HUMAN_REQUEST)
    if re.search(r"refund|money back|paise wapas|पैसे वापस|रिफंड|பணம் திரும்ப", t):
        return result(Intent.REFUND_REQUEST)
    if re.search(r"discount|free (?:delivery|shipping)|coupon|waive.*(?:fee|shipping|charge)|(?:fee|charge|shipping).*maaf|शुल्क माफ|छूट|मुफ्त|தள்ளுபடி|இலவச", t):
        return result(Intent.DISCOUNT_REQUEST)
    if unrelated(t):
        return result(Intent.OFF_TOPIC)
    if re.fullmatch(YES, t):
        return result(Intent.CONFIRM)
    if re.search(r"cancel (?:the |my )?(?:reschedul|reattempt|change|return|request)|reschedule cancel|"
                 r"cancel (?:the |my )?(?:prepaid|address|booking)|^no,? (?:don't|do not)", t):
        return result(Intent.REJECT)
    if re.fullmatch(r"(?:please )?cancel(?: it)?\??", t) or re.search(
            r"cancel (?:the |my )?(?:slot|appointment|time)|cancel.*(?:reschedul|change time)", t):
        return result(Intent.REJECT)
    # Conflicting choices require clarification before a new proposal.
    if re.search(r"\b(?:can't decide|cannot decide|undecided|not sure|decide nahi)\b|"
                 r"समझ नहीं|தெரியவில்லை|(?:return|send .*back|cancel|wapas|vapas|वापस).* (?:or|ya|या) ", t):
        return result(Intent.REJECT)
    decision = return_intent(t) or payment_intent(t)
    if decision and decision != Intent.RESCHEDULE:
        return result(decision)
    if re.search(r"\b(address|landmark|flat|house|pincode|postal code|pin|pata|unit|city)\b|deliver to\s+[#\d]|"
                 r"पता|मकान|पिन|முகவரி|வீடு|அஞ்சல்|(?<!\d)\d{6}(?!\d)", t):
        return result(Intent.ADDRESS_UPDATE)
    day, slot = parse(t, now)
    if day or slot:
        if excludes_time(t):
            return result(Intent.CORRECTION)
        return Interpretation(Intent.RESCHEDULE, lang, day, slot)
    if decision == Intent.RESCHEDULE or re.search(r"brother|family|sister|ghar wale|परिवार|குடும்ப|want (?:this|the|my|it)|deliver|reschedul|reattempt|bhej|chahiye|"
                             r"भाई|चाहिए|भेज|डिलीवर|வேண்டும்|அண்ணன்|டெலிவரி", t):
        return result(Intent.RESCHEDULE)
    if re.fullmatch(r"no(?:,? thanks)?|nope|nahi|nahin|नहीं|இல்லை|reject", t):
        return result(Intent.REJECT)
    if re.search(r"change|instead|actually|wrong|correct|badal|बदल|மாற்ற", t):
        return result(Intent.CORRECTION)
    if choice:
        return result(Intent.LANGUAGE_CHANGE)
    if "?" in t and not re.search(r"order|parcel|courier|slot|package|cash|cod|payment|समय|நேரம்", t):
        return result(Intent.OFF_TOPIC)
    return result(Intent.UNKNOWN)
