// Chapter mock exam: harder than practice, timed and invigilated. The server owns the questions, the timer, the answers
// and the marking (backend/app/mock.py); this screen only shows the exam, saves each answer as it is given and reports
// integrity events (leaving the tab or full screen, copy/paste, right-click, blocked shortcuts, reload).
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, getToken } from '../../api'
import { Badge, Button, Card, ErrorBox, fmtDate } from '../../components/ui'
import { McqCard } from './pathUi'

const tokenKey = (id) => `edugreet_mock_${id}`
const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('edugreet-mock') : null
const TAB_ID = Math.random().toString(36).slice(2)

const LEVEL = { exam: 'Exam standard', hard: 'Hard' }
const REASON = { deadline: 'Submitted automatically when the time ran out.', violations: 'Submitted automatically: the limit of integrity warnings was reached.' }

function enterFullscreen() {
  const el = document.documentElement
  if (!document.fullscreenElement && el.requestFullscreen) el.requestFullscreen().catch(() => {})
}
function leaveFullscreen() {
  if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {})
}

// Asks other tabs of this browser whether the same exam is already open there.
function openElsewhere(id) {
  return new Promise((resolve) => {
    if (!channel) return resolve(false)
    let busy = false
    const onMsg = (e) => { if (e.data?.type === 'busy' && e.data.id === id && e.data.tab !== TAB_ID) busy = true }
    channel.addEventListener('message', onMsg)
    channel.postMessage({ type: 'hello', id, tab: TAB_ID })
    setTimeout(() => { channel.removeEventListener('message', onMsg); resolve(busy) }, 400)
  })
}

/* ---------- The Mock exam tab: rules, start/resume, attempts, result ---------- */

