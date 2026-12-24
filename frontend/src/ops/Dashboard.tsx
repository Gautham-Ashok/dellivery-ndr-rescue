import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  Clock3,
  IndianRupee,
  Headset,
  MessageSquareText,
  Package,
  PackageCheck,
  ShieldCheck,
  TriangleAlert,
  Percent,
} from 'lucide-react'
import { pretty, stamp, status, useData, type Case, type Dates, type Summary } from './api'
import { Header, Loading, Empty } from './Layout'

export function Range({ value, onChange }: { value: Dates; onChange: (next: Dates) => void }) {
  return (
    <div className="range">
      <input
        type="date"
        aria-label="Failed from"
        max={value.end}
        value={value.start}
        onChange={(e) => onChange({ ...value, start: e.target.value })}
      />
      <span>–</span>
      <input
        type="date"
        aria-label="Failed through"
        min={value.start}
        value={value.end}
        onChange={(e) => onChange({ ...value, end: e.target.value })}
      />
      {value.start || value.end ? (
        <button onClick={() => onChange({ start: '', end: '' })}>Clear</button>
      ) : (
        <span>All dates</span>
      )}
    </div>
  )
}
export function Badge({ item }: { item: Case }) {
  return (
    <span
      className={'obadge ' + (item.owner === 'human' ? 'warn' : item.state === 'resolved' ? 'done' : '')}
    >
      {status(item)}
    </span>
  )
}
function Bars({ title, counts }: { title: string; counts: Record<string, number> }) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0)
  return (
    <section className="panel">
      <h2>{title}</h2>
      {!total ? (
        <Empty>No records for these dates.</Empty>
      ) : (
        <div className="bars">
          {Object.entries(counts)
            .sort((a, b) => b[1] - a[1])
            .map(([name, count], i) => (
              <div key={name}>
                <span>{pretty(name)}</span>
                <div>
                  <i
                    style={{
                      width: (count / total) * 100 + '%',
                      background: ['#0f766e', '#527cb3', '#d97706', '#8b74bd', '#589990'][i % 5],
                    }}
                  />
                </div>
                <strong>{count}</strong>
                <span>{Math.round((count / total) * 100)}%</span>
              </div>
            ))}
        </div>
      )}
    </section>
  )
}
export default function Dashboard({ analytics = false }: { analytics?: boolean }) {
  const [range, setRange] = useState({ start: '', end: '' })
  const dates = new URLSearchParams(Object.entries(range).filter(([, v]) => v))
  const q = useData<Summary>('overview?' + dates)
  const d = q.data
  const title = analytics ? 'Recovery analytics' : 'Operations overview'
  const metrics = d
    ? ([
        ['Total NDRs', d.total, Package, 'Distinct delivery failures'],
        [
          'Contacted',
          d.contacted,
          MessageSquareText,
          d.replied + ' shipment' + (d.replied === 1 ? '' : 's') + ' replied',
        ],
        ['Resolved', d.resolved, ShieldCheck, 'Terminal conversations'],
        [
          'Rescue rate',
          d.rescue_rate === null ? '—' : d.rescue_rate + '%',
          Percent,
          'Provisional / contacted',
        ],
        ['Provisionally rescued', d.rescued, PackageCheck, 'Verified corrective actions'],
        [
          'Median resolution',
          d.median_minutes === null ? '—' : d.median_minutes + ' min',
          Clock3,
          'From failed attempt',
        ],
        ['Awaiting assistance', d.waiting, Headset, d.human + ' human-owned'],
        [
          'AI cost per rescue',
          d.cost_per_rescue === null ? '—' : '₹' + d.cost_per_rescue.toFixed(4),
          IndianRupee,
          d.ai_inr === null ? 'No case attribution' : 'Estimated · INR',
        ],
      ] as const)
    : []
  return (
    <>
      <Header title={title} updated={q.dataUpdatedAt} busy={q.isFetching} error={q.error}>
        <Range value={range} onChange={setRange} />
      </Header>
      {q.isLoading && <Loading />}
      {d && (
        <>
          <div className="metrics">
            {metrics.map(([name, value, Icon, note]) => (
              <div key={name} className="panel">
                <div>
                  {name}
                  <span>
                    <Icon size={18} />
                  </span>
                </div>
                <strong>{value}</strong>
                <small>{note}</small>
              </div>
            ))}
          </div>
          {!d.total && (
            <div className="panel">
              <Empty>
                Nothing in this cohort. Check the failure dates or start a demo in this browser.
                <Link className="ob" to="/" target="_blank">
                  Customer demo <ArrowRight size={15} />
                </Link>
              </Empty>
            </div>
          )}
          {!analytics && (
            <section className="panel attention">
              <h2>
                <TriangleAlert size={18} />
                Needs attention <b>{d.attention.total}</b>
                <Link to="/ops/review">
                  Review queue <ArrowRight size={15} />
                </Link>
              </h2>
              {d.attention.items.map((c) => (
                <Link key={c.id} to={'/ops/conversations?id=' + c.id}>
                  <strong>{c.reference}</strong>
                  {c.brand}
                  <span>{c.issue}</span>
                  <ArrowRight size={15} />
                </Link>
              ))}
              {!d.attention.total && (
                <p>No overdue outreach, open handoffs or operations needing review.</p>
              )}
            </section>
          )}
          <div className="two">
            <Bars title="Failed deliveries by reason" counts={d.reasons} />
            <Bars title="Recovery outcomes" counts={d.outcomes} />
          </div>
          {analytics ? (
            <>
              <div className="two">
                <Bars title="Conversation languages" counts={d.languages} />
                <Bars title="Verified actions by shipment" counts={d.corrections} />
              </div>
              <section className="panel">
                <h2>Human intervention</h2>
                <p>
                  {d.ever_human} of {d.chats} conversations handed off{' '}
                  {d.chats ? '(' + Math.round((100 * d.ever_human) / d.chats) + '%)' : ''} · {d.human}{' '}
                  currently human-owned · {d.waiting} waiting
                </p>
                <p>
                  Dates use failed attempts in IST. Scheduled deliveries are provisional. Physical
                  delivery is unverified. Only case-linked AI usage is included.
                </p>
                <p>
                  Attributed calls · {d.ai_calls ?? 'Unavailable'} &nbsp; Estimated cost ·{' '}
                  {d.ai_inr === null ? 'Unavailable' : '₹' + d.ai_inr.toFixed(4)}
                </p>
              </section>
            </>
          ) : (
            <section className="panel">
              <h2>
                Recent activity
                <Link to="/ops/shipments">
                  View all <ArrowRight size={15} />
                </Link>
              </h2>
              <div className="tableScroll">
                <table>
                  <thead>
                    <tr>
                      {['Tracking', 'Brand', 'Delivery issue', 'Status', 'Last activity · IST', ''].map(
                        (t) => (
                          <th key={t}>{t}</th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {d.recent.items.map((c) => (
                      <tr key={c.id}>
                        <td>{c.reference}</td>
                        <td>{c.brand}</td>
                        <td>{pretty(c.reason)}</td>
                        <td>
                          <Badge item={c} />
                        </td>
                        <td>{stamp(c.updated)}</td>
                        <td>
                          <Link to={'/ops/shipments?id=' + c.id}>View</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!d.recent.total && <p>No activity yet.</p>}
            </section>
          )}
        </>
      )}
    </>
  )
}
