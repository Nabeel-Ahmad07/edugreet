import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, apiDownload } from '../../api'
import { useAuth } from '../../auth'
import { Badge, Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, inputCls } from '../../components/ui'
import { Drawer, FilterBar, Notice, Tabs, fmtDay, label, plural } from '../../components/staffUi'

export const SOURCE_LABEL = { walk_in: 'Walk-in', website: 'Website', whatsapp: 'WhatsApp', voice: 'Voice call', iqsf: 'IQSF', manual: 'Manual', portal: 'Portal' }
export const sourceLabel = (s) => SOURCE_LABEL[s] || (s ? s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) : '—')
// Pakistani mobile (03xx…, 3xx…, +92 3xx…) or an international number starting with +. Letters are never stripped.
export function phoneProblem(raw) {
  const v = (raw || '').trim()
  if (!v) return null
  if (/[a-z]/i.test(v)) return 'A phone number cannot contain letters.'
  if (!/^\+?[\d\s()-]+$/.test(v)) return 'Use digits only, e.g. 0300 1234567 or +92 300 1234567.'
  const d = v.replace(/\D/g, '')
  if (v.startsWith('+')) {
    if (d.startsWith('92')) return /^923\d{9}$/.test(d) ? null : 'A Pakistani mobile number has 10 digits after +92, starting with 3 (e.g. +92 300 1234567).'
    return d.length >= 8 && d.length <= 15 ? null : 'An international number needs 8 to 15 digits after the +.'
  }
  if (/^03\d{9}$/.test(d) || /^3\d{9}$/.test(d) || /^923\d{9}$/.test(d)) return null
  return 'Enter a Pakistani mobile number (e.g. 0300 1234567) or an international number starting with +.'
}

