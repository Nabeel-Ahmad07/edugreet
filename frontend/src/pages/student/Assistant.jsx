import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, apiStream } from '../../api'
import { useAuth } from '../../auth'
import { AnswerText, Badge, ConfidenceBadge, Empty, ErrorBox, Sources, Spinner } from '../../components/ui'
import { MarkForm, MarkedQuestion, MarkingResult } from './MarkAnswer'
import { useMyCourses } from './useCourses'

export default function Assistant() {
  const { user } = useAuth()
  const { courses, error } = useMyCourses()
  const [params, setParams] = useSearchParams()
  const chatId = params.get('chat') ? Number(params.get('chat')) : null
  const [threads, setThreads] = useState([])
  const [thread, setThread] = useState(null)
  const [messages, setMessages] = useState([])
  const [loadingChat, setLoadingChat] = useState(false)
  const [pending, setPending] = useState(null) // { mine, steps, draft, error, running }
  const [courseChoice, setCourseChoice] = useState(params.get('course') || 'auto')
  const [loadErr, setLoadErr] = useState(null)
  const [style, setStyle] = useState('standard') // standard | quick | simple
  const [marking, setMarking] = useState(!!params.get('mark'))
  const [start, setStart] = useState(null)
  const createdHere = useRef(null)
  const endRef = useRef(null)

  const loadThreads = useCallback(() => api('/api/student/chats').then(setThreads).catch(setLoadErr), [])
  useEffect(() => {
    loadThreads()
  }, [loadThreads])

  // open a chat when the URL changes (but not the one this screen just created while streaming)
  useEffect(() => {
    if (!chatId) {
      setThread(null)
      setMessages([])
      return
    }
    if (createdHere.current === chatId) return
    setLoadingChat(true)
    setPending(null)
    api(`/api/student/chats/${chatId}`)
      .then((d) => {
        setThread(d.thread)
        setMessages(d.messages)
      })
      .catch(setLoadErr)
      .finally(() => setLoadingChat(false))
  }, [chatId])

  // personal line and suggestions for the empty screen
  useEffect(() => {
    if (chatId) return
    let live = true
    api(`/api/student/assistant/start?course=${courseChoice}`).then((d) => live && setStart(d)).catch(() => {})
    return () => {
      live = false
    }
  }, [chatId, courseChoice])

  useEffect(() => {
    const last = messages[messages.length - 1]
    const marked = !pending && last?.meta?.marking && document.getElementById(`msg-${last.id}`)
    if (marked) marked.scrollIntoView({ behavior: 'smooth', block: 'start' }) // show the score first
    else endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, pending])

  const newChat = () => {
    createdHere.current = null
    setPending(null)
    setMarking(false)
    setParams({})
  }

  const send = (text) => {
    const message = text.trim()
    if (message) run('/api/student/chats/send', { message, style, course_code: courseChoice }, { content: message, meta: { style } })
  }

  const mark = (body) => {
    setMarking(false)
    run('/api/student/chats/mark', body, { content: '', meta: { kind: 'mark', question: body.question, marks: body.marks, answer: body.answer } })
  }

  // Runs one turn. `mine` is the student's message as shown on screen.
  const run = async (path, body, mine) => {
    if (pending?.running) return
    const started = Date.now()
    setPending({ mine, steps: [], running: true })
    let threadId = thread?.id ?? null
    try {
      await apiStream(path, { ...body, thread_id: threadId }, (ev) => {
        if (ev.type === 'step') {
          setPending((p) => {
            if (!p) return p
            const steps = p.steps.some((s) => s.key === ev.key)
              ? p.steps.map((s) => (s.key === ev.key ? ev : s))
              : [...p.steps, ev]
            return { ...p, steps }
          })
        } else if (ev.type === 'draft') {
          setPending((p) => p && { ...p, draft: ev.text })
        } else if (ev.type === 'thread') {
          setThread(ev.thread)
          setThreads((ts) => [ev.thread, ...ts.filter((t) => t.id !== ev.thread.id)])
          if (!threadId) {
            threadId = ev.thread.id
            createdHere.current = ev.thread.id
            setParams({ chat: String(ev.thread.id) })
          }
        } else if (ev.type === 'message') {
          const seconds = Math.round((Date.now() - started) / 1000)
          setMessages((m) => [
            ...m,
            { id: `s-${ev.message.id}`, role: 'student', ...mine },
            { ...ev.message, meta: { ...ev.message.meta, seconds } },
          ])
          setThreads((ts) => [ev.thread, ...ts.filter((t) => t.id !== ev.thread.id)])
          setPending(null)
        } else if (ev.type === 'error') {
          setPending((p) => ({ ...p, running: false, draft: null, error: ev.detail }))
        }
      })
    } catch (e) {
      setPending((p) => ({ ...p, running: false, draft: null, error: e.message }))
    }
  }

  const rename = async (t) => {
    const title = window.prompt('Rename chat', t.title)
    if (!title?.trim()) return
    const updated = await api(`/api/student/chats/${t.id}`, { method: 'PATCH', body: { title } })
    setThreads((ts) => ts.map((x) => (x.id === t.id ? updated : x)))
    if (thread?.id === t.id) setThread(updated)
  }

  const remove = async (t) => {
    if (!window.confirm(`Delete the chat "${t.title}"? This cannot be undone.`)) return
    await api(`/api/student/chats/${t.id}`, { method: 'DELETE' })
    setThreads((ts) => ts.filter((x) => x.id !== t.id))
    if (thread?.id === t.id) newChat()
  }

  if (error) return <ErrorBox error={error} />
  if (!courses) return <Spinner label="Loading..." />
  if (!courses.length) return <Empty>None of your active courses has study material yet.</Empty>

  const courseName = (code) => courses.find((c) => c.code === code)?.name
  const groups = [
    ...courses.map((c) => ({ code: c.code, name: c.name, items: threads.filter((t) => t.course_code === c.code) })),
    { code: 'other', name: 'All your courses: each question goes to the right one', items: threads.filter((t) => !courses.some((c) => c.code === t.course_code)) },
  ].filter((g) => g.items.length || g.code !== 'other')
  const empty = !chatId && !pending

  return (
    <div className="-mx-8 -my-7 flex h-screen">
      {/* chat list */}
      <aside className="flex w-72 shrink-0 flex-col border-r border-slate-200 bg-white/40">
        <div className="p-3">
          <button
            type="button"
            onClick={newChat}
            className="flex w-full items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-800 transition hover:bg-slate-100"
          >
            <span className="text-lg leading-none text-brand-600">+</span> New chat
          </button>
        </div>
        <div className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
          {groups.map((g) => (
            <div key={g.code}>
              <div className="px-2 font-mono text-[10px] uppercase tracking-wider text-brand-600">{g.code === 'other' ? 'Auto' : g.code}</div>
              <div className="truncate px-2 text-[11px] text-slate-400">{g.name}</div>
              <ul className="mt-1.5 space-y-0.5">
                {g.items.map((t) => (
                  <li key={t.id} className="group relative">
                    <button
                      type="button"
                      onClick={() => {
                        createdHere.current = null
                        setParams({ chat: String(t.id) })
                      }}
                      className={`w-full truncate rounded-lg px-2 py-1.5 pr-12 text-left text-sm transition ${
                        t.id === chatId ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:bg-slate-100/60 hover:text-slate-900'
                      }`}
                      title={t.title}
                    >
                      {t.title}
                    </button>
                    <span className="absolute right-1 top-1/2 hidden -translate-y-1/2 gap-0.5 group-hover:flex">
                      <button type="button" onClick={() => rename(t)} className="rounded px-1 text-xs text-slate-400 hover:text-slate-800" title="Rename">✎</button>
                      <button type="button" onClick={() => remove(t)} className="rounded px-1 text-xs text-slate-400 hover:text-rose-600" title="Delete">✕</button>
                    </span>
                  </li>
                ))}
                {!g.items.length && <li className="px-2 py-1 text-xs text-slate-400">No chats yet</li>}
              </ul>
            </div>
          ))}
        </div>
      </aside>

      {/* conversation */}
      <section className="flex min-w-0 flex-1 flex-col">
        {thread && (
          <header className="flex items-center justify-between gap-3 border-b border-slate-200 px-6 py-3">
            <div className="min-w-0 truncate text-sm font-medium text-slate-800">{thread.title}</div>
            {thread.course_code ? <Badge tone="brand">{thread.course_code} · {courseName(thread.course_code) || 'course'}</Badge> : <Badge tone="slate">Auto · all your courses</Badge>}
          </header>
        )}
        {loadErr && (
          <div className="m-6 space-y-3">
            <ErrorBox error={loadErr} />
            <button type="button" onClick={() => { setLoadErr(null); newChat() }} className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">Start a new chat</button>
          </div>
        )}
        {start?.active_mock && (
          <div className="m-6 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            You have a mock exam in progress ({start.active_mock.course_code}). The Exam Assistant is closed until you submit it.{' '}
            <Link className="font-medium underline" to={`/student/path/${start.active_mock.course_code}/${start.active_mock.topic_id}?tab=test`}>Go to the exam</Link>
          </div>
        )}

        {empty ? (
          <div className="flex flex-1 flex-col items-center justify-center px-6 pb-16">
            <h1 className="text-center text-4xl text-slate-900">What are we studying today, {user?.full_name?.split(' ')[0]}?</h1>
            <p className="mt-2 text-sm text-slate-500">Answers come only from your course material, with sources.</p>
            {start?.lines.map((l) => (
              <p key={l.course} className="mt-1 text-sm text-brand-700"><strong>{l.course}</strong>: {l.text}</p>
            ))}
            <div className="mt-8 w-full max-w-2xl">
              {marking ? (
                <MarkForm courses={courses} courseChoice={courseChoice} startRef={params.get('mark')} onSubmit={mark} onClose={() => setMarking(false)} />
              ) : (
                <>
                  <Composer onSend={send} busy={false} courses={courses} courseChoice={courseChoice} setCourseChoice={setCourseChoice} style={style} setStyle={setStyle} onMark={() => setMarking(true)} autoFocus />
                  <div className="mt-4 flex flex-wrap justify-center gap-2">
                    {start?.questions.map((s) => (
                      <button key={s} type="button" onClick={() => send(s)} className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-brand-400 hover:text-slate-900">
                        {s}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto px-6">
              <div className="mx-auto max-w-3xl space-y-6 py-8">
                {loadingChat && <Spinner label="Opening chat..." />}
                {messages.map((m) => (m.role === 'student' ? <StudentMessage key={m.id} m={m} /> : <AssistantMessage key={m.id} m={m} />))}
                {pending && (
                  <>
                    <StudentMessage m={pending.mine} />
                    <div>
                      <Steps steps={pending.steps} running={pending.running} />
                      {pending.draft && <div className="mt-3"><Typing text={pending.draft} /></div>}
                      {pending.error && <div className="mt-3"><ErrorBox error={pending.error} /></div>}
                    </div>
                  </>
                )}
                <div ref={endRef} />
              </div>
            </div>
            <div className="px-6 pb-5">
              <div className="mx-auto max-w-3xl">
                {marking ? (
                  <MarkForm key={thread?.id} courses={courses} lockedCourse={thread?.course_code} courseChoice={courseChoice} busy={!!pending?.running} onSubmit={mark} onClose={() => setMarking(false)} />
                ) : (
                  <Composer onSend={send} busy={!!pending?.running} courses={courses} lockedCourse={thread?.course_code} courseChoice={courseChoice} setCourseChoice={setCourseChoice} style={style} setStyle={setStyle} onMark={() => setMarking(true)} />
                )}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  )
}

const STYLE_LABEL = { quick: 'Quick answer', simple: 'Explain simply' }

// The answer while it is being written, revealed a few words at a time.
function Typing({ text }) {
  const [shown, setShown] = useState(0)
  const full = useRef(text)
  useEffect(() => {
    full.current = text
  }, [text])
  useEffect(() => {
    const t = setInterval(() => {
      setShown((n) => {
        const left = full.current.length - n
        return left <= 0 ? Math.min(n, full.current.length) : n + Math.max(3, Math.ceil(left / 18))
      })
    }, 30)
    return () => clearInterval(t)
  }, [])
  return <AnswerText text={text.slice(0, shown)} />
}

function StudentMessage({ m }) {
  if (m.meta?.kind === 'mark') return <MarkedQuestion meta={m.meta} />
  return <StudentBubble text={m.content} label={STYLE_LABEL[m.meta?.style]} />
}

function StudentBubble({ text, label }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-slate-100 px-4 py-2.5 text-sm text-slate-900">
        {label && <div className="mb-0.5 text-xs font-semibold text-brand-700">{label}</div>}
        {text}
      </div>
    </div>
  )
}

function AssistantMessage({ m }) {
  const meta = m.meta || {}
  const [showSources, setShowSources] = useState(false)
  return (
    <div id={`msg-${m.id}`} className="scroll-mt-4">
      {meta.steps?.length > 0 && <Steps steps={meta.steps} seconds={meta.seconds} />}
      <div className="mt-3">{meta.marking ? <MarkingResult m={meta.marking} /> : <AnswerText text={m.content} />}</div>
      {meta.personal && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-brand-200 bg-brand-50 px-3 py-2 text-sm text-slate-800">
          <span>{meta.personal.text}</span>
          <Link to={meta.personal.link} className="font-medium text-brand-700 hover:underline">{meta.personal.action} →</Link>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {meta.level && <ConfidenceBadge level={meta.level} value={meta.confidence} />}
        {meta.kind === 'about_you' && <Badge tone="brand">From your study record</Badge>}
        {meta.mode === 'offline' && <Badge>offline mode</Badge>}
        {meta.sources?.length > 0 && (
          <button type="button" onClick={() => setShowSources(!showSources)} className="text-xs text-slate-500 hover:text-slate-900">
            {showSources ? 'Hide sources' : `${meta.sources.filter((s) => s.cited).length || meta.sources.length} source(s)`}
          </button>
        )}
      </div>
      {showSources && <Sources sources={meta.sources} />}
      {meta.removed_claims?.length > 0 && (
        <details className="mt-2 text-xs text-slate-500">
          <summary className="cursor-pointer">{meta.removed_claims.length} unsupported {meta.removed_claims.length === 1 ? "statement" : "statements"} removed by the answer check</summary>
          <ul className="mt-1 list-disc pl-5">{meta.removed_claims.map((c, j) => <li key={j}>{c}</li>)}</ul>
        </details>
      )}
    </div>
  )
}

/* The live "what the assistant is doing" block: its thinking and tool steps. */
function Steps({ steps, running = false, seconds }) {
  const [open, setOpen] = useState(false)
  const current = [...steps].reverse().find((s) => s.status === 'running')
  const expanded = open
  return (
    <div className="rounded-xl border border-slate-200 bg-white/50 text-sm">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left">
        {running ? (
          <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
        ) : (
          <span className="text-brand-600">✓</span>
        )}
        <span className={running ? 'text-slate-800' : 'text-slate-500'}>
          {running ? current?.label || 'Thinking…' : `Worked through ${steps.length} step${steps.length === 1 ? '' : 's'}${seconds ? ` · ${seconds}s` : ''}`}
        </span>
        <span className="ml-auto text-xs text-slate-400">{open ? 'hide' : running ? `show steps (${steps.length})` : 'show'}</span>
      </button>
      {expanded && steps.length > 0 && (
        <ol className="space-y-2 border-t border-slate-200 px-3.5 py-3">
          {steps.map((s) => (
            <li key={s.key} className="flex gap-2.5">
              <span className="mt-0.5 w-4 shrink-0 text-center">
                {s.status === 'running' ? (
                  <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
                ) : (
                  <span className="text-xs text-brand-600">●</span>
                )}
              </span>
              <span>
                <span className="text-slate-800">{s.label}</span>
                {s.detail && <span className="block font-mono text-[11px] text-slate-500">{s.detail}</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

function Composer({ onSend, busy, courses, lockedCourse, courseChoice, setCourseChoice, style, setStyle, onMark, autoFocus }) {
  const [text, setText] = useState('')
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])

  const submit = () => {
    if (!text.trim() || busy) return
    onSend(text)
    setText('')
  }

  return (
    <div className="rounded-2xl border border-slate-300 bg-white p-3 shadow-sm focus-within:border-brand-400">
      <textarea
        ref={ref}
        rows={1}
        autoFocus={autoFocus}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            submit()
          }
        }}
        placeholder={lockedCourse ? 'Ask a follow-up…' : 'Ask a question about your course…'}
        className="w-full resize-none bg-transparent px-1 text-sm text-slate-900 outline-none placeholder:text-slate-400"
      />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {Object.entries(STYLE_LABEL).map(([k, label]) => (
          <button
            key={k}
            type="button"
            aria-pressed={style === k}
            onClick={() => setStyle(style === k ? 'standard' : k)}
            className={`rounded-full border px-2.5 py-1 text-xs transition ${style === k ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-slate-200 text-slate-600 hover:text-slate-900'}`}
          >
            {label}
          </button>
        ))}
        <button type="button" onClick={onMark} className="rounded-full border border-slate-200 px-2.5 py-1 text-xs text-slate-600 transition hover:text-slate-900">
          ✎ Mark my answer
        </button>
      </div>
      <div className="mt-2 flex items-center justify-between gap-3">
        {lockedCourse === null ? (
          <span className="text-xs text-slate-500">Auto: each question goes to the right course</span>
        ) : lockedCourse ? (
          <span className="text-xs text-slate-500">This chat is for <span className="text-brand-600">{lockedCourse}</span>. A question from another of your courses is answered from that course.</span>
        ) : (
          <select
            value={courseChoice}
            onChange={(e) => setCourseChoice(e.target.value)}
            className="rounded-lg border border-slate-200 bg-transparent px-2 py-1 text-xs text-slate-700 outline-none"
          >
            <option value="auto">Auto: pick the course for me</option>
            {courses.map((c) => <option key={c.code} value={c.code}>{c.code} {c.name}</option>)}
          </select>
        )}
        <button
          type="button"
          onClick={submit}
          disabled={busy || !text.trim()}
          className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-white transition hover:bg-brand-700 disabled:opacity-40"
          aria-label="Send"
        >
          {busy ? <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" /> : '↑'}
        </button>
      </div>
    </div>
  )
}
