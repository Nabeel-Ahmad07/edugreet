import { useCallback, useEffect, useState } from 'react'
import { api, apiDownload } from '../../api'
import { Badge, Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { Notice, Tabs } from '../../components/staffUi'

const ABOUT = {
  admissions: 'Leads and applicants by stage, with eligibility outcomes.',
  exam_prep: 'Questions asked, practice, mock exams (latest attempt per chapter, flagged and voided) and study plans per student and course. Withdrawn students are left out.',
  payments: 'Billed, collected and outstanding fees, payment states and reconciliation with Neem.',
}

export default function Reports() {
  const [tab, setTab] = useState('reports')
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const loadMeta = useCallback(() => api('/api/staff/reports').then(setMeta).catch(setError), [])
  useEffect(() => { loadMeta() }, [loadMeta])

  const download = async (path, name) => {
    setError(null)
    try {
      await apiDownload(path, name)
    } catch (e) {
      setError(e)
    }
  }

  return (
    <>
      <PageHeader title="Reports" subtitle="Generate reports on demand, export them as PDF or CSV, and schedule them for the roles that need them." />
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: 'reports', label: 'Generate' },
        { value: 'inbox', label: 'My reports inbox', count: meta?.unread || undefined },
        { value: 'schedules', label: 'Scheduled reports' },
      ]} />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />
      {!meta ? <Spinner label="Loading..." /> : tab === 'reports' ? (
        <Generate meta={meta} download={download} setError={setError} />
      ) : tab === 'inbox' ? (
        <Inbox meta={meta} download={download} onRead={loadMeta} setError={setError} />
      ) : (
        <Schedules meta={meta} setError={setError} setMsg={setMsg} />
      )}
    </>
  )
}

function ReportView({ data }) {
  return (
    <>
      <ul className="mb-4 space-y-1 text-sm text-slate-700">{data.summary.map((s, i) => <li key={i}>• {s}</li>)}</ul>
      <div className="max-h-[50vh] overflow-auto rounded-lg border border-slate-200">
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-slate-100 text-xs uppercase text-slate-500">
            <tr>{data.columns.map((c) => <th key={c} className="whitespace-nowrap px-3 py-2">{c}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="whitespace-nowrap px-3 py-1.5">{typeof v === 'number' ? v.toLocaleString() : v}</td>)}</tr>)}
          </tbody>
        </table>
        {!data.rows.length && <div className="p-4 text-sm text-slate-500">No rows.</div>}
      </div>
    </>
  )
}

function Generate({ meta, download, setError }) {
  const [open, setOpen] = useState(null)
  const [data, setData] = useState(null)
  const show = (t) => {
    setOpen(t)
    setData(null)
    api(`/api/staff/reports/${t}`).then(setData).catch((e) => { setError(e); setOpen(null) })
  }
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-3">
        {meta.reports.map((r) => (
          <Card key={r.type} className={open === r.type ? 'ring-2 ring-brand-400' : ''}>
            <div className="font-semibold text-slate-900">{r.title}</div>
            <p className="mt-1 min-h-10 text-sm text-slate-500">{ABOUT[r.type]}</p>
            {r.entitled ? (
              <div className="mt-3 flex flex-wrap gap-2">
                <Button onClick={() => show(r.type)}>View</Button>
                {meta.can_export && (
                  <>
                    <Button variant="secondary" onClick={() => download(`/api/staff/reports/${r.type}?format=pdf`, `${r.type}.pdf`)}>PDF</Button>
                    <Button variant="secondary" onClick={() => download(`/api/staff/reports/${r.type}?format=csv`, `${r.type}.csv`)}>CSV</Button>
                  </>
                )}
              </div>
            ) : <p className="mt-3 text-xs text-slate-500">Your role is not entitled to this report.</p>}
          </Card>
        ))}
      </div>
      {open && (
        <Card>
          {!data ? <Spinner label="Generating..." /> : (
            <>
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <div className="font-serif text-xl text-slate-900">{data.title}</div>
                <div className="text-xs text-slate-500">Generated {fmtDate(data.generated_at)}</div>
              </div>
              <ReportView data={data} />
            </>
          )}
        </Card>
      )}
    </div>
  )
}

