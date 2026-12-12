import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, Card, Empty, ErrorBox, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { Notice, Tabs, fmtDay } from '../../components/staffUi'

const store = (s) => (s === 'kb' ? 'Institutional KB' : s)

export default function Gaps() {
  const [tab, setTab] = useState('report')
  const [report, setReport] = useState(null)
  const [list, setList] = useState(null)
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)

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
            <p className="text-sm text-slate-500">{report.total} unresolved question(s) in {report.clusters.length} report(s), largest first.</p>
            {report.clusters.map((c, i) => <ClusterCard key={i} c={c} meta={meta} act={act} />)}
          </div>
        )
      ) : !list ? <Spinner label="Loading..." /> : !list.length ? <Empty>Nothing here.</Empty> : (
        <div className="space-y-3">
          {list.map((g) => (
            <Card key={g.id}>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge tone="brand">{store(g.store)}</Badge><Badge>{g.channel}</Badge>
                <span className="text-slate-400">asked {fmtDate(g.at)}{g.by ? ` · ${g.status === 'proposed' ? 'proposed' : g.status} by ${g.by}` : ''}</span>
              </div>
              <p className="mt-2 font-medium text-slate-900">{g.question}</p>
              {g.answer && <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">{g.status === 'proposed' ? 'Proposed: ' : 'Added: '}{g.answer}</p>}
              {g.status === 'proposed' && meta?.can_approve && (
                <div className="mt-3 flex gap-2">
                  <Button onClick={() => act('/api/staff/gaps/approve', { gap_ids: [g.id] }, 'Approved. The knowledge base now has this answer.')}>Approve</Button>
                  <Button variant="danger" onClick={() => act('/api/staff/gaps/reject', { gap_ids: [g.id] }, 'Proposal rejected. The knowledge base was not changed.')}>Reject</Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </>
  )
}

function ClusterCard({ c, meta, act }) {
  const [open, setOpen] = useState(false)
  const proposal = c.questions.find((q) => q.status === 'proposed')?.answer || ''
  const [answer, setAnswer] = useState(proposal)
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
            {c.channels.map((s) => <Badge key={s}>{s}</Badge>)}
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
                <span className="shrink-0 text-xs text-slate-400">{Math.round(q.confidence * 100)}% · {q.channel}</span></li>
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
              <textarea className={inputCls} rows={3} placeholder="Write the answer that should be added to the knowledge base..." value={answer} onChange={(e) => setAnswer(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {meta.can_propose && (
                  <Button variant={meta.can_approve ? 'secondary' : 'primary'} disabled={answer.trim().length < 5}
                    onClick={() => act('/api/staff/gaps/propose', { gap_ids: ids, answer }, 'Update proposed. It now waits for approval.')}>
                    Propose update
                  </Button>
                )}
                {meta.can_approve && (
                  <>
                    <Button disabled={answer.trim().length < 5} onClick={() => act('/api/staff/gaps/approve', { gap_ids: ids, answer }, 'Approved and added to the knowledge base.')}>
                      Approve and add to knowledge base
                    </Button>
                    <Button variant="danger" onClick={() => act('/api/staff/gaps/reject', { gap_ids: ids }, 'Rejected. The knowledge base was not changed.')}>Reject</Button>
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
      {ai.missing && <p className="mt-1 text-amber-800">Still missing: {ai.missing}</p>}
      {ai.sources.length > 0 && (
        <details className="mt-2" open={used.some((s) => s.kind === 'staff_reply')}>
          <summary className="cursor-pointer text-xs font-medium text-slate-600">
            Based on {used.length || 'none'} of {ai.sources.length} source(s) · {ai.sources.filter((s) => s.kind === 'staff_reply').length} staff reply(ies) found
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
