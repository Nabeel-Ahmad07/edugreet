import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { Badge, Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { DateInput, Drawer, FilterBar, Notice, Tabs, fmtDay, label, pkr, plural } from '../../components/staffUi'

// Payment states are status colours, always shown with their text label.
const STATE_TONE = { pending: 'amber', successful: 'green', failed: 'red', expired: 'slate', partially_paid: 'blue', refunded: 'brand' }
const INVOICE_TONE = { paid: 'green', partially_paid: 'blue', unpaid: 'amber', overdue: 'red' }
const title = (s) => { const t = label(s); return t && t !== '—' ? t[0].toUpperCase() + t.slice(1) : t }
const NO_INVOICES = 'No invoices yet. IQSF\'s own fee system is not connected to EduGreet, so invoices are created here by Accounts with "New invoice". Payments then arrive from Neem once it is connected.'
const KIND_TONE = { invoice: 'slate', payment: 'green', adjustment: 'amber', refund: 'brand' }
const MM_LABEL = { amount: 'Amount differs', status: 'Status differs', missing_in_ledger: 'Missing in ledger', missing_in_neem: 'Missing in Neem' }

export default function Payments() {
  const [tab, setTab] = useState('invoices')
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [invoiceId, setInvoiceId] = useState(null)
  const [refundFor, setRefundFor] = useState(null)
  const [version, setVersion] = useState(0)

  const refresh = useCallback(() => {
    api('/api/staff/payments/summary').then(setSummary).catch(setError)
    setVersion((v) => v + 1)
  }, [])
  useEffect(refresh, [refresh])

  const [creating, setCreating] = useState(false)
  const ctx = { setError, setMsg, refresh, version, summary, openInvoice: setInvoiceId, openRefund: setRefundFor }
  return (
    <>
      <PageHeader title="Payments & Reconciliation" subtitle="Invoices, payments, adjustments and refunds from the fee ledger, checked against Neem's transaction records."
        actions={summary?.can_create && <Button onClick={() => setCreating(true)}>New invoice</Button>} />
      {summary && (
        <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Tile label="Billed" value={pkr(summary.billed)} />
          <Tile label="Collected" value={pkr(summary.collected)} hint={summary.billed ? `${Math.round((summary.collected / summary.billed) * 100)}% of billed` : ''} />
          <Tile label="Outstanding" value={pkr(summary.outstanding)} />
          <Tile label="Open mismatches" value={summary.open_mismatches} hint="ledger vs Neem" />
        </div>
      )}
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: 'invoices', label: 'Invoices' },
        { value: 'payments', label: 'Payments' },
        { value: 'ledger', label: 'Fee ledger' },
        { value: 'recon', label: 'Reconciliation', count: summary?.open_mismatches || undefined },
      ]} />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />
      {tab === 'invoices' && <Invoices {...ctx} />}
      {tab === 'payments' && <PaymentList {...ctx} />}
      {tab === 'ledger' && <Ledger {...ctx} />}
      {tab === 'recon' && <Recon {...ctx} />}
      <InvoiceDrawer id={invoiceId} onClose={() => setInvoiceId(null)} {...ctx} />
      <RefundDrawer payment={refundFor} onClose={() => setRefundFor(null)} {...ctx} />
      <Drawer open={creating} onClose={() => setCreating(false)} title="New invoice" width="max-w-md">
        {creating && <NewInvoice onDone={(inv) => { setCreating(false); setMsg(`Invoice ${inv.number} created for ${inv.name}.`); refresh(); setInvoiceId(inv.id) }} />}
      </Drawer>
    </>
  )
}

