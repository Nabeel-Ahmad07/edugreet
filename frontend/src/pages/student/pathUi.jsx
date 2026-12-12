// Small pieces shared by the My Study Path pages.
import { Badge } from '../../components/ui'

export const STATUS = {
  completed: { label: 'Completed', tone: 'green' },
  revise: { label: 'Revise later', tone: 'amber' },
  redo: { label: 'Redo', tone: 'red' },
  in_progress: { label: 'In progress', tone: 'blue' },
  not_started: { label: 'Not started', tone: 'slate' },
  revision: { label: 'Revision', tone: 'brand' },
}

export function StatusBadge({ status }) {
  const s = STATUS[status] || STATUS.not_started
  return <Badge tone={s.tone}>{s.label}</Badge>
}

export const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)

export function fmtDay(iso) {
  return new Date(iso + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

// One multiple-choice question. `result` (after marking) has correct_index and optional explanation.
export function McqCard({ index, question, chosen, onChoose, result, disabled, tag }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <span className="font-semibold text-slate-500">Q{index + 1}</span>
        {tag}
        {question.origin === 'generated' && <Badge tone="blue">AI generated</Badge>}
      </div>
      <p className="font-medium text-slate-900">{question.question}</p>
      <div className="mt-3 grid gap-2">
        {question.options.map((o, i) => {
          let cls = 'border-slate-200 hover:border-brand-500 hover:bg-brand-50'
          if (result) {
            if (i === result.correct_index) cls = 'border-emerald-400 bg-emerald-50'
            else if (i === chosen) cls = 'border-rose-400 bg-rose-50'
            else cls = 'border-slate-200 opacity-60'
          } else if (i === chosen) {
            cls = 'border-brand-500 bg-brand-50 ring-1 ring-brand-500'
          }
          return (
            <button
              key={i}
              type="button"
              disabled={disabled || !!result}
              onClick={() => onChoose(i)}
              className={`rounded-lg border px-3 py-2 text-left text-sm transition ${cls}`}
            >
              <span className="mr-2 font-semibold text-slate-500">{String.fromCharCode(65 + i)}.</span>
              {o}
            </button>
          )
        })}
      </div>
      {result && (
        <div className={`mt-3 rounded-lg px-3 py-2 text-sm ${result.is_correct ?? result.correct ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-800'}`}>
          <strong>{result.is_correct ?? result.correct ? 'Correct.' : chosen == null ? 'Not answered.' : 'Not quite.'}</strong>{' '}
          {result.explanation}
        </div>
      )}
    </div>
  )
}
