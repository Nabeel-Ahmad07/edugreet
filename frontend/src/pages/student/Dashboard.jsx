import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { Badge, Card, Empty, ErrorBox, PageHeader, Spinner, fmtDate } from '../../components/ui'

function Bar({ value }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div className="h-full rounded-full bg-brand-500" style={{ width: `${Math.round((value || 0) * 100)}%` }} />
    </div>
  )
}

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    api('/api/student/dashboard').then(setData).catch(setError)
  }, [])

  if (error) return <ErrorBox error={error} />
  if (!data) return <Spinner label="Loading your dashboard..." />

  const active = data.courses.filter((c) => c.status === 'active')
  const inactive = data.courses.filter((c) => c.status !== 'active')
  return (
    <>
      <PageHeader title={`Welcome, ${data.student.name.split(' ')[0]}`} subtitle={`IQSF student ID ${data.student.student_id} · courses from IQSF records`} />
      {!data.courses.length && <Empty>IQSF has no active course enrolment for your account yet. Please contact IQSF.</Empty>}
      <div className="grid gap-4 lg:grid-cols-2">
        {active.map((c) => (
          <Card key={c.code}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-xs font-semibold text-brand-600">{c.code} · {c.stage}{c.group ? ` ${c.group}` : ''}</div>
                <div className="mt-0.5 text-lg font-semibold text-slate-900">{c.name}</div>
                <div className="text-sm text-slate-500">{c.instructors.join(', ')}</div>
              </div>
              {c.has_material ? <Badge tone="green">Assistant ready</Badge> : <Badge tone="amber">Material pending</Badge>}
            </div>
            {c.has_material ? (
              <>
                <div className="mt-5 grid grid-cols-3 gap-3 text-center">
                  <div>
                    <div className="text-xl font-semibold">{Math.round(c.summary.coverage * 100)}%</div>
                    <div className="text-xs text-slate-500">syllabus started</div>
                  </div>
                  <div>
                    <div className="text-xl font-semibold">{c.summary.accuracy == null ? '—' : `${Math.round(c.summary.accuracy * 100)}%`}</div>
                    <div className="text-xs text-slate-500">practice accuracy</div>
                  </div>
                  <div>
                    <div className="text-xl font-semibold">{c.summary.attempts}</div>
                    <div className="text-xs text-slate-500">questions done</div>
                  </div>
                </div>
                <div className="mt-3"><Bar value={c.summary.coverage} /></div>
                <div className="mt-4">
                  <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Chapters that need work</div>
                  {c.summary.weak_topics.length ? (
                    <ul className="mt-2 space-y-1">
                      {c.summary.weak_topics.map((t) => (
                        <li key={t.topic_id}>
                          <Link to={`/student/path/${c.code}/${t.topic_id}`} className="flex flex-wrap items-center gap-2 text-sm hover:underline">
                            <Badge tone="red">{t.title}</Badge>
                            <span className="text-xs text-slate-500">{t.reason}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1 text-sm text-slate-500">None flagged yet. Practice and mock exams will show them.</p>
                  )}
                </div>
                {c.path && (
                  <div className="mt-4 rounded-lg bg-brand-50 px-3 py-2.5 text-sm">
                    <div className="flex items-center justify-between text-xs text-brand-700">
                      <span className="font-semibold uppercase tracking-wide">Next step</span>
                      <span>{c.path.progress.completed}/{c.path.progress.total} chapters completed</span>
                    </div>
                    <div className="mt-1 text-slate-800">{c.path.next_step.text}</div>
                  </div>
                )}
                <div className="mt-5 flex flex-wrap gap-2 text-sm">
                  <Link to={`/student/path?course=${c.code}`} className="rounded-lg bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700">Open study path</Link>
                  <Link to={`/student/assistant?course=${c.code}`} className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium hover:bg-slate-50">Ask a question</Link>
                </div>
              </>
            ) : (
              <p className="mt-4 text-sm text-slate-500">IQSF has not added study material for this course yet. The Exam Assistant will open for it once material is added.</p>
            )}
          </Card>
        ))}
      </div>
      {inactive.length > 0 && (
        <Card className="mt-4">
          <div className="text-sm font-medium text-slate-700">Not active</div>
          {inactive.map((c) => (
            <div key={c.code} className="mt-2 flex items-center justify-between text-sm text-slate-500">
              <span>{c.code} {c.name}</span>
              <Badge>{c.status}</Badge>
            </div>
          ))}
        </Card>
      )}
      <Card className="mt-6">
        <div className="text-sm font-semibold text-slate-900">Your recent questions</div>
        {data.recent_questions.length ? (
          <ul className="mt-3 divide-y divide-slate-100">
            {data.recent_questions.map((q, i) => (
              <li key={i}>
                <Link to={`/student/assistant?chat=${q.thread_id}`} className="-mx-2 flex items-center justify-between gap-4 rounded-md px-2 py-2 text-sm hover:bg-slate-50">
                  <span className="truncate text-slate-700">{q.question}</span>
                  <span className="shrink-0 text-xs text-slate-400">{q.store ? `${q.store} · ` : ''}{fmtDate(q.at)} →</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-slate-500">No questions yet.</p>
        )}
      </Card>
    </>
  )
}
