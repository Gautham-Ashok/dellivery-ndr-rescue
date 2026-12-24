import type { Lang } from '../types/customer'
const labels: Record<string, string[]> = {
  addressHint: [
    'Street · Landmark · City · PIN',
    'Gali · Landmark · Shehar · PIN',
    'सड़क · निशानी · शहर · पिन',
    'தெரு · அடையாளம் · நகரம் · அஞ்சல் குறியீடு',
  ],
  CUSTOMER_NOT_REACHABLE: [
    'Customer unreachable',
    'Contact nahi hua',
    'संपर्क नहीं हुआ',
    'தொடர்பு கிடைக்கவில்லை',
  ],
  ADDRESS_ISSUE: ['Incorrect address', 'Galat address', 'गलत पता', 'தவறான முகவரி'],
  FUTURE_DELIVERY_REQUESTED: [
    'Future delivery requested',
    'Baad mein delivery',
    'बाद में डिलीवरी',
    'பிறகு விநியோகம்',
  ],
  CUSTOMER_REFUSED: ['Customer refused', 'Delivery mana ki', 'डिलीवरी से इनकार', 'பெற மறுப்பு'],
  COD_NOT_READY: ['Cash on delivery unavailable', 'Cash ready nahi tha', 'नकद उपलब्ध नहीं', 'பணம் இல்லை'],
  schedule: ['Schedule delivery', 'Delivery tay karein', 'डिलीवरी तय करें', 'நேரம் தேர்வு'],
  address: ['Change address', 'Pata badlein', 'पता बदलें', 'முகவரி மாற்றம்'],
  pay: ['Pay online', 'Online pay karein', 'ऑनलाइन भुगतान', 'ஆன்லைன் கட்டணம்'],
  return: ['Return order', 'Wapas bhejein', 'वापस भेजें', 'திருப்பி அனுப்பவும்'],
  support: ['Talk to support', 'Support se baat karein', 'सहायता लें', 'உதவி பெறவும்'],
  confirm: ['Confirm', 'Confirm karein', 'पुष्टि करें', 'உறுதி செய்யவும்'],
  change: ['Change details', 'Details badlein', 'विवरण बदलें', 'விவரங்களை மாற்றவும்'],
  morning: ['Morning', 'Subah', 'सुबह', 'காலை'],
  afternoon: ['Afternoon', 'Dopahar', 'दोपहर', 'மதியம்'],
  evening: ['Evening', 'Shaam', 'शाम', 'மாலை'],
  today: ['Today', 'Aaj', 'आज', 'இன்று'],
  active: ['Awaiting your reply', 'Jawab ka intezar', 'आपके उत्तर की प्रतीक्षा', 'பதிலுக்குக் காத்திருக்கிறது'],
  confirming: [
    'Confirm details',
    'Details confirm karein',
    'विवरण की पुष्टि करें',
    'விவரங்களை உறுதி செய்யவும்',
  ],
  processing: [
    'Checking your request',
    'Request check ho rahi hai',
    'अनुरोध की जाँच जारी है',
    'கோரிக்கை சரிபார்க்கப்படுகிறது',
  ],
  review: ['Awaiting verification', 'Verification baaki hai', 'सत्यापन बाकी है', 'சரிபார்ப்பு நிலுவையில்'],
  failed: [
    'Update failed · support requested',
    'Update nahi hua · support ko bheja',
    'बदलाव नहीं हुआ · सहायता माँगी',
    'மாற்றம் தோல்வி · உதவி கோரப்பட்டது',
  ],
  human: ['Support requested', 'Support ko bheja', 'सहायता अनुरोध भेजा', 'உதவி கோரப்பட்டது'],
  opt_out: ['Messages stopped', 'Messages band hain', 'संदेश बंद हैं', 'செய்திகள் நிறுத்தப்பட்டன'],
  reattempt: ['Delivery scheduled', 'Delivery tay hai', 'डिलीवरी तय हुई', 'விநியோகம் திட்டமிடப்பட்டது'],
  address_update: ['Address updated', 'Pata badal gaya', 'पता बदला गया', 'முகவரி மாற்றப்பட்டது'],
  rto: [
    'Return confirmed',
    'Return confirm ho gaya',
    'वापसी की पुष्टि हुई',
    'திருப்பி அனுப்புவது உறுதியானது',
  ],
  prepaid: ['Payment requested', 'Payment request bheji', 'भुगतान का अनुरोध भेजा', 'கட்டணம் கோரப்பட்டது'],
  close_politely: ['Chat closed', 'Chat band hai', 'बातचीत बंद है', 'உரையாடல் முடிந்தது'],
  payment: ['Payment link', 'Payment link', 'भुगतान लिंक', 'கட்டண இணைப்பு'],
  bot: ['Automated assistant', 'Digital sahayak', 'डिजिटल सहायक', 'தானியங்கி உதவி'],
  agent: ['Human support', 'Support team', 'सहायता टीम', 'உதவிக் குழு'],
  subtitle: ['Delivery assistance', 'Delivery sahayata', 'डिलीवरी सहायता', 'விநியோக உதவி'],
  placeholder: ['Type a message…', 'Message likhein…', 'संदेश लिखें…', 'செய்தி எழுதவும்…'],
  send: ['Send', 'Bhejein', 'भेजें', 'அனுப்பு'],
  sending: ['Sending…', 'Bhej rahe hain…', 'भेज रहे हैं…', 'அனுப்பப்படுகிறது…'],
  details: ['Shipment details', 'Delivery details', 'शिपमेंट विवरण', 'பார்சல் விவரங்கள்'],
  tracking: ['Tracking ID', 'Tracking ID', 'ट्रैकिंग आईडी', 'கண்காணிப்பு எண்'],
  brand: ['Brand', 'Brand', 'ब्रांड', 'நிறுவனம்'],
  method: ['Payment mode', 'Payment ka tareeka', 'भुगतान का तरीका', 'கட்டண முறை'],
  COD: ['Cash on delivery', 'Delivery par cash', 'डिलीवरी पर नकद', 'பெறும்போது பணம்'],
  PREPAID: ['Prepaid', 'Prepaid', 'प्रीपेड', 'முன்பணம்'],
  PREPAID_PENDING: ['Payment pending', 'Payment baaki', 'भुगतान बाकी', 'கட்டணம் நிலுவையில்'],
  reason: ['Delivery issue', 'Delivery ki dikkat', 'डिलीवरी की समस्या', 'விநியோகச் சிக்கல்'],
  updated: ['Updated', 'Update hua', 'अपडेट', 'புதுப்பிப்பு'],
  restart: ['New demo', 'Naya demo', 'नया डेमो', 'புதிய டெமோ'],
  resume: ['Resume chat', 'Chat jaari rakhein', 'चैट जारी रखें', 'தொடரவும்'],
  start: ['Start conversation', 'Chat shuru karein', 'बातचीत शुरू करें', 'உரையாடலைத் தொடங்கவும்'],
  loading: ['Please wait…', 'Rukiye…', 'कृपया प्रतीक्षा करें…', 'காத்திருக்கவும்…'],
  retry: ['Retry', 'Phir koshish karein', 'फिर कोशिश करें', 'மீண்டும் முயலவும்'],
  expired: ['Your session expired.', 'Session khatam hua.', 'सत्र समाप्त हुआ।', 'அமர்வு முடிந்தது.'],
  invalid: ['Check your message.', 'Message check karein.', 'संदेश जाँचें।', 'செய்தியைச் சரிபார்க்கவும்.'],
  unavailable: [
    'Unable to connect. Try again.',
    'Connection nahi hua. Phir try karein.',
    'कनेक्शन नहीं हुआ। फिर कोशिश करें।',
    'இணைக்க முடியவில்லை. மீண்டும் முயலவும்.',
  ],
  stale: [
    'Chat changed. Check the latest details.',
    'Chat update hui. Details dekhein.',
    'चैट बदली है। विवरण देखें।',
    'உரையாடல் மாறியது. விவரங்களைப் பார்க்கவும்.',
  ],
  limit: [
    'Demo limit reached. Try later.',
    'Limit aa gayi. Baad mein try karein.',
    'सीमा पूरी हुई। बाद में कोशिश करें।',
    'வரம்பு முடிந்தது. பிறகு முயலவும்.',
  ],
  uncertain: [
    'Creation unverified. Check again in two minutes before starting another demo.',
    'Demo confirm nahi hua. Do minute baad check karein.',
    'डेमो की पुष्टि नहीं हुई। दो मिनट बाद जाँचें।',
    'டெமோ உறுதியாகவில்லை. இரண்டு நிமிடங்களில் பார்க்கவும்.',
  ],
  private: ['Private message', 'Private message', 'निजी संदेश', 'தனிப்பட்ட செய்தி'],
  privacy: [
    'Demo only. Use fictional details.',
    'Demo hai. Asli details na dein.',
    'डेमो में असली जानकारी न दें।',
    'மாதிரி விவரங்களை மட்டும் பயன்படுத்தவும்.',
  ],
  YES: ['Yes', 'Haan', 'हाँ', 'ஆம்'],
  NO: ['No', 'Nahi', 'नहीं', 'இல்லை'],
}
export function label(lang: Lang, key: string) {
  const index = { en: 0, hinglish: 1, hi: 2, ta: 3 }[lang]
  return labels[key]?.[index] ?? labels.unavailable[index]
}
export function dateLabel(lang: Lang, value: string, time = false) {
  const locale = { en: 'en-IN', hi: 'hi-IN', ta: 'ta-IN', hinglish: 'en-IN' }[lang]
  return new Intl.DateTimeFormat(locale, {
    timeZone: 'Asia/Kolkata',
    ...(time
      ? { hour: 'numeric', minute: '2-digit' }
      : { weekday: 'short', day: 'numeric', month: 'short' }),
  }).format(new Date(value))
}
export const choiceLabel = (lang: Lang, key: string) =>
  /^\d{4}-/.test(key) ? dateLabel(lang, key) : label(lang, key)
export const errorLabel = (lang: Lang, error: unknown) =>
  label(lang, error instanceof Error ? error.message : 'unavailable')
