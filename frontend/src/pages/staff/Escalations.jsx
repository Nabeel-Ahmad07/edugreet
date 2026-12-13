import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { Badge, Button, Card, Empty, ErrorBox, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { CHANNEL, Notice, Tabs, Transcript, label } from '../../components/staffUi'

const PRIORITY_TONE = { high: 'red', medium: 'amber', low: 'slate' }

export default function Escalations() {
  const { can } = useAuth()
  const [tab, setTab] = useState('open')
  const [rows, setRows] = useState(null)
  const [pending, setPending] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [openRows, setOpenRows] = useState(null) // open escalations, for the tab badge on every tab

  const refreshOpen = useCallback(() => { api('/api/staff/escalations?status=open').then(setOpenRows).catch(() => {}) }, [])
  const load = useCallback(() => {
    setRows(null)
    if (tab === 'pending') api('/api/staff/pending-actions').then(setPending).catch(setError)
    else api(`/api/staff/escalations?status=${tab}`).then((r) => { setRows(r); if (tab === 'open') setOpenRows(r) }).catch(setError)
  }, [tab])
  useEffect(load, [load])
  useEffect(() => { setMsg(null); setError(null) }, [tab]) // a success message belongs to the tab it was shown on
  useEffect(() => { api('/api/staff/pending-actions').then(setPending).catch(() => {}); refreshOpen() }, [refreshOpen])
  const replied = openRows ? openRows.filter((e) => e.status === 'in_progress').length : 0

  const act = async (fn, done) => {
    setError(null)
    try {
      const r = await fn()
      setMsg(typeof done === 'function' ? done(r) : done)
      load()
      refreshOpen()
      api('/api/staff/pending-actions').then(setPending).catch(() => {})
    } catch (e) {
      setError(e)
    }
  }

  return (
    <>
      <PageHeader
        title="Escalations & Pending Actions"
        subtitle="Requests the AI passed to staff because it could not decide the right action, plus everything else waiting for a person."
      />
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: 'open', label: 'Escalation queue', count: openRows?.length, hint: replied ? `${replied} replied, not yet resolved` : undefined },
        { value: 'pending', label: 'Pending actions', count: pending?.length },
        { value: 'resolved', label: 'Resolved' },
      ]} />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />

      {tab === 'pending' ? (
        !pending ? <Spinner label="Loading..." /> : !pending.length ? <Empty>Nothing is waiting. Well done.</Empty> : (
          <Card className="p-0">
            <ul className="divide-y divide-slate-100">
              {pending.map((p, i) => (
                <li key={i} className="flex items-center gap-4 px-5 py-3">
                  <Badge tone={PRIORITY_TONE[p.priority]}>{p.priority}</Badge>
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-slate-900">{p.title}</div>
                    <div className="truncate text-xs text-slate-500">{p.detail}{p.at ? ` · ${fmtDate(p.at)}` : ''}</div>
                  </div>
                  <Badge>{p.kind}</Badge>
                  <Link to={p.link} className="text-sm text-brand-600 hover:underline">Open</Link>
                </li>
              ))}
            </ul>
          </Card>
        )
      ) : !rows ? <Spinner label="Loading..." /> : !rows.length ? <Empty>No {tab === 'open' ? 'open' : 'resolved'} escalations.</Empty> : (
        <div className="space-y-4">
          {rows.map((e) => <EscalationCard key={e.id} e={e} canAct={can('escalations:update')} act={act} />)}
        </div>
      )}
    </>
  )
}