function Tile({ label: l, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{l}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-900">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  )
}

function Invoices({ setError, version, openInvoice }) {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [rows, setRows] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => {
      const p = new URLSearchParams(Object.entries({ q, status }).filter(([, v]) => v))
      api(`/api/staff/payments/invoices?${p}`).then(setRows).catch(setError)
    }, 250)
    return () => clearTimeout(t)
  }, [q, status, version, setError])
  return (
    <>
      <FilterBar>
        <Field label="Search"><input className={`${inputCls} w-64`} placeholder="Invoice number, name or description" value={q} onChange={(e) => setQ(e.target.value)} /></Field>
        <Field label="Status">
          <select className={`${inputCls} w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any</option>{Object.keys(INVOICE_TONE).map((s) => <option key={s} value={s}>{title(s)}</option>)}
          </select>
        </Field>
      </FilterBar>
      <Card className="overflow-x-auto p-0">
        {!rows ? <div className="p-5"><Spinner label="Loading..." /></div> : !rows.length ? <div className="p-5"><Empty>{q || status ? 'No invoices match.' : NO_INVOICES}</Empty></div> : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">Invoice</th><th>Name</th><th>For</th><th className="text-right">Billed</th><th className="text-right">Paid</th><th className="text-right">Balance</th><th className="pl-4">Status</th><th className="pr-4">Due</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((i) => (
                <tr key={i.id} onClick={() => openInvoice(i.id)} className="cursor-pointer hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-mono text-xs">{i.number}</td>
                  <td>{i.name}</td><td className="text-slate-600">{i.description}</td>
                  <td className="text-right">{pkr(i.billed + i.adjusted)}</td>
                  <td className="text-right">{pkr(i.paid - i.refunded)}</td>
                  <td className="text-right font-medium">{pkr(i.balance)}</td>
                  <td className="pl-4"><Badge tone={INVOICE_TONE[i.status]}>{title(i.status)}</Badge></td>
                  <td className="pr-4 text-xs text-slate-500">{fmtDay(i.due_date)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  )
}

function PaymentTable({ rows, summary, openInvoice, openRefund }) {
  return (
    <table className="w-full text-left text-sm">
      <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">Neem transaction</th><th>Invoice</th><th>Name</th><th className="text-right">Amount</th><th className="pl-4">State</th><th>Method</th><th>Date</th><th className="pr-4" /></tr></thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((p) => (
          <tr key={p.id}>
            <td className="px-4 py-2.5 font-mono text-xs">{p.txn_id}</td>
            <td><button type="button" className="font-mono text-xs text-brand-600 hover:underline" onClick={() => openInvoice(p.invoice_id)}>{p.invoice_number}</button></td>
            <td>{p.name}</td>
            <td className="text-right">{pkr(p.amount)}{p.refunded_amount > 0 && <div className="text-xs text-slate-500">refunded {pkr(p.refunded_amount)}</div>}</td>
            <td className="pl-4"><Badge tone={STATE_TONE[p.state]}>{title(p.state)}</Badge></td>
            <td className="capitalize text-slate-600">{p.method}</td>
            <td className="text-xs text-slate-500">{fmtDay(p.created_at)}</td>
            <td className="pr-4 text-right">
              {summary?.can_refund && p.refundable > 0 && <button type="button" className="text-xs text-brand-600 hover:underline" onClick={() => openRefund(p)}>Refund</button>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function PaymentList({ setError, version, summary, openInvoice, openRefund }) {
  const [state, setState] = useState('')
  const [rows, setRows] = useState(null)
  useEffect(() => {
    api(`/api/staff/payments/list${state ? `?state=${state}` : ''}`).then(setRows).catch(setError)
  }, [state, version, setError])
  return (
    <>
      <FilterBar>
        <Field label="Payment state">
          <select className={`${inputCls} w-44`} value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">All states</option>{Object.keys(STATE_TONE).map((s) => <option key={s} value={s}>{title(s)}</option>)}
          </select>
        </Field>
        {summary && <div className="flex flex-wrap gap-1.5 pb-1.5">{Object.entries(summary.by_state).map(([s, n]) => <Badge key={s} tone={STATE_TONE[s]}>{title(s)} {n}</Badge>)}</div>}
      </FilterBar>
      <Card className="overflow-x-auto p-0">
        {!rows ? <div className="p-5"><Spinner label="Loading..." /></div> : !rows.length ? <div className="p-5"><Empty>No payments yet. Payments appear here when a student pays an invoice through Neem (simulated until the Neem API is connected).</Empty></div> : (
          <PaymentTable rows={rows} summary={summary} openInvoice={openInvoice} openRefund={openRefund} />
        )}
      </Card>
      {summary && !summary.can_refund && <p className="mt-2 text-xs text-slate-500">Refunds need the approval right on payments (System Administrator by default).</p>}
    </>
  )
}

function Ledger({ setError, version, openInvoice }) {
  const [kind, setKind] = useState('')
  const [rows, setRows] = useState(null)
  useEffect(() => {
    api(`/api/staff/payments/ledger${kind ? `?kind=${kind}` : ''}`).then(setRows).catch(setError)
  }, [kind, version, setError])
  return (
    <>
      <FilterBar>
        <Field label="Entry type">
          <select className={`${inputCls} w-40`} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All entries</option>{Object.keys(KIND_TONE).map((k) => <option key={k} value={k}>{title(k)}</option>)}
          </select>
        </Field>
        <span className="pb-2 text-xs text-slate-500">Amounts are from the student's side: charges add, payments subtract.</span>
      </FilterBar>
      <Card className="overflow-x-auto p-0">
        {!rows ? <div className="p-5"><Spinner label="Loading..." /></div> : !rows.length ? <div className="p-5"><Empty>The fee ledger is empty. Every invoice, payment, adjustment and refund is written here as it happens.</Empty></div> : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">Date</th><th>Type</th><th>Invoice</th><th>Name</th><th className="text-right">Amount</th><th className="pl-4">Reference</th><th>Note</th><th className="pr-4">By</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-2 text-xs text-slate-500">{fmtDate(e.at)}</td>
                  <td><Badge tone={KIND_TONE[e.kind]}>{e.kind}</Badge></td>
                  <td><button type="button" className="font-mono text-xs text-brand-600 hover:underline" onClick={() => openInvoice(e.invoice_id)}>{e.invoice_number}</button></td>
                  <td>{e.name}</td>
                  <td className="text-right font-mono">{e.amount > 0 ? '+' : ''}{e.amount.toLocaleString()}</td>
                  <td className="pl-4 font-mono text-xs text-slate-500">{e.reference || ''}</td>
                  <td className="max-w-xs truncate text-slate-600">{e.note}</td>
                  <td className="pr-4 text-xs text-slate-500">{e.actor}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  )
}

function Recon({ setError, setMsg, refresh, version, summary }) {
  const [status, setStatus] = useState('open')
  const [rows, setRows] = useState(null)
  const [notes, setNotes] = useState({})
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    api(`/api/staff/payments/mismatches?status=${status}`).then(setRows).catch(setError)
  }, [status, version, setError])
  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      const r = await api('/api/staff/payments/reconcile', { method: 'POST' })
      setMsg(`Reconciliation checked ${plural(r.checked_payments, 'ledger payment')} against ${plural(r.checked_neem, 'Neem transaction')}: ${plural(r.new_mismatches, 'new mismatch', 'new mismatches')}, ${r.open_mismatches} open.`)
      refresh()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }
  const resolve = async (m) => {
    try {
      await api(`/api/staff/payments/mismatches/${m.id}/resolve`, { method: 'POST', body: { note: notes[m.id] } })
      setMsg(`Mismatch ${m.txn_id} marked as reviewed.`)
      refresh()
    } catch (e) {
      setError(e)
    }
  }
  return (
    <>
      <FilterBar>
        <Field label="Show">
          <select className={`${inputCls} w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="open">Open</option><option value="resolved">Reviewed</option>
          </select>
        </Field>
        {summary?.can_adjust && <Button onClick={run} disabled={busy}>{busy ? 'Checking...' : 'Run reconciliation now'}</Button>}
        {summary?.neem && (
          <span className="pb-2 text-xs text-slate-500">
            Neem: {summary.neem.connected ? 'connected' : 'not connected (simulated data)'} · last reconciled {summary.neem.last_reconciled ? fmtDate(summary.neem.last_reconciled) : 'never'}
          </span>
        )}
      </FilterBar>
      {!rows ? <Spinner label="Loading..." /> : !rows.length ? <Empty>{status !== 'open' ? 'Nothing reviewed yet.'
        : !summary?.payments && !summary?.neem?.transactions ? 'Nothing to reconcile yet: there are no payments in the ledger and no Neem transactions.'
        : !summary?.neem?.last_reconciled ? 'Reconciliation has not been run yet. Click "Run reconciliation now".'
        : `No open mismatches. At the last check (${fmtDate(summary.neem.last_reconciled)}) the ledger and Neem agreed.`}</Empty> : (
        <div className="space-y-3">
          {rows.map((m) => (
            <Card key={m.id}>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge tone="red">{MM_LABEL[m.kind]}</Badge>
                <span className="font-mono text-slate-700">{m.txn_id}</span>
                {m.invoice_number && <span className="font-mono text-slate-500">{m.invoice_number}</span>}
                <span className="text-slate-400">flagged {fmtDate(m.created_at)}</span>
              </div>
              <p className="mt-2 text-sm text-slate-800">{m.detail}</p>
              <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
                <div className="rounded-lg bg-slate-50 px-3 py-2"><span className="text-xs text-slate-500">EduGreet ledger</span><div>{m.ledger_value || 'not recorded'}</div></div>
                <div className="rounded-lg bg-slate-50 px-3 py-2"><span className="text-xs text-slate-500">Neem</span><div>{m.neem_value || 'not recorded'}</div></div>
              </div>
              {m.status === 'open' && summary?.can_adjust ? (
                <div className="mt-3 flex gap-2">
                  <input className={inputCls} placeholder="What did you find / do? e.g. Confirmed with Neem, ledger corrected" value={notes[m.id] || ''} onChange={(e) => setNotes({ ...notes, [m.id]: e.target.value })} />
                  <Button disabled={(notes[m.id] || '').trim().length < 3} onClick={() => resolve(m)}>Mark reviewed</Button>
                </div>
              ) : m.status === 'resolved' && <p className="mt-2 text-sm text-slate-600">Reviewed by {m.resolved_by}: {m.resolution}</p>}
            </Card>
          ))}
        </div>
      )}
    </>
  )
}

