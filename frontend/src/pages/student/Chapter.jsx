import { useCallback, useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { AnswerText, Button, Card, ConfidenceBadge, ErrorBox, Sources, Spinner, inputCls } from '../../components/ui'
import { Markdown } from '../../components/Markdown'
import ChapterNotes from './ChapterNotes'
import { MockTab } from './MockExam'
import { McqCard, StatusBadge, pct } from './pathUi'

const TABS = [
  ['learn', 'Learn'],
  ['practice', 'Practice'],
  ['test', 'Mock exam'],
]

// A short, properly cased example question for the chapter, e.g. "Explain IAS 16 simply"
function exampleQuestion(title) {
  const t = title.split(/[(:]/)[0].replace(/\band the\b.*$/i, '').trim()
  return `e.g. Explain ${t.length > 28 ? t.slice(0, t.lastIndexOf(' ', 28)) : t}`
}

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

  if (err) return <ErrorWithBack error={err} code={code} />
  if (!ch) return <Spinner label="Loading chapter..." />
  const lockedHere = ch.active_mock && String(ch.active_mock.topic_id) === String(topicId)
  const lockedElsewhere = ch.active_mock && !lockedHere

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
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Mock exam</div>
          <div className="mt-1 text-xl font-semibold">{pct(ch.test.latest)}</div>
          <div className="text-xs text-slate-500">{ch.test.attempts ? `latest of ${ch.test.attempts} · best ${pct(ch.test.best)}` : 'not taken yet'}</div>
        </Card>
        <Card className="p-4 sm:col-span-1">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Recommendation</div>
          <div className="mt-1 text-sm font-medium text-slate-800">{ch.recommendation}</div>
        </Card>
      </div>

      {ch.active_mock && (
        <div className="mt-5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          You have a mock exam in progress{lockedElsewhere ? ' in another chapter' : ''}. Notes, practice and the Exam Assistant are closed until you submit it.
          {lockedElsewhere && <> <Link className="font-medium underline" to={`/student/path/${ch.active_mock.course_code}/${ch.active_mock.topic_id}?tab=test`}>Go to the exam</Link></>}
        </div>
      )}

      <div className="mt-6 flex gap-1 border-b border-slate-200">
        {TABS.filter(([k]) => !ch.active_mock || k === 'test').map(([k, label]) => (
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
        {tab === 'learn' && !ch.active_mock && <Learn ch={ch} code={code} onPractice={() => setParams({ tab: 'practice' })} />}
        {tab === 'practice' && !ch.active_mock && <Practice code={code} topicId={Number(topicId)} onChange={reload} onTest={() => setParams({ tab: 'test' })} />}
        {(tab === 'test' || ch.active_mock) && <MockTab ch={ch} code={code} topicId={topicId} onChange={reload} />}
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
          <form onSubmit={ask} className="mt-3 flex flex-col items-end gap-2">
            <input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} placeholder={exampleQuestion(ch.title)} />
            <Button type="submit" disabled={busy}>{busy ? '...' : 'Ask'}</Button>
          </form>
          {busy && <div className="mt-3"><Spinner label="Searching your course material..." /></div>}
          <ErrorBox error={err} />
        </Card>
        {answers.map((a, i) => (
          <Card key={i} className="p-4">
            <div className="text-sm font-medium text-slate-900">{a.question}</div>
            {a.level !== "n/a" && <div className="my-2"><ConfidenceBadge level={a.level} value={a.confidence} /></div>}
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
                You got <strong>{score} / {set.questions.length}</strong>. Practise more, or check yourself with the mock exam.
              </div>
              <Button onClick={onTest}>Go to the mock exam</Button>
            </Card>
          )}
        </>
      )}
    </div>
  )
}

/* ---------- Errors with a way back ---------- */

function ErrorWithBack({ error, code }) {
  const notEnrolled = error?.status === 403
  return (
    <div className="space-y-3">
      <ErrorBox error={error} />
      <div className="flex gap-2">
        <Link to={notEnrolled ? '/student' : `/student/path?course=${code}`} className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">
          {notEnrolled ? 'Back to dashboard' : `Back to ${code} study path`}
        </Link>
        {!notEnrolled && <Link to="/student" className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Dashboard</Link>}
      </div>
    </div>
  )
}
