import type { Chat, Session } from '../types/customer'

export async function customer<T>(path: string, payload?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch('/api/customer/' + path, {
    signal,
    cache: 'no-store',
    credentials: 'same-origin',
    method: payload ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', 'X-RescueDesk': '1' },
    body: payload ? JSON.stringify(payload) : undefined,
  })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.detail ?? 'unavailable')
  }
  return response.json()
}
export const session = () => customer<Session>('session')
export const messages = (signal?: AbortSignal) => customer<Chat>('messages', undefined, signal)
