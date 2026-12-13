export function Button({ variant = 'primary', className = '', ...props }) {
  const styles = {
    primary: 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-200',
    secondary: 'bg-white text-slate-700 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400',
    danger: 'bg-white text-rose-700 border border-rose-200 hover:bg-rose-50',
    ghost: 'text-slate-600 hover:bg-slate-100',
  }
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed ${styles[variant]} ${className}`}
      {...props}
    />
  )
}

export function Card({ className = '', children }) {
  return <div className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</div>
}

export function Badge({ tone = 'slate', children }) {
  const tones = {
    slate: 'bg-slate-100 text-slate-700',
    green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
    amber: 'bg-amber-50 text-amber-800 ring-amber-200',
    red: 'bg-rose-50 text-rose-700 ring-rose-200',
    blue: 'bg-sky-50 text-sky-700 ring-sky-200',
    brand: 'bg-brand-50 text-brand-700 ring-brand-200',
  }
  return (
    <span className={`inline-flex shrink-0 items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ring-transparent ${tones[tone]}`}>
      {children}
    </span>
  )
}

export function Spinner({ label }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
      {label}
    </div>
  )
}

export function ErrorBox({ error }) {
  if (!error) return null
  return <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{String(error.message || error)}</div>
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions}
    </div>
  )
}

export function Stat({ label, value, hint }) {
  return (
    <Card className="p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-900">{value ?? '—'}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </Card>
  )
}

export function ConfidenceBadge({ level, value }) {
  const tone = { high: 'green', medium: 'amber', low: 'red' }[level] || 'slate'
  const label = { high: 'High confidence', medium: 'Medium confidence', low: 'Low confidence' }[level] || level
  return (
    <Badge tone={tone}>
      {label}
      {value != null ? ` · ${Math.round(value * 100)}%` : ''}
    </Badge>
  )
}

export function Empty({ children }) {
  return <div className="rounded-lg border border-dashed border-slate-300 px-4 py-8 text-center text-sm text-slate-500">{children}</div>
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium text-slate-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}

export const inputCls =
  'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100'

export { AnswerText } from './Markdown'

export function Sources({ sources }) {
  if (!sources?.length) return null
  const shown = sources.filter((s) => s.cited).length ? sources.filter((s) => s.cited) : sources.slice(0, 2)
  return (
    <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Sources</div>
      {shown.map((s) => (
        <div key={s.n} className="rounded-lg bg-slate-50 px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-brand-100 px-1.5 font-semibold text-brand-700">{s.n}</span>
            <span className="font-medium text-slate-700">{s.title}</span>
            {s.verified ? (
              <Badge tone="green">Verified</Badge>
            ) : ['study_note', 'sample_note'].includes(s.source_type) ? (
              <Badge tone="blue">Study note</Badge>
            ) : s.source_type === 'own_work' ? (
              <Badge tone="green">Your work</Badge>
            ) : (
              <Badge tone="amber">Website, unconfirmed</Badge>
            )}
            {s.url && (
              <a href={s.url} target="_blank" rel="noreferrer" className="text-brand-600 hover:underline">
                open page
              </a>
            )}
          </div>
          <div className="mt-1 text-slate-500">{s.snippet}</div>
        </div>
      ))}
    </div>
  )
}

// Pakistani style: 13 Dec 2026, 2:06 AM (Pakistan time)
export const fmtDate = (iso) => {
  if (!iso) return '—'
  const d = new Date(iso + (iso.endsWith('Z') || iso.includes('+') ? '' : 'Z'))
  const day = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Karachi' })
  const time = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Karachi' })
  return `${day}, ${time}`
}
export const fmtFee = (v) => (v ? `Rs ${v.toLocaleString()}` : 'Not listed')
