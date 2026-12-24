import { useQuery, useQueryClient } from '@tanstack/react-query'

export type Session = { mode: 'operator' | 'demo' }
export type Case = {
  id: string
  reference: string
  brand: string
  payment: string
  language: string | null
  reason: string
  owner: string | null
  state: string | null
  outcome: string | null
  updated: string
  preview: string | null
  issue: string | null
  since: string | null
  operation: string | null
  error: string | null
}
export type Page = { total: number; items: Case[] }
type Counts = Record<string, number>
export type Summary = {
  ai_calls: number | null
  ai_inr: number | null
  cost_per_rescue: number | null
  total: number
  contacted: number
  replied: number
  resolved: number
  rescued: number
  human: number
  waiting: number
  ever_human: number
  chats: number
  median_minutes: number | null
  rescue_rate: number | null
  reasons: Counts
  languages: Counts
  outcomes: Counts
  corrections: Counts
  attention: Page
  recent: Page
}
type Event = { label: string; detail: string; at: string }
export type Detail = Case & {
  history: Event[]
  timeline: Event[]
  suggestions: string[]
  version: number | null
  blocked: boolean
}
export type Policy = {
  brand: string
  tone: string
  actions: string[]
  languages: string[]
  reminder: number
}
export type Dates = { start: string; end: string }
const errors: Record<string, string> = {
  expired: 'Session expired. Sign in again.',
  stale: 'This conversation changed. Check the latest activity before trying again.',
  inactive: 'Conversation closed, suppressed or superseded.',
  review: 'The pending operation needs review first.',
  unsafe:
    'Use a suggested reply or simple delivery terms. Personal details, links and commercial promises are blocked.',
  disabled: 'Operator sign-in is not configured.',
  denied: 'Access denied.',
  search: 'Enter at least four tracking characters.',
  invalid: 'Check the selected values and dates.',
  missing: 'This case is no longer available.',
}

export async function api<T>(
  path: string,
  body?: object,
  method = body ? 'POST' : 'GET',
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch('/api/ops/' + path, {
    method,
    credentials: 'same-origin',
    signal,
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-RescueDesk': '1' },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const error = await res.json().catch(() => ({}))
    throw new Error(errors[error.detail] || 'Could not update the workspace. Please retry.')
  }
  return res.json()
}
export function useData<T>(path: string, body?: object, interval: number | false = 30000) {
  return useQuery({
    queryKey: ['ops', path, body],
    queryFn: ({ signal }) => api<T>(path, body, undefined, signal),
    refetchInterval: interval,
    gcTime: 0,
    refetchIntervalInBackground: false,
  })
}
export function useRefresh() {
  const cache = useQueryClient()
  return () => cache.invalidateQueries({ queryKey: ['ops'] })
}
export const stamp = (at: string) =>
  new Date(at).toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  })
export function pretty(raw?: string | null) {
  if (!raw) return '—'
  const known: Record<string, string> = {
    en: 'English',
    hi: 'Hindi',
    ta: 'Tamil',
    hinglish: 'Hinglish',
    COD: 'COD',
    COD_NOT_READY: 'COD not ready',
    ndr_received: 'NDR received',
    ndr_ingested: 'NDR ingested',
    PREPAID: 'Prepaid',
    rto: 'Return confirmed',
    reattempt: 'Reattempt',
    opt_out: 'Opted out',
    address_update: 'Address updated',
    prepaid: 'Prepaid requested',
    agent: 'Assistant',
    human: 'Human',
    close_politely: 'Closed politely',
    handed_off: 'Waiting for support',
  }
  return (
    known[raw] ??
    raw
      .toLowerCase()
      .replaceAll('_', ' ')
      .replace(/^./, (c) => c.toUpperCase())
  )
}
export const status = (c: Case) =>
  c.state === 'resolved'
    ? pretty(c.outcome)
    : c.owner === 'human' && c.state !== 'handed_off'
      ? 'Human handling'
      : pretty(c.state || 'Open')
export function display(text: string | null) {
  if (!text) return 'No messages yet'
  if (text.startsWith('choice:')) return pretty(text.slice(7))
  if (text.startsWith('[')) return 'Private message'
  return text
}
