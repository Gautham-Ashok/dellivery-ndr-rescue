import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api, pretty, useData, useRefresh, type Policy } from './api'
import { Empty, Header, Loading, ErrorBox } from './Layout'

function Editor({ initial }: { initial: Policy }) {
  const [form, set] = useState(initial)
  const refresh = useRefresh()
  const save = useMutation({
    mutationFn: () => api<Policy>('policy', form, 'PATCH'),
    onSuccess: () => refresh(),
  })
  function choices(key: 'actions' | 'languages', values: string[]) {
    return (
      <fieldset>
        <legend>{key === 'actions' ? 'Allowed actions' : 'Supported languages'}</legend>
        {values.map((v) => (
          <label key={v}>
            <input
              type="checkbox"
              checked={form[key].includes(v)}
              onChange={(e) =>
                set({
                  ...form,
                  [key]: e.target.checked ? [...form[key], v] : form[key].filter((x) => x !== v),
                })
              }
            />
            {pretty(v)}
          </label>
        ))}
      </fieldset>
    )
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
      onChange={() => save.reset()}
    >
      <div className="tools">
        <label>
          Greeting tone
          <select value={form.tone} onChange={(e) => set({ ...form, tone: e.target.value })}>
            {['neutral', 'warm', 'formal'].map((t) => (
              <option key={t} value={t}>
                {pretty(t)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Reminder delay (minutes)
          <input
            type="number"
            min={1}
            max={1440}
            required
            value={form.reminder || ''}
            onChange={(e) => set({ ...form, reminder: Number(e.target.value) })}
          />
        </label>
      </div>
      {choices('languages', ['en', 'hi', 'hinglish', 'ta'])}
      {choices('actions', ['reattempt', 'address_update', 'prepaid', 'rto'])}
      <p>
        Greeting and reminder changes apply to new chats. Actions are checked again at confirmation.
        STOP, privacy and business validation always apply.
      </p>
      <button className="ob primaryOp" disabled={!form.languages.length || save.isPending}>
        Save changes
      </button>
      {!form.languages.length && <p>Select a language.</p>}
      {save.isSuccess && <p role="status">Settings saved</p>}
      <ErrorBox error={save.error} />
    </form>
  )
}
function PolicyPanel({ brand }: { brand: string }) {
  const q = useData<Policy>('policy?brand=' + encodeURIComponent(brand), undefined, false)
  return q.data ? <Editor initial={q.data} /> : q.error ? <ErrorBox error={q.error} /> : <Loading />
}
export default function Settings() {
  const q = useData<string[]>('brands')
  const [brand, set] = useState('')
  const name = brand || q.data?.[0]
  return (
    <>
      <Header title="Brand settings" updated={q.dataUpdatedAt} busy={q.isFetching} error={q.error} />
      <section className="panel preferences">
        {q.isLoading ? (
          <Loading />
        ) : name ? (
          <>
            <label>
              Brand
              <select value={name} onChange={(e) => set(e.target.value)}>
                {q.data?.map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </label>
            <PolicyPanel key={name} brand={name} />
          </>
        ) : (
          <Empty>Start a customer demo to configure a brand.</Empty>
        )}
      </section>
    </>
  )
}
