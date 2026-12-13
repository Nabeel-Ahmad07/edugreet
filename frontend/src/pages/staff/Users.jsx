import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { Badge, Button, Card, Empty, ErrorBox, Field, PageHeader, Spinner, fmtDate, inputCls } from '../../components/ui'
import { ConfirmDialog, Drawer, Notice, Tabs, label } from '../../components/staffUi'

const ROLE_TONE = { admin: 'brand', staff: 'blue', student: 'slate' }
const SEVERITY_TONE = { critical: 'red', warning: 'amber', info: 'blue' }

export default function Users() {
  const { can } = useAuth()
  const [tab, setTab] = useState('users')
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [alertCount, setAlertCount] = useState(null)
  useEffect(() => {
    if (can('settings:view')) api('/api/admin/alerts').then((a) => setAlertCount(a.length)).catch(() => {})
  }, [can])

  const ctx = { setError, setMsg, canEdit: can('users:update'), canCreate: can('users:create') }
  return (
    <>
      <PageHeader title="Users & Permissions" subtitle="Accounts, roles, department access, the role-permission matrix, system configuration and monitoring alerts. Every change is written to the audit log." />
      <Tabs value={tab} onChange={(t) => { setTab(t); setMsg(null); setError(null) }} tabs={[
        { value: 'users', label: 'Users & roles' },
        { value: 'matrix', label: 'Permission matrix' },
        { value: 'departments', label: 'Department access' },
        ...(can('settings:view') ? [{ value: 'settings', label: 'System configuration' }, { value: 'alerts', label: 'Alerts', count: alertCount || undefined }] : []),
      ]} />
      <Notice onClose={() => setMsg(null)}>{msg}</Notice>
      <ErrorBox error={error} />
      {tab === 'users' && <UsersTab {...ctx} />}
      {tab === 'matrix' && <MatrixTab {...ctx} />}
      {tab === 'departments' && <DepartmentsTab {...ctx} />}
      {tab === 'settings' && <SettingsTab {...ctx} canEdit={can('settings:update')} />}
      {tab === 'alerts' && <AlertsTab setError={setError} />}
    </>
  )
}

const EMPTY = { username: '', full_name: '', email: '', role: 'staff', department: 'Admissions', password: '' }

