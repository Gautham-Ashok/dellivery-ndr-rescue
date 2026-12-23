# Offline Phase 6A transcripts

These eight runs used fictional input, temporary SQLite storage, a fixed clock and HTTPX MockTransport. No sandbox writes were made. Regenerate from the repository root with `backend\.venv\Scripts\python.exe -m scripts.demo_conversations`.

```text
MOCK CUSTOMER_NOT_REACHABLE en
Bot: Demo · We missed you. When can we try delivery again?
Test: Tomorrow
Bot: Morning, afternoon or evening?
Test: Evening
Bot: Deliver on 2026-01-02 (evening)? Please confirm.
Test: Yes
Bot: Delivery scheduled for 2026-01-02 (evening).
State: resolved reattempt
MOCK FUTURE_DELIVERY_REQUESTED hinglish
Bot: Demo · Aapne baad mein delivery maangi thi. Kaunsa din aur time theek hai?
Test: Kal subah
Bot: 2026-01-02 (subah) delivery karein? Confirm kijiye.
Test: Haan, lekin shaam
Bot: 2026-01-02 (shaam) delivery karein? Confirm kijiye.
Test: Haan
Bot: 2026-01-02 (shaam) delivery schedule ho gayi.
State: resolved reattempt
MOCK COD_NOT_READY hi
Bot: Demo · नकद तैयार नहीं था। ऑनलाइन भुगतान करेंगे या डिलीवरी का समय बदलें?
Test: ऑनलाइन भुगतान करना है
Bot: नकद की जगह ऑनलाइन भुगतान का लिंक मंगवाएँ?
Test: हाँ
Bot: ऑनलाइन भुगतान का अनुरोध दर्ज हुआ। भुगतान लिंक देखें।
State: resolved prepaid
MOCK CUSTOMER_NOT_REACHABLE ta
Bot: Demo · உங்களைத் தொடர்புகொள்ள முடியவில்லை. மீண்டும் எப்போது டெலிவரி செய்யலாம்?
Test: நாளை காலை
Bot: 2026-01-02 (காலை) டெலிவரி செய்யலாமா? உறுதி செய்யுங்கள்.
Test: சரி
Bot: 2026-01-02 (காலை) டெலிவரி திட்டமிடப்பட்டது.
State: resolved reattempt
MOCK ADDRESS_ISSUE en
Bot: Demo · We couldn't locate the address. Please share house or flat, street, landmark, city and PIN.
Test: Flat 4 Demo Lane, near Test Gate, city: Example, 000000
Bot: We don't serve that PIN. Is there another delivery PIN?
Test: 000001
Bot: Use your new address and landmark, PIN **01? Please confirm.
Test: Yes
Bot: Your delivery address was updated.
State: resolved address_update
MOCK CUSTOMER_REFUSED en
Bot: Demo · Delivery was declined. Would you like another attempt or a return?
Test: I never ordered this
Bot: Could someone at home have ordered it? Say return to send it back, or choose delivery.
Test: Return it
Bot: Return this order to the sender? Please confirm.
Test: Yes
Bot: Return confirmed. Thank you.
State: resolved rto
MOCK CUSTOMER_NOT_REACHABLE en
Bot: Demo · We missed you. When can we try delivery again?
Test: STOP
State: resolved opt_out
MOCK CUSTOMER_NOT_REACHABLE en
Bot: Demo · We missed you. When can we try delivery again?
Bot: Still need delivery help? Please reply when convenient.
State: handed_off no_reply
```
