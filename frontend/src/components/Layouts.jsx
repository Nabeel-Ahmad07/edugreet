import { useEffect, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { Icon } from './site'

export function Logo({ subtitle = 'IQ School of Finance' }) {
  return (
    <Link to="/" className="block leading-tight">
      <span className="block font-serif text-2xl tracking-tight text-cream">edugreet</span>
      {subtitle && <span className="mt-0.5 block font-mono text-[10px] uppercase tracking-wider text-dust">{subtitle}</span>}
    </Link>
  )
}

export { PublicLayout } from './site'

const STUDENT_NAV = [
  { to: '/student', label: 'Dashboard', end: true, icon: 'layout' },
  { to: '/student/assistant', label: 'Exam Assistant', icon: 'chat' },
  { to: '/student/path', label: 'My Study Path', icon: 'route' },
]

export const STAFF_NAV = [
  { to: '/staff/conversations', label: 'Conversations', perm: 'conversations:view', icon: 'chat' },
  { to: '/staff/records', label: 'Leads & Records', perm: 'records:view', icon: 'grad' },
  { to: '/staff/escalations', label: 'Escalations', perm: 'escalations:view', icon: 'support' },
  { to: '/staff/knowledge', label: 'Knowledge Base', perm: 'knowledge:view', icon: 'database' },
  { to: '/staff/gaps', label: 'Knowledge Gaps', perm: 'knowledge:view', icon: 'spark' },
  { to: '/staff/mock-exams', label: 'Mock Exams', perm: 'knowledge:view', icon: 'shield' },
  { to: '/staff/analytics', label: 'Analytics', perm: 'analytics:view', icon: 'layout' },
  { to: '/staff/reports', label: 'Reports', perm: 'reports:view', icon: 'book' },
  { to: '/staff/payments', label: 'Payments', perm: 'payments:view', icon: 'card' },
  { to: '/staff/audit', label: 'Audit Log', perm: 'audit:view', icon: 'shield' },
  { to: '/staff/users', label: 'Users & Permissions', perm: 'users:view', icon: 'user' },
  { to: '/staff/console', label: 'Channel Simulator', perm: 'conversations:create', icon: 'channels' },
]

// /staff opens the first screen the signed-in staff member is allowed to use.
export function StaffHome() {
  const { can } = useAuth()
  const first = STAFF_NAV.find((i) => can(i.perm))
  if (first) return <Navigate to={first.to} replace />
  return <div className="text-sm text-slate-500">Your account has no screens assigned yet. Ask the System Administrator to give your department access.</div>
}

const COLLAPSE_KEY = 'edugreet_sidebar_collapsed'

export function PortalLayout({ kind }) {
  const { user, logout, can } = useAuth()
  const navigate = useNavigate()
  const items = kind === 'student' ? STUDENT_NAV : STAFF_NAV.filter((i) => can(i.perm))
  const roleLabel = { student: 'Student', staff: `Staff · ${user?.department || ''}`, admin: 'System Administrator' }[user?.role]
  // the sidebar folds into a thin rail (remembered on this device)
  const canCollapse = true
  const [collapsed, setCollapsed] = useState(() => canCollapse && localStorage.getItem(COLLAPSE_KEY) === '1')
  const toggle = () => {
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSE_KEY, c ? '0' : '1')
      return !c
    })
  }
  const signOut = () => {
    logout()
    navigate('/login')
  }
  const initials = (user?.full_name || '?').split(' ').map((w) => w[0]).slice(0, 2).join('')

  // dark page background behind the portal too (matches the public site)
  useEffect(() => {
    document.documentElement.style.background = '#17120e'
    return () => {
      document.documentElement.style.background = ''
    }
  }, [])

  return (
    <div className="portal flex min-h-screen">
      {/* sticky and screen-high, so the account box always sits at the bottom of the screen */}
      <aside
        className={`sticky top-0 flex h-screen shrink-0 flex-col border-r border-cream/10 bg-ink-900 py-6 text-sand transition-[width] duration-200 ${
          collapsed ? 'w-16 px-2' : 'w-64 px-4'
        }`}
      >
        <div className={`flex items-start ${collapsed ? 'justify-center' : 'justify-between px-3'}`}>
          {!collapsed && <Logo />}
          {canCollapse && (
            <button
              type="button"
              onClick={toggle}
              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-dust transition hover:bg-cream/5 hover:text-cream"
              title={collapsed ? 'Open sidebar' : 'Close sidebar'}
              aria-label={collapsed ? 'Open sidebar' : 'Close sidebar'}
            >
              <Icon name="panel" className="h-5 w-5" />
            </button>
          )}
        </div>
        {!collapsed && (
          <div className="mt-8 px-3 font-mono text-[10px] uppercase tracking-[0.18em] text-mint">
            {kind === 'student' ? 'Student portal' : 'Staff portal'}
          </div>
        )}
        <nav className={`flex flex-col gap-1 ${collapsed ? 'mt-8 items-center' : 'mt-2'}`}>
          {items.map((i) => (
            <NavLink
              key={i.to}
              to={i.to}
              end={i.end}
              title={collapsed ? i.label : undefined}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg text-sm transition ${collapsed ? 'h-10 w-10 justify-center' : 'px-3 py-2'} ${
                  isActive ? 'bg-cream/10 font-medium text-cream' : 'hover:bg-cream/5 hover:text-cream'
                }`
              }
            >
              {i.icon && (collapsed || canCollapse) && <Icon name={i.icon} className="h-[18px] w-[18px] shrink-0" />}
              {!collapsed && i.label}
            </NavLink>
          ))}
        </nav>
        {collapsed ? (
          <div className="mt-auto flex flex-col items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-full bg-cream/10 text-xs font-medium text-cream" title={user?.full_name}>
              {initials}
            </span>
            <button type="button" onClick={signOut} title="Sign out" aria-label="Sign out" className="grid h-8 w-8 place-items-center rounded-lg text-dust hover:bg-cream/5 hover:text-cream">
              <Icon name="logout" className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <div className="mt-auto rounded-xl border border-cream/10 bg-cream/5 p-3 text-sm">
            <div className="font-medium text-cream">{user?.full_name}</div>
            <div className="text-xs text-dust">{user?.iqsf_student_id || user?.username} · {roleLabel}</div>
            <button onClick={signOut} className="mt-2 text-xs text-sand underline hover:text-cream">
              Sign out
            </button>
          </div>
        )}
      </aside>
      <main className="min-w-0 flex-1 px-8 py-7">
        <Outlet />
      </main>
    </div>
  )
}
