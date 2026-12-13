import { Fragment, useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, Card, ErrorBox, Field, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { DateInput, FilterBar, label } from '../../components/staffUi'

const PAGE = 50

const TONE = { allowed: 'green', denied: 'red', failed: 'amber' }
const EMPTY = { actor: '', action: '', outcome: '', date_from: '', date_to: '' }

export default function Audit() {
  const [data, setData] = useState(null)
  const [offset, setOffset] = useState(0)
  const [f, setF] = useState(EMPTY)
  const [actions, setActions] = useState([])
  const [chain, setChain] = useState(null)
  const [open, setOpen] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => { api('/api/admin/audit/actions').then(setActions).catch(() => {}) }, [])
  const load = useCallback(() => {
    const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v))
    p.set('paged', 'true')
    p.set('offset', offset)
    p.set('limit', PAGE)
    api(`/api/admin/audit?${p}`).then(setData).catch(setError)
  }, [f, offset])
  const rows = data?.items
  useEffect(() => {
    const t = setTimeout(load, 250)
    return () => clearTimeout(t)
  }, [load])
  const set = (k) => (e) => { setOffset(0); setF({ ...f, [k]: e?.target ? e.target.value : e }) }

  return (
    <>
      <PageHeader
        title="Audit Log"
        subtitle="Data access, role and permission changes, AI actions and system operations. Entries are read-only: each one is chained to the previous with a hash, so any change made outside the app is detected."
        actions={<Button variant="secondary" onClick={() => api('/api/admin/audit/verify').then(setChain).catch(setError)}>Verify log integrity</Button>}
      />
      {chain && (
        <div className={`mb-4 rounded-lg px-4 py-3 text-sm ${chain.valid ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-800'}`}>
          {chain.valid ? `✓ Integrity check passed: all ${chain.checked} entries are unchanged.` : `✗ Integrity check FAILED at entry #${chain.broken_at_id}.`}
        </div>
      )}
      <ErrorBox error={error} />
      <FilterBar>
        <Field label="User"><input className={`${inputCls} w-44`} placeholder="Username" value={f.actor} onChange={set('actor')} /></Field>
        <Field label="Action">
          <select className={`${inputCls} w-52`} value={f.action} onChange={set('action')}>
            <option value="">All actions</option>{actions.map((a) => <option key={a} value={a}>{label(a)}</option>)}
          </select>
        </Field>
        <Field label="Outcome">
          <select className={`${inputCls} w-36`} value={f.outcome} onChange={set('outcome')}>
            <option value="">All</option><option value="allowed">Allowed</option><option value="denied">Denied</option><option value="failed">Failed</option>
          </select>
        </Field>
        <Field label="From"><DateInput className={`${inputCls} w-36`} value={f.date_from} onChange={set('date_from')} /></Field>
        <Field label="To"><DateInput className={`${inputCls} w-36`} value={f.date_to} onChange={set('date_to')} /></Field>
        {Object.values(f).some(Boolean) && <button type="button" className="pb-2 text-sm text-brand-600 hover:underline" onClick={() => { setOffset(0); setF(EMPTY) }}>Clear</button>}
      </FilterBar>
      {!rows ? <Spinner label="Loading..." /> : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">Time</th><th>User</th><th>Action</th><th>Resource</th><th>Outcome</th><th className="pr-4">Hash</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <Fragment key={r.id}>
                  <tr onClick={() => setOpen(open === r.id ? null : r.id)} className="cursor-pointer hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-2 text-xs text-slate-500">{fmtDate(r.at)}</td>
                    <td>{r.actor} <span className="text-xs text-slate-400">({r.role})</span></td>
                    <td>{label(r.action)}</td>
                    <td className="max-w-xs truncate text-slate-600">{r.resource}</td>
                    <td><Badge tone={TONE[r.outcome]}>{r.outcome}</Badge></td>
                    <td className="pr-4 font-mono text-xs text-slate-400">{r.hash}</td>
                  </tr>
                  {open === r.id && (
                    <tr><td colSpan={6} className="bg-slate-50 px-4 py-2 font-mono text-xs text-slate-600">{JSON.stringify(r.detail)}</td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
            <span>
              {data.total ? `Showing ${data.offset + 1}–${data.offset + rows.length} of ${data.total} entr${data.total === 1 ? 'y' : 'ies'}` : 'No entries match.'}
              {' '}Times are Pakistan time. Click a row for details. Entries cannot be edited or deleted.
            </span>
            <span className="flex gap-2">
              <Button variant="secondary" className="!px-3 !py-1 text-xs" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
              <Button variant="secondary" className="!px-3 !py-1 text-xs" disabled={data.offset + rows.length >= data.total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
            </span>
          </div>
        </Card>
      )}
    </>
  )
}
