import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { AnswerText, Badge, Button, Card, ConfidenceBadge, ErrorBox, Sources, Spinner, fmtDate, inputCls } from '../../components/ui'
import { Markdown } from '../../components/Markdown'
import ChapterNotes from './ChapterNotes'
import { McqCard, StatusBadge, pct } from './pathUi'

const TABS = [
  ['learn', 'Learn'],
  ['practice', 'Practice'],
  ['test', 'Chapter test'],
]

export default function Chapter() {
  const { code, topicId } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'learn'
  const [ch, setCh] = useState(null)
  const [err, setErr] = useState(null)

  const reload = useCallback(() => {
    api(`/api/student/path/${code}/chapters/${topicId}`).then(setCh).catch(setErr)
  }, [code, topicId])
  useEffect(() => {
    setCh(null)
    reload()
  }, [reload])

  if (err) return <ErrorBox error={err} />
  if (!ch) return <Spinner label="Loading chapter..." />

  return (
    <>
      <Link to={`/student/path?course=${code}`} className="text-sm text-brand-600 hover:underline">← {code} study path</Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="text-xs font-semibold text-brand-600">{code} · Chapter {ch.chapter}</div>
          <h1 className="mt-0.5 text-2xl font-semibold text-slate-900">{ch.title}</h1>
        </div>
        <StatusBadge status={ch.status} />
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <Card className="p-4 sm:col-span-1">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Practice</div>
          <div className="mt-1 text-xl font-semibold">{pct(ch.practice.accuracy)}</div>
          <div className="text-xs text-slate-500">{ch.practice.correct}/{ch.practice.attempts} correct</div>
        </Card>
        <Card className="p-4 sm:col-span-1">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Chapter test</div>
          <div className="mt-1 text-xl font-semibold">{pct(ch.test.latest)}</div>
          <div className="text-xs text-slate-500">{ch.test.attempts ? `latest of ${ch.test.attempts} · best ${pct(ch.test.best)}` : 'not taken yet'}</div>
        </Card>
        <Card className="p-4 sm:col-span-1">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Recommendation</div>
          <div className="mt-1 text-sm font-medium text-slate-800">{ch.recommendation}</div>
        </Card>
      </div>

      <div className="mt-6 flex gap-1 border-b border-slate-200">
        {TABS.map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => setParams({ tab: k })}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${tab === k ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="mt-5">
        {tab === 'learn' && <Learn ch={ch} code={code} onPractice={() => setParams({ tab: 'practice' })} />}
        {tab === 'practice' && <Practice code={code} topicId={Number(topicId)} onChange={reload} onTest={() => setParams({ tab: 'test' })} />}
        {tab === 'test' && <ChapterTest ch={ch} code={code} topicId={topicId} onChange={reload} />}
      </div>
    </>
  )
}

/* ---------- Learn: notes + ask about this chapter ---------- */

function Learn({ ch, code, onPractice }) {
  const [q, setQ] = useState('')
  const [answers, setAnswers] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)

  const ask = async (e) => {
    e.preventDefault()
    const text = q.trim()
    if (!text) return
    setBusy(true)
    setErr(null)
    try {
      const r = await api('/api/student/ask', { method: 'POST', body: { course_code: code, question: text } })
      setAnswers((a) => [{ question: text, ...r }, ...a])
      setQ('')
    } catch (e2) {
      setErr(e2)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
      <div className="min-w-0 space-y-4">
        {ch.material ? (
          <ChapterNotes m={ch.material} />
        ) : (
          <Card>
            <div className="font-semibold text-slate-900">Chapter notes</div>
            {ch.notes.length ? (
              ch.notes.map((n, i) => <div key={i} className="mt-3"><Markdown>{n.content}</Markdown></div>)
            ) : (
              <p className="mt-2 text-sm text-slate-500">No notes for this chapter yet.</p>
            )}
          </Card>
        )}
        <Button onClick={onPractice}>I've read this, start practising</Button>
      </div>
      <div className="space-y-4 lg:sticky lg:top-4 lg:self-start">
        <Card>
          <div className="font-semibold text-slate-900">Ask about this chapter</div>
          <p className="mt-1 text-xs text-slate-500">Answers come from your {code} material, with sources.</p>
          <form onSubmit={ask} className="mt-3 flex gap-2">
            <input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} placeholder={`e.g. explain ${ch.title.split('(')[0].trim().toLowerCase()} simply`} />
            <Button type="submit" disabled={busy}>{busy ? '...' : 'Ask'}</Button>
          </form>
          {busy && <div className="mt-3"><Spinner label="Searching your course material..." /></div>}
          <ErrorBox error={err} />
        </Card>
        {answers.map((a, i) => (
          <Card key={i} className="p-4">
            <div className="text-sm font-medium text-slate-900">{a.question}</div>
            <div className="my-2"><ConfidenceBadge level={a.level} value={a.confidence} /></div>
            <AnswerText text={a.answer} />
            <Sources sources={a.sources} />
          </Card>
        ))}
      </div>
    </div>
  )
}

