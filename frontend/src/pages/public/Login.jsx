import { useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth'
import { Heading } from '../../components/site'

const input =
  'w-full rounded-xl border border-white/10 bg-ink-950/60 px-3.5 py-2.5 text-sm text-cream placeholder:text-dust outline-none transition focus:border-mint/50 focus:ring-2 focus:ring-mint/15'

export default function Login() {
  const { login, user } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [kind, setKind] = useState(params.get('as') === 'staff' ? 'staff' : 'student')
  const [id, setId] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={user.role === 'student' ? '/student' : '/staff'} replace />

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const body = kind === 'student' ? { student_id: id, password } : { username: id, password }
      const u = await login(kind, body)
      navigate(u.role === 'student' ? '/student' : '/staff')
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 py-20 md:grid-cols-2 md:px-8">
      <div className="hidden md:block">
        <Heading as="h1" className="text-5xl">Welcome back.</Heading>
        <p className="mt-4 max-w-sm text-sand">
          {kind === 'student'
            ? 'Sign in with the student ID and password from your institute to reach your courses, study path and Exam Assistant.'
            : 'Staff and administrators sign in with their EduGreet account to handle conversations, escalations, records and reports.'}
        </p>
      </div>

      <div className="glass mx-auto w-full max-w-md p-7">
        <h2 className="font-serif text-3xl text-cream md:hidden">Welcome back.</h2>
        <div className="grid grid-cols-2 rounded-xl bg-ink-950/60 p-1 text-sm font-medium md:mt-0 mt-5">
          {[
            ['student', 'Student'],
            ['staff', 'Staff'],
          ].map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => {
                if (k !== kind) { setId(''); setPassword('') }
                setKind(k)
                setError(null)
              }}
              className={`rounded-lg py-2 transition ${kind === k ? 'bg-cream text-ink-950' : 'text-sand hover:text-cream'}`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="mt-4 text-sm text-sand">
          {kind === 'student'
            ? 'Your institute checks your ID and password. EduGreet never stores your password.'
            : 'For institute staff and administrators with an EduGreet account.'}
        </p>
        <form onSubmit={submit} className="mt-5 space-y-4">
          <label className="block">
            <span className="mb-1.5 block text-sm text-cream/90">{kind === 'student' ? 'Student ID' : 'Username'}</span>
            <input
              className={input}
              value={id}
              onChange={(e) => setId(e.target.value)}
              placeholder={kind === 'student' ? 'e.g. IQSF-24-1001' : 'username'}
              autoComplete="username"
              required
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm text-cream/90">Password</span>
            <input
              type="password"
              className={input}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error && (
            <div className="rounded-xl border border-rose-300/20 bg-rose-400/10 px-3.5 py-2.5 text-sm text-rose-200">
              {String(error.message || error)}
            </div>
          )}
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-cream py-2.5 text-sm font-medium text-ink-950 transition hover:bg-white disabled:opacity-60"
          >
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  )
}
