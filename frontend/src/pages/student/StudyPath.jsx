import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, apiStream } from '../../api'
import { Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, inputCls } from '../../components/ui'
import { STATUS, StatusBadge, fmtDay, pct } from './pathUi'
import { useMyCourses } from './useCourses'

export default function StudyPath() {
  const { courses, error, selected, select } = useMyCourses()
  const [path, setPath] = useState(null)
  const [err, setErr] = useState(null)

  const load = useCallback(() => {
    if (!selected) return
    setPath(null)
    setErr(null)
    api(`/api/student/path/${selected}`).then(setPath).catch(setErr)
  }, [selected])
  useEffect(load, [load])

  if (error) return <ErrorBox error={error} />
  if (!courses) return <Spinner label="Loading..." />
  if (!courses.length) return <Empty>None of your active courses has study material yet.</Empty>

  return (
    <>
      <PageHeader
        title="My Study Path"
        subtitle="Your plan, chapter practice and mock exams in one place. Each course has its own path."
      />

      {/* course toggle */}
      <div className="mb-6 flex flex-wrap gap-2">
        {courses.map((c) => (
          <button
            key={c.code}
            type="button"
            onClick={() => select(c.code)}
            className={`rounded-xl border px-4 py-2 text-left text-sm transition ${
              selected === c.code ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 bg-white text-slate-700 hover:border-brand-400'
            }`}
          >
            <div className="font-semibold">{c.code}</div>
            <div className={`text-xs ${selected === c.code ? 'text-brand-100' : 'text-slate-500'}`}>{c.name}</div>
          </button>
        ))}
      </div>

      <ErrorBox error={err} />
      {!path && !err && <Spinner label="Loading your path..." />}
      {path && <PathView key={selected} path={path} code={selected} courseName={courses.find((c) => c.code === selected)?.name} onChange={setPath} />}
    </>
  )
}

