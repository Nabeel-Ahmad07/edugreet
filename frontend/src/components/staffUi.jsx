// Small building blocks shared by the staff and administrator screens.
import { useEffect } from 'react'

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

export function Notice({ tone = 'green', children, onClose }) {
  if (!children) return null
  const cls = { green: 'bg-emerald-50 text-emerald-800', amber: 'bg-amber-50 text-amber-800', red: 'bg-rose-50 text-rose-800' }[tone]
  return (
    <div className={`mb-4 flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm ${cls}`}>
      <span>{children}</span>
      {onClose && <button type="button" onClick={onClose} className="text-xs opacity-70 hover:opacity-100">dismiss</button>}
    </div>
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
export const fmtTime = (iso) => (iso ? new Date(iso + (iso.endsWith('Z') || iso.includes('+') ? '' : 'Z')).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')
export const fmtDay = (iso) => (iso ? new Date(iso + (iso.endsWith('Z') || iso.includes('+') || iso.length === 10 ? '' : 'Z')).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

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
              {m.text}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