function Inbox({ meta, download, onRead, setError }) {
  const [rows, setRows] = useState(null)
  const [open, setOpen] = useState(null)
  const [data, setData] = useState(null)
  useEffect(() => { api('/api/staff/reports/inbox').then(setRows).catch(setError) }, [setError])
  const view = (d) => {
    setOpen(d.id)
    setData(null)
    api(`/api/staff/reports/inbox/${d.id}`).then((x) => {
      setData(x)
      setRows((rs) => rs.map((r) => (r.id === d.id ? { ...r, read: true } : r)))
      onRead()
    }).catch(setError)
  }
  if (!rows) return <Spinner label="Loading..." />
  if (!rows.length) return <Empty>No reports have been delivered to you yet.</Empty>
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
      <Card className="p-0">
        <ul className="divide-y divide-slate-100">
          {rows.map((d) => (
            <li key={d.id}>
              <button type="button" onClick={() => view(d)} className={`w-full px-4 py-3 text-left hover:bg-slate-50 ${open === d.id ? 'bg-brand-50/60' : ''}`}>
                <div className="flex items-center gap-2">
                  {!d.read && <span className="h-2 w-2 rounded-full bg-brand-500" />}
                  <span className={`text-sm ${d.read ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>{d.title}</span>
                </div>
                <div className="mt-0.5 text-xs text-slate-500">{fmtDate(d.created_at)}</div>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        {!open ? <div className="py-12 text-center text-sm text-slate-500">Choose a delivered report to read it.</div> : !data ? <Spinner label="Opening..." /> : (
          <>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="font-serif text-xl text-slate-900">{data.title}</div>
              {meta.can_export && (
                <div className="flex gap-2">
                  <Button variant="secondary" onClick={() => download(`/api/staff/reports/inbox/${open}?format=pdf`, 'report.pdf')}>PDF</Button>
                  <Button variant="secondary" onClick={() => download(`/api/staff/reports/inbox/${open}?format=csv`, 'report.csv')}>CSV</Button>
                </div>
              )}
            </div>
            <ReportView data={data} />
          </>
        )}
      </Card>
    </div>
  )
}

function Schedules({ meta, setError, setMsg }) {
  const [rows, setRows] = useState(null)
  const [form, setForm] = useState({ report_type: 'exam_prep', frequency: 'weekly', roles: ['admin'] })
  const load = useCallback(() => api('/api/staff/reports/schedules').then(setRows).catch(setError), [setError])
  useEffect(() => { load() }, [load])

  const call = async (fn, done) => {
    setError(null)
    try {
      const r = await fn()
      setMsg(typeof done === 'function' ? done(r) : done)
      load()
    } catch (e) {
      setError(e)
    }
  }
  const toggleRole = (r) => setForm({ ...form, roles: form.roles.includes(r) ? form.roles.filter((x) => x !== r) : [...form.roles, r] })
  const titles = Object.fromEntries(meta.reports.map((r) => [r.type, r.title]))

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <Card className="p-0">
        {!rows ? <div className="p-5"><Spinner label="Loading..." /></div> : !rows.length ? <div className="p-5"><Empty>No scheduled reports.</Empty></div> : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">Report</th><th>Frequency</th><th>Delivered to</th><th>Next run</th><th className="pr-4" /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((s) => (
                <tr key={s.id} className={s.active ? '' : 'opacity-60'}>
                  <td className="px-4 py-2.5">{s.title}<div className="text-xs text-slate-500">last sent {s.last_run_at ? fmtDate(s.last_run_at) : 'never'}</div></td>
                  <td className="capitalize">{s.frequency}</td>
                  <td>{s.roles.map((r) => <Badge key={r}>{r}</Badge>)}</td>
                  <td className="text-xs text-slate-500">{s.active ? fmtDate(s.next_run_at) : 'paused'}</td>
                  <td className="space-x-2 whitespace-nowrap pr-4 text-right">
                    {meta.can_schedule && <button type="button" className="text-xs text-brand-600 hover:underline" onClick={() => call(() => api(`/api/staff/reports/schedules/${s.id}/run`, { method: 'POST' }), (r) => `Report delivered to ${r.recipients} entitled ${r.recipients === 1 ? "person" : "people"}.`)}>Run now</button>}
                    {meta.can_schedule && <button type="button" className="text-xs text-slate-500 hover:underline" onClick={() => call(() => api(`/api/staff/reports/schedules/${s.id}/toggle`, { method: 'POST' }), s.active ? 'Schedule paused.' : 'Schedule resumed.')}>{s.active ? 'Pause' : 'Resume'}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {meta.can_schedule ? (
        <Card>
          <div className="mb-3 font-semibold text-slate-900">Schedule a report</div>
          <div className="space-y-3">
            <Field label="Report">
              <select className={inputCls} value={form.report_type} onChange={(e) => setForm({ ...form, report_type: e.target.value })}>
                {Object.entries(titles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </Field>
            <Field label="How often">
              <select className={inputCls} value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value })}>
                <option value="daily">Every day</option><option value="weekly">Every week</option><option value="monthly">Every month</option>
              </select>
            </Field>
            <div>
              <span className="mb-1 block text-sm font-medium text-slate-700">Deliver to</span>
              {[['admin', 'System Administrators'], ['staff', 'Staff']].map(([r, l]) => (
                <label key={r} className="mr-4 inline-flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={form.roles.includes(r)} onChange={() => toggleRole(r)} />{l}
                </label>
              ))}
              <p className="mt-1 text-xs text-slate-500">Only role holders entitled to the report receive it (for example, only Accounts staff get the payments report).</p>
            </div>
            <Button disabled={!form.roles.length} onClick={() => call(() => api('/api/staff/reports/schedules', { method: 'POST', body: form }), 'Report scheduled.')}>Create schedule</Button>
          </div>
        </Card>
      ) : <Card><p className="text-sm text-slate-500">Scheduled reports are set up by the System Administrator.</p></Card>}
    </div>
  )
}
