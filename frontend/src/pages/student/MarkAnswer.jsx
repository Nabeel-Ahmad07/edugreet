// Mark my answer: the form where a student writes an answer, and the marked result.
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, ErrorBox, Spinner } from '../../components/ui'
import { AnswerText, Markdown } from '../../components/Markdown'

const field = 'w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 outline-none focus:border-brand-500'

export function MarkForm({ courses, lockedCourse, courseChoice, startRef, busy, onSubmit, onClose }) {
  const [code, setCode] = useState(
    lockedCourse || startRef?.slice(0, 6) || (courses.some((c) => c.code === courseChoice) ? courseChoice : courses[0].code),
  )
  const [own, setOwn] = useState(false)
  const [questions, setQuestions] = useState(null)
  const [err, setErr] = useState(null)
  const [ref, setRef] = useState(startRef || '')
  const [question, setQuestion] = useState('')
  const [marks, setMarks] = useState('')
  const [answer, setAnswer] = useState('')

  useEffect(() => {
    let live = true
    setQuestions(null)
    setErr(null)
    api(`/api/student/courses/${code}/written-questions`)
      .then((qs) => {
        if (!live) return
        setQuestions(qs)
        setRef((r) => (qs.some((q) => q.ref === r) ? r : qs[0]?.ref || ''))
      })
      .catch((e) => live && setErr(e))
    return () => {
      live = false
    }
  }, [code])

  const picked = questions?.find((q) => q.ref === ref)
  const chapters = [...new Map((questions || []).map((q) => [q.chapter, q.title]))]
  const m = Number(marks)
  const ready = answer.trim().length >= 10 && (own ? question.trim().length >= 10 && m >= 1 && m <= 25 : !!picked)

  const submit = (e) => {
    e.preventDefault()
    if (!ready || busy) return
    onSubmit(
      own
        ? { course_code: code, question: question.trim(), marks: m, answer: answer.trim() }
        : { course_code: code, ref, question: picked.question, marks: picked.marks, answer: answer.trim() },
    )
  }

  const tab = (on) => `rounded-full border px-3 py-1 text-xs transition ${on ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-slate-200 text-slate-600 hover:text-slate-900'}`

  return (
    <form onSubmit={submit} className="max-h-[75vh] space-y-3 overflow-y-auto rounded-2xl border border-slate-300 bg-white p-4 text-left shadow-sm">
      <div className="flex items-center justify-between">
        <div className="text-sm font-semibold text-slate-900">Mark my answer</div>
        <button type="button" onClick={onClose} className="text-xs text-slate-500 hover:text-slate-900">Close</button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={tab(!own)} aria-pressed={!own} onClick={() => setOwn(false)}>Question from my notes</button>
        <button type="button" className={tab(own)} aria-pressed={own} onClick={() => setOwn(true)}>My own question</button>
        {!lockedCourse && courses.length > 1 && (
          <select value={code} onChange={(e) => setCode(e.target.value)} aria-label="Course" className="ml-auto rounded-lg border border-slate-200 bg-transparent px-2 py-1 text-xs text-slate-700">
            {courses.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
          </select>
        )}
      </div>

      {own ? (
        <>
          <textarea className={field} rows={3} maxLength={3000} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={`Paste a ${code} exam question`} aria-label="Question" />
          <label className="flex items-center gap-2 text-xs text-slate-600">
            Marks for this question
            <input type="number" min="1" max="25" step="1" value={marks} onChange={(e) => setMarks(e.target.value)} className="w-20 rounded-lg border border-slate-300 bg-slate-50 px-2 py-1 text-sm text-slate-900 outline-none" />
          </label>
        </>
      ) : (
        <>
          <ErrorBox error={err} />
          {!questions && !err && <Spinner label="Loading questions..." />}
          {questions && (
            <select className={field} value={ref} onChange={(e) => setRef(e.target.value)} aria-label="Question">
              {chapters.map(([n, title]) => (
                <optgroup key={n} label={`${n}. ${title}`}>
                  {questions.filter((q) => q.chapter === n).map((q) => (
                    <option key={q.ref} value={q.ref}>({q.marks} marks) {q.question.replace(/\s+/g, ' ').slice(0, 90)}</option>
                  ))}
                </optgroup>
              ))}
            </select>
          )}
          {picked && (
            <div className="max-h-56 overflow-y-auto rounded-lg border border-slate-200 p-3">
              <Badge>{picked.marks} marks</Badge>
              <div className="mt-2"><Markdown>{picked.question}</Markdown></div>
            </div>
          )}
        </>
      )}

      <textarea className={field} rows={6} maxLength={8000} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Write your answer here, as you would in the exam" aria-label="Your answer" />
      <div className="flex justify-end">
        <Button type="submit" disabled={!ready || busy}>{busy ? 'Marking...' : 'Mark my answer'}</Button>
      </div>
    </form>
  )
}

export function MarkedQuestion({ meta }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-slate-100 px-4 py-3 text-sm text-slate-900">
        <div className="text-xs font-semibold text-brand-700">Mark my answer · {meta.marks} marks</div>
        <div className="mt-1"><Markdown>{meta.question}</Markdown></div>
        <div className="mt-3 border-t border-slate-200 pt-2 text-xs font-semibold text-slate-500">My answer</div>
        <div className="mt-1 whitespace-pre-wrap">{meta.answer}</div>
      </div>
    </div>
  )
}

