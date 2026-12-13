// Small building blocks shared by the staff and administrator screens.
import { useEffect, useRef, useState } from 'react'

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="mb-5 flex flex-wrap gap-1 border-b border-slate-200">
      {tabs.map((t) => (
        <button
          key={t.value}
          type="button"
          onClick={() => onChange(t.value)}
          className={`-mb-px border-b-2 px-3.5 py-2 text-sm transition ${
            value === t.value ? 'border-brand-600 font-medium text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          {t.label}
          {t.count != null && <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 text-xs text-slate-600">{t.count}</span>}
          {t.hint && <span className="ml-1.5 text-xs text-slate-500">· {t.hint}</span>}
        </button>
      ))}
    </div>
  )
}

export function Segmented({ options, value, onChange }) {
  return (
    <div className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)}
          className={`rounded-md px-3 py-1 ${value === o.value ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function FilterBar({ children }) {
  return <div className="mb-4 flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-3">{children}</div>
}

export function Drawer({ open, onClose, title, children, width = 'max-w-2xl' }) {
  useEffect(() => {
    if (!open) return
    const k = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/50" onClick={onClose} />
      <div className={`relative flex h-full w-full ${width} flex-col border-l border-slate-200 bg-slate-50 shadow-2xl`}>
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div className="font-serif text-xl text-slate-900">{title}</div>
          <button type="button" onClick={onClose} className="rounded-md px-2 py-1 text-sm text-slate-500 hover:bg-slate-100">Close</button>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
      </div>
    </div>
  )
}

export function Notice({ tone = 'green', children, onClose, autoHide = tone === 'green' ? 6000 : 0 }) {
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    if (!children || !close.current || !autoHide) return
    const t = setTimeout(() => close.current?.(), autoHide)
    return () => clearTimeout(t)
  }, [children, autoHide])
  if (!children) return null
  const cls = { green: 'bg-emerald-50 text-emerald-800', amber: 'bg-amber-50 text-amber-800', red: 'bg-rose-50 text-rose-800' }[tone]
  return (
    <div className={`mb-4 flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm ${cls}`}>
      <span>{children}</span>
      {onClose && <button type="button" onClick={onClose} className="text-xs opacity-70 hover:opacity-100">dismiss</button>}
    </div>
  )
}

// The app's own confirmation dialog (used instead of the browser's confirm()). With `reasons` the person must
// pick one; with `needNote` (true, or a function of the chosen reason) they must also write a short note.
export function ConfirmDialog({ open, title, children, confirmLabel = 'Confirm', danger = false, reasons, needNote,
  notePlaceholder = 'Reason', defaultReason = '', onConfirm, onClose }) {
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  useEffect(() => { if (open) { setReason(defaultReason || ''); setNote(''); setErr(null); setBusy(false) } }, [open, defaultReason])
  useEffect(() => {
    if (!open) return
    const k = (e) => e.key === 'Escape' && !busy && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, busy, onClose])
  if (!open) return null
  const noteNeeded = typeof needNote === 'function' ? needNote(reason) : !!needNote
  const missing = (reasons && !reason) ? 'Choose a reason.' : noteNeeded && note.trim().length < 3 ? 'Write a short reason (at least 3 characters).' : null
  const go = async () => {
    if (missing) return
    setBusy(true)
    setErr(null)
    try {
      await onConfirm({ reason, note: note.trim() })
      onClose()
    } catch (e) {
      setErr(e?.message || String(e))
      setBusy(false)
    }
  }
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/50" onClick={() => !busy && onClose()} />
      <div className="relative w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-2xl">
        <div className="font-serif text-lg text-slate-900">{title}</div>
        {children && <div className="mt-2 text-sm text-slate-600">{children}</div>}
        {reasons && (
          <div className="mt-3 space-y-1.5">
            {reasons.map((r) => (
              <label key={r.value} className="flex cursor-pointer items-start gap-2 text-sm text-slate-700">
                <input type="radio" name="confirm-reason" className="mt-1" checked={reason === r.value} onChange={() => setReason(r.value)} />
                <span>{r.label}{r.hint && <span className="block text-xs text-slate-500">{r.hint}</span>}</span>
              </label>
            ))}
          </div>
        )}
        {(noteNeeded || needNote !== undefined) && (
          <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder={noteNeeded ? notePlaceholder : `${notePlaceholder} (optional)`}
            className="mt-3 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
        )}
        {err && <div className="mt-2 rounded bg-rose-50 px-3 py-2 text-xs text-rose-700">{err}</div>}
        <div className="mt-4 flex items-center justify-end gap-2">
          {missing && <span className="mr-auto text-xs text-slate-500">{missing}</span>}
          <button type="button" disabled={busy} onClick={onClose} className="rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">Cancel</button>
          <button type="button" disabled={busy || !!missing} onClick={go}
            className={`rounded-lg px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50 ${danger ? 'bg-rose-600 hover:bg-rose-700' : 'bg-brand-600 hover:bg-brand-700'}`}>
            {busy ? 'Working...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}

// Info icon with a definition shown on hover or focus.
export function Info({ text }) {
  if (!text) return null
  return (
    <span className="group relative ml-1 inline-flex align-middle" tabIndex={0}>
      <span className="flex h-4 w-4 cursor-help items-center justify-center rounded-full border border-slate-300 text-[10px] font-semibold normal-case text-slate-500">i</span>
      <span className="pointer-events-none absolute left-1/2 top-5 z-30 hidden w-64 -translate-x-1/2 rounded-lg bg-slate-900 px-3 py-2 text-left text-xs font-normal normal-case leading-snug tracking-normal text-white shadow-lg group-hover:block group-focus:block">{text}</span>
    </span>
  )
}

export const CHANNEL = {
  whatsapp: { label: 'WhatsApp', tone: 'green' },
  voice: { label: 'Voice call', tone: 'blue' },
  portal: { label: 'Portal', tone: 'brand' },
}

export const pkr = (v) => (v == null ? '—' : `Rs ${Number(v).toLocaleString()}`)
export const dur = (s) => (s == null ? '' : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`)
export const label = (s) => (s ? String(s).replace(/_/g, ' ') : '—')
// All staff dates are shown in Pakistan time, in one format: 13 Dec 2026, 3:25 AM
const asDate = (iso) => new Date(iso + (iso.endsWith('Z') || /[+-]\d\d:\d\d$/.test(iso) ? '' : 'Z'))
// One format everywhere: 13 Dec 2026, 3:25 AM (Pakistan time)
export const fmtWhen = (iso) => (iso ? `${fmtDay(iso)}, ${fmtTime(iso)}` : '—')
export const fmtTime = (iso) => (iso ? asDate(iso).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Karachi' }) : '')
export const fmtDay = (iso) => {
  if (!iso) return '—'
  if (iso.length === 10) return new Date(iso + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
  return asDate(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Karachi' })
}
export const plural = (n, word, many) => `${n} ${n === 1 ? word : (many || `${word}s`)}`

// Date filter shown as DD/MM/YYYY (never the browser's mm/dd/yyyy); value is an ISO date or ''.
export function DateInput({ value, onChange, className = '' }) {
  const show = (iso) => (iso ? iso.split('-').reverse().join('/') : '')
  const [text, setText] = useState(show(value))
  const [bad, setBad] = useState(false)
  useEffect(() => { setText(show(value)); setBad(false) }, [value])
  const commit = (t) => {
    if (!t.trim()) { setBad(false); onChange(''); return }
    const m = t.trim().match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/)
    const d = m && new Date(Date.UTC(+m[3], +m[2] - 1, +m[1]))
    if (!d || d.getUTCDate() !== +m[1] || d.getUTCMonth() !== +m[2] - 1) { setBad(true); return }
    setBad(false)
    onChange(d.toISOString().slice(0, 10))
  }
  return (
    <input type="text" inputMode="numeric" placeholder="DD/MM/YYYY" value={text} title={bad ? 'Use DD/MM/YYYY, e.g. 13/12/2026' : undefined}
      onChange={(e) => setText(e.target.value)} onBlur={(e) => commit(e.target.value)}
      onKeyDown={(e) => { if (e.key === 'Enter') commit(e.target.value) }}
      className={`${className} ${bad ? '!border-red-400' : ''}`} aria-invalid={bad} />
  )
}

export function Transcript({ messages }) {
  return (
    <ol className="space-y-3">
      {messages.map((m) => {
        if (m.sender === 'system') {
          return <li key={m.id} className="text-center font-mono text-[11px] text-slate-500">— {m.text} · {fmtTime(m.at)} —</li>
        }
        const mine = m.sender !== 'user'
        const who = m.sender === 'user' ? 'Caller / sender' : m.sender === 'ai' ? 'EduGreet AI' : m.name || 'Staff'
        return (
          <li key={m.id} className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-sm ${
              m.sender === 'user' ? 'bg-slate-100 text-slate-800' : m.sender === 'ai' ? 'bg-brand-50 text-slate-800' : 'bg-sky-50 text-slate-800'
            }`}>
              <div className="mb-0.5 text-[11px] font-medium text-slate-500">{who} · {fmtTime(m.at)}</div>
              <div className="whitespace-pre-line">{m.text}</div>
              {m.sender === 'ai' && m.meta && (m.meta.sources?.length > 0 || m.meta.confidence != null) && (
                <details className="mt-1 text-[11px] text-slate-500">
                  <summary className="cursor-pointer">
                    {m.meta.confidence != null ? `confidence ${Math.round(m.meta.confidence * 100)}%` : 'details'}
                    {m.meta.sources?.length ? ` · ${m.meta.sources.length} source${m.meta.sources.length === 1 ? '' : 's'}` : ''}
                    {m.meta.conflicts?.length ? ' · website conflict noted' : ''} (staff only)
                  </summary>
                  <ol className="mt-1 list-decimal space-y-0.5 pl-4">
                    {(m.meta.sources || []).map((s, i) => (
                      <li key={i}>{s.url ? <a href={s.url} target="_blank" rel="noreferrer" className="hover:underline">{s.title}</a> : s.title}</li>
                    ))}
                  </ol>
                </details>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
