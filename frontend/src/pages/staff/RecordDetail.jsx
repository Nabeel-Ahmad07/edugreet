import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../api'
import { Badge, Button, Card, ErrorBox, Field, Spinner, inputCls } from '../../components/ui'
import { CHANNEL, Notice, fmtDay, fmtTime, fmtWhen, label, pkr } from '../../components/staffUi'
import { Courses, STAGE_TONE, phoneProblem, sourceLabel } from './Records'

const STAGE_LABEL = {
  new: 'New inquiry', contacted: 'Contacted', qualified: 'Qualified', lost: 'Lost', applied: 'Applied',
  documents_pending: 'Documents pending', eligible: 'Eligible', not_eligible: 'Not eligible', dropped: 'Dropped out',
  enrolled: 'Enrolled', completed: 'Completed', withdrawn: 'Withdrawn',
  unverified: 'Guardian (not verified)', verified: 'Guardian (verified)',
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

  // stages staff can choose: leads and applicants only. Enrolled, Completed and Withdrawn come from the IQSF sync.
  const next = { lead: ['lead', 'applicant'], applicant: ['applicant'], student: [], guardian: ['guardian'] }[r.kind] || []
  const options = next.flatMap((k) => r.stages[k])
  const changed = form.name !== r.name || form.phone !== (r.phone || '') || form.email !== (r.email || '') ||
    form.course_interest !== (r.course_interest || '') || form.stage !== r.stage || form.eligibility !== (r.eligibility || '')

  return (
    <>
      <Link to="/staff/records" className="text-sm text-brand-600 hover:underline">← All records</Link>
      <div className="mb-6 mt-2 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl text-slate-900">{r.named === false ? r.phone : r.name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-500">
            <span className="capitalize">{r.kind}</span>·<Badge tone={STAGE_TONE[r.stage]}>{r.stage_label}</Badge>
            {r.student_id && <span className="font-mono text-xs">{r.student_id}</span>}
            <span>· {r.department}</span><span>· since {fmtDay(r.created_at)}</span>
            {r.source && <span>· source {sourceLabel(r.source)}</span>}
            {r.linked_record_id && <Link to={`/staff/records/${r.linked_record_id}`} className="text-brand-600 hover:underline">· linked student record</Link>}
          </div>
        </div>
      </div>
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="space-y-6">
          <Card>
            <div className="mb-3 font-semibold text-slate-900">Details</div>
            {r.from_iqsf ? (
              <div className="space-y-3 text-sm">
                <dl className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                  <ReadOnly label="Full name">{r.name}</ReadOnly>
                  <ReadOnly label="IQSF student ID"><span className="font-mono">{r.student_id || '—'}</span></ReadOnly>
                  <ReadOnly label="Phone">{r.phone || '—'}</ReadOnly>
                  <ReadOnly label="Email">{r.email || '—'}</ReadOnly>
                  <ReadOnly label="Courses"><Courses list={r.courses} /></ReadOnly>
                  <ReadOnly label="Enrolment status"><Badge tone={STAGE_TONE[r.stage]}>{r.stage_label}</Badge></ReadOnly>
                </dl>
                <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-500">These details come from IQSF and are read-only here.
                  Change them in IQSF's own system; EduGreet picks up the change on the next sync. You can still add notes below.</p>
              </div>
            ) : (
            <fieldset disabled={!r.can_update} className="space-y-3">
              <Field label="Full name"><input className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Phone">
                  <input className={`${inputCls} ${phoneProblem(form.phone) ? '!border-red-400' : ''}`} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
                  {phoneProblem(form.phone) && <div className="mt-1 text-xs text-red-600">{phoneProblem(form.phone)}</div>}
                </Field>
                <Field label="Email"><input className={inputCls} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Course of interest"><input className={inputCls} value={form.course_interest} onChange={(e) => setForm({ ...form, course_interest: e.target.value.toUpperCase() })} /></Field>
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
                <Button disabled={!changed || !!phoneProblem(form.phone)} onClick={() => {
                  const body = {}
                  for (const k of ['name', 'phone', 'email', 'course_interest', 'stage']) if (form[k] !== (r[k] || '')) body[k] = form[k]
                  if (form.eligibility && form.eligibility !== r.eligibility) body.eligibility = form.eligibility
                  save(body, 'Record updated.')
                }}>Save changes</Button>
              ) : <p className="text-xs text-slate-500">Your role can view this record but not change it.</p>}
              <p className="text-xs text-slate-500">Enrolled is set automatically when IQSF lists this person as a student.</p>
            </fieldset>
            )}
          </Card>

          {r.can_update && (
            <Card>
              <div className="mb-2 font-semibold text-slate-900">Add a note</div>
              <textarea className={inputCls} rows={3} placeholder="e.g. Called, wants the evening batch." value={note} onChange={(e) => setNote(e.target.value)} />
              <Button className="mt-2" disabled={note.trim().length < 2} onClick={() => { save({ notes: note.trim() }, 'Note added.'); setNote('') }}>Add note</Button>
            </Card>
          )}

          {r.kind === 'student' && <StudyActivity id={id} />}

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
                  <span>{fmtWhen(h.at)}</span>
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

function ReadOnly({ label, children }) {
  return (
    <div>
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-slate-900">{children}</dd>
    </div>
  )
}

const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** The student's use of the EduGreet portal (progress, practice, mock exams, plan, questions, last sign-in). */
function StudyActivity({ id }) {
  const [d, setD] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => { api(`/api/staff/records/${id}/study`).then(setD).catch(setError) }, [id])
  if (error) return <Card><div className="font-semibold text-slate-900">Study activity</div><ErrorBox error={error} /></Card>
  if (!d) return <Card><Spinner label="Loading study activity..." /></Card>
  if (!d.available) return <Card><div className="font-semibold text-slate-900">Study activity</div><p className="mt-2 text-sm text-slate-500">{d.reason}</p></Card>
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="font-semibold text-slate-900">Study activity</div>
        <div className="text-xs text-slate-500">Last portal sign-in: {d.last_login || 'never'}</div>
      </div>
      <div className="mt-3 space-y-4">
        {d.courses.map((c) => (
          <div key={c.code} className="rounded-lg border border-slate-200 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="brand">{c.code}</Badge><span className="font-medium text-slate-800">{c.name}</span>
              {c.status !== 'active' && <Badge>{c.status}</Badge>}
            </div>
            {!c.has_material ? <p className="mt-1 text-xs text-slate-500">No study material in EduGreet for this course yet.</p> : (
              <>
                <dl className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div><dt className="text-slate-500">Chapters done</dt><dd className="text-slate-900">{c.completed} of {c.chapters}</dd></div>
                  <div><dt className="text-slate-500">Practice</dt><dd className="text-slate-900">{c.practice.answers ? `${pct(c.practice.accuracy)} of ${c.practice.answers}` : 'not started'}</dd></div>
                  <div><dt className="text-slate-500">Mock exam score</dt><dd className="text-slate-900">{pct(c.mock_score)}</dd></div>
                  <div><dt className="text-slate-500">Study plan</dt><dd className="text-slate-900">{c.plan ? `exam ${fmtDay(c.plan.exam_date)}, ${c.plan.hours_per_week} h/week` : 'none'}</dd></div>
                </dl>
                {c.needs_work.length > 0 && (
                  <p className="mt-2 text-xs text-amber-800">Needs work: {c.needs_work.map((n) => `${n.chapter} (${n.reason})`).join('; ')}</p>
                )}
                {c.mock_exams === null ? <p className="mt-2 text-xs text-slate-400">Mock exam details need the mock exams view right.</p>
                  : c.mock_exams.length > 0 && (
                    <table className="mt-2 w-full text-left text-xs">
                      <thead className="text-slate-500"><tr><th className="py-1">Mock exam</th><th>Score</th><th>Status</th><th>When</th></tr></thead>
                      <tbody className="divide-y divide-slate-100">
                        {c.mock_exams.map((m) => (
                          <tr key={m.id}>
                            <td className="py-1 pr-2"><Link to={`/staff/mock-exams?attempt=${m.id}`} className="hover:underline">{m.chapter}</Link></td>
                            <td>{m.status === 'active' ? 'in progress' : pct(m.score)}</td>
                            <td className="space-x-1">
                              {m.flagged && <Badge tone="red">flagged</Badge>}
                              {m.review === 'voided' && <Badge>voided</Badge>}
                              {m.review === 'reset' && <Badge>reset</Badge>}
                              {m.review === 'accepted' && <Badge tone="green">accepted</Badge>}
                              {m.status !== 'active' && !m.counts && !m.review && m.flagged && <span className="text-slate-500">not counted yet</span>}
                            </td>
                            <td className="whitespace-nowrap text-slate-500">{m.at}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
              </>
            )}
          </div>
        ))}
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Recent Exam Assistant questions</div>
          {d.recent_questions.length ? (
            <ul className="mt-1 space-y-1 text-sm">
              {d.recent_questions.map((q, i) => (
                <li key={i} className="flex gap-2"><span className="flex-1 text-slate-800">{q.question}</span>
                  <span className="shrink-0 text-xs text-slate-400">{q.course ? `${q.course} · ` : ''}{q.at}</span></li>
              ))}
            </ul>
          ) : <p className="mt-1 text-sm text-slate-500">No questions yet.</p>}
        </div>
      </div>
    </Card>
  )
}
