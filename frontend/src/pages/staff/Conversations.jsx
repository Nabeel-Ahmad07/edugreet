import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { Badge, Card, Empty, ErrorBox, Field, PageHeader, Spinner, inputCls } from '../../components/ui'
import { CHANNEL, DateInput, FilterBar, Transcript, dur, fmtDay, fmtTime, fmtWhen, label, plural } from '../../components/staffUi'

const STATUS_TONE = { ai: 'brand', escalated: 'amber', staff: 'blue', closed: 'slate' }
const STATUS_LABEL = { ai: 'Handled by AI', escalated: 'Escalated', staff: 'With staff', closed: 'Closed' }

export default function Conversations() {
  const EMPTY = { q: '', search_in: 'customer', channel: '', status: '', date_from: '', date_to: '' }
  const [filters, setFilters] = useState(EMPTY)
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState(null)
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(() => {
    const p = new URLSearchParams(Object.entries(filters).filter(([, v]) => v))
    api(`/api/staff/conversations?${p}`).then(setData).catch(setError)
  }, [filters])
  useEffect(() => {
    const t = setTimeout(load, 250)
    return () => clearTimeout(t)
  }, [load])

  useEffect(() => {
    if (!selected) return setDetail(null)
    setDetail(null)
    api(`/api/staff/conversations/${selected}`).then(setDetail).catch(setError)
  }, [selected])

  const set = (k) => (e) => setFilters({ ...filters, [k]: e?.target ? e.target.value : e })
  const filtered = Object.entries(filters).some(([k, v]) => v && !(k === 'search_in' && v === 'customer'))

  return (
    <>
      <PageHeader
        title="Conversations"
        subtitle="Every voice call and WhatsApp conversation in one place. Opening a transcript is recorded in the audit log."
        actions={data && <Badge tone="slate">Showing: {data.scope}</Badge>}
      />
      <FilterBar>
        <Field label="Search">
          <input className={`${inputCls} w-64`} placeholder="Name, number or words said" value={filters.q} onChange={set('q')} />
        </Field>
        <Field label="Search in">
          <select className={`${inputCls} w-44`} value={filters.search_in} onChange={set('search_in')}>
            <option value="customer">Customer messages</option>
            <option value="all">All messages</option>
          </select>
        </Field>
        <Field label="Channel">
          <select className={`${inputCls} w-36`} value={filters.channel} onChange={set('channel')}>
            <option value="">All channels</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="voice">Voice calls</option>
          </select>
        </Field>
        <Field label="Status">
          <select className={`${inputCls} w-36`} value={filters.status} onChange={set('status')}>
            <option value="">Any status</option>
            {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="From"><DateInput className={`${inputCls} w-36`} value={filters.date_from} onChange={set('date_from')} /></Field>
        <Field label="To"><DateInput className={`${inputCls} w-36`} value={filters.date_to} onChange={set('date_to')} /></Field>
        {filtered && (
          <button type="button" className="pb-2 text-sm text-brand-600 hover:underline" onClick={() => setFilters(EMPTY)}>Clear</button>
        )}
      </FilterBar>
      <ErrorBox error={error} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <Card className="min-w-0 p-0">
          {!data ? <div className="p-5"><Spinner label="Loading..." /></div> : !data.items.length ? <div className="p-5"><Empty>No conversations match.</Empty></div> : (
            <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto">
              {data.items.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => setSelected(c.id)}
                    className={`flex w-full gap-3 px-4 py-3 text-left hover:bg-slate-50 ${selected === c.id ? 'bg-brand-50/60' : ''}`}>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`truncate font-medium text-slate-900 ${c.named ? '' : 'font-mono text-sm'}`}>{c.name}</span>
                        {c.named && <span className="shrink-0 font-mono text-[11px] text-slate-500">{c.contact}</span>}
                      </div>
                      <div className="truncate text-sm text-slate-600">{c.topic}</div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5">
                        <Badge tone={CHANNEL[c.channel].tone}>{CHANNEL[c.channel].label}{c.duration_sec ? ` · ${dur(c.duration_sec)}` : ''}</Badge>
                        <Badge tone={STATUS_TONE[c.status]}>{STATUS_LABEL[c.status]}</Badge>
                        <Badge>{c.department}</Badge>
                      </div>
                    </div>
                    <div className="shrink-0 text-right text-xs text-slate-500">
                      <div title="Latest message">{fmtDay(c.last_at || c.started_at)}</div>
                      <div>{fmtTime(c.last_at || c.started_at)}</div>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {data && <div className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">{plural(data.items.length, 'conversation')}, newest activity first</div>}
        </Card>

        <Card className="min-w-0">
          {!selected ? (
            <div className="py-16 text-center text-sm text-slate-500">Choose a conversation to read its full transcript.</div>
          ) : !detail ? <Spinner label="Opening transcript..." /> : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <div className="font-serif text-xl text-slate-900">{detail.name}</div>
                  {detail.named && <div className="font-mono text-xs text-slate-500">{detail.contact}</div>}
                  <div className="mt-1 text-sm text-slate-600">{detail.topic}</div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Badge tone={CHANNEL[detail.channel].tone}>{CHANNEL[detail.channel].label}</Badge>
                  <Badge tone={STATUS_TONE[detail.status]}>{STATUS_LABEL[detail.status]}</Badge>
                  <Badge>{detail.department}</Badge>
                </div>
              </div>
              <div className="flex flex-wrap gap-x-5 gap-y-1 py-3 text-xs text-slate-500">
                <span>Started {fmtWhen(detail.started_at)}</span>
                {detail.duration_sec != null && <span>Call length {dur(detail.duration_sec)}</span>}
                <span>{detail.transcript.length} messages</span>
                {detail.record_id && <Link to={`/staff/records/${detail.record_id}`} className="text-brand-600 hover:underline">Open record</Link>}
                {detail.escalations.map((e) => (
                  <Link key={e.id} to="/staff/escalations" className="text-amber-700 hover:underline">Escalation #{e.id} ({label(e.status)})</Link>
                ))}
              </div>
              <div className="max-h-[56vh] overflow-y-auto pr-1">
                <Transcript messages={detail.transcript} />
              </div>
            </>
          )}
        </Card>
      </div>
    </>
  )
}
