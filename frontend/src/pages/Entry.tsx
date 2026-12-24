import { useRef, useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight,
  CalendarClock,
  Check,
  CircleHelp,
  FlaskConical,
  Languages,
  LayoutDashboard,
  LoaderCircle,
  MapPinOff,
  PackageX,
  PhoneMissed,
  ShieldCheck,
  Wallet,
  X,
} from 'lucide-react'
import { languages, scenarios, type Chat, type Lang, type Scenario } from '../types/customer'
import { customer, session } from '../services/customer'
import { errorLabel, label } from '../utils/language'
import Brand from '../components/common/Brand'
import DeliveryScene from '../components/DeliveryScene'

const icons = [PhoneMissed, MapPinOff, CalendarClock, PackageX, Wallet]
const descriptions = [
  'Arrange another delivery attempt',
  'Correct the address or add a landmark',
  'Pick a more convenient date and time',
  'Choose to receive or return the order',
  'Switch to online payment or reschedule',
]
export default function Entry() {
  const [reason, setReason] = useState<Scenario>(scenarios[0])
  const [lang, setLang] = useState<Lang>('en')
  const help = useRef<HTMLDialogElement>(null)
  const cache = useQueryClient()
  const navigate = useNavigate()
  const current = useQuery({ queryKey: ['session'], queryFn: session, gcTime: 0 })
  const start = useMutation({
    mutationFn: () =>
      customer<Chat>('demo', {
        request_id: crypto.randomUUID(),
        previous: current.data?.demo,
        reason,
        language: lang,
      }),
    onSuccess: (chat) => {
      cache.setQueryData(['chat'], chat)
      navigate('/chat')
    },
    onError: () => current.refetch(),
  })
  const pending = start.isPending
  const error = current.error ?? start.error
  return (
    <div className="entry">
      <header className="top">
        <div className="wrap flex items-center justify-between">
          <Brand />
          <div className="flex gap-5 items-center">
            <span className="badge">
              <FlaskConical size={15} />
              Sandbox demo
            </span>
            <Link className="help" aria-label="Operations Console" to="/ops">
              <LayoutDashboard size={17} />
              <span>Operations Console</span>
            </Link>
            <button aria-label="How it works" className="help" onClick={() => help.current?.showModal()}>
              <CircleHelp size={18} />
              <span>How it works</span>
            </button>
          </div>
        </div>
      </header>
      <dialog ref={help}>
        <button className="icon float-right" aria-label="Close" onClick={() => help.current?.close()}>
          <X />
        </button>
        <h2>How it works</h2>
        <p>
          Choose a delivery issue and a language. Starting a demo creates one fictional shipment in the
          sandbox.
        </p>
        <p>
          Use the suggested replies or type a message. Check the proposal before you confirm. Type STOP
          to end contact immediately.
        </p>
        <p>Use made-up details only. No real payment is needed.</p>
      </dialog>
      <main className="wrap">
        <div className="intro">
          <div>
            <h1>Delivery recovery</h1>
            <p>Choose a scenario and resolve a missed delivery through chat.</p>
          </div>
          {current.data?.state === 'active' && (
            <Link className="pill" to="/chat">
              {label(lang, 'resume')} <ArrowRight size={16} />
            </Link>
          )}
        </div>
        <div className="setup">
          <fieldset className="scenarios" disabled={pending}>
            <legend>Delivery scenario</legend>
            {scenarios.map((reasonCode, i) => {
              const Icon = icons[i]
              return (
                <label className={'scenario tone' + i} key={reasonCode}>
                  <input
                    className="sr-only"
                    type="radio"
                    name="reason"
                    checked={reason === reasonCode}
                    onChange={() => setReason(reasonCode)}
                  />
                  <span className="tile">
                    <Icon size={22} />
                  </span>
                  <span>
                    <strong>{label('en', reasonCode)}</strong>
                    <small>{descriptions[i]}</small>
                  </span>
                  <span className="radio">
                    {reason === reasonCode && <Check size={14} strokeWidth={3} />}
                  </span>
                </label>
              )
            })}
          </fieldset>
          <section className="launch">
            <DeliveryScene />
            <div className="launch-body">
              <fieldset disabled={pending}>
                <legend>
                  <Languages size={20} /> Chat language
                </legend>
                <div className="langs">
                  {(Object.keys(languages) as Lang[]).map((code) => (
                    <label key={code} lang={code}>
                      <input
                        className="sr-only"
                        type="radio"
                        name="lang"
                        checked={lang === code}
                        onChange={() => setLang(code)}
                      />
                      {languages[code]}
                      {lang === code && <Check size={17} />}
                    </label>
                  ))}
                </div>
              </fieldset>
              {(error || current.data?.state === 'uncertain') && (
                <p className="error" role="alert">
                  {error ? errorLabel(lang, error) : label(lang, 'uncertain')}
                </p>
              )}
              <button
                className="primary"
                disabled={pending || current.isFetching || !current.data}
                onClick={() => start.mutate()}
              >
                {pending || current.isLoading ? (
                  <>
                    <LoaderCircle className="animate-spin" />
                    {label(lang, 'loading')}
                  </>
                ) : (
                  <>
                    {label(lang, current.data?.demo ? 'restart' : 'start')}
                    <ArrowRight size={20} />
                  </>
                )}
              </button>
              {current.isError && (
                <button className="pill" onClick={() => current.refetch()}>
                  {label(lang, 'retry')}
                </button>
              )}
              <div className="notice">
                <ShieldCheck size={16} />
                Fictional shipment · No personal details needed
              </div>
            </div>
          </section>
        </div>
      </main>
    </div>
  )
}
