export const languages = { en: 'English', hinglish: 'Hinglish', hi: 'हिन्दी', ta: 'தமிழ்' }
export type Lang = keyof typeof languages
export const scenarios = [
  'CUSTOMER_NOT_REACHABLE',
  'ADDRESS_ISSUE',
  'FUTURE_DELIVERY_REQUESTED',
  'CUSTOMER_REFUSED',
  'COD_NOT_READY',
] as const
export type Scenario = (typeof scenarios)[number]
export type Session = { demo: string | null; state: 'empty' | 'active' | 'uncertain' }
export type Bubble = {
  sequence: number
  sender: 'customer' | 'assistant' | 'human' | 'system'
  at: string
  language: Lang
  text: string | null
  choice: string | null
  client_id: string | null
}
export type Chat = {
  demo: string
  version: number
  language: Lang
  status: string
  human: boolean
  handling: boolean
  languages: string[]
  ended: boolean
  choices: string[]
  proposal: string | null
  payment_available: boolean
  messages: Bubble[]
  shipment: {
    reference: string
    brand: string
    reason: Scenario
    payment: string
    updated: string
    date: string | null
    slot: string | null
    address_hint: string | null
  }
}
export type Turn = { client_id: string; text?: string; choice?: string; version: number; demo: string }
