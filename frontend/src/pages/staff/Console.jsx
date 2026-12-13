import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { AnswerText, Badge, Button, Card, ConfidenceBadge, ErrorBox, Field, PageHeader, Sources, Spinner, inputCls } from '../../components/ui'
import { fmtTime } from '../../components/staffUi'

const WA_EXAMPLES = ['What is the fee for CAF-08?', 'Who teaches it?', 'What do I need before CAF Group B?', 'What is my fee status?', 'I want to talk to someone', 'Explain IAS 16 revaluation']
const SENDERS = [
  { label: 'Student · Ali Raza', phone: '+923000001001' },
  { label: 'Student · Bilal Ahmed', phone: '+923000001006' },
]
const KIND = {
  student: { tone: 'green', label: 'IQSF student' },
  applicant: { tone: 'blue', label: 'Applicant' },
  lead: { tone: 'amber', label: 'Lead' },
  new: { tone: 'slate', label: 'New number' },
}
const newNumber = () => '+92300' + String(Math.floor(1000000 + Math.random() * 8999999))

export default function Console() {
  const [phone, setPhone] = useState('+923000001001')
  const [text, setText] = useState('')
  const [view, setView] = useState(null) // contact + conversation from the server
  const [pendingText, setPendingText] = useState(null)
  const [last, setLast] = useState(null) // how the last message was handled
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const endRef = useRef(null)
  const valid = /^\+?\d{10,15}$/.test(phone)

  const load = useCallback(() => {
    if (!valid) return Promise.resolve()
    return api(`/api/channels/whatsapp/thread?phone=${encodeURIComponent(phone)}`).then(setView).catch(() => {})
  }, [phone, valid])

  // Staff replies from the Escalations page appear here on their own, like on a real phone
  useEffect(() => {
    setView(null)
    setLast(null)
    load()
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [load])

  const messages = view?.conversation?.transcript || []
  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [messages.length, pendingText])

  const send = async (msg) => {
    const t = (msg ?? text).trim()
    if (!t || !valid) return
    setText('')
    setError(null)
    setBusy(true)
    setPendingText(t)
    try {
      const r = await api('/api/channels/whatsapp/simulate', { method: 'POST', body: { from_number: phone, text: t } })
      setLast(r)
      await load()
    } catch (e) {
      setError(e)
    } finally {
      setPendingText(null)
      setBusy(false)
    }
  }

  const c = view?.contact
  const k = KIND[c?.kind] || KIND.new
  const esc = view?.escalation
  const closed = view?.conversation?.status === 'closed'
  return (
    <>
      <PageHeader
        title="Channel Simulator"
        subtitle="Send a message as if it came from WhatsApp. It goes through the real pipeline: identify the sender, remember the conversation, detect intent, check permissions, then answer from the knowledge base or escalate to staff. Staff replies from Escalations appear here."
      />
      <div className="grid gap-6 lg:grid-cols-[420px_1fr]">
        <Card className="flex h-[70vh] flex-col bg-ink-950 p-0">
          <div className="flex items-center justify-between gap-2 rounded-t-xl border-b border-cream/10 bg-ink-800 px-4 py-3 text-sm text-cream">
            <div className="min-w-0">
              <div className="font-semibold">IQSF on WhatsApp</div>
              <div className="truncate text-xs text-dust">You are {c?.name && c.kind !== 'new' ? c.name : 'a new contact'} · {view?.number || phone}</div>
            </div>
            <Badge tone={view?.mode === 'meta' ? 'green' : 'slate'}>{view?.mode === 'meta' ? 'Meta connected' : 'Simulated'}</Badge>
          </div>
          <div className="flex-1 space-y-2 overflow-y-auto p-4">
            {!messages.length && !pendingText && (
              <p className="py-10 text-center text-xs text-dust">No messages from this number in the last conversation. Type one below.</p>
            )}
            {messages.map((m) => <Bubble key={m.id} m={m} />)}
            {pendingText && <Bubble m={{ sender: 'user', text: pendingText }} />}
            {busy && <Spinner label="EduGreet is replying..." />}
            {closed && !pendingText && <p className="text-center font-mono text-[11px] text-dust">Your next message starts a new conversation.</p>}
            <div ref={endRef} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send() }} className="flex gap-2 rounded-b-xl bg-white p-3">
            <input className={inputCls} value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a WhatsApp message..." />
            <Button type="submit" disabled={busy || !valid}>Send</Button>
          </form>
        </Card>

        <div className="min-w-0 space-y-4">
          <Card>
            <Field label="Send as (phone number)">
              <input className={`${inputCls} w-60`} value={phone} onChange={(e) => setPhone(e.target.value.trim())} />
            </Field>
            <div className="mt-2 flex flex-wrap gap-2">
              {SENDERS.map((s) => (
                <button key={s.phone} onClick={() => setPhone(s.phone)}
                  className={`rounded-full px-3 py-1 text-sm ${phone === s.phone ? 'bg-brand-100 text-brand-800' : 'bg-slate-100 hover:bg-slate-200'}`}>{s.label}</button>
              ))}
              <button onClick={() => setPhone(newNumber())} className="rounded-full bg-slate-100 px-3 py-1 text-sm hover:bg-slate-200">New number (becomes a lead)</button>
            </div>
            {c && (
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 text-sm">
                <span className="text-slate-500">Who is this:</span>
                <Badge tone={k.tone}>{k.label}</Badge>
                {c.kind === 'new' ? (
                  <span className="text-slate-500">Unknown number. A lead is created when they send a message.</span>
                ) : (
                  <>
                    <span className="font-medium text-slate-900">{c.name}</span>
                    {c.iqsf_student_id && <span className="text-slate-500">{c.iqsf_student_id}</span>}
                    {c.courses?.length ? <span className="text-slate-500">· {c.courses.join(", ")}</span> : c.course_interest && <span className="text-slate-500">· interested in {c.course_interest}</span>}
                    {c.record_id && <Link to={`/staff/records/${c.record_id}`} className="text-brand-600 hover:underline">Open record</Link>}
                  </>
                )}
                {esc && esc.status !== 'resolved' && (
                  <Link to="/staff/escalations"><Badge tone={esc.status === 'open' ? 'red' : 'blue'}>
                    escalation #{esc.id} · {esc.status === 'open' ? 'waiting for staff' : 'staff replied'}
                  </Badge></Link>
                )}
              </div>
            )}
            <div className="mt-4 text-sm font-medium text-slate-700">Example messages</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {WA_EXAMPLES.map((s) => <button key={s} onClick={() => send(s)} disabled={busy} className="rounded-full bg-slate-100 px-3 py-1 text-sm hover:bg-slate-200">{s}</button>)}
            </div>
          </Card>
          <ErrorBox error={error} />
          {last && (
            <Card>
              <div className="text-sm font-semibold text-slate-900">How the last message was handled</div>
              <div className="mt-2 flex flex-wrap gap-2">
                <Badge tone={KIND[last.contact?.kind]?.tone}>{last.contact?.created ? 'new lead created' : KIND[last.contact?.kind]?.label}</Badge>
                <Badge tone="brand">intent: {last.intent}</Badge>
                <Badge tone="blue">route: {last.route}</Badge>
                {last.escalation_id && <Badge tone="amber">escalation #{last.escalation_id}</Badge>}
                {last.kb_result && <ConfidenceBadge level={last.kb_result.level} value={last.kb_result.confidence} />}
              </div>
              <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm text-slate-600">{last.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
              <div className="mt-3 text-xs text-slate-500">Normalised message: <code className="break-all rounded bg-slate-100 px-1">{JSON.stringify(last.normalized)}</code></div>
              {last.kb_result && <Sources sources={last.kb_result.sources} />}
            </Card>
          )}
        </div>
      </div>
    </>
  )
}

function Bubble({ m }) {
  if (m.sender === 'system') {
    return <div className="text-center font-mono text-[11px] text-dust">— {m.text} —</div>
  }
  const me = m.sender === 'user'
  const who = m.sender === 'ai' ? 'IQSF assistant (AI)' : m.sender === 'staff' ? `IQSF staff · ${m.name || 'Staff'}` : null
  return (
    <div className={`flex ${me ? 'justify-end' : 'justify-start'}`}>
      <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm shadow-sm ${me ? 'bg-mint/15 text-cream' : m.sender === 'staff' ? 'bg-sky-50 text-slate-800' : 'bg-white text-slate-800'}`}>
        {who && <div className={`mb-0.5 text-[11px] font-medium ${m.sender === 'staff' ? 'text-sky-700' : 'text-slate-500'}`}>{who}</div>}
        {me ? m.text : <AnswerText text={m.text} />}
        {m.at && <div className={`mt-0.5 text-right text-[10px] ${me ? 'text-dust' : 'text-slate-400'}`}>{fmtTime(m.at)}</div>}
      </div>
    </div>
  )
}
