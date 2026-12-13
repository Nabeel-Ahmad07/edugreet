// Mock exams (staff): every chapter mock exam with its score and integrity record, the timestamped event log of each
// attempt, staff decisions on attempts (accept, void, reset), the exam settings and question pool of each chapter,
// and a read-only viewer of each chapter's exam questions with a "retire question" action.
import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, Card, Empty, ErrorBox, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { ConfirmDialog, Drawer, Notice, Tabs, fmtTime, plural } from '../../components/staffUi'

const STATUS = { active: ['In progress', 'blue'], submitted: ['Submitted', 'green'], auto_submitted: ['Auto-submitted', 'amber'], abandoned: ['Ended by staff', 'slate'] }
const REASON = { student: 'by the student', deadline: 'time ran out', violations: 'integrity limit reached' }
const REVIEW = { accepted: ['Accepted', 'green'], voided: ['Voided', 'slate'], reset: ['Reset', 'slate'] }
const ACTIONS = {
  accept: { label: 'Accept', title: 'Accept this attempt?', confirm: 'Accept', text: 'The score counts towards the chapter, even though the attempt was flagged.' },
  void: { label: 'Void', title: 'Void this attempt?', confirm: 'Void attempt', danger: true, text: 'The attempt will not count. The student must retake the mock exam, with new questions.' },
  reset: { label: 'Reset / allow retake', title: 'Reset this attempt?', confirm: 'Reset', danger: true, text: "The attempt will not count, and its questions go back into the student's pool. An exam still in progress is ended." },
}
const pctScore = (r) => (r.score == null ? '—' : `${Math.round(r.score * 100)}% (${r.correct}/${r.total})`)

export default function MockExams() {
  const [tab, setTab] = useState('attempts')
  return (
    <>
      <PageHeader title="Mock Exams" subtitle="Chapter mock exams taken by students, with their integrity log. Attempts with two or more warnings are flagged for staff." />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'attempts', label: 'Attempts' }, { value: 'settings', label: 'Exam settings and questions' }]} />
      {tab === 'attempts' ? <Attempts /> : <Settings />}
    </>
  )
}

