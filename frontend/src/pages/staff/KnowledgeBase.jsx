import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { AnswerText, Badge, Button, Card, ConfidenceBadge, Empty, ErrorBox, Field, PageHeader, Sources, Spinner, inputCls } from '../../components/ui'
import { ConfirmDialog, Drawer, FilterBar, Notice, Tabs, fmtDay, plural } from '../../components/staffUi'

const SOURCE_TONE = { staff_approved: 'green', website: 'amber', study_note: 'blue', sample_note: 'slate' }
const PAGE = 50
const STORE_NAME = (s) => (s === 'kb' ? 'Institutional' : s)
// A tidy title from a question: single spaces, capital first letter, no trailing punctuation.
export const tidyTitle = (q) => {
  const t = (q || '').replace(/\s+/g, ' ').trim().replace(/[?.!\s]+$/, '')
  return t ? t[0].toUpperCase() + t.slice(1) : ''
}

/** Everything the assistants answer from: browse, search, test a question, and manage staff answers. */
export default function KnowledgeBase() {
  const [store, setStore] = useState('kb')
  const [source, setSource] = useState('')
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState(null)
  const [open, setOpen] = useState(null) // id of the entry shown in the drawer, or 'new'
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [conflicts, setConflicts] = useState(null)
  const loadConflicts = useCallback(() => { api('/api/staff/kb/conflicts').then(setConflicts).catch(() => {}) }, [])
  useEffect(loadConflicts, [loadConflicts])

  const load = useCallback(() => {
    if (store === 'conflicts') return
    setError(null)
    const p = new URLSearchParams({ store, offset, limit: PAGE })
    if (source) p.set('source', source)
    if (search) p.set('q', search)
    api(`/api/staff/kb/library?${p}`).then(setData).catch(setError)
  }, [store, source, search, offset])
  useEffect(load, [load])

  useEffect(() => {
    const t = setTimeout(() => { setOffset(0); setSearch(q.trim()) }, 350)
    return () => clearTimeout(t)
  }, [q])

  const changeStore = (s) => { setStore(s); setSource(''); setOffset(0); setData(null) }
  const done = (text) => { setMsg(text); setOpen(null); load() }

  return (
    <>
      <PageHeader
        title="Knowledge Base"
        subtitle="Everything the assistants answer from. Website data and study notes come from files and are read-only here; staff-approved answers can be added, edited and removed."
        actions={data?.can_edit && <Button onClick={() => setOpen('new')}>Add an answer</Button>}
      />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />

      {data && (
        <Tabs value={store} onChange={changeStore}
          tabs={[...data.stores.map((s) => ({ value: s.value, label: `${STORE_NAME(s.value)} (${s.count})` })),
            { value: 'conflicts', label: 'Possible conflicts', count: conflicts?.open }]} />
      )}

      {store === 'conflicts' ? <Conflicts data={conflicts} reload={loadConflicts} /> : <>
      <TryQuestion store={store} />
      <FilterBar>
        <Field label="Search">
          <input className={`${inputCls} w-72`} placeholder="Words in the title or text" value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <Field label="Source">
          <select className={inputCls} value={source} onChange={(e) => { setSource(e.target.value); setOffset(0) }}>
            <option value="">All sources</option>
            {data?.sources.map((s) => <option key={s.value} value={s.value}>{s.label} ({s.count})</option>)}
          </select>
        </Field>
        {data && (
          <span className="pb-2 text-xs text-slate-500">
            {data.stores.find((s) => s.value === store)?.label} · {plural(data.total, 'entry', 'entries')}
          </span>
        )}
      </FilterBar>

      <Card className="overflow-x-auto p-0">
        {!data ? <div className="p-5"><Spinner label="Loading..." /></div> : !data.items.length ? <div className="p-5"><Empty>No entries match.</Empty></div> : (
          <ul className="divide-y divide-slate-100">
            {data.items.map((d) => (
              <li key={d.id}>
                <button type="button" onClick={() => setOpen(d.id)} className="w-full px-4 py-3 text-left hover:bg-slate-50">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-slate-900">{d.title}</span>
                    <Badge tone={SOURCE_TONE[d.source_type]}>{d.source_label}</Badge>
                    {d.verified && <Badge tone="green">Verified</Badge>}
                    <Searchable d={d} />
                  </div>
                  <div className="mt-1 line-clamp-2 text-xs text-slate-500">{d.preview}</div>
                  <div className="mt-1 text-[11px] text-slate-400">#{d.id} · {d.words} words · added {fmtDay(d.created_at)}{d.note ? ` · ${d.note}` : ''}</div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {data && data.total > PAGE && (
        <div className="mt-3 flex items-center gap-3 text-sm">
          <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
          <span className="text-slate-500">{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <Button variant="secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
        </div>
      )}
      </>}
      <Drawer open={open !== null} onClose={() => setOpen(null)} title={open === 'new' ? 'Add an answer' : 'Knowledge base entry'}>
        {open === 'new' ? <EntryForm store={store === 'conflicts' ? 'kb' : store} stores={data?.stores || []} onDone={done} />
          : open !== null && <Entry id={open} canEdit={data?.can_edit} onDone={done} />}
      </Drawer>
    </>
  )
}

function Searchable({ d }) {
  if (!d.chunks) return null
  return d.embedded === d.chunks
    ? <span className="text-[11px] text-slate-400">searchable</span>
    : <span title="The meaning-search index for this entry is added automatically on a later question, once Gemini is available. Keyword search already finds it."
        className="text-[11px] text-amber-600">keyword search only for now</span>
}

function Entry({ id, canEdit, onDone }) {
  const [d, setD] = useState(null)
  const [editing, setEditing] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [error, setError] = useState(null)
  useEffect(() => { setD(null); setEditing(false); api(`/api/staff/kb/library/${id}`).then(setD).catch(setError) }, [id])

  const remove = async () => {
    await api(`/api/staff/kb/library/${id}`, { method: 'DELETE' })
    onDone('Entry removed. The assistants no longer use it.')
  }

  if (error && !d) return <ErrorBox error={error} />
  if (!d) return <Spinner label="Loading..." />
  if (editing) return <EntryForm entry={d} onDone={onDone} />
  return (
    <div className="space-y-4 text-sm">
      <ErrorBox error={error} />
      <div>
        <div className="text-lg font-semibold text-slate-900">{d.title}</div>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <Badge tone={SOURCE_TONE[d.source_type]}>{d.source_label}</Badge>
          {d.verified ? <Badge tone="green">Verified</Badge> : <Badge tone="amber">Not confirmed by IQSF</Badge>}
          <Searchable d={d} />
        </div>
        <div className="mt-2 text-xs text-slate-500">
          #{d.id} · {d.store === 'kb' ? 'Institutional knowledge base' : `${d.store} study material`} · {d.words} words in {d.chunks} search piece{d.chunks === 1 ? '' : 's'} · added {fmtDay(d.created_at)}
          {d.note && <> · {d.note}</>}
        </div>
        {d.source_url && <a href={d.source_url} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs text-brand-600 hover:underline">{d.source_url}</a>}
      </div>
      <Card className="whitespace-pre-wrap text-[13px] leading-relaxed text-slate-700">{d.content}</Card>
      {d.editable ? (
        canEdit ? (
          <div className="flex gap-2">
            <Button onClick={() => setEditing(true)}>Edit</Button>
            <Button variant="danger" onClick={() => setRemoving(true)}>Remove</Button>
            <ConfirmDialog open={removing} danger title="Remove this answer?" confirmLabel="Remove" onConfirm={remove} onClose={() => setRemoving(false)}>
              “{d.title.replace(/^Staff-approved answer:\s*/, '')}” will no longer be used by the assistants, from now on. The full text is kept in the audit log, so it can be added back.
            </ConfirmDialog>
          </div>
        ) : <p className="text-xs text-slate-500">Editing and removing answers needs the knowledge approval right.</p>
      ) : <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-500">Read-only: this entry comes from {d.managed_by}. To change it, change the file and reload, so the change is not lost on the next reload. To add or correct information, add a staff answer instead.</p>}
    </div>
  )
}

function EntryForm({ entry, store, stores = [], onDone }) {
  const [form, setForm] = useState(entry ? null : { question: '', answer: '', title: '', store })
  const [titleTouched, setTitleTouched] = useState(!!entry)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  useEffect(() => {
    if (entry) api(`/api/staff/kb/library/${entry.id}/parts`).then(setForm).catch(setError)
  }, [entry])

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      if (entry) {
        await api(`/api/staff/kb/library/${entry.id}`, { method: 'PATCH', body: { question: form.question, answer: form.answer, title: form.title || null } })
        onDone('Entry updated. The assistants use the new text from now on.')
      } else {
        await api('/api/staff/kb/library', { method: 'POST', body: { ...form, title: form.title || null } })
        onDone(`Answer added to ${form.store === 'kb' ? 'the institutional knowledge base' : `${form.store} study material`}. The assistants can use it from now on.`)
      }
    } catch (e) {
      setError(e)
      setBusy(false)
    }
  }

  if (!form) return error ? <ErrorBox error={error} /> : <Spinner label="Loading..." />
  const why = form.question.trim().length < 5 ? 'Write the question first (at least 5 characters).'
    : form.answer.trim().length < 5 ? 'Write the answer (at least 5 characters).' : null
  const target = entry ? entry.store : form.store
  return (
    <div className="space-y-4">
      <ErrorBox error={error} />
      {!entry && (
        <Field label="Add to" hint={target === 'kb' ? 'Used on WhatsApp, voice and the website.' : `Used by the Exam Assistant for ${target}. Labelled as a staff-added answer, not part of the study notes.`}>
          <select className={inputCls} value={form.store} onChange={(e) => setForm({ ...form, store: e.target.value })}>
            {(stores.length ? stores : [{ value: 'kb' }]).map((s) => (
              <option key={s.value} value={s.value}>{s.value === 'kb' ? 'Institutional knowledge base' : `${s.value} study material`}</option>
            ))}
          </select>
        </Field>
      )}
      <Field label="Question" hint="Write it the way a student would ask. For example: Is there a hostel at IQSF?">
        <input className={inputCls} value={form.question} onChange={(e) => setForm({ ...form, question: e.target.value, title: titleTouched ? form.title : tidyTitle(e.target.value) })} />
      </Field>
      <Field label="Title" hint="Shown in this list. Suggested from the question; correct any typos.">
        <input className={inputCls} value={form.title || ''} placeholder={tidyTitle(form.question)} maxLength={150}
          onChange={(e) => { setTitleTouched(true); setForm({ ...form, title: e.target.value }) }} />
      </Field>
      <Field label="Answer" hint="Only facts you are sure of. The assistants repeat this as confirmed information.">
        <textarea className={inputCls} rows={8} value={form.answer} onChange={(e) => setForm({ ...form, answer: e.target.value })} />
      </Field>
      <div className="flex items-center gap-3">
        <Button disabled={busy || !!why} onClick={save}>
          {busy ? 'Saving...' : entry ? 'Save changes' : 'Add to knowledge base'}
        </Button>
        {why && <span className="text-xs text-slate-500">{why}</span>}
      </div>
    </div>
  )
}

function TryQuestion({ store }) {
  const [q, setQ] = useState('')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  useEffect(() => { setRes(null) }, [store])
  const ask = async () => {
    setBusy(true)
    setError(null)
    try {
      setRes(await api('/api/staff/kb/ask', { method: 'POST', body: { question: q.trim(), store } }))
    } catch (e) {
      setError(e)
    }
    setBusy(false)
  }
  return (
    <Card className="mb-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Test a question">
          <input className={`${inputCls} w-96 max-w-full`} placeholder="e.g. What is the fee for CAF-08?" value={q}
            onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && q.trim().length > 2 && ask()} />
        </Field>
        <Button disabled={busy || q.trim().length < 3} onClick={ask}>{busy ? 'Asking...' : 'Ask'}</Button>
        <span className="pb-2 text-xs text-slate-500">Shows the answer the assistant would give from this store, and which entries it used.</span>
      </div>
      <ErrorBox error={error} />
      {res && (
        <div className="mt-4 border-t border-slate-100 pt-3 text-sm">
          <div className="mb-2"><ConfidenceBadge level={res.level} value={res.confidence} /></div>
          <AnswerText text={res.answer} />
          <Sources sources={res.sources} />
        </div>
      )}
    </Card>
  )
}

const KIND = { title: 'Different course titles', fee: 'Different fees', sections: 'Same course, several pages', page_text: 'Page text does not match the course' }
const SEV_TONE = { high: 'red', medium: 'amber', low: 'slate' }

/** Possible conflicts in the website data: listed for staff to check with IQSF. Nothing here edits the knowledge base. */
function Conflicts({ data, reload }) {
  const [show, setShow] = useState('open')
  const [act, setAct] = useState(null) // { item, status }
  if (!data) return <Spinner label="Checking the website data..." />
  const items = data.items.filter((c) => (show === 'all' ? true : c.status === show))
  const save = async ({ note }) => {
    await api('/api/staff/kb/conflicts', { method: 'POST', body: { key: act.item.key, status: act.status, note: note || null } })
    reload()
  }
  return (
    <>
      <p className="mb-3 text-sm text-slate-500">
        Found by comparing the website's course pages. While a title or fee conflict is open, the assistants list each course
        separately, mention the difference and lower their confidence instead of merging the pages. Marking one resolved records
        what IQSF confirmed; it does not change the knowledge base.
      </p>
      <div className="mb-3 flex gap-2 text-sm">
        {['open', 'resolved', 'ignored', 'all'].map((s) => (
          <button key={s} type="button" onClick={() => setShow(s)}
            className={`rounded-full px-3 py-1 ${show === s ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`}>
            {s[0].toUpperCase() + s.slice(1)} ({s === 'all' ? data.items.length : data.items.filter((c) => c.status === s).length})
          </button>
        ))}
      </div>
      {!items.length ? <Empty>{show === 'open' ? 'No open conflicts.' : 'Nothing here.'}</Empty> : (
        <div className="space-y-3">
          {items.map((c) => (
            <Card key={c.key}>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge tone={SEV_TONE[c.severity]}>{c.severity}</Badge>
                <Badge tone="brand">{c.code}</Badge>
                <span className="font-medium text-slate-700">{KIND[c.kind] || c.kind}</span>
                {c.status !== 'open' && <Badge tone={c.status === 'resolved' ? 'green' : 'slate'}>{c.status}{c.reviewed_by ? ` by ${c.reviewed_by}` : ''}</Badge>}
              </div>
              <p className="mt-2 text-sm text-slate-800">{c.summary}</p>
              <ul className="mt-2 space-y-1 text-xs text-slate-600">
                {c.entries.map((e, i) => (
                  <li key={i}>
                    “{e.title}” · {e.teachers?.length ? e.teachers.join(', ') : 'teacher not stated'}{e.fee ? ` · ${e.fee}` : ''}
                    {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer" className="text-brand-600 hover:underline">page</a></>}
                  </li>
                ))}
              </ul>
              {c.note && <p className="mt-2 rounded bg-slate-50 px-3 py-2 text-xs text-slate-600">Note: {c.note}</p>}
              {data.can_edit && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {c.status !== 'resolved' && <Button variant="secondary" className="!py-1 text-xs" onClick={() => setAct({ item: c, status: 'resolved' })}>Mark resolved</Button>}
                  {c.status !== 'ignored' && <Button variant="ghost" className="!py-1 text-xs" onClick={() => setAct({ item: c, status: 'ignored' })}>Not a problem</Button>}
                  {c.status !== 'open' && <Button variant="ghost" className="!py-1 text-xs" onClick={() => setAct({ item: c, status: 'open' })}>Reopen</Button>}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
      <ConfirmDialog open={!!act} onClose={() => setAct(null)} onConfirm={save}
        title={act?.status === 'resolved' ? 'Mark this conflict resolved' : act?.status === 'ignored' ? 'Mark as not a problem' : 'Reopen this conflict'}
        confirmLabel={act?.status === 'resolved' ? 'Mark resolved' : act?.status === 'ignored' ? 'Confirm' : 'Reopen'}
        needNote={act?.status === 'resolved'} notePlaceholder={act?.status === 'resolved' ? 'What did IQSF confirm? e.g. Two different courses: CAF-06 is Corporate Reporting…' : 'Note'}>
        {act?.item.summary}
      </ConfirmDialog>
    </>
  )
}