function InvoiceDrawer({ id, onClose, setError, setMsg, refresh, version, summary, openRefund }) {
  const [inv, setInv] = useState(null)
  const [adj, setAdj] = useState({ amount: '', reason: '', kind: 'discount' })
  useEffect(() => {
    if (!id) return setInv(null)
    api(`/api/staff/payments/invoices/${id}`).then(setInv).catch(setError)
  }, [id, version, setError])
  const adjust = async () => {
    const amount = Math.abs(Number(adj.amount)) * (adj.kind === 'discount' ? -1 : 1)
    try {
      await api(`/api/staff/payments/invoices/${id}/adjust`, { method: 'POST', body: { amount, reason: adj.reason } })
      setMsg(`Fee adjustment of ${pkr(amount)} applied to ${inv.number}.`)
      setAdj({ amount: '', reason: '', kind: 'discount' })
      refresh()
    } catch (e) {
      setError(e)
    }
  }
  return (
    <Drawer open={!!id} onClose={onClose} title={inv ? `Invoice ${inv.number}` : 'Invoice'} width="max-w-3xl">
      {!inv ? <Spinner label="Loading..." /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="font-medium text-slate-900">{inv.name}</span><span className="text-slate-500">{inv.description}</span>
            <Badge tone={INVOICE_TONE[inv.status]}>{title(inv.status)}</Badge><span className="text-xs text-slate-500">due {fmtDay(inv.due_date)}</span>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            {[['Billed', inv.billed], ['Adjusted', inv.adjusted], ['Paid', inv.paid], ['Refunded', inv.refunded], ['Balance', inv.balance]].map(([l, v]) => (
              <div key={l} className="rounded-lg bg-white px-3 py-2 ring-1 ring-slate-200"><div className="text-xs text-slate-500">{l}</div><div className="font-medium text-slate-900">{pkr(v)}</div></div>
            ))}
          </div>
          <div>
            <div className="mb-2 text-sm font-semibold text-slate-900">Payments</div>
            <Card className="overflow-x-auto p-0">
              {inv.payments.length ? <PaymentTable rows={inv.payments} summary={summary} openInvoice={() => {}} openRefund={openRefund} /> : <div className="p-4 text-sm text-slate-500">No payments yet.</div>}
            </Card>
          </div>
          <div>
            <div className="mb-2 text-sm font-semibold text-slate-900">Ledger history</div>
            <ol className="space-y-2">
              {inv.ledger.map((e) => (
                <li key={e.id} className="flex items-center gap-3 rounded-lg bg-white px-3 py-2 text-sm ring-1 ring-slate-200">
                  <Badge tone={KIND_TONE[e.kind]}>{e.kind}</Badge>
                  <span className="flex-1 text-slate-700">{e.note}{e.reference && <span className="ml-2 font-mono text-xs text-slate-500">{e.reference}</span>}</span>
                  <span className="font-mono">{e.amount > 0 ? '+' : ''}{e.amount.toLocaleString()}</span>
                  <span className="w-28 text-right text-xs text-slate-500">{fmtDay(e.at)} · {e.actor}</span>
                </li>
              ))}
            </ol>
          </div>
          {summary?.can_adjust && (
            <Card>
              <div className="mb-2 text-sm font-semibold text-slate-900">Apply a fee adjustment</div>
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Type">
                  <select className={`${inputCls} w-40`} value={adj.kind} onChange={(e) => setAdj({ ...adj, kind: e.target.value })}>
                    <option value="discount">Discount / waiver</option><option value="charge">Extra charge</option>
                  </select>
                </Field>
                <Field label="Amount (PKR)"><input type="number" min={1} className={`${inputCls} w-32`} value={adj.amount} onChange={(e) => setAdj({ ...adj, amount: e.target.value })} /></Field>
                <Field label="Reason"><input className={`${inputCls} w-56`} placeholder="e.g. Merit scholarship" value={adj.reason} onChange={(e) => setAdj({ ...adj, reason: e.target.value })} /></Field>
                <Button disabled={!Number(adj.amount) || adj.reason.trim().length < 3} onClick={adjust}>Apply</Button>
              </div>
            </Card>
          )}
        </div>
      )}
    </Drawer>
  )
}