/* ---------- Practice: instant feedback, one question at a time ---------- */

function Practice({ code, topicId, onChange, onTest }) {
  const [generate, setGenerate] = useState(false)
  const [set, setSet] = useState(null)
  const [answers, setAnswers] = useState({})
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)

  const start = async () => {
    setBusy(true)
    setErr(null)
    setAnswers({})
    try {
      setSet(await api('/api/student/practice', { method: 'POST', body: { course_code: code, topic_id: topicId, count: 5, generate_new: generate } }))
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  const choose = async (q, idx) => {
    if (answers[q.id]) return
    setAnswers((a) => ({ ...a, [q.id]: { chosen: idx } }))
    try {
      const r = await api('/api/student/practice/answer', { method: 'POST', body: { question_id: q.id, chosen_index: idx } })
      setAnswers((a) => ({ ...a, [q.id]: { chosen: idx, result: r } }))
      onChange()
    } catch (e) {
      setErr(e)
    }
  }

  const done = set ? set.questions.filter((q) => answers[q.id]?.result) : []
  const score = done.filter((q) => answers[q.id].result.correct).length
  const finished = set && done.length === set.questions.length

  return (
    <div className="space-y-4">
      <Card className="flex flex-wrap items-center gap-4">
        <div className="flex-1 text-sm text-slate-600">
          Practise as much as you like. Each answer is marked straight away with an explanation.
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={generate} onChange={(e) => setGenerate(e.target.checked)} />
          New AI questions
        </label>
        <Button onClick={start} disabled={busy}>{busy ? 'Preparing...' : set ? 'Another 5 questions' : 'Start 5 questions'}</Button>
      </Card>
      <ErrorBox error={err} />
      {busy && <Spinner label={generate ? 'Writing new questions from this chapter...' : 'Picking questions...'} />}
      {set && !busy && (
        <>
          {set.questions.map((q, n) => (
            <McqCard key={q.id} index={n} question={q} chosen={answers[q.id]?.chosen} result={answers[q.id]?.result} disabled={!!answers[q.id]} onChoose={(i) => choose(q, i)} />
          ))}
          {finished && (
            <Card className="flex flex-wrap items-center justify-between gap-3 bg-slate-50">
              <div className="text-sm text-slate-700">
                You got <strong>{score} / {set.questions.length}</strong>. Practise more, or check yourself with the chapter test.
              </div>
              <Button onClick={onTest}>Go to chapter test</Button>
            </Card>
          )}
        </>
      )}
    </div>
  )
}

/* ---------- Chapter test: timed, unlimited attempts ---------- */

function ChapterTest({ ch, code, topicId, onChange }) {
  const [test, setTest] = useState(null)
  const [chosen, setChosen] = useState([])
  const [result, setResult] = useState(null)
  const [left, setLeft] = useState(0)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const submitted = useRef(false)

  const start = async () => {
    setBusy(true)
    setErr(null)
    setResult(null)
    try {
      const t = await api(`/api/student/path/${code}/chapters/${topicId}/tests`, { method: 'POST' })
      submitted.current = false
      setTest(t)
      setChosen(t.questions.map(() => null))
      setLeft(t.time_limit_sec)
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  const submit = useCallback(async () => {
    if (!test || submitted.current) return
    submitted.current = true
    setBusy(true)
    try {
      setResult(await api(`/api/student/tests/${test.test_id}/submit`, { method: 'POST', body: { answers: chosen } }))
      setTest(null)
      onChange()
    } catch (e) {
      submitted.current = false
      setErr(e)
    } finally {
      setBusy(false)
    }
  }, [test, chosen, onChange])

  // countdown; submits automatically when time runs out
  useEffect(() => {
    if (!test) return
    if (left <= 0) {
      submit()
      return
    }
    const t = setTimeout(() => setLeft((s) => s - 1), 1000)
    return () => clearTimeout(t)
  }, [test, left, submit])

  if (test) {
    const answered = chosen.filter((c) => c != null).length
    return (
      <div className="space-y-4">
        <div className="sticky top-0 z-10 flex items-center justify-between rounded-xl border border-slate-200 bg-white/95 px-5 py-3 shadow-sm backdrop-blur">
          <span className="text-sm text-slate-600">{answered} of {test.questions.length} answered</span>
          <span className={`font-mono text-lg font-semibold ${left < 60 ? 'text-rose-600' : 'text-slate-900'}`}>
            {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
          </span>
          <Button onClick={submit} disabled={busy}>{busy ? 'Marking...' : 'Submit test'}</Button>
        </div>
        {test.questions.map((q, n) => (
          <McqCard key={q.id} index={n} question={q} chosen={chosen[n]} onChoose={(i) => setChosen((c) => c.map((v, j) => (j === n ? i : v)))} />
        ))}
        <ErrorBox error={err} />
      </div>
    )
  }

  if (result) {
    const tone = { completed: 'bg-emerald-50 border-emerald-200 text-emerald-900', revise: 'bg-amber-50 border-amber-200 text-amber-900', redo: 'bg-rose-50 border-rose-200 text-rose-900' }[result.chapter.status]
    return (
      <div className="space-y-4">
        <div className={`rounded-xl border p-5 ${tone}`}>
          <div className="text-sm font-medium">Your score</div>
          <div className="mt-1 text-3xl font-semibold">{Math.round(result.score * 100)}% <span className="text-base font-normal">({result.correct}/{result.total})</span></div>
          <div className="mt-2 font-medium">{result.chapter.recommendation}</div>
          {result.overtime && <div className="mt-1 text-xs">Submitted after the time limit.</div>}
          <div className="mt-4 flex gap-2">
            <Button onClick={start} disabled={busy}>{busy ? 'Preparing...' : 'Retake with new questions'}</Button>
            <Link to={`/student/path?course=${code}`} className="rounded-lg border border-current/20 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Back to study path</Link>
          </div>
        </div>
        <div className="text-sm font-semibold text-slate-900">Review your answers</div>
        {result.review.map((q, n) => (
          <McqCard key={q.id} index={n} question={q} chosen={q.chosen} result={q} onChoose={() => {}} />
        ))}
      </div>
    )
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <Card>
        <div className="font-semibold text-slate-900">Chapter test</div>
        <ul className="mt-3 space-y-1.5 text-sm text-slate-600">
          <li>• {ch.test_format.questions} exam-style questions, {ch.test_format.minutes} minutes</li>
          <li>• No feedback until you submit, like a real exam</li>
          <li>• Take it any time, as often as you like. New questions each attempt</li>
          <li>• Your latest score decides the chapter: 75%+ completed, 50–74% revise later, below 50% redo</li>
        </ul>
        <Button className="mt-5" onClick={start} disabled={busy}>{busy ? 'Preparing your test...' : ch.test.attempts ? 'Retake test' : 'Start test'}</Button>
        {busy && <p className="mt-2 text-xs text-slate-500">Writing fresh questions from this chapter can take a few seconds.</p>}
        <ErrorBox error={err} />
      </Card>
      <Card className="h-fit">
        <div className="font-semibold text-slate-900">Your attempts</div>
        {ch.tests.length ? (
          <ul className="mt-3 divide-y divide-slate-100">
            {ch.tests.map((t, i) => (
              <li key={t.id} className="flex items-center justify-between py-2 text-sm">
                <span className="text-slate-500">{i === 0 ? 'Latest · ' : ''}{fmtDate(t.submitted_at)}</span>
                <Badge tone={t.score >= 0.75 ? 'green' : t.score >= 0.5 ? 'amber' : 'red'}>{Math.round(t.score * 100)}% · {t.correct}/{t.total}</Badge>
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
