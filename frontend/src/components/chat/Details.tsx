import { Package, ShieldCheck, Clock3 } from 'lucide-react'
import type { Chat } from '../../types/customer'
import { label, dateLabel } from '../../utils/language'

export default function Details({ chat }: { chat: Chat }) {
  const { language: l, shipment: s, status } = chat
  const rows = [
    ['tracking', s.reference],
    ['brand', s.brand],
    ['method', label(l, s.payment)],
    ['reason', label(l, s.reason)],
  ]
  return (
    <div className="details">
      <h2>
        <Package size={21} />
        {label(l, 'details')}
      </h2>
      <div
        className={
          'status ' +
          (['opt_out', 'close_politely'].includes(status) ? 'neutral' : chat.ended ? 'ended' : '')
        }
      >
        <span />
        {label(l, status)}
      </div>
      <dl>
        {rows.map(([name, value]) => (
          <div key={name}>
            <dt>{label(l, name)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
        {status === 'reattempt' && s.date && (
          <div>
            <dt>{label(l, 'reattempt')}</dt>
            <dd>
              {dateLabel(l, s.date)} · {label(l, s.slot!)}
            </dd>
          </div>
        )}
      </dl>
      <p className="notice">
        <Clock3 size={15} />
        {label(l, 'updated')} {dateLabel(l, s.updated, true)} IST
      </p>
      <div className="privacy">
        <ShieldCheck size={19} />
        {label(l, 'privacy')}
      </div>
    </div>
  )
}