function RefundDrawer({ payment, onClose, setError, setMsg, refresh }) {
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  useEffect(() => { if (payment) { setAmount(String(payment.refundable)); setReason('') } }, [payment])
  const submit = async () => {
    try {
      const r = await api(`/api/staff/payments/${payment.id}/refund`, { method: 'POST', body: { amount: Number(amount), reason } })
      setMsg(`Refund ${r.refund_txn} of ${pkr(r.amount)} processed against ${r.original_txn}.`)
      onClose()
      refresh()
    } catch (e) {
      setError(e)
    }
  }
  return (
    <Drawer open={!!payment} onClose={onClose} title="Process a refund" width="max-w-md">
      {payment && (
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">Linked to the original Neem transaction <span className="font-mono text-slate-900">{payment.txn_id}</span> for {payment.name} ({pkr(payment.amount)}). Up to {pkr(payment.refundable)} can be refunded.</p>
          <Field label="Refund amount (PKR)"><input type="number" min={1} max={payment.refundable} className={inputCls} value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
          <Field label="Reason"><input className={inputCls} placeholder="e.g. Withdrew within the refund window" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <Button className="w-full" disabled={!Number(amount) || Number(amount) > payment.refundable || reason.trim().length < 3} onClick={submit}>Refund {pkr(Number(amount) || 0)}</Button>
          <p className="text-xs text-slate-500">The refund is added to the fee ledger and the audit log.</p>
        </div>
      )}
    </Drawer>
  )
}

