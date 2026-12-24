"""Only reviewed phrases or a limited delivery vocabulary can enter the shared transcript."""
import re

SUGGESTIONS = {
    "en": ["Hello, how can I help with your delivery?", "Which day and time work for you?",
           "I’ll return you to the assistant to confirm the change."],
    "hi": ["नमस्ते, डिलीवरी में कैसे मदद करूँ?", "कौन सा दिन और समय ठीक रहेगा?",
           "बदलाव की पुष्टि के लिए आपको सहायक से जोड़ रहा हूँ।"],
    "ta": ["வணக்கம், விநியோகத்தில் என்ன உதவி வேண்டும்?", "எந்த நாள், நேரம் வசதியாக இருக்கும்?",
           "மாற்றத்தை உறுதிப்படுத்த உதவியாளரிடம் இணைக்கிறேன்."],
    "hinglish": ["Namaste, delivery mein kaise help karun?", "Kaunsa din aur time theek rahega?",
                 "Change confirm karne ke liye assistant se jod raha hoon."],
}
WORDS = set("""hi hello thanks thank you welcome how can may i we am here to help assist with the your
my delivery order parcel shipment is delayed late please need assistance support human operator today
tomorrow morning afternoon evening time slot change date day what which would work for prefer like want
when are available will check checking this now let me know back assistant return automation confirm
reschedule about tell more issue problem request failed update status a an on at or and yes no ok okay
again wait moment sorry inconvenience understand have do not did receive received any questions there
can you hear see message chat testing test from customer agent team speaking looking into it shortly
choose another schedule address payment prepaid cod option online details requested""".split())


def safe_phrase(text):
    if any(text in group for group in SUGGESTIONS.values()):
        return True
    words = re.findall("[a-z]+", text.lower())
    if "payment" in words and set(words) & {"received", "receive", "confirm", "yes"}:
        return False
    return bool(words and re.fullmatch("[a-zA-Z ,.?!]+", text) and set(words) <= WORDS)