function EscalationCard({ e, canAct, act }) {
  const [reply, setReply] = useState('')
  const [showAll, setShowAll] = useState(e.status !== 'resolved')
  const conv = e.conversation
  const voice = e.channel === 'voice'
  const open = e.status !== 'resolved'

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Badge tone={CHANNEL[e.channel]?.tone}>{CHANNEL[e.channel]?.label || e.channel}</Badge>
        <span className="font-medium text-slate-700">{e.name || e.contact}</span>
        {e.context?.contact_kind && <Badge tone={{ student: 'green', applicant: 'blue', lead: 'amber' }[e.context.contact_kind]}>{e.context.contact_kind === 'student' ? 'IQSF student' : e.context.contact_kind}</Badge>}
        {conv?.simulated && <Badge>simulated</Badge>}
        {e.context?.record_id && <Link to={`/staff/records/${e.context.record_id}`} className="text-brand-600 hover:underline">record</Link>}
        {e.context?.gap_id && <Link to="/staff/gaps" className="text-brand-600 hover:underline">knowledge gap #{e.context.gap_id}</Link>}
        <Badge tone="amber">{e.reason}</Badge>
        {e.department && <Badge>{e.department}</Badge>}
        <Badge tone={e.status === 'open' ? 'red' : e.status === 'in_progress' ? 'blue' : 'green'}>
          {e.status === 'open' ? 'Waiting for staff' : e.status === 'in_progress' ? (voice ? 'Staff on the call' : 'Staff replied · awaiting resolution') : 'Resolved'}
        </Badge>
        <span className="text-slate-400">{fmtDate(e.at)}</span>
      </div>
      <p className="mt-2 text-slate-900">“{e.message}”</p>

      {conv ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
          <button type="button" onClick={() => setShowAll(!showAll)} className="mb-2 text-xs text-brand-600 hover:underline">
            {showAll ? 'Hide' : 'Show'} the conversation ({conv.transcript.length} messages)
          </button>
          {showAll && <div className="max-h-72 overflow-y-auto pr-1"><Transcript messages={conv.transcript} /></div>}
        </div>
      ) : e.context?.steps && (
        <details className="mt-2 text-xs text-slate-500">
          <summary className="cursor-pointer">How the AI handled it</summary>
          <ol className="mt-1 list-decimal pl-5">{e.context.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
        </details>
      )}

      {open && canAct && (
        <div className="mt-3 space-y-2">
          {voice ? (
            <div className="flex flex-wrap gap-2">
              {e.status === 'open' && (
                <Button onClick={() => act(() => api(`/api/staff/escalations/${e.id}/takeover`, { method: 'POST' }), 'You have taken over the call. The caller was told they are being connected to you.')}>
                  Take over the call
                </Button>
              )}
              <Button variant="secondary" onClick={() => act(() => api(`/api/staff/escalations/${e.id}/resolve`, { method: 'POST', body: {} }), 'Escalation resolved and written to the audit log.')}>
                Mark resolved
              </Button>
            </div>
          ) : (
            <>
              <textarea className={inputCls} rows={2} placeholder="Reply on WhatsApp..." value={reply} onChange={(ev) => setReply(ev.target.value)} />
              <div className="flex flex-wrap gap-2">
                <Button disabled={reply.trim().length < 2} onClick={() => act(() => api(`/api/staff/escalations/${e.id}/reply`, { method: 'POST', body: { reply } }), (r) => r?.delivery === 'simulated' ? 'Reply sent. It shows in the Channel Simulator (WhatsApp is simulated until Meta is connected).' : r?.delivery === 'failed' ? 'Reply saved, but WhatsApp could not deliver it. See the integration log.' : 'Reply sent on WhatsApp.').then(() => setReply(''))}>
                  Send reply
                </Button>
                <Button variant="secondary" disabled={e.status === 'open' && reply.trim().length < 2}
                  onClick={() => act(() => api(`/api/staff/escalations/${e.id}/resolve`, { method: 'POST', body: { reply: reply.trim() || null } }), 'Escalation resolved and written to the audit log.').then(() => setReply(''))}>
                  {reply.trim() ? 'Send and mark resolved' : 'Mark resolved'}
                </Button>
              </div>
            </>
          )}
        </div>
      )}
      {!open && (
        <p className="mt-2 text-sm text-slate-600">
          Resolved by {e.resolved_by || 'staff'} {e.resolved_at ? `on ${fmtDate(e.resolved_at)}` : ''}{e.staff_reply ? ` · reply: “${e.staff_reply}”` : ''}
        </p>
      )}
      {open && !canAct && <p className="mt-2 text-xs text-slate-500">Your role can view escalations but not act on them ({label('escalations:update')} needed).</p>}
    </Card>
  )
}