function Attempts() {
  const [flagged, setFlagged] = useState(false)
  const [data, setData] = useState(null)
  const [open, setOpen] = useState(null)
  const [err, setErr] = useState(null)
  const [msg, setMsg] = useState(null)
  const [action, setAction] = useState(null) // 'accept' | 'void' | 'reset'

  const load = useCallback(() => {
    api(`/api/staff/mock-exams?flagged=${flagged}`).then(setData).catch(setErr)
  }, [flagged])
  useEffect(() => { load() }, [load])

  const show = useCallback(async (id) => {
    try { setOpen(await api(`/api/staff/mock-exams/${id}`)) } catch (e) { setErr(e) }
  }, [])
  useEffect(() => { // opened from a student's record: /staff/mock-exams?attempt=12
    const id = new URLSearchParams(window.location.search).get('attempt')
    if (id) show(id)
  }, [show])

  const decide = async ({ note }) => {
    await api(`/api/staff/mock-exams/${open.id}/review`, { method: 'POST', body: { action, reason: note } })
    setMsg(`Attempt ${({ accept: 'accepted', void: 'voided', reset: 'reset' })[action]}. The decision and reason are in the audit log.`)
    load()
    show(open.id)
  }

  if (err && !data) return <ErrorBox error={err} />
  if (!data) return <Spinner label="Loading mock exams..." />
  return (
    <>
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={err} />
      <div className="grid gap-5 2xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Card className="min-w-0 p-0">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-3">
            <div className="text-sm text-slate-600">
              {plural(data.total, 'attempt')} · <span className="font-medium text-rose-700">{data.flagged} flagged</span>
              {data.awaiting_review ? <> ({data.awaiting_review} awaiting a decision)</> : null} · auto-submit after {data.max_violations} warnings
              {data.need_accept ? ' · flagged attempts count only after staff accept them' : ''}
            </div>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={flagged} onChange={(e) => setFlagged(e.target.checked)} /> Flagged only
            </label>
          </div>
          {data.items.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr><th className="px-4 py-2">Student</th><th>Chapter</th><th>Score</th><th>Warnings</th><th>Status</th><th className="pr-4">Started</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((r) => (
                    <tr key={r.id} onClick={() => show(r.id)} className={`cursor-pointer hover:bg-slate-50 ${open?.id === r.id ? 'bg-brand-50/50' : ''}`}>
                      <td className="whitespace-nowrap px-4 py-2"><div className="font-medium text-slate-900">{r.student}</div><div className="text-xs text-slate-500">{r.student_id}</div></td>
                      <td className="max-w-[16rem] pr-3"><div className="line-clamp-2" title={r.chapter}>{r.chapter}</div><div className="text-xs text-slate-500">{r.course_code}</div></td>
                      <td className="whitespace-nowrap pr-3">{pctScore(r)}{r.score != null && !r.counts && <div className="text-[11px] text-slate-500">not counted</div>}</td>
                      <td className="whitespace-nowrap">{r.flagged ? <Badge tone="red">{r.violations} · flagged</Badge> : r.violations ? <Badge tone="amber">{r.violations}</Badge> : <span className="text-slate-400">0</span>}</td>
                      <td className="whitespace-nowrap pr-3">
                        <Badge tone={(STATUS[r.status] || ['', 'slate'])[1]}>{(STATUS[r.status] || [r.status])[0]}</Badge>
                        {r.review && <span className="ml-1"><Badge tone={REVIEW[r.review][1]}>{REVIEW[r.review][0]}</Badge></span>}
                      </td>
                      <td className="whitespace-nowrap pr-4 text-xs text-slate-500">{fmtDate(r.started_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-5"><Empty>{flagged ? 'No flagged attempts.' : 'No mock exams taken yet.'}</Empty></div>
          )}
        </Card>
        <Card className="h-fit min-w-0 2xl:sticky 2xl:top-4">
          {open ? (
            <>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="font-semibold text-slate-900">{open.student} <span className="font-normal text-slate-500">({open.student_id})</span></div>
                  <div className="text-sm text-slate-600">{open.course_code} · {open.chapter}</div>
                </div>
                <div className="flex gap-1">
                  {open.flagged && <Badge tone="red">Flagged</Badge>}
                  {open.review && <Badge tone={REVIEW[open.review][1]}>{REVIEW[open.review][0]}</Badge>}
                </div>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
                <div><dt className="text-xs text-slate-500">Score</dt><dd>{pctScore(open)}</dd></div>
                <div><dt className="text-xs text-slate-500">Counts towards the chapter</dt><dd>{open.status === 'active' ? 'not finished' : open.counts ? 'Yes' : 'No'}</dd></div>
                <div><dt className="text-xs text-slate-500">Answered</dt><dd>{open.answered} of {open.total}</dd></div>
                <div><dt className="text-xs text-slate-500">Time allowed</dt><dd>{open.time_limit_min} min</dd></div>
                <div className="col-span-2"><dt className="text-xs text-slate-500">Submitted</dt><dd>{open.submitted_at ? `${fmtDate(open.submitted_at)} (${REASON[open.submit_reason] || open.submit_reason || 'ended'})` : 'not yet'}</dd></div>
              </dl>
              {open.review && (
                <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                  {open.review_label} by {open.reviewed_by || 'staff'} on {fmtDate(open.reviewed_at)}: “{open.review_reason}”
                </p>
              )}
              {open.can_review && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {open.status !== 'active' && open.review !== 'accepted' && <Button variant="secondary" className="!py-1 text-xs" onClick={() => setAction('accept')}>{ACTIONS.accept.label}</Button>}
                  {open.status !== 'active' && open.review !== 'voided' && <Button variant="danger" className="!py-1 text-xs" onClick={() => setAction('void')}>{ACTIONS.void.label}</Button>}
                  {open.review !== 'reset' && <Button variant="danger" className="!py-1 text-xs" onClick={() => setAction('reset')}>{ACTIONS.reset.label}</Button>}
                </div>
              )}
              <div className="mt-4 text-sm font-semibold text-slate-900">Event log <span className="font-normal text-slate-500">(Pakistan time)</span></div>
              <ol className="mt-2 space-y-1.5 text-sm">
                {open.events.map((e, i) => (
                  <li key={i} className={`flex gap-3 rounded-md px-2 py-1 ${e.violation ? 'bg-rose-50 text-rose-800' : 'text-slate-600'}`}>
                    <span className="w-16 shrink-0 font-mono text-xs leading-5">{fmtTime(e.at)}</span>
                    <span>{e.label}{e.detail && e.kind !== 'shortcut' ? <span className="text-xs opacity-75"> · {e.detail}</span> : null}{e.violation ? ' (warning)' : ''}</span>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p className="text-sm text-slate-500">Click an attempt to see its event log{data.can_review ? ' and accept, void or reset it' : ''}.</p>
          )}
        </Card>
      </div>
      <ConfirmDialog open={!!action} onClose={() => setAction(null)} onConfirm={decide}
        title={action && ACTIONS[action].title} confirmLabel={action && ACTIONS[action].confirm} danger={action && ACTIONS[action].danger}
        needNote notePlaceholder="Reason (kept in the audit log)">
        {action && ACTIONS[action].text}
      </ConfirmDialog>
    </>
  )
}

function Settings() {
  const [data, setData] = useState(null)
  const [course, setCourse] = useState('')
  const [edit, setEdit] = useState({})
  const [err, setErr] = useState(null)
  const [rowErr, setRowErr] = useState({})
  const [msg, setMsg] = useState(null)
  const [viewing, setViewing] = useState(null) // chapter whose questions are open
  const load = useCallback(() => api('/api/staff/mock-exams/settings').then((d) => { setData(d); setCourse((c) => c || d.items[0]?.course_code || '') }).catch(setErr), [])
  useEffect(() => { load() }, [load])

  const problem = (e) => {
    const q = Number(e.questions)
    if (!Number.isInteger(q) || q < 3) return 'At least 3 questions per exam.'
    if (q > 30) return 'Max 30 questions per exam.'
    if (e.minutes !== '' && (!Number.isInteger(Number(e.minutes)) || Number(e.minutes) < 2)) return 'At least 2 minutes (or leave empty for the default).'
    if (e.minutes !== '' && Number(e.minutes) > 120) return 'Max 120 minutes.'
    return null
  }
  const stopEdit = (id) => {
    setEdit((x) => { const y = { ...x }; delete y[id]; return y })
    setRowErr((x) => { const y = { ...x }; delete y[id]; return y })
  }
  const save = async (t) => {
    const e = edit[t.topic_id]
    const p = problem(e)
    if (p) { setRowErr({ ...rowErr, [t.topic_id]: p }); return }
    setErr(null)
    try {
      const r = await api(`/api/staff/mock-exams/settings/${t.topic_id}`, { method: 'PUT', body: { questions: Number(e.questions), minutes: e.minutes === '' ? null : Number(e.minutes) } })
      stopEdit(t.topic_id)
      setMsg(`Saved chapter ${t.order}: ${plural(r.questions, 'question')} in ${r.minutes} minutes.`)
      load()
    } catch (er) { setRowErr({ ...rowErr, [t.topic_id]: er.message }) }
  }

  if (!data) return err ? <ErrorBox error={err} /> : <Spinner label="Loading settings..." />
  const courses = [...new Set(data.items.map((t) => t.course_code))]
  return (
    <>
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={err} />
      <Card className="p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-3">
          <div className="max-w-3xl text-sm text-slate-600">
            Default: {data.default_questions} questions, {data.seconds_per_question / 60} minutes a question. Leave minutes empty to use the default.
            A student never sees the same exam question twice, so "exams available" is how many full mock exams a student can sit from the current pool.
            {!data.can_edit && ' Your role can view these settings but not change them.'}
          </div>
          <select className="rounded-lg border border-slate-300 px-2 py-1 text-sm" value={course} onChange={(e) => setCourse(e.target.value)}>
            {courses.map((c) => <option key={c}>{c}</option>)}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] table-fixed text-sm">
            <colgroup><col /><col className="w-24" /><col className="w-24" /><col className="w-56" /><col className="w-44" /></colgroup>
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="px-4 py-2">Chapter</th><th>Questions</th><th>Minutes</th><th>Question pool</th><th className="pr-4" /></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.filter((t) => t.course_code === course).map((t) => {
                const e = edit[t.topic_id]
                return (
                  <tr key={t.topic_id} className="align-top">
                    <td className="px-4 py-2">
                      <div className="line-clamp-2" title={t.title}>{t.order}. {t.title}</div>
                      {rowErr[t.topic_id] && <div className="mt-1 text-xs text-red-600">{rowErr[t.topic_id]}</div>}
                    </td>
                    <td className="py-2">{e ? <input className={`${inputCls} !w-20 !py-1`} type="number" min="3" max="30" value={e.questions} onChange={(ev) => setEdit({ ...edit, [t.topic_id]: { ...e, questions: ev.target.value } })} /> : t.questions}</td>
                    <td className="py-2">{e ? <input className={`${inputCls} !w-20 !py-1`} type="number" min="2" max="120" placeholder="auto" value={e.minutes} onChange={(ev) => setEdit({ ...edit, [t.topic_id]: { ...e, minutes: ev.target.value } })} /> : `${t.minutes}${t.custom_minutes ? '' : ' (auto)'}`}</td>
                    <td className={`py-2 ${t.attempts_available < 2 ? 'text-amber-700' : ''}`}>
                      {plural(t.pool, 'question')} · {t.attempts_available === 0 ? 'no full exam yet' : `${plural(t.attempts_available, 'exam')} available`}
                      {t.attempts_available < 2 && <div className="text-[11px]">More are written automatically before the pool runs out.</div>}
                    </td>
                    <td className="py-2 pr-4 text-right">
                      <span className="flex justify-end gap-1">
                        {data.can_edit && (e
                          ? <><Button className="!px-3 !py-1" onClick={() => save(t)}>Save</Button><Button variant="ghost" className="!px-2 !py-1" onClick={() => stopEdit(t.topic_id)}>Cancel</Button></>
                          : <Button variant="secondary" className="!px-3 !py-1" onClick={() => setEdit({ ...edit, [t.topic_id]: { questions: t.questions, minutes: t.custom_minutes ? t.minutes : '' } })}>Edit</Button>)}
                        {!e && <Button variant="ghost" className="!px-2 !py-1" onClick={() => setViewing(t)}>Questions</Button>}
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>
      <Drawer open={!!viewing} onClose={() => setViewing(null)} title={viewing ? `${viewing.course_code} · ${viewing.order}. ${viewing.title}` : ''} width="max-w-3xl">
        {viewing && <QuestionViewer topic={viewing} onChanged={load} />}
      </Drawer>
    </>
  )
}

const LETTERS = 'ABCDEFGH'

/** Read-only list of a chapter's exam questions, with the answer, for staff review; staff can retire a bad one. */
function QuestionViewer({ topic, onChanged }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState(null)
  const [retiring, setRetiring] = useState(null)
  const [msg, setMsg] = useState(null)
  const load = useCallback(() => api(`/api/staff/mock-exams/questions/${topic.topic_id}`).then(setD).catch(setErr), [topic.topic_id])
  useEffect(() => { setD(null); load() }, [load])
  const retire = async ({ note }) => {
    await api(`/api/staff/mock-exams/questions/${retiring.id}/retire`, { method: 'POST', body: { reason: note } })
    setMsg('Question retired. It will not be used in any new mock exam.')
    load()
    onChanged()
  }
  if (err) return <ErrorBox error={err} />
  if (!d) return <Spinner label="Loading questions..." />
  const inUse = d.items.filter((q) => q.status === 'in use')
  return (
    <div className="space-y-3 text-sm">
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <p className="text-slate-500">{plural(inUse.length, 'question')} in use{d.items.length > inUse.length ? `, ${d.items.length - inUse.length} retired` : ''}. Students never see the answers before they submit.</p>
      {!d.items.length && <Empty>No exam questions yet. They are written when the first student starts this chapter's mock exam.</Empty>}
      {d.items.map((q, n) => (
        <Card key={q.id} className={q.status === 'in use' ? '' : 'opacity-60'}>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-medium text-slate-500">#{n + 1}</span>
            {q.difficulty && <Badge tone={q.difficulty === 'hard' ? 'red' : 'amber'}>{q.difficulty === 'exam' ? 'exam-standard' : q.difficulty}</Badge>}
            <Badge tone={q.status === 'in use' ? 'green' : 'slate'}>{q.status}</Badge>
            <span className="text-slate-400">used in {plural(q.times_used, 'attempt')} · {q.origin === 'generated' ? 'AI-written' : 'from the notes'}</span>
          </div>
          <p className="mt-2 whitespace-pre-line text-slate-900">{q.question}</p>
          <ol className="mt-2 space-y-1">
            {q.options.map((o, i) => (
              <li key={i} className={`rounded px-2 py-1 ${i === q.correct_index ? 'bg-emerald-50 font-medium text-emerald-800' : 'text-slate-700'}`}>
                {LETTERS[i]}. {o}{i === q.correct_index ? ' ✓' : ''}
              </li>
            ))}
          </ol>
          {q.explanation && <p className="mt-2 text-xs text-slate-600">{q.explanation}</p>}
          {d.can_edit && q.status === 'in use' && (
            <div className="mt-2"><Button variant="danger" className="!py-1 text-xs" onClick={() => setRetiring(q)}>Retire question</Button></div>
          )}
        </Card>
      ))}
      <ConfirmDialog open={!!retiring} onClose={() => setRetiring(null)} onConfirm={retire} danger title="Retire this question?" confirmLabel="Retire"
        needNote notePlaceholder="Why? e.g. two options are correct">
        It will not be used in any new mock exam. Past attempts keep their marks.
      </ConfirmDialog>
    </div>
  )
}
