import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Card, ErrorBox, PageHeader, Spinner } from '../../components/ui'
import { Info, Segmented, fmtDay, plural } from '../../components/staffUi'

// Categorical slots 1-3 of the reference palette, dark steps (validated on the portal surface #1f1914:
// worst adjacent CVD ΔE 12.8, normal-vision ΔE 27.4, all ≥ 3:1 contrast).
const SERIES = [
  { key: 'whatsapp', label: 'WhatsApp', color: '#338ced' },
  { key: 'voice', label: 'Voice calls', color: '#e76624' },
  { key: 'portal', label: 'Portal questions', color: '#00a888' },
]
const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)

export default function Analytics() {
  const [days, setDays] = useState(30)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setData(null)
    api(`/api/staff/analytics?days=${days}`).then(setData).catch(setError)
  }, [days])

  return (
    <>
      <PageHeader
        title="Analytics"
        subtitle="How many people ask, where they drop out of admissions, which channels they use, and how fast they get an answer."
        actions={<Segmented value={days} onChange={setDays} options={[{ value: 7, label: '7 days' }, { value: 30, label: '30 days' }, { value: 90, label: '90 days' }]} />}
      />
      <ErrorBox error={error} />
      {!data ? <Spinner label="Crunching numbers..." /> : (
        <div className="space-y-6">
          <Performance p={data.performance} total={data.total_inquiries} days={data.days} defs={data.definitions || {}} />
          <Card>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <div className="font-semibold text-slate-900">Inquiry volume over time</div>
                <div className="text-xs text-slate-500">{plural(data.total_inquiries, 'inquiry', 'inquiries')} in the last {data.days} days, by channel<Info text={data.definitions?.total_inquiries} /></div>
              </div>
            </div>
            <VolumeChart volume={data.volume} />
          </Card>
          <div className="grid gap-6 xl:grid-cols-2">
            <Card><Funnel funnel={data.funnel} lost={data.lost} scope={data.funnel_scope} iqsf={data.iqsf_students} def={data.definitions?.funnel} /></Card>
            <Card><Channels channels={data.channels} def={data.definitions?.portal} /></Card>
          </div>
        </div>
      )}
    </>
  )
}

function Tile({ label, value, hint, info }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}<Info text={info} /></div>
      <div className="mt-1 text-2xl font-semibold text-slate-900">{value ?? '—'}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  )
}

function Performance({ p, total, days, defs }) {
  return (
    <div>
      <div className="mb-2 text-sm font-semibold text-slate-900">Response performance</div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="AI first response" value={p.ai_first_response_sec != null ? `${p.ai_first_response_sec}s` : null} hint="average time to the AI's reply" info={defs.ai_first_response_sec} />
        <Tile label="Staff response" value={p.staff_response_min != null ? `${p.staff_response_min} min` : null} hint="from escalation to first staff reply" info={defs.staff_response_min} />
        <Tile label="Resolved by AI" value={pct(p.ai_resolution_rate)} info={defs.ai_resolution_rate}
          hint={p.conversations ? `${p.resolved_by_ai} of ${plural(p.conversations, 'conversation')}` : 'no WhatsApp or voice conversations'} />
        <Tile label="Escalation rate" value={pct(p.escalation_rate)} info={defs.escalation_rate}
          hint={p.conversations ? `${p.escalated_conversations} of ${plural(p.conversations, 'conversation')} (${plural(p.escalations, 'escalation')})` : 'no WhatsApp or voice conversations'} />
        <Tile label="Average answer confidence" value={pct(p.avg_confidence)} hint={`over ${plural(p.answers, 'AI answer')}`} info={defs.avg_confidence} />
        <Tile label="Answered without staff" value={pct(p.answered_rate)} info={defs.answered_rate}
          hint={p.answered_threshold != null ? `confidence at or above ${Math.round(p.answered_threshold * 100)}%` : null} />
        <Tile label="Inquiries" value={total} hint={`last ${days} days`} info={defs.total_inquiries} />
        <Tile label="Open escalations" value={p.open_escalations} hint="not yet resolved, right now" info={defs.open_escalations} />
        <Tile label="Time to resolve" value={p.avg_resolution_hours != null ? `${p.avg_resolution_hours} h` : null} hint="average per escalation" info={defs.avg_resolution_hours} />
      </div>
    </div>
  )
}

