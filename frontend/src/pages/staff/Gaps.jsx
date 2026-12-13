import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, Card, Empty, ErrorBox, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { ConfirmDialog, Notice, Tabs, fmtDay, plural } from '../../components/staffUi'
import { tidyTitle } from './KnowledgeBase'

const CHANNELS = { exam_assistant: 'Exam Assistant', whatsapp: 'WhatsApp', whatsapp_sim: 'WhatsApp (simulator)', voice: 'Voice call', website: 'Website chat', staff_console: 'Staff test', portal: 'Student portal' }
const channelLabel = (c) => CHANNELS[c] || c

const REASONS = [
  { value: 'off_topic', label: 'Off-topic', hint: 'Not about IQSF or the courses (e.g. a cover letter request).' },
  { value: 'duplicate', label: 'Duplicate', hint: 'The same question is already in another report.' },
  { value: 'already_answered', label: 'Already answered', hint: 'The knowledge base or the study notes already cover it.' },
  { value: 'other', label: 'Other', hint: 'Write the reason below.' },
]
const REASON_LABEL = Object.fromEntries(REASONS.map((r) => [r.value, r.label]))

const store = (s) => (s === 'kb' ? 'Institutional KB' : s)

export default function Gaps() {
  const [tab, setTab] = useState('report')
  const [report, setReport] = useState(null)
  const [list, setList] = useState(null)
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [rejecting, setRejecting] = useState(null) // { ids, suggested, answered_in }

  const loadMeta = useCallback(() => api('/api/staff/gaps?status=open').then(setMeta).catch(setError), [])
  const load = useCallback(() => {
    setError(null)
    if (tab === 'report') {
      setReport(null)
      api('/api/staff/gaps/report').then(setReport).catch(setError)
    } else {
      setList(null)
      api(`/api/staff/gaps?status=${tab}`).then((d) => setList(d.items)).catch(setError)
    }
    loadMeta()
  }, [tab, loadMeta])
  useEffect(load, [load])

  const act = async (path, body, done) => {
    setError(null)
    try {
      await api(path, { method: 'POST', body })
      setMsg(done)
      load()
    } catch (e) {
      setError(e)
    }
  }
  const reject = (ids, suggested, answeredIn) => setRejecting({ ids, suggested, answered_in: answeredIn })
  const doReject = async ({ reason, note }) => {
    await api('/api/staff/gaps/reject', { method: 'POST', body: { gap_ids: rejecting.ids, reason, note: note || null, answered_in: rejecting.answered_in || null } })
    setMsg(`Rejected as ${REASON_LABEL[reason].toLowerCase()}. The knowledge base was not changed. You can undo this from the Rejected tab.`)
    load()
  }

  const counts = meta?.counts || {}
  return (
    <>
      <PageHeader
        title="Knowledge Gaps"
        subtitle="Questions the AI could not answer with confidence, grouped into reports. Staff propose an update; the knowledge base only changes after an authorised approver accepts it."
      />
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: 'report', label: 'Gap reports', count: (counts.open || 0) + (counts.proposed || 0) },
        { value: 'proposed', label: 'Awaiting approval', count: counts.proposed },
        { value: 'approved', label: 'Approved', count: counts.approved },
        { value: 'rejected', label: 'Rejected', count: counts.rejected },
      ]} />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />
      {meta && !meta.can_approve && (
        <p className="mb-4 text-xs text-slate-500">You can propose answers. An administrator (or a role with the approval right) accepts or rejects them.</p>
      )}

      {tab === 'report' ? (
        !report ? <Spinner label="Grouping unanswered questions..." /> : !report.clusters.length ? <Empty>No unanswered questions. The knowledge base covered everything asked.</Empty> : (
          <div className="space-y-4">
            <p className="text-sm text-slate-500">{plural(report.total, 'unresolved question')} in {plural(report.clusters.length, 'report')}, largest first.</p>
            {report.clusters.map((c) => <ClusterCard key={c.questions.map((q) => q.id).join('-')} c={c} meta={meta} act={act} reject={reject} />)}
          </div>
        )
      ) : !list ? <Spinner label="Loading..." /> : !list.length ? <Empty>Nothing here.</Empty> : (
        <div className="space-y-3">
          {list.map((g) => (
            <Card key={g.id}>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge tone="brand">{store(g.store)}</Badge><Badge>{channelLabel(g.channel)}</Badge>
                <span className="text-slate-400">asked {fmtDate(g.at)}{g.by ? ` · ${g.status === 'proposed' ? 'proposed' : g.status} by ${g.by}` : ''}</span>
              </div>
              <p className="mt-2 font-medium text-slate-900">{g.question}</p>
              {g.answer && g.status !== 'rejected' && <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">{g.status === 'proposed' ? 'Proposed: ' : 'Added: '}{g.answer}</p>}
              {g.status === 'rejected' && (
                <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
                  Rejected{g.reject_reason ? ` as ${REASON_LABEL[g.reject_reason]?.toLowerCase() || g.reject_reason}` : ''}{g.reject_note ? `: ${g.reject_note}` : ''}
                </p>
              )}
              {g.status === 'proposed' && meta?.can_approve && (
                <div className="mt-3 flex gap-2">
                  <Button onClick={() => act('/api/staff/gaps/approve', { gap_ids: [g.id], title: tidyTitle(g.question) }, 'Approved. The knowledge base now has this answer.')}>Approve</Button>
                  <Button variant="danger" onClick={() => reject([g.id])}>Reject</Button>
                </div>
              )}
              {g.status === 'rejected' && meta?.can_approve && (
                <div className="mt-3">
                  <Button variant="secondary" className="!py-1 text-xs" onClick={() => act('/api/staff/gaps/reopen', { gap_ids: [g.id] }, 'Reopened. The question is back in the gap reports.')}>Undo reject</Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
      <ConfirmDialog open={!!rejecting} onClose={() => setRejecting(null)} onConfirm={doReject} danger confirmLabel="Reject"
        title={`Reject ${rejecting ? plural(rejecting.ids.length, 'question') : ''}?`} reasons={REASONS} defaultReason={rejecting?.suggested || ''}
        needNote={(r) => r === 'other'} notePlaceholder="Reason">
        The knowledge base is not changed. {rejecting?.suggested ? `The AI suggests: ${REASON_LABEL[rejecting.suggested]}.` : ''}
      </ConfirmDialog>
    </>
  )
}

function ClusterCard({ c, meta, act, reject }) {
  const [open, setOpen] = useState(false)
  const proposal = c.questions.find((q) => q.status === 'proposed')?.answer || ''
  const [answer, setAnswer] = useState(proposal)
  const [title, setTitle] = useState(tidyTitle(c.representative))
  const [target, setTarget] = useState(c.stores[0])
  const [ai, setAi] = useState(null) // AI suggestion: { answer, missing, sources }
  const [drafting, setDrafting] = useState(false)
  const [aiError, setAiError] = useState(null)
  const suggest = async () => {
    setDrafting(true)
    setAiError(null)
    try {
      const r = await api('/api/staff/gaps/suggest', { method: 'POST', body: { gap_ids: ids } })
      setAi(r)
      if (r.answer) setAnswer(r.answer)
      if (r.title) setTitle(r.title)
    } catch (e) {
      setAiError(e)
    } finally {
      setDrafting(false)
    }
  }
  const ids = c.questions.map((q) => q.id)
  const multiStore = c.stores.length > 1

  return (
    <Card>
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full flex-wrap items-start justify-between gap-3 text-left">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="red">asked {c.size} time{c.size > 1 ? 's' : ''}</Badge>
            {c.stores.map((s) => <Badge key={s} tone="brand">{store(s)}</Badge>)}
            {c.channels.map((s) => <Badge key={s}>{channelLabel(s)}</Badge>)}
            {c.proposed > 0 && <Badge tone="amber">update proposed</Badge>}
          </div>
          <div className="mt-2 text-slate-900">“{c.representative}”</div>
          <div className="mt-1 text-xs text-slate-500">First asked {fmtDay(c.first_seen)} · last asked {fmtDay(c.last_seen)}</div>
        </div>
        <span className="text-sm text-brand-600">{open ? 'Close' : 'Review'}</span>
      </button>
      {open && (
        <div className="mt-4 border-t border-slate-100 pt-4">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Questions in this report</div>
          <ul className="mt-2 space-y-1.5 text-sm text-slate-700">
            {c.questions.map((q) => (
              <li key={q.id} className="flex gap-2"><span className="text-slate-400">•</span><span className="flex-1">{q.question}</span>
                <span className="shrink-0 text-xs text-slate-400">{Math.round(q.confidence * 100)}% · {channelLabel(q.channel)}</span></li>
            ))}
          </ul>
          {multiStore ? (
            <p className="mt-4 text-xs text-amber-700">These questions come from different knowledge stores. Approve them one by one from the lists instead.</p>
          ) : (meta?.can_propose || meta?.can_approve) && (
            <div className="mt-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="secondary" onClick={suggest} disabled={drafting}>{drafting ? 'Drafting...' : ai ? 'Suggest again' : 'Suggest a fix with AI'}</Button>
                <span className="text-xs text-slate-500">Drafts an answer from staff replies to these questions and the knowledge base. You check it before it is added.</span>
              </div>
              <ErrorBox error={aiError} />
              {ai && <Suggestion ai={ai} />}
              {ai?.recommend === 'reject_off_topic' && meta.can_approve && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
                  <span className="flex-1">This is outside what EduGreet answers (not about IQSF or the courses). Recommended: reject it as off-topic.</span>
                  <Button variant="danger" className="!py-1 text-xs" onClick={() => reject(ids, 'off_topic')}>Reject (off-topic)</Button>
                </div>
              )}
              {ai?.recommend === 'close_answered' && ai.answered_in && meta.can_approve && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
                  <span className="flex-1">Already answered in the {store(ai.answered_in)} {ai.answered_in === 'kb' ? '' : 'notes'}. No new content is needed: re-tag the question to {store(ai.answered_in)} and close it.</span>
                  <Button variant="secondary" className="!py-1 text-xs" onClick={() => act('/api/staff/gaps/reject', { gap_ids: ids, reason: 'already_answered', answered_in: ai.answered_in, note: `Already answered in ${store(ai.answered_in)}` }, `Re-tagged to ${store(ai.answered_in)} and closed as already answered.`)}>
                    Re-tag and close as answered
                  </Button>
                </div>
              )}
              <textarea className={inputCls} rows={3} placeholder="Write the answer that should be added to the knowledge base..." value={answer} onChange={(e) => setAnswer(e.target.value)} />
              {meta.can_approve && (
                <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                  <input className={inputCls} value={title} maxLength={150} onChange={(e) => setTitle(e.target.value)} placeholder="Title for the knowledge base entry" aria-label="Title" />
                  <select className={inputCls} value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Add to">
                    {[...new Set(['kb', ...c.stores, ...(ai?.answered_in ? [ai.answered_in] : [])])].map((s) => <option key={s} value={s}>{s === 'kb' ? 'Institutional KB' : `${s} study material`}</option>)}
                  </select>
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                {meta.can_propose && (
                  <Button variant={meta.can_approve ? 'secondary' : 'primary'} disabled={answer.trim().length < 5}
                    onClick={() => act('/api/staff/gaps/propose', { gap_ids: ids, answer }, 'Update proposed. It now waits for approval.')}>
                    Propose update
                  </Button>
                )}
                {answer.trim().length < 5 && <span className="self-center text-xs text-slate-500">Write the answer first (at least 5 characters).</span>}
                {meta.can_approve && (
                  <>
                    <Button disabled={answer.trim().length < 5} onClick={() => act('/api/staff/gaps/approve', { gap_ids: ids, answer, title: title.trim() || null, store: target }, 'Approved and added to the knowledge base.')}>
                      Approve and add to knowledge base
                    </Button>
                    <Button variant="danger" onClick={() => reject(ids, ai?.recommend === 'reject_off_topic' ? 'off_topic' : null)}>Reject</Button>
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </Card>
  )
}

function Suggestion({ ai }) {
  const used = ai.sources.filter((s) => s.used)
  return (
    <div className="rounded-lg border border-brand-200 bg-brand-50/50 p-3 text-sm">
      {ai.answer ? (
        <p className="text-slate-700">AI draft placed in the box below. Edit it if needed, then propose or approve it.</p>
      ) : (
        <p className="text-slate-700">The AI could not draft an answer from what EduGreet has.</p>
      )}
      {ai.missing && !ai.recommend && <p className="mt-1 text-amber-800">Still missing: {ai.missing}</p>}
      {ai.sources.length > 0 && (
        <details className="mt-2" open={used.some((s) => s.kind === 'staff_reply')}>
          <summary className="cursor-pointer text-xs font-medium text-slate-600">
            Based on {used.length || 'none'} of {plural(ai.sources.length, 'source')} · {plural(ai.sources.filter((s) => s.kind === 'staff_reply').length, 'staff reply', 'staff replies')} found
          </summary>
          <ul className="mt-2 space-y-2">
            {ai.sources.map((s) => (
              <li key={s.n} className={`rounded border px-2 py-1.5 text-xs ${s.used ? 'border-brand-200 bg-white' : 'border-slate-200 bg-white/60 text-slate-500'}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={s.kind === 'staff_reply' ? 'blue' : 'slate'}>{s.kind === 'staff_reply' ? 'staff reply' : 'knowledge base'}</Badge>
                  <span className="font-medium">{s.title}</span>
                  {s.by && <span>by {s.by}</span>}
                  {s.used && <span className="text-brand-700">used</span>}
                </div>
                {s.question && <div className="mt-1 italic">Asked: “{s.question}”</div>}
                <div className="mt-1 line-clamp-3 whitespace-pre-line">{s.text}</div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