export const STAGE_TONE = {
  new: 'blue', contacted: 'blue', qualified: 'brand', lost: 'slate', applied: 'brand', documents_pending: 'amber',
  eligible: 'green', not_eligible: 'red', dropped: 'slate', enrolled: 'green', completed: 'green', withdrawn: 'slate',
  unverified: 'amber', verified: 'green',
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
  const [courseList, setCourseList] = useState([])
  const [dupes, setDupes] = useState(null) // possible duplicates returned by the server
  const [formError, setFormError] = useState(null)
  useEffect(() => {
    if (newOpen && !courseList.length) api('/api/public/courses').then((cs) => setCourseList([...cs].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true })))).catch(() => {})
  }, [newOpen, courseList.length])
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
        : r.followups || r.lost ? `Sent ${plural(r.followups, 'follow-up')} and marked ${plural(r.lost, 'lead')} as lost.`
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

  const phoneErr = phoneProblem(lead.phone)
  const createLead = async (e, confirmDuplicate = false) => {
    e?.preventDefault()
    setFormError(null)
    if (phoneErr) return
    if (!lead.phone.trim() && !lead.email.trim()) { setFormError({ message: 'Give a phone number or an email, so IQSF can reach this person.' }); return }
    try {
      const r = await api('/api/staff/records', { method: 'POST', body: { ...lead, course_interest: lead.course_interest || null, confirm_duplicate: confirmDuplicate } })
      setNewOpen(false)
      setLead(EMPTY_LEAD)
      setDupes(null)
      nav(`/staff/records/${r.id}`)
    } catch (err) {
      if (err.status === 409 && err.data?.duplicates) setDupes(err.data.duplicates)
      else setFormError(err)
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
            ...(data.counts.guardian ? [{ value: 'guardian', label: 'Guardians', count: data.counts.guardian }] : []),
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
                  <td className="px-4 py-2.5 font-medium text-slate-900">{r.named === false ? <span className="font-normal italic text-slate-500">Name not known yet</span> : r.name}{r.student_id && <div className="font-mono text-[11px] font-normal text-slate-500">{r.student_id}</div>}</td>
                  <td className="capitalize">{r.kind}</td>
                  <td><Badge tone={STAGE_TONE[r.stage]}>{r.stage_label}</Badge></td>
                  <td className="pr-3"><Courses list={r.courses} /></td>
                  <td className="pr-3 text-xs text-slate-600">{r.phone || r.email || '—'}</td>
                  <td className="pr-3 text-slate-600">{sourceLabel(r.source)}</td>
                  <td className="capitalize text-slate-600">{r.eligibility ? label(r.eligibility) : '—'}</td>
                  <td className="pr-4 text-xs text-slate-500">{fmtDay(r.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Drawer open={newOpen} onClose={() => { setNewOpen(false); setDupes(null); setFormError(null) }} title="New lead" width="max-w-md">
        <form onSubmit={createLead} className="space-y-3" noValidate>
          <ErrorBox error={formError} />
          <Field label="Full name"><input className={inputCls} required minLength={2} value={lead.name} onChange={(e) => setLead({ ...lead, name: e.target.value })} /></Field>
          <Field label="Phone" hint={phoneErr ? undefined : 'Pakistani mobile (0300 1234567) or international with + and country code.'}>
            <input className={`${inputCls} ${phoneErr ? '!border-red-400' : ''}`} inputMode="tel" placeholder="0300 1234567" value={lead.phone}
              onChange={(e) => { setDupes(null); setLead({ ...lead, phone: e.target.value }) }} aria-invalid={!!phoneErr} />
            {phoneErr && <div className="mt-1 text-xs text-red-600">{phoneErr}</div>}
          </Field>
          <Field label="Email"><input type="email" className={inputCls} value={lead.email} onChange={(e) => { setDupes(null); setLead({ ...lead, email: e.target.value }) }} /></Field>
          <Field label="Course of interest">
            <select className={inputCls} value={lead.course_interest} onChange={(e) => setLead({ ...lead, course_interest: e.target.value })}>
              <option value="">Not decided yet</option>
              {courseList.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
            </select>
          </Field>
          <Field label="Source">
            <select className={inputCls} value={lead.source} onChange={(e) => setLead({ ...lead, source: e.target.value })}>
              {['walk_in', 'website', 'whatsapp', 'voice'].map((s) => <option key={s} value={s}>{sourceLabel(s)}</option>)}
            </select>
          </Field>
          <Field label="Notes"><textarea className={inputCls} rows={3} value={lead.notes} onChange={(e) => setLead({ ...lead, notes: e.target.value })} /></Field>
          {dupes ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
              <div className="font-medium">This may be someone already in EduGreet:</div>
              <ul className="mt-1 space-y-1">
                {dupes.map((d) => (
                  <li key={d.id}><a href={`/staff/records/${d.id}`} className="underline" onClick={(ev) => { ev.preventDefault(); nav(`/staff/records/${d.id}`) }}>{d.name}</a>
                    {' '}· {d.kind} ({d.stage?.replace(/_/g, " ")}) · same {d.match}</li>
                ))}
              </ul>
              <div className="mt-2 flex gap-2">
                <Button type="button" variant="secondary" onClick={(ev) => createLead(ev, true)}>Save anyway</Button>
                <Button type="button" variant="ghost" onClick={() => setDupes(null)}>Edit details</Button>
              </div>
            </div>
          ) : <Button type="submit" className="w-full" disabled={!!phoneErr || lead.name.trim().length < 2}>Create lead</Button>}
        </form>
      </Drawer>
    </>
  )
}

/** Course chips: a student's IQSF enrolments (withdrawn ones crossed out), or a lead's course of interest. */
export function Courses({ list }) {
  if (!list || !list.length) return <span className="text-slate-400">—</span>
  return (
    <span className="flex gap-1 whitespace-nowrap">
      {list.map((c) => (
        <span key={c.code} title={c.status === 'interested' ? 'Course of interest' : `IQSF: ${c.status}`}
          className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${c.status === 'enrolled' ? 'bg-brand-50 text-brand-700'
            : c.status === 'interested' ? 'bg-slate-100 text-slate-600' : 'bg-slate-100 text-slate-400 line-through'}`}>{c.code}</span>
      ))}
    </span>
  )
}