export function MockTab({ ch, code, topicId, onChange, onRunning }) {
  const [accepted, setAccepted] = useState(false)
  const [paper, setPaper] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const active = ch.active_mock
  const here = active && String(active.topic_id) === String(topicId)
  const fmt = ch.test_format

  useEffect(() => { onRunning?.(!!paper) }, [paper, onRunning])

  const open = (p) => {
    sessionStorage.setItem(tokenKey(p.id), p.token)
    setResult(null)
    setPaper(p)
  }

  const start = async ({ takeover = false } = {}) => {
    enterFullscreen() // needs the click, so it comes first
    setBusy(true)
    setErr(null)
    try {
      open(await api(`/api/student/path/${code}/chapters/${topicId}/mock`, { method: 'POST', body: { accepted_rules: true, takeover } }))
    } catch (e) {
      leaveFullscreen()
      setErr(e)
      onChange()
    } finally {
      setBusy(false)
    }
  }

  const resume = async () => {
    enterFullscreen()
    setBusy(true)
    setErr(null)
    try {
      const token = sessionStorage.getItem(tokenKey(active.id))
      const elsewhere = await openElsewhere(active.id)
      const r = token && !elsewhere ? await api(`/api/student/mock/${active.id}?token=${encodeURIComponent(token)}`) : null
      if (r?.finished) {
        leaveFullscreen()
        setResult(r.result)
        onChange()
      } else if (r && !r.elsewhere) {
        open(r)
      } else {
        await start({ takeover: true }) // the other tab or device stops working
      }
    } catch (e) {
      leaveFullscreen()
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  const finished = (res) => {
    leaveFullscreen()
    setPaper(null)
    setResult(res)
    onChange()
  }

  if (paper) return <ExamRoom paper={paper} onFinished={finished} onLost={() => { leaveFullscreen(); setPaper(null); onChange() }} />
  if (result) return <MockResult result={result} code={code} onRetake={() => setResult(null)} />

  return (
    <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <Card>
        <div className="flex items-center justify-between gap-3">
          <div className="font-semibold text-slate-900">Chapter mock exam</div>
          <Badge tone="red">Exam standard and hard</Badge>
        </div>
        <ul className="mt-3 space-y-1.5 text-sm text-slate-600">
          <li>• {fmt.questions} questions, {fmt.minutes} minutes. Harder than practice: multi-step calculations and scenarios, like the ICAP paper.</li>
          <li>• Its own questions: never shown in practice, and never repeated in your later mock exams.</li>
          <li>• Your latest score decides the chapter: 75%+ completed, 50–74% revise later, below 50% redo.</li>
        </ul>
        {active && !here ? (
          <div className="mt-5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            You have a mock exam in progress in another chapter.{' '}
            <Link className="font-medium underline" to={`/student/path/${active.course_code}/${active.topic_id}?tab=test`}>Go to it</Link> and finish it first.
          </div>
        ) : here ? (
          <div className="mt-5 rounded-lg border border-brand-200 bg-brand-50 p-4 text-sm text-slate-800">
            <div className="font-medium">Your exam is still running.</div>
            <div className="mt-1 text-slate-600">The timer kept going on the server. Continue with the same questions and the time that is left. If it is open in another tab or device, that one will stop.</div>
            <Button className="mt-3" onClick={resume} disabled={busy}>{busy ? 'Opening...' : 'Continue the exam'}</Button>
          </div>
        ) : (
          <>
            <div className="mt-5 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="text-sm font-semibold text-slate-900">Exam rules</div>
              <ul className="mt-2 space-y-1 text-sm text-slate-600">
                <li>• The exam opens in full screen. Stay in it until you submit.</li>
                <li>• Do not switch tabs or windows, copy, paste, right-click, print or open developer tools.</li>
                <li>• Each of these is logged with the time. The first is a warning; from the second your attempt is flagged for IQSF staff; after {fmt.max_violations} it is submitted automatically.</li>
                <li>• The Exam Assistant, chapter notes and practice are closed until you submit.</li>
                <li>• Your answers are saved as you go. If your browser closes, come back and continue: the timer does not stop.</li>
                <li>• When the time runs out the exam is submitted with the answers you have given.</li>
              </ul>
              <label className="mt-3 flex items-start gap-2 text-sm text-slate-800">
                <input type="checkbox" className="mt-0.5" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
                I have read the rules and will follow them.
              </label>
            </div>
            <Button className="mt-4" onClick={() => start()} disabled={busy || !accepted}>
              {busy ? 'Preparing your exam...' : ch.test.attempts ? 'Start a new mock exam' : 'Start the mock exam'}
            </Button>
            {busy && <p className="mt-2 text-xs text-slate-500">New exam questions are written when needed. This can take up to 30 seconds.</p>}
          </>
        )}
        <div className="mt-3"><ErrorBox error={err} /></div>
      </Card>
      <Card className="h-fit">
        <div className="font-semibold text-slate-900">Your attempts</div>
        {ch.tests.length ? (
          <ul className="mt-3 divide-y divide-slate-100">
            {ch.tests.map((t, i) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span className="text-slate-500">{i === 0 ? 'Latest · ' : ''}{fmtDate(t.submitted_at)}</span>
                <span className="flex items-center gap-1.5">
                  {t.review_state === 'voided' ? <Badge tone="slate">Voided</Badge>
                    : t.review_state === 'reset' ? <Badge tone="slate">Reset</Badge>
                    : t.counted === false ? <Badge tone="amber">Awaiting staff review</Badge>
                    : t.flagged ? <Badge tone="red">Flagged</Badge> : null}
                  <Badge tone={t.score >= 0.75 ? 'green' : t.score >= 0.5 ? 'amber' : 'red'}>{Math.round(t.score * 100)}% · {t.correct}/{t.total}</Badge>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-slate-500">No attempts yet.</p>
        )}
      </Card>
    </div>
  )
}

function MockResult({ result, code, onRetake }) {
  const band = result.score >= 0.75 ? 'completed' : result.score >= 0.5 ? 'revise' : 'redo'
  const tone = { completed: 'bg-emerald-50 border-emerald-200 text-emerald-900', revise: 'bg-amber-50 border-amber-200 text-amber-900', redo: 'bg-rose-50 border-rose-200 text-rose-900' }[band]
  const text = { completed: 'Well done. Move on to the next chapter.', revise: 'Move on, and come back to this chapter in revision.', redo: 'Redo this chapter: re-read the notes, practise, then take a new mock exam.' }[band]
  return (
    <div className="space-y-4">
      <div className={`rounded-xl border p-5 ${tone}`}>
        <div className="text-sm font-medium">Your mock exam score</div>
        <div className="mt-1 text-3xl font-semibold">{Math.round(result.score * 100)}% <span className="text-base font-normal">({result.correct}/{result.total})</span></div>
        <div className="mt-2 font-medium">{result.counted === false ? 'This score does not count yet.' : text}</div>
        {result.review_note && <div className="mt-1 text-sm font-medium">{result.review_note}</div>}
        {REASON[result.submit_reason] && <div className="mt-1 text-sm">{REASON[result.submit_reason]}</div>}
        {result.flagged && <div className="mt-1 text-sm">This attempt was flagged for IQSF staff because of {result.violations} integrity warning{result.violations === 1 ? '' : 's'}.</div>}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={onRetake}>Take a new mock exam</Button>
          <Link to={`/student/path?course=${code}`} className="rounded-lg border border-current/20 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Back to study path</Link>
        </div>
      </div>
      <div className="text-sm font-semibold text-slate-900">Review your answers</div>
      {result.review.map((q, n) => (
        <McqCard key={q.id} index={n} question={q} chosen={q.chosen} result={q} onChoose={() => {}} tag={LEVEL[q.difficulty] && <Badge tone="slate">{LEVEL[q.difficulty]}</Badge>} />
      ))}
    </div>
  )
}

/* ---------- The exam room: covers the whole portal until the exam is submitted ---------- */

const BLOCKED_KEYS = (e) => {
  const k = e.key?.toLowerCase()
  const mod = e.ctrlKey || e.metaKey
  if (k === 'f12' || k === 'printscreen') return true
  if (mod && e.shiftKey && ['i', 'j', 'c', 'k'].includes(k)) return true
  if (mod && ['u', 'p', 's', 'a', 'c', 'v', 'x', 'f'].includes(k)) return true
  return false
}

function ExamRoom({ paper, onFinished, onLost }) {
  const id = paper.id
  const token = useRef(paper.token)
  const [answers, setAnswers] = useState(paper.questions.map((q) => q.chosen))
  const [current, setCurrent] = useState(Math.max(0, paper.questions.findIndex((q) => q.chosen == null)))
  const [review, setReview] = useState(() => new Set())
  const [violations, setViolations] = useState(paper.violations)
  const [warning, setWarning] = useState(null)
  const [confirm, setConfirm] = useState(null) // 'submit' | 'leave'
  const [fullscreen, setFullscreen] = useState(!!document.fullscreenElement)
  const [lost, setLost] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const done = useRef(false)
  const offset = useRef(new Date(paper.server_now).getTime() - Date.now()) // server clock minus this clock
  const deadline = new Date(paper.deadline).getTime()
  const [left, setLeft] = useState(paper.seconds_left)
  const max = paper.max_violations
  const n = paper.questions.length

  const handleError = useCallback((e) => {
    if (e?.status === 409) {
      done.current = true
      setLost(e.message)
    } else {
      setErr(e)
    }
  }, [])

  const submit = useCallback(async () => {
    if (done.current) return
    done.current = true
    setBusy(true)
    try {
      const r = await api(`/api/student/mock/${id}/submit`, { method: 'POST', body: { token: token.current } })
      sessionStorage.removeItem(tokenKey(id))
      onFinished(r)
    } catch (e) {
      done.current = false
      handleError(e)
    } finally {
      setBusy(false)
    }
  }, [id, onFinished, handleError])

  const report = useCallback(async (kind, detail) => {
    if (done.current) return
    try {
      const r = await api(`/api/student/mock/${id}/event`, { method: 'POST', body: { token: token.current, kind, detail } })
      setViolations(r.violations)
      if (r.finished) {
        done.current = true
        sessionStorage.removeItem(tokenKey(id))
        onFinished(r.result)
      } else if (r.counted) {
        setWarning({ kind, count: r.violations })
      }
    } catch (e) {
      handleError(e)
    }
  }, [id, onFinished, handleError])

  // timer from the server's deadline; at zero the server marks it with the saved answers
  useEffect(() => {
    const t = setInterval(() => {
      const s = Math.max(0, Math.round((deadline - (Date.now() + offset.current)) / 1000))
      setLeft(s)
      if (s <= 0) submit()
    }, 500)
    return () => clearInterval(t)
  }, [deadline, submit])

  // integrity monitoring
  useEffect(() => {
    const onVisibility = () => { if (document.visibilityState === 'hidden') report('left_page', 'switched tab or minimised') }
    const onBlur = () => report('left_page', 'window lost focus')
    const onFs = () => {
      const on = !!document.fullscreenElement
      setFullscreen(on)
      if (!on && !done.current) report('fullscreen_exit')
    }
    const block = (kind) => (e) => { e.preventDefault(); report(kind) }
    const onCopy = block('copy')
    const onPaste = block('paste')
    const onCut = block('cut')
    const onContext = block('context_menu')
    const onKey = (e) => {
      if (BLOCKED_KEYS(e)) {
        e.preventDefault()
        const combo = [(e.ctrlKey || e.metaKey) && 'ctrl', e.shiftKey && 'shift', e.key?.toLowerCase()].filter(Boolean).join('+')
        report('shortcut', combo)
      }
    }
    const onUnload = (e) => {
      if (done.current) return
      fetch(`/api/student/mock/${id}/event`, {
        method: 'POST', keepalive: true,
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` },
        body: JSON.stringify({ token: token.current, kind: 'reload', detail: 'reload or close' }),
      }).catch(() => {})
      e.preventDefault()
      e.returnValue = ''
    }
    const onPop = () => {
      window.history.pushState({ exam: id }, '')
      report('navigation', 'browser back button')
      setConfirm('leave')
    }
    const onMsg = (e) => { if (e.data?.type === 'hello' && e.data.id === id && e.data.tab !== TAB_ID) channel.postMessage({ type: 'busy', id, tab: TAB_ID }) }
    window.history.pushState({ exam: id }, '')
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('blur', onBlur)
    document.addEventListener('fullscreenchange', onFs)
    document.addEventListener('copy', onCopy)
    document.addEventListener('paste', onPaste)
    document.addEventListener('cut', onCut)
    document.addEventListener('contextmenu', onContext)
    document.addEventListener('keydown', onKey, true)
    window.addEventListener('beforeunload', onUnload)
    window.addEventListener('popstate', onPop)
    channel?.addEventListener('message', onMsg)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('blur', onBlur)
      document.removeEventListener('fullscreenchange', onFs)
      document.removeEventListener('copy', onCopy)
      document.removeEventListener('paste', onPaste)
      document.removeEventListener('cut', onCut)
      document.removeEventListener('contextmenu', onContext)
      document.removeEventListener('keydown', onKey, true)
      window.removeEventListener('beforeunload', onUnload)
      window.removeEventListener('popstate', onPop)
      channel?.removeEventListener('message', onMsg)
    }
  }, [id, report])

  const choose = async (i) => {
    const before = answers
    setAnswers((a) => a.map((v, j) => (j === current ? i : v)))
    try {
      await api(`/api/student/mock/${id}/answer`, { method: 'PUT', body: { token: token.current, n: current, choice: i } })
      setErr(null)
    } catch (e) {
      setAnswers(before)
      handleError(e)
    }
  }

  const q = paper.questions[current]
  const answered = answers.filter((a) => a != null).length
  const mm = Math.floor(left / 60)
  const ss = String(left % 60).padStart(2, '0')

  return (
    <div className="fixed inset-0 z-50 flex select-none flex-col bg-slate-50" style={{ userSelect: 'none' }}>
      <header className="flex flex-wrap items-center gap-4 border-b border-slate-200 bg-white px-6 py-3 shadow-sm">
        <div className="min-w-0 flex-1">
          <div className="text-xs font-semibold text-brand-600">{paper.course_code} · Mock exam</div>
          <div className="truncate text-sm font-medium text-slate-900">{paper.chapter_title}</div>
        </div>
        <span className="text-sm text-slate-600">{answered} of {n} answered</span>
        <span className={`rounded-md px-2 py-1 text-xs font-medium ${violations ? 'bg-rose-50 text-rose-700' : 'bg-slate-100 text-slate-600'}`}>Warnings {violations}/{max}</span>
        <span className={`font-mono text-xl font-semibold ${left < 60 ? 'text-rose-600' : 'text-slate-900'}`}>{mm}:{ss}</span>
        <Button onClick={() => setConfirm('submit')} disabled={busy}>{busy ? 'Marking...' : 'Submit exam'}</Button>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-56 shrink-0 overflow-y-auto border-r border-slate-200 bg-white p-4 md:block">
          <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">Questions</div>
          <div className="mt-3 grid grid-cols-5 gap-1.5">
            {paper.questions.map((_, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setCurrent(i)}
                className={`relative h-9 rounded-md border text-sm font-medium ${i === current ? 'ring-2 ring-brand-500' : ''} ${answers[i] != null ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}
              >
                {i + 1}
                {review.has(i) && <span className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-amber-500" />}
              </button>
            ))}
          </div>
          <div className="mt-4 space-y-1 text-xs text-slate-500">
            <div className="flex items-center gap-2"><span className="h-3 w-3 rounded bg-brand-600" /> Answered</div>
            <div className="flex items-center gap-2"><span className="h-3 w-3 rounded border border-slate-300" /> Not answered</div>
            <div className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Marked for review</div>
          </div>
        </aside>

        <main className="min-w-0 flex-1 overflow-y-auto p-6">
          <div className="mx-auto max-w-3xl">
            <McqCard index={current} question={q} chosen={answers[current]} onChoose={choose} tag={LEVEL[q.difficulty] && <Badge tone="slate">{LEVEL[q.difficulty]}</Badge>} />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
              <Button variant="secondary" disabled={current === 0} onClick={() => setCurrent((c) => c - 1)}>← Previous</Button>
              <label className="flex items-center gap-2 text-sm text-slate-600">
                <input type="checkbox" checked={review.has(current)} onChange={() => setReview((r) => { const s = new Set(r); s.has(current) ? s.delete(current) : s.add(current); return s })} />
                Mark for review
              </label>
              {current < n - 1
                ? <Button onClick={() => setCurrent((c) => c + 1)}>Next →</Button>
                : <Button onClick={() => setConfirm('submit')}>Finish</Button>}
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5 md:hidden">
              {paper.questions.map((_, i) => (
                <button key={i} type="button" onClick={() => setCurrent(i)} className={`h-8 w-8 rounded border text-xs ${i === current ? 'ring-2 ring-brand-500' : ''} ${answers[i] != null ? 'bg-brand-600 text-white' : 'bg-white'}`}>{i + 1}</button>
              ))}
            </div>
            <div className="mt-4"><ErrorBox error={err} /></div>
          </div>
        </main>
      </div>

      {!fullscreen && !lost && (
        <div className="absolute inset-x-0 top-16 mx-auto w-fit rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-900 shadow">
          You are not in full screen. <button type="button" className="font-semibold underline" onClick={enterFullscreen}>Return to full screen</button>
        </div>
      )}

      {warning && (
        <Modal>
          <div className="text-lg font-semibold text-rose-700">Warning {warning.count} of {max}</div>
          <p className="mt-2 text-sm text-slate-700">
            {{ left_page: 'You left the exam page.', fullscreen_exit: 'You left full screen.', copy: 'Copying is not allowed.', paste: 'Pasting is not allowed.', cut: 'Cutting text is not allowed.', context_menu: 'Right-click is not allowed.', shortcut: 'That shortcut is blocked during the exam.', navigation: 'You tried to leave the exam.', reload: 'You reloaded the page.' }[warning.kind] || 'That action is not allowed.'}{' '}
            This has been recorded. {warning.count >= 2 ? 'Your attempt is now flagged for IQSF staff. ' : ''}After {max} warnings the exam is submitted automatically.
          </p>
          <Button className="mt-4" onClick={() => { setWarning(null); enterFullscreen(); report('warning_shown') }}>Back to the exam</Button>
        </Modal>
      )}

      {confirm && (
        <Modal>
          <div className="text-lg font-semibold text-slate-900">{confirm === 'leave' ? 'Leave the exam?' : 'Submit your exam?'}</div>
          <p className="mt-2 text-sm text-slate-700">
            {confirm === 'leave' ? 'You cannot leave during the exam. Leaving now submits it with the answers you have given.' : `You have answered ${answered} of ${n} questions.`}
            {' '}You cannot change your answers after this.
          </p>
          <div className="mt-4 flex gap-2">
            <Button onClick={() => { setConfirm(null); submit() }}>{confirm === 'leave' ? 'Submit and leave' : 'Submit'}</Button>
            <Button variant="secondary" onClick={() => { setConfirm(null); enterFullscreen() }}>Back to the exam</Button>
          </div>
        </Modal>
      )}

      {lost && (
        <Modal>
          <div className="text-lg font-semibold text-slate-900">This exam has stopped here</div>
          <p className="mt-2 text-sm text-slate-700">{lost} Your saved answers are kept.</p>
          <Button className="mt-4" onClick={onLost}>Back to the chapter</Button>
        </Modal>
      )}
    </div>
  )
}

function Modal({ children }) {
  return (
    <div className="absolute inset-0 z-10 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl">{children}</div>
    </div>
  )
}
