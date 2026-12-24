import { Fragment, useLayoutEffect, useRef } from 'react'
import { CalendarDays, CheckCircle2, ClipboardCheck, Clock3 } from 'lucide-react'
import type { Chat, Turn } from '../../types/customer'
import { label, choiceLabel, dateLabel } from '../../utils/language'

export function SummaryCard({ chat }: { chat: Chat }) {
  const { shipment: s, language: l, proposal, status } = chat
  const complete = chat.ended && ['reattempt', 'prepaid', 'rto', 'address_update'].includes(status)
  if (!complete && !proposal) return null
  const key = proposal
    ? ({ reattempt: 'schedule', prepaid: 'pay', rto: 'return', address_update: 'address' }[proposal] ??
      'confirming')
    : status
  const Icon = complete ? CheckCircle2 : ClipboardCheck
  return (
    <div className={'summary ' + (complete ? 'complete' : '')}>
      <Icon size={21} />
      <div>
        <strong>{label(l, key)}</strong>
        {s.address_hint && (
          <div className="mt-2">
            <small>{label(l, 'addressHint')}</small>
            {s.address_hint}
          </div>
        )}
        {s.date && (
          <div className="flex gap-2 flex-wrap items-center mt-1">
            <CalendarDays size={15} />
            {dateLabel(l, s.date)}{' '}
            {s.slot && (
              <>
                <Clock3 size={15} />
                {label(l, s.slot)}
              </>
            )}
          </div>
        )}
        {!complete && <small>{label(l, 'confirming')}</small>}
      </div>
    </div>
  )
}

export default function History({
  chat,
  pending,
  echo,
}: {
  chat: Chat
  pending?: Turn
  echo: Record<string, string>
}) {
  const scroll = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const l = chat.language
  const last = chat.messages.at(-1)?.sequence
  useLayoutEffect(() => {
    const el = scroll.current
    if (el && (stick.current || pending)) {
      const animate = el.scrollTop && !window.matchMedia('(prefers-reduced-motion: reduce)').matches
      el.scrollTo({ top: el.scrollHeight, behavior: animate ? 'smooth' : 'instant' })
    }
  }, [last, pending, chat.demo, l])
  const day = (iso: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
  return (
    <div
      className="history"
      ref={scroll}
      role="log"
      aria-live="polite"
      onScroll={(e) => {
        const el = e.currentTarget
        stick.current = el.scrollHeight - el.clientHeight - el.scrollTop < 85
      }}
    >
      {chat.messages.map((m, i) => {
        const own = m.sender === 'customer'
        const previous = chat.messages[i - 1]
        const stamp = day(m.at)
        const lang = m.language
        const text = m.choice
          ? choiceLabel(lang, m.choice)
          : !own
            ? m.text
            : (echo[m.client_id ?? ''] ??
              (m.text === 'STOP'
                ? 'STOP'
                : label(lang, ['YES', 'NO'].includes(m.text ?? '') ? m.text! : 'private')))
        return (
          <Fragment key={m.sequence}>
            {(!previous || day(previous.at) !== stamp) && (
              <div className="day">
                {day(new Date().toISOString()) === stamp ? label(l, 'today') : dateLabel(l, m.at)}
              </div>
            )}
            <div
              className={`bubble ${own ? 'own' : ''} ${previous?.sender === m.sender ? 'grouped' : ''}`}
              lang={lang}
            >
              {m.sender === 'human' && <strong className="block text-teal">{label(l, 'agent')}</strong>}
              {text}
              <time dateTime={m.at}>{dateLabel(l, m.at, true)}</time>
            </div>
          </Fragment>
        )
      })}
      {pending && !chat.messages.some((m) => m.client_id === pending.client_id) && (
        <>
          <div className="bubble own">
            {pending.choice ? choiceLabel(l, pending.choice) : pending.text}
            <time>{label(l, 'sending')}</time>
          </div>
          {!chat.human && !/^stop\b/i.test(pending.text ?? '') && (
            <div className="bubble typing" aria-label={label(l, 'loading')}>
              <i />
              <i />
              <i />
            </div>
          )}
        </>
      )}
      {!pending && <SummaryCard chat={chat} />}
    </div>
  )
}
