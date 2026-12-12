import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../api'
import { Badge, Button, Card, ErrorBox, Field, Spinner, inputCls } from '../../components/ui'
import { CHANNEL, Notice, fmtDay, fmtTime, label, pkr } from '../../components/staffUi'
import { STAGE_TONE } from './Records'

const STAGE_LABEL = {
  new: 'New inquiry', contacted: 'Contacted', qualified: 'Qualified', lost: 'Lost', applied: 'Applied',
  documents_pending: 'Documents pending', eligible: 'Eligible', not_eligible: 'Not eligible', dropped: 'Dropped out',
  enrolled: 'Enrolled', completed: 'Completed', withdrawn: 'Withdrawn',
}
const EVENT_TONE = { stage: 'brand', note: 'amber', update: 'slate', created: 'green', contact: 'blue',
  conversation: 'blue', escalation: 'red', payment: 'green', followup: 'amber' }

export default function RecordDetail() {
  const { id } = useParams()
  const [r, setR] = useState(null)
  const [form, setForm] = useState(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)

  const load = useCallback(() => {
    api(`/api/staff/records/${id}`).then((d) => {
      setR(d)
      setForm({ name: d.name, phone: d.phone || '', email: d.email || '', course_interest: d.course_interest || '',
        stage: d.stage, eligibility: d.eligibility || '' })
    }).catch(setError)
  }, [id])
  useEffect(load, [load])

  const save = async (body, done) => {
    setError(null)
    try {
      const res = await api(`/api/staff/records/${id}`, { method: 'PATCH', body })
      setMsg(res.moved || done)
      if (res.moved) setR(null)
      else load()
    } catch (e) {
      setError(e)
    }
  }

  if (error && !r) return <ErrorBox error={error} />
  if (!r || !form) return msg ? <Notice>{msg} <Link to="/staff/records" className="underline">Back to records</Link></Notice> : <Spinner label="Loading record..." />

  // stages this record can move to: its own kind, plus the next kind in the lifecycle
  const next = { lead: ['lead', 'applicant'], applicant: ['applicant', 'student'], student: ['student'] }[r.kind]
  const options = next.flatMap((k) => r.stages[k])
  const changed = form.name !== r.name || form.phone !== (r.phone || '') || form.email !== (r.email || '') ||
    form.course_interest !== (r.course_interest || '') || form.stage !== r.stage || form.eligibility !== (r.eligibility || '')

  return (
    <>
      <Link to="/staff/records" className="text-sm text-brand-600 hover:underline">← All records</Link>
      <div className="mb-6 mt-2 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl text-slate-900">{r.name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-500">
            <span className="capitalize">{r.kind}</span>·<Badge tone={STAGE_TONE[r.stage]}>{r.stage_label}</Badge>
            {r.student_id && <span className="font-mono text-xs">{r.student_id}</span>}
            <span>· {r.department}</span><span>· since {fmtDay(r.created_at)}</span>
          </div>
        </div>
      </div>
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="space-y-6">
          <Card>
            <div className="mb-3 font-semibold text-slate-900">Details</div>
            <fieldset disabled={!r.can_update} className="space-y-3">
              <Field label="Full name"><input className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Phone"><input className={inputCls} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
                <Field label="Email"><input className={inputCls} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Course"><input className={inputCls} value={form.course_interest} onChange={(e) => setForm({ ...form, course_interest: e.target.value.toUpperCase() })} /></Field>
                <Field label="Lifecycle stage">
                  <select className={inputCls} value={form.stage} onChange={(e) => setForm({ ...form, stage: e.target.value })}>
                    {options.map((s) => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
                  </select>
                </Field>
              </div>
              {r.kind !== 'student' && (
                <Field label="Eligibility">
                  <select className={inputCls} value={form.eligibility} onChange={(e) => setForm({ ...form, eligibility: e.target.value })}>
                    <option value="">Not assessed</option><option value="pending">Pending</option>
                    <option value="eligible">Eligible</option><option value="not_eligible">Not eligible</option>
                  </select>
                </Field>
              )}
              {r.can_update ? (
                <Button disabled={!changed} onClick={() => {
                  const body = {}
                  for (const k of ['name', 'phone', 'email', 'course_interest', 'stage']) if (form[k] !== (r[k] || '')) body[k] = form[k]
                  if (form.eligibility && form.eligibility !== r.eligibility) body.eligibility = form.eligibility
                  save(body, 'Record updated.')
                }}>Save changes</Button>
              ) : <p className="text-xs text-slate-500">Your role can view this record but not change it.</p>}
            </fieldset>
          </Card>

          {r.can_update && (
            <Card>
              <div className="mb-2 font-semibold text-slate-900">Add a note</div>
              <textarea className={inputCls} rows={3} placeholder="e.g. Called, wants the evening batch." value={note} onChange={(e) => setNote(e.target.value)} />
              <Button className="mt-2" disabled={note.trim().length < 2} onClick={() => { save({ notes: note.trim() }, 'Note added.'); setNote('') }}>Add note</Button>
            </Card>
          )}

          {r.invoices && r.invoices.length > 0 && (
            <Card>
              <div className="mb-3 font-semibold text-slate-900">Fees</div>
              <ul className="divide-y divide-slate-100 text-sm">
                {r.invoices.map((i) => (
                  <li key={i.id} className="flex items-center justify-between py-2">
                    <span>{i.description}<span className="block font-mono text-[11px] text-slate-500">{i.number}</span></span>
                    <span className="text-right">{pkr(i.balance)} due<span className="block text-xs capitalize text-slate-500">{label(i.status)}</span></span>
                  </li>
                ))}
              </ul>
              <Link to="/staff/payments" className="mt-2 inline-block text-xs text-brand-600 hover:underline">Open payments</Link>
            </Card>
          )}
        </div>

        <Card>
          <div className="mb-4 font-semibold text-slate-900">Interaction history</div>
          <ol className="relative space-y-4 border-l border-slate-200 pl-5">
            {r.history.map((h, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[25px] top-1 h-2.5 w-2.5 rounded-full border-2 border-white bg-brand-500" />
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <Badge tone={EVENT_TONE[h.kind] || 'slate'}>{h.kind === 'conversation' ? CHANNEL[h.actor]?.label || 'Conversation' : label(h.kind)}</Badge>
                  <span>{fmtDay(h.at)} {fmtTime(h.at)}</span>
                  {h.kind !== 'conversation' && h.kind !== 'escalation' && <span>by {h.actor}</span>}
                </div>
                <div className="mt-1 text-sm text-slate-800">
                  {h.conversation_id ? <Link to="/staff/conversations" className="hover:underline">{h.text}</Link> : h.text}
                </div>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  )
}