function UsersTab({ setError, setMsg, canEdit, canCreate }) {
  const { user: me } = useAuth()
  const [data, setData] = useState(null)
  const [role, setRole] = useState('')
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState(EMPTY)
  const [editing, setEditing] = useState(null)
  const [rights, setRights] = useState(null)
  const [toggling, setToggling] = useState(null)
  const load = useCallback(() => api('/api/admin/users').then(setData).catch(setError), [setError])
  useEffect(() => { load() }, [load])

  const call = async (fn, done) => {
    setError(null)
    try {
      await fn()
      setMsg(done)
      load()
      return true
    } catch (e) {
      setError(e)
      return false
    }
  }
  const openEdit = (u) => {
    setEditing({ ...u, password: '' })
    setRights(null)
    api(`/api/admin/users/${u.id}/effective`).then(setRights).catch(() => {})
  }

  if (!data) return <Spinner label="Loading..." />
  const rows = data.users.filter((u) => !role || u.role === role)
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {[['', 'All'], ['admin', 'System Administrators'], ['staff', 'Staff'], ['student', 'Students & Applicants']].map(([v, l]) => (
          <button key={v} type="button" onClick={() => setRole(v)} className={`rounded-full px-3 py-1 text-sm ${role === v ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-600'}`}>
            {l} <span className="opacity-70">{data.users.filter((u) => !v || u.role === v).length}</span>
          </button>
        ))}
        {canCreate && <Button className="ml-auto" onClick={() => setCreating(true)}>New user</Button>}
      </div>
      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase text-slate-500"><tr><th className="px-4 py-2.5">User</th><th>Role</th><th>Department</th><th>Status</th><th>Last sign-in</th><th className="pr-4" /></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((u) => (
              <tr key={u.id} className={u.active ? '' : 'opacity-60'}>
                <td className="px-4 py-2.5"><div className="font-medium text-slate-900">{u.full_name}</div><div className="font-mono text-xs text-slate-500">{u.username}</div></td>
                <td><Badge tone={ROLE_TONE[u.role]}>{data.roles[u.role]}</Badge></td>
                <td>{u.department || '—'}</td>
                <td>{u.status?.startsWith('Withdrawn') ? <Badge tone="amber" title="IQSF lists no active enrolment, so the student portal is closed">Withdrawn</Badge>
                  : u.active ? <Badge tone="green">Active</Badge> : <Badge tone="slate">Deactivated</Badge>}</td>
                <td className="text-xs text-slate-500">{fmtDate(u.last_login)}</td>
                <td className="space-x-3 whitespace-nowrap pr-4 text-right">
                  {canEdit && <button type="button" className="text-xs text-brand-600 hover:underline" onClick={() => openEdit(u)}>Edit</button>}
                  {canEdit && u.id !== me.id && (
                    <button type="button" className={`text-xs hover:underline ${u.active ? 'text-rose-700' : 'text-slate-600'}`}
                      onClick={() => setToggling(u)}>
                      {u.active || u.status?.startsWith('Withdrawn') ? 'Deactivate' : 'Activate'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <ConfirmDialog open={!!toggling} onClose={() => setToggling(null)} danger={toggling?.status !== 'Disabled'}
        title={toggling?.status === 'Disabled' ? `Activate ${toggling?.full_name}?` : `Deactivate ${toggling?.full_name}?`}
        confirmLabel={toggling?.status === 'Disabled' ? 'Activate' : 'Deactivate'}
        onConfirm={() => call(() => api(`/api/admin/users/${toggling.id}/toggle`, { method: 'POST' }), `${toggling.username} ${toggling.status === 'Disabled' ? 're-activated' : 'deactivated'}.`)}>
        {toggling?.status === 'Disabled' ? 'They can sign in again with their existing password.' : 'They are signed out and can no longer sign in until an administrator activates the account again. This is written to the audit log.'}
      </ConfirmDialog>
      <p className="mt-2 text-xs text-slate-500">Withdrawn: IQSF lists no active enrolment for this student, so their portal access is closed automatically; it reopens if IQSF re-enrols them. Students normally sign in with their IQSF account. Student or Applicant accounts created here sign in on the student login with the username as their ID.</p>

      <Drawer open={creating} onClose={() => setCreating(false)} title="New user" width="max-w-md">
        <form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault()
          if (await call(() => api('/api/admin/users', { method: 'POST', body: { ...form, email: form.email || null, department: form.role === 'staff' ? form.department : null } }), `User ${form.username} created.`)) {
            setCreating(false)
            setForm(EMPTY)
          }
        }}>
          <Field label="Role">
            <select className={inputCls} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {Object.entries(data.roles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label={form.role === 'student' ? 'Student / applicant ID' : 'Username'} hint={form.role === 'student' ? 'e.g. APP-2026-0042. Used to sign in.' : undefined}>
            <input className={inputCls} required minLength={3} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          </Field>
          <Field label="Full name"><input className={inputCls} required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
          <Field label="Email"><input type="email" className={inputCls} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
          {form.role === 'staff' && (
            <Field label="Department">
              <select className={inputCls} value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })}>
                {data.departments.map((d) => <option key={d}>{d}</option>)}
              </select>
            </Field>
          )}
          <Field label="Temporary password" hint="At least 8 characters."><input type="password" className={inputCls} required minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
          <Button type="submit" className="w-full">Create user</Button>
        </form>
      </Drawer>

      <Drawer open={!!editing} onClose={() => setEditing(null)} title={editing ? `Edit ${editing.username}` : ''} width="max-w-md">
        {editing && (
          <div className="space-y-3">
            <Field label="Full name"><input className={inputCls} value={editing.full_name} onChange={(e) => setEditing({ ...editing, full_name: e.target.value })} /></Field>
            <Field label="Email"><input className={inputCls} value={editing.email || ''} onChange={(e) => setEditing({ ...editing, email: e.target.value })} /></Field>
            {editing.role !== 'student' ? (
              <Field label="Role" hint={editing.id === me.id ? 'You cannot change your own role.' : undefined}>
                <select className={inputCls} disabled={editing.id === me.id} value={editing.role} onChange={(e) => setEditing({ ...editing, role: e.target.value, department: e.target.value === 'staff' ? editing.department || 'Admissions' : null })}>
                  <option value="admin">System Administrator</option><option value="staff">Staff</option>
                </select>
              </Field>
            ) : <p className="text-xs text-slate-500">Role: Student or Applicant</p>}
            {editing.role === 'staff' && (
              <Field label="Department">
                <select className={inputCls} value={editing.department || ''} onChange={(e) => setEditing({ ...editing, department: e.target.value })}>
                  {data.departments.map((d) => <option key={d}>{d}</option>)}
                </select>
              </Field>
            )}
            <Field label="Reset password" hint="Leave empty to keep the current password."><input type="password" className={inputCls} value={editing.password} onChange={(e) => setEditing({ ...editing, password: e.target.value })} /></Field>
            <Button className="w-full" onClick={async () => {
              const body = { full_name: editing.full_name, email: editing.email || null, role: editing.role, department: editing.department }
              if (editing.password) body.password = editing.password
              if (await call(() => api(`/api/admin/users/${editing.id}`, { method: 'PATCH', body }), `${editing.username} updated.`)) setEditing(null)
            }}>Save</Button>
            {rights && (
              <div className="pt-2">
                <div className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Current rights</div>
                <div className="flex flex-wrap gap-1">{rights.map((r) => <Badge key={r}>{r}</Badge>)}</div>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </>
  )
}

function MatrixTab({ setError, setMsg, canEdit }) {
  const [data, setData] = useState(null)
  const [role, setRole] = useState('staff')
  useEffect(() => { api('/api/admin/permissions').then(setData).catch(setError) }, [setError])
  if (!data) return <Spinner label="Loading..." />
  const toggle = async (resource, action, allowed) => {
    setError(null)
    try {
      const r = await api('/api/admin/permissions', { method: 'PUT', body: { role, resource, action, allowed } })
      setData({ ...data, matrix: r.matrix })
      setMsg(`${allowed ? 'Granted' : 'Removed'} ${action} on ${resource} for ${data.roles[role]}.`)
    } catch (e) {
      setError(e)
    }
  }
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="font-semibold text-slate-900">Rights per role and resource</div>
          <p className="text-xs text-slate-500">Staff rights are also limited to the resources their department works with (see Department access). Student rights are fixed to their own portal.</p>
        </div>
        <div className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm">
          {['admin', 'staff'].map((r) => (
            <button key={r} type="button" onClick={() => setRole(r)} className={`rounded-md px-3 py-1 ${role === r ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}>{data.roles[r]}</button>
          ))}
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-500"><tr><th className="py-2 pr-6">Resource</th>{data.actions.map((a) => <th key={a} className="px-3 text-center">{a}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {Object.entries(data.resources).map(([res, desc]) => (
              <tr key={res}>
                <td className="py-2 pr-6"><div className="font-medium capitalize text-slate-900">{res}</div><div className="text-xs text-slate-500">{desc}</div></td>
                {data.actions.map((a) => {
                  const on = data.matrix[role][res].includes(a)
                  const locked = role === 'admin' && data.locked.includes(`${res}:${a}`)
                  return (
                    <td key={a} className="px-3 text-center">
                      <input type="checkbox" className="h-4 w-4 accent-[var(--color-brand-600)]" aria-label={`${role} ${a} ${res}`}
                        checked={on || locked} disabled={!canEdit || locked} title={locked ? 'Locked so the administrator cannot be locked out' : ''}
                        onChange={(e) => toggle(res, a, e.target.checked)} />
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function DepartmentsTab({ setError, setMsg, canEdit }) {
  const [data, setData] = useState(null)
  useEffect(() => { api('/api/admin/permissions').then(setData).catch(setError) }, [setError])
  if (!data) return <Spinner label="Loading..." />
  const assignable = Object.keys(data.resources).filter((r) => !['users', 'audit', 'settings'].includes(r))
  const toggle = async (dept, res) => {
    const cur = data.departments[dept] || []
    const next = cur.includes(res) ? cur.filter((x) => x !== res) : [...cur, res]
    setError(null)
    try {
      const d = await api('/api/admin/departments', { method: 'PUT', body: { department: dept, resources: next } })
      setData({ ...data, departments: d })
      setMsg(`${dept}: ${cur.includes(res) ? 'removed' : 'added'} ${res}.`)
    } catch (e) {
      setError(e)
    }
  }
  return (
    <Card>
      <div className="mb-4">
        <div className="font-semibold text-slate-900">What each department works with</div>
        <p className="text-xs text-slate-500">A staff member gets the Staff role's rights only on the resources ticked for their department. Records and conversations are further limited to their own department's.</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-500"><tr><th className="py-2 pr-6">Department</th>{assignable.map((r) => <th key={r} className="px-2 text-center">{r}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {Object.keys(data.departments).map((d) => (
              <tr key={d}>
                <td className="py-2.5 pr-6 font-medium text-slate-900">{d}</td>
                {assignable.map((r) => (
                  <td key={r} className="px-2 text-center">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--color-brand-600)]" aria-label={`${d} ${r}`} disabled={!canEdit}
                      checked={(data.departments[d] || []).includes(r)} onChange={() => toggle(d, r)} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function SettingsTab({ setError, setMsg, canEdit }) {
  const [rows, setRows] = useState(null)
  const [draft, setDraft] = useState({})
  useEffect(() => { api('/api/admin/settings').then(setRows).catch(setError) }, [setError])
  if (!rows) return <Spinner label="Loading..." />
  const save = async (key, value) => {
    setError(null)
    try {
      setRows(await api('/api/admin/settings', { method: 'PUT', body: { key, value } }))
      setDraft((d) => { const n = { ...d }; delete n[key]; return n })
      setMsg('Setting saved.')
    } catch (e) {
      setError(e)
    }
  }
  return (
    <Card className="p-0">
      <ul className="divide-y divide-slate-100">
        {rows.map((s) => (
          <li key={s.key} className="flex flex-wrap items-center gap-4 px-5 py-4">
            <div className="min-w-0 flex-1">
              <div className="font-medium text-slate-900">{s.label}</div>
              <div className="text-xs text-slate-500">{s.help}</div>
            </div>
            {s.type === 'bool' ? (
              <button type="button" disabled={!canEdit} onClick={() => save(s.key, !s.value)}
                className={`relative h-6 w-11 rounded-full transition ${s.value ? 'bg-brand-600' : 'bg-slate-300'}`} aria-pressed={s.value} aria-label={s.label}>
                <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${s.value ? 'left-[22px]' : 'left-0.5'}`} />
              </button>
            ) : (
              <div className="flex gap-2">
                <input className={`${inputCls} ${s.type === 'number' ? 'w-28' : 'w-64'}`} disabled={!canEdit} type={s.type === 'number' ? 'number' : 'text'} step="any"
                  value={draft[s.key] ?? s.value} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })} />
                {draft[s.key] !== undefined && String(draft[s.key]) !== String(s.value) && <Button onClick={() => save(s.key, draft[s.key])}>Save</Button>}
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}

function AlertsTab({ setError }) {
  const [rows, setRows] = useState(null)
  const load = useCallback(() => { setRows(null); api('/api/admin/alerts').then(setRows).catch(setError) }, [setError])
  useEffect(() => { load() }, [load])
  if (!rows) return <Spinner label="Checking the system..." />
  return (
    <>
      <div className="mb-3 flex justify-end"><Button variant="secondary" onClick={load}>Check again</Button></div>
      {!rows.length ? <Empty>No alerts. Everything looks healthy.</Empty> : (
        <div className="space-y-3">
          {rows.map((a, i) => (
            <Card key={i} className="flex items-start gap-3">
              <Badge tone={SEVERITY_TONE[a.severity]}>{a.severity === 'critical' ? '⛔ ' : a.severity === 'warning' ? '⚠ ' : 'ℹ '}{a.severity}</Badge>
              <div className="flex-1">
                <div className="font-medium text-slate-900">{a.title}</div>
                <div className="text-sm text-slate-600">{a.detail}</div>
              </div>
              <Badge>{label(a.kind)}</Badge>
            </Card>
          ))}
        </div>
      )}
    </>
  )
}