export function MarkingResult({ m }) {
  const share = m.out_of ? m.score / m.out_of : 0
  const tone = share >= 0.75 ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : share >= 0.5 ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-rose-200 bg-rose-50 text-rose-900'
  return (
    <div className="space-y-4">
      <div className={`rounded-xl border px-4 py-3 ${tone}`}>
        <span className="text-2xl font-semibold">{m.score} / {m.out_of}</span>
        <span className="ml-2 text-sm">marks</span>
      </div>
      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200">
        {m.points.map((p, i) => {
          const [mark, color] = p.awarded >= p.marks ? ['✓', 'text-emerald-700'] : p.awarded > 0 ? ['½', 'text-amber-700'] : ['✗', 'text-rose-700']
          return (
            <li key={i} className="flex gap-3 px-4 py-2.5 text-sm">
              <span className={`w-4 shrink-0 font-semibold ${color}`}>{mark}</span>
              <div className="min-w-0 flex-1">
                <div className="text-slate-900">{p.point}</div>
                {p.comment && <div className="text-slate-500">{p.comment}</div>}
              </div>
              <span className={`shrink-0 font-medium ${color}`}>{p.awarded} / {p.marks}</span>
            </li>
          )
        })}
      </ul>
      {m.corrections?.length > 0 && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm">
          <div className="font-semibold text-rose-800">Corrections</div>
          <ul className="mt-1 space-y-1.5 text-rose-900">
            {m.corrections.map((c, i) => (
              <li key={i}>You wrote <em>“{c.wrong}”</em>. {c.correct}</li>
            ))}
          </ul>
        </div>
      )}
      {m.strengths.length > 0 && (
        <div className="text-sm">
          <div className="font-semibold text-slate-900">What you did well</div>
          <ul className="mt-1 list-disc pl-5 text-slate-700">{m.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul>
        </div>
      )}
      {m.improve.length > 0 && (
        <div className="text-sm">
          <div className="font-semibold text-slate-900">How to get more marks</div>
          <ul className="mt-1 list-disc pl-5 text-slate-700">{m.improve.map((s, i) => <li key={i}>{s}</li>)}</ul>
        </div>
      )}
      <details className="rounded-xl border border-slate-200">
        <summary className="cursor-pointer px-4 py-2.5 text-sm font-medium text-brand-700">Show model answer</summary>
        <div className="border-t border-slate-200 px-4 py-3"><AnswerText text={m.model_answer} /></div>
      </details>
      <p className="text-xs text-slate-500">
        {m.scheme === 'ai' ? 'Marking scheme written by AI from your notes.' : 'Marked against the scheme in your notes.'} AI marking is a guide and can be wrong.
      </p>
    </div>
  )
}