function VolumeChart({ volume }) {
  const [hover, setHover] = useState(null)
  const [asTable, setAsTable] = useState(false)
  const max = Math.max(1, ...volume.map((d) => d.total))
  const step = max <= 4 ? 1 : Math.ceil(max / 4)
  const ticks = []
  for (let t = 0; t <= max; t += step) ticks.push(t)
  const top = ticks[ticks.length - 1] < max ? ticks[ticks.length - 1] + step : ticks[ticks.length - 1]
  if (top !== ticks[ticks.length - 1]) ticks.push(top)
  const h = (v) => `${(v / top) * 100}%`
  const every = volume.length > 45 ? 14 : volume.length > 20 ? 7 : 1

  return (
    <div className="mt-4">
      <div className="mb-3 flex flex-wrap items-center gap-4 text-xs text-slate-600">
        {SERIES.map((s) => (
          <span key={s.key} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.label}</span>
        ))}
        <button type="button" onClick={() => setAsTable(!asTable)} className="ml-auto text-brand-600 hover:underline">{asTable ? 'Show chart' : 'Show as table'}</button>
      </div>
      {asTable ? (
        <div className="max-h-72 overflow-y-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500"><tr><th className="py-1">Date</th>{SERIES.map((s) => <th key={s.key} className="text-right">{s.label}</th>)}<th className="text-right">Total</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {volume.filter((d) => d.total).map((d) => (
                <tr key={d.date}><td className="py-1">{fmtDay(d.date)}</td>{SERIES.map((s) => <td key={s.key} className="text-right">{d[s.key]}</td>)}<td className="text-right font-medium">{d.total}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative mt-5 flex gap-2">
          <div className="relative h-52 w-6 shrink-0 text-right text-[10px] text-slate-500">
            {ticks.map((t) => <span key={t} className="absolute right-0 -translate-y-1/2" style={{ bottom: h(t) }}>{t}</span>)}
          </div>
          <div className="relative h-52 flex-1">
            {ticks.map((t) => <div key={t} className="absolute inset-x-0 border-t border-slate-200/70" style={{ bottom: h(t) }} />)}
            <div className="absolute inset-0 flex items-end gap-[2px]">
              {volume.map((d, i) => (
                <div key={d.date} className="relative flex h-full flex-1 cursor-default flex-col justify-end"
                  onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                  {hover === i && <div className="absolute inset-0 rounded-sm bg-slate-400/10" />}
                  <div className="relative flex flex-col-reverse gap-[2px]" style={{ height: h(d.total) }}>
                    {SERIES.filter((s) => d[s.key]).map((s, k, arr) => (
                      <div key={s.key} className={k === arr.length - 1 ? 'rounded-t-[4px]' : ''}
                        style={{ background: s.color, flexGrow: d[s.key], minHeight: 2 }} />
                    ))}
                  </div>
                  {hover === i && (
                    <div className={`pointer-events-none absolute bottom-full z-10 mb-2 w-40 rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-xl ${i > volume.length / 2 ? 'right-0' : 'left-0'}`}>
                      <div className="mb-1 font-medium text-slate-900">{fmtDay(d.date)}</div>
                      {SERIES.map((s) => (
                        <div key={s.key} className="flex items-center justify-between gap-2 text-slate-600">
                          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>
                          <span className="text-slate-900">{d[s.key]}</span>
                        </div>
                      ))}
                      <div className="mt-1 flex justify-between border-t border-slate-100 pt-1 font-medium text-slate-900"><span>Total</span><span>{d.total}</span></div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
      {!asTable && (
        <div className="ml-8 mt-1 flex gap-[2px] text-[10px] text-slate-500">
          {volume.map((d, i) => (
            <div key={d.date} className="flex-1 overflow-visible whitespace-nowrap">{i % every === 0 ? new Date(d.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : ''}</div>
          ))}
        </div>
      )}
    </div>
  )
}

function Funnel({ funnel, lost, scope, iqsf, def }) {
  const [hover, setHover] = useState(null)
  const top = funnel[0]?.count || 1
  return (
    <>
      <div className="font-semibold text-slate-900">Admission funnel<Info text={def} /></div>
      <div className="text-xs text-slate-500">{scope || 'Leads created in EduGreet'} only: people reaching each stage, and the drop-off from the stage before</div>
      <ol className="mt-4 space-y-2.5">
        {funnel.map((f, i) => (
          <li key={f.stage} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} className="relative">
            <div className="mb-1 flex items-baseline justify-between text-sm">
              <span className="text-slate-800">{f.stage}</span>
              <span className="text-slate-900">{f.count}
                {i > 0 && <span className={`ml-2 text-xs ${f.drop_off > 0.3 ? 'text-rose-700' : 'text-slate-500'}`}>{f.drop_off == null || f.drop_off === 0 ? '–' : `−${Math.round(f.drop_off * 100)}%`}</span>}
              </span>
            </div>
            <div className="h-3 rounded-r-[4px] bg-slate-100">
              <div className="h-full rounded-r-[4px] bg-brand-500 transition-all" style={{ width: `${(f.count / top) * 100}%`, opacity: hover == null || hover === i ? 1 : 0.55 }} />
            </div>
            {hover === i && (
              <div className="pointer-events-none absolute right-0 top-full z-10 mt-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600 shadow-xl">
                {f.of_total == null ? 'No leads yet' : `${f.count} of ${plural(funnel[0].count, 'lead')} (${Math.round(f.of_total * 100)}%)`}{i > 0 && funnel[i - 1].count ? ` · ${funnel[i - 1].count - f.count} dropped after ${funnel[i - 1].stage.toLowerCase()}` : ''}
              </div>
            )}
          </li>
        ))}
      </ol>
      <p className="mt-4 text-xs text-slate-500">
        Exits: {plural(lost.lost || 0, 'lost lead')}, {lost.not_eligible || 0} not eligible, {plural(lost.dropped || 0, 'dropped applicant')}.
        {iqsf != null && <> Also {plural(iqsf, 'student')} enrolled through IQSF directly (synced, not counted above).</>}
      </p>
    </>
  )
}

function Channels({ channels, def }) {
  const rows = [
    { key: 'whatsapp', label: 'WhatsApp', color: SERIES[0].color },
    { key: 'voice', label: 'Voice calls', color: SERIES[1].color },
    { key: 'portal', label: 'Student portal', color: SERIES[2].color },
  ]
  return (
    <>
      <div className="font-semibold text-slate-900">Channel usage</div>
      <div className="text-xs text-slate-500">Conversations, people and messages on each channel</div>
      <table className="mt-4 w-full text-left text-sm">
        <thead className="text-xs uppercase text-slate-500">
          <tr><th className="py-1.5">Channel</th><th className="text-right">Conversations</th><th className="text-right">People</th><th className="text-right">Messages</th><th className="text-right">Escalated</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => {
            const c = channels[r.key]
            return (
              <tr key={r.key}>
                <td className="py-2"><span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: r.color }} />{r.label}</span>
                  {r.key === 'voice' && <span className="block pl-[18px] text-xs text-slate-500">{c.minutes} min of calls</span>}
                  {r.key === 'portal' && <span className="block pl-[18px] text-xs text-slate-500">Exam Assistant chats and questions<Info text={def} /></span>}
                </td>
                <td className="text-right">{c.conversations}</td>
                <td className="text-right">{c.contacts}</td>
                <td className="text-right">{c.messages}</td>
                <td className="text-right">{c.escalated}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </>
  )
}
