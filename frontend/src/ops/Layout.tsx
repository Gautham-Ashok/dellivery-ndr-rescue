import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ArrowUpRight,
  ChartColumn,
  ChevronRight,
  FlaskConical,
  Headset,
  LayoutDashboard,
  LogOut,
  Menu,
  MessagesSquare,
  Package,
  RefreshCw,
  Settings2,
  ShieldCheck,
  ListChecks,
  X,
} from 'lucide-react'
import Brand from '../components/common/Brand'
import { session } from '../services/customer'
import { api, useData, useRefresh, type Session } from './api'

const nav = [
  ['', 'Overview', LayoutDashboard],
  ['shipments', 'Shipments', Package],
  ['conversations', 'Conversations', MessagesSquare],
  ['review', 'Review queue', ListChecks],
  ['analytics', 'Analytics', ChartColumn],
  ['settings', 'Brand settings', Settings2],
] as const
export function Loading() {
  return <div className="skeleton" role="status" aria-label="Loading" />
}
export function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="blank">
      <Package size={27} />
      {children}
    </div>
  )
}
export function ErrorBox({ error }: { error: Error | null }) {
  const refresh = useRefresh()
  return error ? (
    <div role="alert" className="opsError">
      {error.message}
      <button onClick={() => refresh()}>Refresh</button>
    </div>
  ) : null
}
export function Header({
  title,
  updated,
  busy,
  error,
  children,
}: {
  title: string
  updated: number
  busy: boolean
  error: Error | null
  children?: React.ReactNode
}) {
  const refresh = useRefresh()
  return (
    <>
      <div className="opheading">
        <div>
          <h1>{title}</h1>
          <div className="fresh">
            <i className={error ? 'bad' : updated ? 'good' : ''} />
            {error
              ? 'Disconnected'
              : updated
                ? 'Updated ' +
                  new Date(updated).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' }) +
                  ' IST'
                : 'Connecting…'}
          </div>
        </div>
        <div className="tools">
          {children}
          <button className="ob" disabled={busy} onClick={() => refresh()} aria-label="Refresh">
            <RefreshCw className={busy ? 'animate-spin' : ''} size={16} />
            Refresh
          </button>
        </div>
      </div>
      <ErrorBox error={error} />
    </>
  )
}
export default function Layout() {
  const cache = useQueryClient()
  const auth = useData<Session>('session', undefined, 30000)
  const [menu, setMenu] = useState(false)
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: async (mode: string) => {
      // Direct visits to /ops may have no browser identity yet. This creates no shipment.
      if (mode === 'demo') await session()
      return mode === 'logout'
        ? api('session', undefined, 'DELETE')
        : api('session', mode === 'operator' ? { mode, password } : { mode })
    },
    onSettled: async () => {
      setPassword('')
      cache.removeQueries({ queryKey: ['ops'], type: 'inactive' })
      await auth.refetch()
    },
  })
  if (auth.isLoading)
    return (
      <div className="ops">
        <Loading />
      </div>
    )
  if (!auth.data || auth.error)
    return (
      <div className="ops gate">
        <section className="panel">
          <Brand />
          <h1>Operations console</h1>
          <p>
            Inspect fictional shipments created in this browser. Start a customer demo first, then open
            this workspace in a second tab.
          </p>
          <button
            className="ob primaryOp"
            disabled={login.isPending}
            onClick={() => login.mutate('demo')}
          >
            <FlaskConical size={17} />
            Open demo workspace
            <ChevronRight size={16} />
          </button>
          <Link className="ob" to="/">
            Customer demo <ArrowUpRight size={16} />
          </Link>
          <details>
            <summary>Operator sign-in</summary>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                login.mutate('operator')
              }}
            >
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-label="Access key"
                placeholder="Operator access key"
              />
              <button disabled={login.isPending} className="ob">
                Sign in
              </button>
            </form>
          </details>
          {login.error && <p role="alert">{login.error.message}</p>}
        </section>
      </div>
    )
  const demo = auth.data.mode === 'demo'
  return (
    <div className="ops layout">
      <nav className={menu ? 'open' : ''}>
        <Brand />
        <button className="navClose" aria-label="Close navigation" onClick={() => setMenu(false)}>
          <X />
        </button>
        <p>WORKSPACE</p>
        {nav.map(([path, name, Icon]) => (
          <NavLink
            key={path}
            end={!path}
            to={'/ops' + (path ? '/' + path : '')}
            onClick={() => setMenu(false)}
          >
            <Icon size={18} />
            {name}
          </NavLink>
        ))}
        <Link className="customerLink" to="/" target="_blank">
          <ArrowUpRight size={18} />
          Customer demo
        </Link>
        <div className="account">
          <Headset size={21} />
          <div>
            {demo ? 'Demo operator' : 'Operator'}
            <small>{demo ? 'Browser access' : 'Tenant access'}</small>
          </div>
          <button
            aria-label="Sign out"
            onClick={() => {
              login.reset()
              login.mutate('logout')
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </nav>
      {menu && (
        <button className="scrim" aria-label="Dismiss navigation" onClick={() => setMenu(false)} />
      )}
      <div className="opbody">
        <div className="opbar">
          <button className="navOpen" aria-label="Open navigation" onClick={() => setMenu(true)}>
            <Menu size={21} />
          </button>
          <span>Operations console</span>
          <b>
            {demo ? <FlaskConical size={15} /> : <ShieldCheck size={15} />}
            {demo ? 'Sandbox · Browser demos' : 'Tenant workspace'}
          </b>
        </div>
        <main>
          <ErrorBox error={login.error} />
          <Outlet />
        </main>
      </div>
    </div>
  )
}