/** Accounts creates an invoice for a student or applicant (IQSF's fee system is not connected yet). */
function NewInvoice({ onDone }) {
  const [people, setPeople] = useState(null)
  const [q, setQ] = useState('')
  const [f, setF] = useState({ record_id: '', description: '', amount: '', due_date: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => {
      api(`/api/staff/records?${new URLSearchParams(q ? { q } : {})}`).then((d) => setPeople(d.items.filter((r) => r.kind === 'student' || r.kind === 'applicant'))).catch(setError)
    }, 250)
    return () => clearTimeout(t)
  }, [q])
  const amount = Number(f.amount)
  const why = !f.record_id ? 'Choose who the invoice is for.' : f.description.trim().length < 3 ? 'Describe what it is for.'
    : !Number.isInteger(amount) || amount <= 0 ? 'Enter the amount in whole rupees.' : !f.due_date ? 'Enter the due date (DD/MM/YYYY).' : null
  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      onDone(await api('/api/staff/payments/invoices', { method: 'POST', body: { ...f, record_id: Number(f.record_id), amount } }))
    } catch (e) {
      setError(e)
      setBusy(false)
    }
  }
  return (
    <div className="space-y-3">
      <ErrorBox error={error} />
      <Field label="Student or applicant">
        <input className={inputCls} placeholder="Search by name or student ID" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={`${inputCls} mt-2`} size={5} value={f.record_id} onChange={(e) => setF({ ...f, record_id: e.target.value })}>
          {(people || []).map((r) => <option key={r.id} value={r.id}>{r.name}{r.student_id ? ` · ${r.student_id}` : ''} ({r.kind})</option>)}
        </select>
      </Field>
      <Field label="For"><input className={inputCls} placeholder="e.g. CAF-01 course fee, Spring 2027" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Amount (Rs)"><input className={inputCls} inputMode="numeric" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value.replace(/[^\d]/g, '') })} /></Field>
        <Field label="Due date"><DateInput className={inputCls} value={f.due_date} onChange={(v) => setF({ ...f, due_date: v })} /></Field>
      </div>
      <div className="flex items-center gap-3">
        <Button disabled={busy || !!why} onClick={save}>{busy ? 'Creating...' : 'Create invoice'}</Button>
        {why && <span className="text-xs text-slate-500">{why}</span>}
      </div>
      <p className="text-xs text-slate-500">The invoice is added to the fee ledger and the audit log.</p>
    </div>
  )
}
