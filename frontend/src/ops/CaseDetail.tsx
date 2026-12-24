import { useLayoutEffect, useState, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  Clock3,
  Headset,
  History,
  MessageCircle,
  SendHorizontal,
  TriangleAlert,
  X,
} from 'lucide-react'
import { api, display, pretty, stamp, useData, useRefresh, type Detail } from './api'
import { Badge } from './Dashboard'
import { ErrorBox, Loading } from './Layout'

function Timeline({ events }: { events: Detail['timeline'] }) {
  return (
    <ol className="otimeline">
      {events.map((e, i) => {
        const Icon = /succeeded|success|resolved/.test(e.label)
          ? CheckCircle2
          : /failed|uncertain|review|rejected/.test(e.label)
            ? TriangleAlert
            : Clock3
        return (
          <li
            key={i}
            className={Icon === TriangleAlert ? 'danger' : Icon === CheckCircle2 ? 'positive' : ''}
          >
            <Icon size={18} />
            <div>
              <strong>{pretty(e.label)}</strong>
              <small>{stamp(e.at)} IST</small>
              {e.detail && pretty(e.label).toLowerCase() !== e.detail.toLowerCase() && (
                <p>{['delivery_failed', 'resolved'].includes(e.label) ? pretty(e.detail) : e.detail}</p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
function Transcript({ history }: { history: Detail['history'] }) {
  const scroll = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  useLayoutEffect(() => {
    const el = scroll.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [history.length])
  return (
    <div
      className="ohistory"
      ref={scroll}
      role="log"
      onScroll={(e) => {
        const el = e.currentTarget
        pinned.current = el.scrollHeight - el.clientHeight - el.scrollTop < 70
      }}
    >
      {history.map((e, i) => (
        <div key={i} className={'line ' + e.label}>
          <strong>{pretty(e.label)}</strong>
          <div>{display(e.detail)}</div>
          <small>{stamp(e.at)} IST</small>
        </div>
      ))}
    </div>
  )
}
export default function CaseDetail({
  id,
  inbox,
  close,
}: {
  id: string
  inbox: boolean
  close: () => void
}) {
  const path = 'cases/' + encodeURIComponent(id)
  const q = useData<Detail>(path, undefined, 3500)
  const item = q.data
  const cache = useQueryClient()
  const refresh = useRefresh()
  const [text, setText] = useState('')
  const [client, setClient] = useState(() => crypto.randomUUID())
  const [events, setEvents] = useState(!inbox)
  const mutation = useMutation({
    mutationFn: (action: string) =>
      api<Detail>(path + '/' + action, {
        version: item?.version,
        ...(action === 'messages' ? { text, client_id: client } : {}),
      }),
    onMutate: () => cache.cancelQueries({ queryKey: ['ops', path] }),
    onSuccess: async (data) => {
      await cache.cancelQueries({ queryKey: ['ops', path] })
      cache.setQueryData(['ops', path, undefined], data)
      setText('')
      setClient(crypto.randomUUID())
    },
    onSettled: () => refresh(),
  })
  const modal = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    if (!inbox) modal.current?.showModal()
  }, [inbox])
  const active = item?.owner === 'human' && item.state === 'awaiting_reply'
  const busy = mutation.isPending || !!q.error
  const body = (
    <>
      <div className="caseHead">
        <h2>{item?.reference || 'Case details'}</h2>
        {item && <Badge item={item} />}
        <button aria-label="Close case" onClick={close}>
          <X size={19} />
        </button>
      </div>
      <ErrorBox error={q.error ?? mutation.error} />
      {q.isLoading && <Loading />}
      {item && (
        <>
          <div className="facts">
            <strong>{item.brand}</strong>
            <span>{pretty(item.reason)}</span>
            <span>{pretty(item.payment)}</span>
            <span>{pretty(item.language)}</span>
            <span>Owner · {pretty(item.owner)}</span>
            <span>Outcome · {pretty(item.outcome)}</span>
            {item.operation && <span>Write · {pretty(item.operation)}</span>}
          </div>
          <div className="actions">
            {inbox ? (
              <button className="ob" onClick={() => setEvents(!events)}>
                {events ? <MessageCircle size={16} /> : <History size={16} />}
                {events ? 'Messages' : 'Timeline'}
              </button>
            ) : (
              item.version && (
                <Link className="ob" to={'/ops/conversations?id=' + id}>
                  Open conversation
                </Link>
              )
            )}
            {item.blocked ? (
              <small>Read only · Closed, suppressed or superseded</small>
            ) : (
              <button
                className="ob primaryOp"
                disabled={busy}
                onClick={() => mutation.mutate(active ? 'release' : 'takeover')}
              >
                <Headset size={16} />
                {active ? 'Return to automation' : 'Take over'}
              </button>
            )}
          </div>
          {events ? <Timeline events={item.timeline} /> : <Transcript history={item.history} />}
          {inbox && active && !item.blocked && !events && (
            <div className="manual">
              <div>
                {item.suggestions.map((s) => (
                  <button
                    key={s}
                    onClick={() => {
                      setText(s)
                      setClient(crypto.randomUUID())
                    }}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (text.trim() && !busy) mutation.mutate('messages')
                }}
              >
                <textarea
                  aria-label="Human reply"
                  placeholder="Use a suggested reply or simple delivery terms"
                  maxLength={300}
                  value={text}
                  disabled={busy}
                  onChange={(e) => {
                    setText(e.target.value)
                    setClient(crypto.randomUUID())
                  }}
                />
                <button className="ob primaryOp" aria-label="Send reply" disabled={busy || !text.trim()}>
                  <SendHorizontal size={18} />
                </button>
              </form>
            </div>
          )}
        </>
      )}
    </>
  )
  return inbox ? (
    <section className="panel ticket">{body}</section>
  ) : (
    <dialog ref={modal} className="ticket" onCancel={close}>
      {body}
    </dialog>
  )
}
