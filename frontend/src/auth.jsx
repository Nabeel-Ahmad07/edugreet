import { createContext, useContext, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(!!getToken())

  useEffect(() => {
    if (getToken()) {
      api('/api/auth/me')
        .then(setUser)
        .catch(() => setToken(null))
        .finally(() => setLoading(false))
    }
    const onLogout = () => setUser(null)
    window.addEventListener('edugreet:logout', onLogout)
    return () => window.removeEventListener('edugreet:logout', onLogout)
  }, [])

  const login = async (kind, credentials) => {
    const path = kind === 'student' ? '/api/auth/student-login' : '/api/auth/staff-login'
    const data = await api(path, { method: 'POST', body: credentials })
    setToken(data.token)
    setUser(data.user)
    return data.user
  }

  const logout = () => {
    setToken(null)
    setUser(null)
  }

  const can = (perm) => !!user?.permissions?.includes(perm)

  return <AuthContext.Provider value={{ user, loading, login, logout, can }}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)
