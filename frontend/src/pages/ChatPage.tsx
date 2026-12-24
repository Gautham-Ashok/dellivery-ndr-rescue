import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowLeft,
  CalendarDays,
  Check,
  ChevronDown,
  Globe2,
  Headphones,
  Info,
  MapPin,
  RotateCcw,
  SendHorizontal,
  Wallet,
  X,
} from 'lucide-react'
import { useMutation } from '@tanstack/react-query'
import { languages, type Lang, type Chat, type Turn } from '../types/customer'
import { customer } from '../services/customer'
import { useChat } from '../hooks/useChat'
import { choiceLabel, label, errorLabel } from '../utils/language'
import { Mark } from '../components/common/Brand'
import History from '../components/chat/History'
import Details from '../components/chat/Details'

const icons: Record<string, typeof Check> = {
  schedule: CalendarDays,
  address: MapPin,
  pay: Wallet,
  return: RotateCcw,
  support: Headphones,
  confirm: Check,
}

export default function ChatPage() {
  const { query, mutation } = useChat()
  const l = query.data?.language ?? 'en'
  if (!query.data || query.error?.message === 'expired') {
    return (
      <div className="centerState">
        <Mark />
        <p role="status">{query.error ? errorLabel(l, query.error) : label(l, 'loading')}</p>
        {query.error && (
          <>
            <Link className="pill" to="/">
              {label(l, 'restart')}
            </Link>
            {query.error.message !== 'expired' && (
              <button className="pill" onClick={() => query.refetch()}>
                {label(l, 'retry')}
              </button>
            )}
          </>
        )}
      </div>
    )
  }
  return (
    <Conversation key={query.data.demo} chat={query.data} mutation={mutation} pollError={query.error} />
  )
}
type Props = { chat: Chat; mutation: ReturnType<typeof useChat>['mutation']; pollError: Error | null }
function Conversation({ chat, mutation, pollError }: Props) {
  const [draft, setDraft] = useState('')
  const [echo, setEcho] = useState<Record<string, string>>({})
  const [compact, setCompact] = useState(() => window.matchMedia('(max-width:900px)').matches)
  const [toggled, setToggled] = useState(false)
  useEffect(() => {
    const media = window.matchMedia('(max-width:900px)')
    const resize = () => {
      setCompact(media.matches)
      setToggled(false)
    }
    media.addEventListener('change', resize)
    return () => media.removeEventListener('change', resize)
  }, [])
  const show = compact ? toggled : !toggled
  const busy = useRef(false)
  const { language: l, version, demo, status } = chat
  const pending = mutation.isPending
  const turn = mutation.variables?.path === 'messages' ? mutation.variables.body : undefined
  const failed = mutation.isError && turn && !chat.messages.some((m) => m.client_id === turn.client_id)
  const payment = useMutation({
    mutationFn: () => customer<{ url: string }>('payment', { demo, version }),
  })
  const error = pollError ?? mutation.error ?? payment.error
  function send(choice?: string, retry?: Turn) {
    if (busy.current || pending || chat.ended || (!choice && !retry && !draft.trim())) return
    const body = retry ?? {
      client_id: crypto.randomUUID(),
      demo,
      version,
      ...(choice ? { choice } : { text: draft.trim() }),
    }
    busy.current = true
    mutation.mutate(
      { path: 'messages', body },
      {
        onSuccess: () => {
          if (body.text) {
            setEcho((old) => ({ ...old, [body.client_id]: body.text! }))
            setDraft('')
          }
        },
        onSettled: () => {
          busy.current = false
        },
      },
    )
  }
  return (
    <main className="workspace" lang={l}>
      <section className="chat">
        <header className="chatHead">
          <Link to="/" aria-label={label(l, 'restart')} className="icon">
            <ArrowLeft size={21} />
          </Link>
          <Mark size={44} />
          <div className="who">
            <strong>RescueDesk</strong>
            <small>{label(l, 'subtitle')}</small>
          </div>
          <label className="language">
            <Globe2 size={17} />
            <span>{languages[l]}</span>
            <ChevronDown size={14} />
            <select
              aria-label="Chat language"
              value={l}
              disabled={pending || status === 'processing'}
              onChange={(e) =>
                mutation.mutate({
                  path: 'language',
                  body: { demo, version, language: e.target.value as Lang },
                })
              }
            >
              {Object.entries(languages)
                .filter(([key]) => chat.languages.includes(key) || key === l)
                .map(([key, value]) => (
                  <option key={key} value={key}>
                    {value}
                  </option>
                ))}
            </select>
          </label>
          <button
            className="icon"
            aria-label={label(l, 'details')}
            aria-expanded={show}
            aria-controls="details"
            onClick={() => setToggled(!toggled)}
          >
            {compact && show ? <X size={20} /> : <Info size={20} />}
          </button>
        </header>
        <div className="ownership">
          <span>{label(l, chat.handling ? 'agent' : chat.human ? 'human' : 'bot')}</span>
          <span>Sandbox demo</span>
        </div>
        <History chat={chat} pending={pending ? turn : undefined} echo={echo} />
        <div className="dock">
          {error && (
            <div role="alert" className="error">
              {errorLabel(l, error)}
              {failed && turn.version === version && turn.text === draft.trim() && (
                <button className="underline ml-2" onClick={() => send(undefined, turn)}>
                  {label(l, 'retry')}
                </button>
              )}
            </div>
          )}
          {!chat.ended && (
            <>
              <div className="choices">
                {chat.choices.map((key) => {
                  const Icon = icons[key]
                  return (
                    <button
                      className={'pill ' + (key === 'confirm' ? 'solid' : '')}
                      disabled={pending || !!pollError}
                      key={key}
                      onClick={() =>
                        send(
                          key,
                          failed && turn.choice === key && turn.version === version ? turn : undefined,
                        )
                      }
                    >
                      {Icon && <Icon size={16} />}
                      {choiceLabel(l, key)}
                    </button>
                  )
                })}
              </div>
              {['processing', 'review', 'failed', 'human'].includes(status) && (
                <p className="state" role="status">
                  {label(l, chat.handling && status === 'human' ? 'agent' : status)}
                </p>
              )}
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault()
                  send(
                    undefined,
                    failed && turn.text === draft.trim() && turn.version === version ? turn : undefined,
                  )
                }}
              >
                <textarea
                  rows={1}
                  maxLength={1000}
                  value={draft}
                  readOnly={pending}
                  placeholder={label(l, 'placeholder')}
                  aria-label={label(l, 'placeholder')}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault()
                      e.currentTarget.form?.requestSubmit()
                    }
                  }}
                />
                <button disabled={pending || !draft.trim()} aria-label={label(l, 'send')}>
                  <SendHorizontal size={21} />
                </button>
              </form>
            </>
          )}
          {chat.ended && (
            <div className="end">
              <span role="status">{label(l, status)}</span>
              {chat.payment_available &&
                (payment.data ? (
                  <a className="pill" rel="noopener noreferrer" target="_blank" href={payment.data.url}>
                    {label(l, 'payment')}
                  </a>
                ) : (
                  <button className="pill" disabled={payment.isPending} onClick={() => payment.mutate()}>
                    {label(l, 'payment')}
                  </button>
                ))}
              <Link className="pill" to="/">
                {label(l, 'restart')} <RotateCcw size={15} />
              </Link>
            </div>
          )}
        </div>
      </section>
      <aside id="details" className={toggled ? 'toggled' : ''}>
        <Details chat={chat} />
      </aside>
    </main>
  )
}