function PathView({ path, code, courseName, onChange }) {
  const [stage, setStage] = useState(path.settings ? 'view' : 'setup')
  const [steps, setSteps] = useState([])
  const [genErr, setGenErr] = useState(null)
  const { progress, next_step: next, schedule } = path

  const generate = async (examDate, hours) => {
    setGenErr(null)
    setSteps([])
    setStage('generating')
    let result = null
    try {
      await apiStream(`/api/student/path/${code}/generate`, { exam_date: examDate, hours_per_week: hours }, (ev) => {
        if (ev.type === 'step') {
          setSteps((prev) => {
            const i = prev.findIndex((s) => s.key === ev.key)
            if (i < 0) return [...prev, ev]
            const copy = [...prev]
            copy[i] = ev
            return copy
          })
        } else if (ev.type === 'path') result = ev.path
        else if (ev.type === 'error') throw new Error(ev.detail)
      })
      if (!result) throw new Error('The plan could not be built. Please try again.')
      await new Promise((r) => setTimeout(r, 700))
      onChange(result)
      setStage('view')
    } catch (e) {
      setGenErr(e)
      setStage('setup')
    }
  }

  if (stage === 'generating') return <Generating code={code} steps={steps} />
  if (stage === 'setup')
    return (
      <PlanSetup
        code={code}
        courseName={courseName}
        chapters={path.chapters}
        settings={path.settings}
        error={genErr}
        onGenerate={generate}
        onCancel={path.settings ? () => setStage('view') : null}
      />
    )

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-4">
        <Card className="p-4">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Exam</div>
          <div className="mt-1 text-lg font-semibold text-slate-900">{new Date(path.settings.exam_date + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</div>
          <div className="text-xs text-slate-500">
            {schedule.days_left > 0 ? `${schedule.days_left} day${schedule.days_left === 1 ? '' : 's'} left` : 'date passed'} · {path.settings.hours_per_week} h/week ·{' '}
            <button type="button" onClick={() => setStage('setup')} className="text-brand-600 hover:underline">change</button>
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Chapters completed</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{progress.completed} / {progress.total}</div>
          <div className="mt-2 h-1.5 rounded-full bg-slate-100">
            <div className="h-full rounded-full bg-brand-500" style={{ width: `${(progress.completed / progress.total) * 100}%` }} />
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Average mock exam score</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{pct(progress.average_test)}</div>
          <div className="text-xs text-slate-500">latest attempt per chapter</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Needs attention</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{progress.to_redo + progress.to_revise}</div>
          <div className="text-xs text-slate-500">{progress.to_redo} to redo · {progress.to_revise} to revise</div>
        </Card>
      </div>

      {path.settings.advice?.length > 0 && (
        <Card>
          <div className="flex items-center justify-between gap-3">
            <div className="font-semibold text-slate-900">Your study advice</div>
            <button type="button" onClick={() => setStage('setup')} className="text-xs text-brand-600 hover:underline">Regenerate plan</button>
          </div>
          <ul className="mt-3 space-y-2">
            {path.settings.advice.map((t, i) => (
              <li key={i} className="flex gap-2.5 text-sm text-slate-700">
                <span className="mt-0.5 font-mono text-xs text-mint">{String(i + 1).padStart(2, '0')}</span>
                <span>{t}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {/* next step */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-mint/25 bg-mint/10 px-5 py-4 text-cream">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-wider text-mint">Your next step</div>
          <div className="mt-1 font-medium">{next.text}</div>
        </div>
        {next.topic_id && (
          <Link to={`/student/path/${code}/${next.topic_id}`} className="rounded-lg bg-cream px-4 py-2 text-sm font-medium text-ink-950 hover:bg-[#fffaf2]">
            Open chapter
          </Link>
        )}
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        {/* chapters */}
        <Card className="min-w-0 p-0">
          <div className="border-b border-slate-100 px-5 py-4">
            <div className="font-semibold text-slate-900">Chapters</div>
            <p className="text-xs text-slate-500">Open any chapter, in any order. Each one has notes, practice and a mock exam.</p>
          </div>
          <ul className="divide-y divide-slate-100">
            {path.chapters.map((c) => (
              <li key={c.topic_id}>
                <Link to={`/student/path/${code}/${c.topic_id}`} className="flex items-center gap-4 px-5 py-3.5 hover:bg-slate-50">
                  <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-semibold ${c.status === 'completed' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
                    {c.status === 'completed' ? '✓' : c.chapter}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium text-slate-900">{c.title}</div>
                    <div className="truncate text-xs text-slate-500">{c.needs_work ? <span className="font-medium text-rose-600">Needs work: {c.needs_work}. </span> : null}{c.recommendation}</div>
                  </div>
                  <div className="hidden w-28 text-right text-xs text-slate-500 sm:block">
                    <div>practice {pct(c.practice.accuracy)}</div>
                    <div>mock {pct(c.test.latest)}{c.test.attempts > 1 ? ` · ${c.test.attempts} tries` : ''}</div>
                  </div>
                  <StatusBadge status={c.status} />
                </Link>
              </li>
            ))}
          </ul>
        </Card>

        {/* schedule */}
        <Card className="h-fit min-w-0">
          <div className="font-semibold text-slate-900">Weekly plan</div>
          {!schedule ? (
            <p className="mt-2 text-sm text-slate-500">Set your exam date and weekly hours to get a week-by-week plan.</p>
          ) : (
            <>
              <p className="mt-1 text-xs text-slate-500">
                Updates itself as you finish chapters and take mock exams. Finished chapters drop out; weak ones come back in revision.
              </p>
              {schedule.warning && <div className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">{schedule.warning}</div>}
              {schedule.note && <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">{schedule.note}</div>}
              {schedule.not_covered?.length > 0 && (
                <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                  <div className="font-semibold">Not covered in this plan ({schedule.not_covered.reduce((a, c) => a + c.hours_needed, 0).toFixed(1)} h of study):</div>
                  <ul className="mt-1 list-disc pl-4">
                    {schedule.not_covered.map((c) => <li key={c.topic_id}>{c.chapter}. {c.title} (about {c.hours_needed} h)</li>)}
                  </ul>
                </div>
              )}
              <div className="mt-3 text-xs text-slate-500">{schedule.planned_hours} h planned of the {schedule.available_hours} h you have before the exam (nothing on exam day).</div>
              <ol className="mt-4 space-y-3">
                {schedule.weeks.map((w, i) => (
                  <li key={w.week} className={`rounded-lg border p-3 ${i === 0 ? 'border-brand-300 bg-brand-50/50' : 'border-slate-200'}`}>
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-slate-700">
                        {i === 0 ? 'This week' : `Week ${w.week}`} · {w.days === 1 ? fmtDay(w.starts) : `${fmtDay(w.starts)} – ${fmtDay(w.ends)}`}{w.days < 7 ? ` (${w.days} day${w.days === 1 ? '' : 's'})` : ''}
                      </span>
                      <span className="flex items-center gap-2 text-slate-500">
                        {w.phase === 'revision' && <StatusBadge status="revision" />}
                        {w.hours} h
                      </span>
                    </div>
                    <ul className="mt-2 space-y-1">
                      {w.items.map((it, j) => (
                        <li key={j} className="flex items-start justify-between gap-3 text-sm">
                          <span className="text-slate-700">
                            {it.topic_id ? (
                              <Link to={`/student/path/${code}/${it.topic_id}`} className="hover:text-brand-700 hover:underline">
                                {it.chapter}. {it.title}{it.continued ? ' (continued)' : ''}{it.partial ? ' (part, as time allows)' : ''}
                              </Link>
                            ) : (
                              it.title
                            )}
                            <span className="block text-xs text-slate-400">{it.activity}</span>
                          </span>
                          <span className="shrink-0 text-xs text-slate-500">{it.hours} h</span>
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            </>
          )}
        </Card>
      </div>

      <p className="text-xs text-slate-400">
        How chapters are marked: mock exam {'≥'} 75% = {STATUS.completed.label}; 50–74% = {STATUS.revise.label} (added to revision);
        below 50% = {STATUS.redo.label}. Your latest mock exam counts.
      </p>
    </div>
  )
}

const HOUR_PRESETS = [4, 6, 8, 10, 12, 15]

function PlanSetup({ code, courseName, chapters, settings, error, onGenerate, onCancel }) {
  const minDate = new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10)
  const [examDate, setExamDate] = useState(settings?.exam_date || '')
  const [hours, setHours] = useState(settings?.hours_per_week || 8)
  const totalHours = chapters.reduce((a, c) => a + (c.est_hours || 0), 0)
  const days = examDate ? Math.round((new Date(examDate) - new Date(new Date().toDateString())) / 864e5) : null

  const submit = (e) => {
    e.preventDefault()
    onGenerate(examDate, Number(hours))
  }

  return (
    <Card className="mx-auto max-w-2xl p-8">
      <div className="font-mono text-[11px] uppercase tracking-wider text-mint">{settings ? 'Change your plan' : 'Build your study plan'}</div>
      <h2 className="mt-2 font-serif text-3xl text-slate-900">{code} {courseName}</h2>
      <p className="mt-2 text-sm text-slate-500">
        {chapters.length} chapters · about {Math.round(totalHours)} hours of study. Tell us your exam date and how much time you have each week,
        and EduGreet will build a week-by-week plan with practice and mock exams.
      </p>

      <form onSubmit={submit} className="mt-6 space-y-5">
        <Field label="When is your exam?">
          <input type="date" className={`${inputCls} w-56`} min={minDate} value={examDate} onChange={(e) => setExamDate(e.target.value)} required />
          {days !== null && days >= 7 && <span className="ml-3 text-xs text-slate-500">{days} days · about {Math.ceil(days / 7)} week{Math.ceil(days / 7) === 1 ? '' : 's'}</span>}
        </Field>
        <div>
          <span className="mb-1 block text-sm font-medium text-slate-700">Hours you can study each week</span>
          <div className="flex flex-wrap items-center gap-2">
            {HOUR_PRESETS.map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHours(h)}
                className={`rounded-lg border px-3 py-1.5 text-sm transition ${
                  Number(hours) === h ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 text-slate-700 hover:border-brand-400'
                }`}
              >
                {h} h
              </button>
            ))}
            <input type="number" aria-label="Other hours" className={`${inputCls} w-24`} min={1} max={60} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)} required />
          </div>
        </div>
        <div className="flex items-center gap-3 pt-2">
          <Button type="submit">{settings ? 'Regenerate my plan' : 'Generate my plan'}</Button>
          {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
        </div>
      </form>
      <ErrorBox error={error} />
    </Card>
  )
}

function Generating({ code, steps }) {
  const done = steps.filter((s) => s.status === 'done').length
  return (
    <Card className="mx-auto max-w-2xl p-8">
      <div className="flex items-center gap-3">
        <span className="h-5 w-5 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
        <div>
          <div className="font-serif text-2xl text-slate-900">Building your {code} plan</div>
          <div className="text-xs text-slate-500">This takes a few seconds.</div>
        </div>
      </div>
      <div className="mt-5 h-1 rounded-full bg-slate-100">
        <div className="h-full rounded-full bg-brand-500 transition-all duration-500" style={{ width: `${Math.min(100, (done / 6) * 100)}%` }} />
      </div>
      <ol className="mt-6 space-y-3">
        {steps.map((s) => (
          <li key={s.key} className="fade-up flex gap-3">
            <span className="mt-0.5 w-4 shrink-0 text-center">
              {s.status === 'running' ? (
                <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
              ) : (
                <span className="text-sm text-brand-600">✓</span>
              )}
            </span>
            <span>
              <span className={s.status === 'running' ? 'text-slate-900' : 'text-slate-700'}>{s.label}</span>
              {s.detail && <span className="block font-mono text-[11px] text-slate-500">{s.detail}</span>}
            </span>
          </li>
        ))}
      </ol>
    </Card>
  )
}
