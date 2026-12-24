import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Search, RotateCcw } from 'lucide-react'
import { languages, scenarios } from '../types/customer'
import { display, pretty, stamp, useData, type Page } from './api'
import { Badge, Range } from './Dashboard'
import { Header, Empty, Loading } from './Layout'
import CaseDetail from './CaseDetail'

const initial = {
  search: '',
  brand: '',
  reason: '',
  payment: '',
  status: '',
  owner: '',
  language: '',
  sort: 'recent',
  page: 1,
}
export default function Cases({ queue }: { queue: 'conversations' | 'shipments' | 'review' }) {
  const [params, setParams] = useSearchParams()
  const id = params.get('id')
  const inbox = queue === 'conversations',
    review = queue === 'review'
  const [filters, setFilters] = useState(initial)
  const [term, setTerm] = useState('')
  const [range, setRange] = useState({ start: '', end: '' })
  const brands = useData<string[]>('brands')
  const data = useData<Page>(
    'search',
    { ...filters, queue, size: 12, start: range.start || null, end: range.end || null },
    inbox ? 4500 : 20000,
  )
  const rows = data.data
  const options: Record<string, readonly string[]> = {
    reason: scenarios,
    brand: brands.data ?? [],
    payment: ['COD', 'PREPAID'],
    language: Object.keys(languages),
    status: ['open', 'resolved', 'awaiting_confirmation', 'waiting', 'handling'],
    owner: ['human', 'agent'],
    sort: ['recent', 'oldest', 'failure'],
  }
  const close = () => setParams({})
  return (
    <>
      <Header
        title={review ? 'Review queue' : pretty(queue)}
        updated={data.dataUpdatedAt}
        busy={data.isFetching}
        error={data.error}
      >
        <Range
          value={range}
          onChange={(next) => {
            setRange(next)
            setFilters({ ...filters, page: 1 })
          }}
        />
      </Header>
      <section className="filters panel">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setFilters({ ...filters, search: term.trim(), page: 1 })
          }}
        >
          <input
            aria-label="Tracking search"
            placeholder="Tracking ID or last 4"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
          />
          <button aria-label="Search">
            <Search size={16} />
          </button>
        </form>
        {Object.entries(options).map(([key, values]) => (
          <select
            key={key}
            aria-label={pretty(key)}
            value={filters[key as keyof typeof filters]}
            onChange={(e) => setFilters({ ...filters, [key]: e.target.value, page: 1 })}
          >
            {key !== 'sort' && <option value="">{pretty(key)}</option>}
            {values.map((v) => (
              <option key={v} value={v}>
                {key === 'brand' ? v : key === 'sort' && v === 'failure' ? 'Latest failure' : pretty(v)}
              </option>
            ))}
          </select>
        ))}
        <button
          className="ob"
          onClick={() => {
            setRange({ start: '', end: '' })
            setTerm('')
            setFilters(initial)
          }}
        >
          <RotateCcw size={14} />
          Reset
        </button>
      </section>
      <div className={inbox ? 'inbox ' + (id ? 'selected' : '') : ''}>
        <section className="panel caseList">
          {data.isLoading && <Loading />}
          {rows && !rows.total && (
            <Empty>
              {review
                ? 'No reviews match these filters.'
                : 'No cases here. Reset filters or start a customer demo.'}
            </Empty>
          )}
          {rows &&
            !!rows.total &&
            (inbox ? (
              <div className="threads">
                {rows.items.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => setParams({ id: c.id })}
                    className={id === c.id ? 'picked' : ''}
                  >
                    <strong>{c.brand}</strong>
                    <small>{stamp(c.updated)}</small>
                    <span>{c.reference}</span>
                    <Badge item={c} />
                    <p>{display(c.preview)}</p>
                  </button>
                ))}
              </div>
            ) : (
              <div className="tableScroll">
                <table>
                  <thead>
                    <tr>
                      {(review
                        ? [
                            'Tracking',
                            'Brand',
                            'Review reason',
                            'Error',
                            'Waiting',
                            'Operation',
                            'Actions',
                          ]
                        : [
                            'Tracking',
                            'Brand',
                            'Failure reason',
                            'Payment',
                            'Language',
                            'Status',
                            'Owner',
                            'Last activity · IST',
                            'Outcome',
                            '',
                          ]
                      ).map((name) => (
                        <th key={name}>{name}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.items.map((c) => (
                      <tr key={c.id} onClick={() => setParams({ id: c.id })}>
                        <td>
                          <button>{c.reference}</button>
                        </td>
                        <td>{c.brand}</td>
                        {review ? (
                          <>
                            <td>{c.issue}</td>
                            <td>{pretty(c.error)}</td>
                            <td>
                              {c.since
                                ? Math.max(
                                    0,
                                    Math.floor((data.dataUpdatedAt - Date.parse(c.since)) / 60000),
                                  ) + ' min'
                                : '—'}
                            </td>
                            <td>{pretty(c.operation)}</td>
                          </>
                        ) : (
                          <>
                            <td>{pretty(c.reason)}</td>
                            <td>{pretty(c.payment)}</td>
                            <td>{pretty(c.language)}</td>
                            <td>
                              <Badge item={c} />
                            </td>
                            <td>{pretty(c.owner)}</td>
                            <td>{stamp(c.updated)}</td>
                            <td>{pretty(c.outcome)}</td>
                          </>
                        )}
                        <td>
                          {review && (
                            <Link
                              to={'/ops/conversations?id=' + c.id}
                              onClick={(e) => e.stopPropagation()}
                            >
                              Chat ·{' '}
                            </Link>
                          )}
                          <button onClick={() => setParams({ id: c.id })}>
                            {review ? 'Timeline' : 'View'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          {rows && (
            <div className="pager">
              {rows.total} {rows.total === 1 ? 'case' : 'cases'}{' '}
              <button
                aria-label="Previous"
                disabled={filters.page === 1}
                onClick={() => setFilters({ ...filters, page: filters.page - 1 })}
              >
                <ChevronLeft size={17} />
              </button>
              {filters.page}
              <button
                aria-label="Next"
                disabled={filters.page * 12 >= rows.total}
                onClick={() => setFilters({ ...filters, page: filters.page + 1 })}
              >
                <ChevronRight size={17} />
              </button>
            </div>
          )}
        </section>
        {id ? (
          <CaseDetail key={id} id={id} inbox={inbox} close={close} />
        ) : (
          inbox && (
            <section className="panel">
              <Empty>Select a conversation to see its history and support controls.</Empty>
            </section>
          )
        )}
      </div>
    </>
  )
}
