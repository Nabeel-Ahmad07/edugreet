// Small fetch wrapper. The login token is kept in sessionStorage (cleared when the tab closes).
const TOKEN_KEY = 'edugreet_token'

export const getToken = () => sessionStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY))

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

// The same GET already on its way (e.g. React running a page's first effect twice in development) shares one
// request, so the server sees, and audits, a single view.
const inflight = new Map()

export function api(path, opts = {}) {
  if ((opts.method || 'GET') !== 'GET') return request(path, opts)
  const key = `${getToken() || ''} ${path}`
  if (inflight.has(key)) return inflight.get(key)
  const p = request(path, opts).finally(() => setTimeout(() => inflight.delete(key), 300))
  inflight.set(key, p)
  return p
}

// Turns the server's field checks into plain sentences ("Must be at most 30.").
function friendly(d) {
  const field = (d.loc || []).filter((x) => x !== 'body' && typeof x === 'string').pop()
  const name = field ? field.replace(/_/g, ' ') : ''
  const lim = d.ctx && (d.ctx.le ?? d.ctx.ge ?? d.ctx.lt ?? d.ctx.gt ?? d.ctx.max_length ?? d.ctx.min_length)
  let text = d.msg || 'Invalid value'
  if (/less than or equal/.test(text)) text = `must be at most ${lim}`
  else if (/greater than or equal/.test(text)) text = `must be at least ${lim}`
  else if (/at most \d+ character/.test(text)) text = `must be ${lim} characters or fewer`
  else if (/at least \d+ character/.test(text)) text = `must be at least ${lim} characters`
  else if (/valid integer|valid number/.test(text)) text = 'must be a number'
  else if (/Field required/.test(text)) text = 'is required'
  else text = text.replace(/^Value error, /, '')
  return name ? `${name[0].toUpperCase()}${name.slice(1)} ${text}.` : `${text[0].toUpperCase()}${text.slice(1)}.`
}

async function request(path, { method = 'GET', body } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let res
  try {
    res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined })
  } catch {
    throw new ApiError(0, 'Cannot reach the EduGreet server. Is the backend running?')
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && token) {
      setToken(null)
      window.dispatchEvent(new Event('edugreet:logout'))
    }
    let msg = data?.detail
    if (Array.isArray(msg)) msg = msg.map(friendly).join(' ')
    else if (msg && typeof msg === 'object') msg = msg.message || JSON.stringify(msg)
    const err = new ApiError(res.status, msg || `Request failed (${res.status})`)
    err.data = data?.detail
    throw err
  }
  return data
}

// Streams newline-delimited JSON events from the server, calling onEvent for each one.
export async function apiStream(path, body, onEvent) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let res
  try {
    res = await fetch(path, { method: 'POST', headers, body: JSON.stringify(body) })
  } catch {
    throw new ApiError(0, 'Cannot reach the EduGreet server. Is the backend running?')
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    if (res.status === 401 && token) {
      setToken(null)
      window.dispatchEvent(new Event('edugreet:logout'))
    }
    throw new ApiError(res.status, data?.detail || `Request failed (${res.status})`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let nl
    while ((nl = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, nl).trim()
      buffer = buffer.slice(nl + 1)
      if (line) onEvent(JSON.parse(line))
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer))
}

// Downloads a file from an authenticated endpoint (CSV / PDF exports).
export async function apiDownload(path, fallbackName) {
  const token = getToken()
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw new ApiError(res.status, data?.detail || `Download failed (${res.status})`)
  }
  const blob = await res.blob()
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '')?.[1] || fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
