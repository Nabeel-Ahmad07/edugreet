import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, apiDownload } from '../../api'
import { useAuth } from '../../auth'
import { Badge, Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, inputCls } from '../../components/ui'
import { Drawer, FilterBar, Notice, Tabs, fmtDay, label } from '../../components/staffUi'

export const STAGE_TONE = {
  new: 'blue', contacted: 'blue', qualified: 'brand', lost: 'slate', applied: 'brand', documents_pending: 'amber',
  eligible: 'green', not_eligible: 'red', dropped: 'slate', enrolled: 'green', completed: 'green', withdrawn: 'slate',
}
const EMPTY_LEAD = { name: '', phone: '', email: '', course_interest: '', source: 'walk_in', notes: '' }

export default function Records() {
  const nav = useNavigate()
  const { can } = useAuth()
  const [kind, setKind] = useState(() => new URLSearchParams(window.location.search).get('kind') || '')
  const [stage, setStage] = useState('')
  const [q, setQ] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  const [newOpen, setNewOpen] = useState(false)
  const [lead, setLead] = useState(EMPTY_LEAD)

  const params = useCallback(() => new URLSearchParams(Object.entries({ kind, stage, q }).filter(([, v]) => v)), [kind, stage, q])
  const load = useCallback(() => {
    api(`/api/staff/records?${params()}`).then(setData).catch(setError)
  }, [params])
  useEffect(() => {
    const t = setTimeout(load, 250)
    return () => clearTimeout(t)
  }, [load])

  const exportAs = async (fmt) => {
    setError(null)
    try {
      await apiDownload(`/api/staff/records/export?format=${fmt}&${params()}`, `records.${fmt}`)
    } catch (e) {
      setError(e)
    }
  }

  const followUp = async () => {
    setMsg(null)
    try {
      const r = await api('/api/staff/records/followups/run', { method: 'POST' })
      setMsg(!r.enabled ? 'Automatic follow-ups are switched off in Settings.'
        : r.followups || r.lost ? `Sent ${r.followups} follow-up(s) and marked ${r.lost} lead(s) as lost.`
        : 'No follow-ups are due. Leads get one after the waiting time set in Settings (this check also runs every minute).')
      load()
    } catch (e) {
      setError(e)
    }
  }
  const sync = async () => {
    setBusy(true)
    setMsg(null)
    try {
      const r = await api('/api/staff/sync', { method: 'POST' })
      setMsg(r.status === 'success' ? `Synced ${r.records} student records from IQSF.` : r.detail)
      load()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const createLead = async (e) => {
    e.preventDefault()
    setError(null)
    try {
      const r = await api('/api/staff/records', { method: 'POST', body: { ...lead, course_interest: lead.course_interest || null } })
      setNewOpen(false)
      setLead(EMPTY_LEAD)
      nav(`/staff/records/${r.id}`)
    } catch (err) {
      setError(err)
    }
  }

  const stages = kind && data ? data.stages[kind] : data ? Object.values(data.stages).flat() : []
  return (
    <>
      <PageHeader
        title="Leads, Applicants & Students"
        subtitle="Every person from first inquiry to enrolled student, with their lifecycle stage. Opening or changing a record is recorded in the audit log."
        actions={
          <div className="flex flex-wrap gap-2">
            {data?.can_create && <Button onClick={() => setNewOpen(true)}>New lead</Button>}
            {data?.can_update && can('records:update') && <Button variant="secondary" onClick={sync} disabled={busy}>{busy ? 'Syncing...' : 'Sync students from IQSF'}</Button>}
            {data?.can_update && can('records:update') && <Button variant="secondary" onClick={followUp}>Run lead follow-ups now</Button>}
            {data?.can_export && (
              <>
                <Button variant="secondary" onClick={() => exportAs('csv')}>Export CSV</Button>
                <Button variant="secondary" onClick={() => exportAs('pdf')}>Export PDF</Button>
              </>
            )}
          </div>
        }
      />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />
      {data && (
        <Tabs
          value={kind}
          onChange={(v) => { setKind(v); setStage('') }}
          tabs={[
            { value: '', label: 'All', count: data.counts.lead + data.counts.applicant + data.counts.student },
            { value: 'lead', label: 'Leads', count: data.counts.lead },
            { value: 'applicant', label: 'Applicants', count: data.counts.applicant },
            { value: 'student', label: 'Students', count: data.counts.student },
          ]}
        />
      )}
      <FilterBar>
        <Field label="Search"><input className={`${inputCls} w-64`} placeholder="Name, phone, email, ID or course" value={q} onChange={(e) => setQ(e.target.value)} /></Field>
        <Field label="Stage">
          <select className={`${inputCls} w-48`} value={stage} onChange={(e) => setStage(e.target.value)}>
            <option value="">Any stage</option>
            {stages.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </Field>
        {data && <span className="pb-2 text-xs text-slate-500">Showing {data.scope.toLowerCase() === 'all departments' ? 'all departments' : `${data.scope} department records`}</span>}
      </FilterBar>

      <Card className="overflow-x-auto p-0">
        {!data ? <div className="p-5"><Spinner label="Loading..." /></div> : !data.items.length ? <div className="p-5"><Empty>No records match.</Empty></div> : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr><th className="px-4 py-2.5">Name</th><th>Type</th><th>Stage</th><th>Course</th><th>Contact</th><th>Source</th><th>Eligibility</th><th className="pr-4">Updated</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((r) => (
                <tr key={r.id} onClick={() => nav(`/staff/records/${r.id}`)} className="cursor-pointer hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-medium text-slate-900">{r.name}{r.student_id && <div className="font-mono text-[11px] font-normal text-slate-500">{r.student_id}</div>}</td>
                  <td className="capitalize">{r.kind}</td>
                  <td><Badge tone={STAGE_TONE[r.stage]}>{r.stage_label}</Badge></td>
                  <td>{r.course_interest || '—'}</td>
                  <td className="text-xs text-slate-600">{r.phone || r.email || '—'}</td>
                  <td className="capitalize text-slate-600">{label(r.source)}</td>
                  <td className="capitalize text-slate-600">{r.eligibility ? label(r.eligibility) : '—'}</td>
                  <td className="pr-4 text-xs text-slate-500">{fmtDay(r.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Drawer open={newOpen} onClose={() => setNewOpen(false)} title="New lead" width="max-w-md">
        <form onSubmit={createLead} className="space-y-3">
          <Field label="Full name"><input className={inputCls} required minLength={2} value={lead.name} onChange={(e) => setLead({ ...lead, name: e.target.value })} /></Field>
          <Field label="Phone"><input className={inputCls} placeholder="+923001234567" value={lead.phone} onChange={(e) => setLead({ ...lead, phone: e.target.value })} /></Field>
          <Field label="Email"><input type="email" className={inputCls} value={lead.email} onChange={(e) => setLead({ ...lead, email: e.target.value })} /></Field>
          <Field label="Course of interest"><input className={inputCls} placeholder="e.g. CAF-01" value={lead.course_interest} onChange={(e) => setLead({ ...lead, course_interest: e.target.value.toUpperCase() })} /></Field>
          <Field label="Source">
            <select className={inputCls} value={lead.source} onChange={(e) => setLead({ ...lead, source: e.target.value })}>
              {['walk_in', 'website', 'whatsapp', 'voice'].map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </Field>
          <Field label="Notes"><textarea className={inputCls} rows={3} value={lead.notes} onChange={(e) => setLead({ ...lead, notes: e.target.value })} /></Field>
          <Button type="submit" className="w-full">Create lead</Button>
        </form>
      </Drawer>
    </>
  )
}

