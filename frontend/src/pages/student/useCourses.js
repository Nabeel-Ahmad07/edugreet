import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api'

// Loads the student's active courses that have material, and keeps the selected one in the URL.
export function useMyCourses() {
  const [params, setParams] = useSearchParams()
  const [courses, setCourses] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    api('/api/student/dashboard')
      .then((d) => setCourses(d.courses.filter((c) => c.status === 'active' && c.has_material)))
      .catch(setError)
  }, [])
  const selected = params.get('course') || courses?.[0]?.code || ''
  const select = (code) => setParams(code ? { course: code } : {})
  return { courses, error, selected, select }
}
