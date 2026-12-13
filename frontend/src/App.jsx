import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { PortalLayout, PublicLayout, StaffHome } from './components/Layouts'
import { Spinner } from './components/ui'
import Faqs from './pages/public/Faqs'
import Features from './pages/public/Features'
import Home from './pages/public/Home'
import HowItWorks from './pages/public/HowItWorks'
import Login from './pages/public/Login'
import Partners from './pages/public/Partners'
import Analytics from './pages/staff/Analytics'
import Audit from './pages/staff/Audit'
import Console from './pages/staff/Console'
import Conversations from './pages/staff/Conversations'
import Escalations from './pages/staff/Escalations'
import Gaps from './pages/staff/Gaps'
import KnowledgeBase from './pages/staff/KnowledgeBase'
import MockExams from './pages/staff/MockExams'
import Payments from './pages/staff/Payments'
import RecordDetail from './pages/staff/RecordDetail'
import Records from './pages/staff/Records'
import Reports from './pages/staff/Reports'
import Users from './pages/staff/Users'
import Assistant from './pages/student/Assistant'
import Dashboard from './pages/student/Dashboard'
import Chapter from './pages/student/Chapter'
import StudyPath from './pages/student/StudyPath'

function Guard({ roles, children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="p-10"><Spinner label="Loading..." /></div>
  if (!user) return <Navigate to="/login" replace />
  if (!roles.includes(user.role)) return <Navigate to={user.role === 'student' ? '/student' : '/staff'} replace />
  return children
}

function Perm({ p, children }) {
  const { can } = useAuth()
  return can(p) ? children : <Navigate to="/staff" replace />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<PublicLayout />}>
            <Route path="/" element={<Home />} />
            <Route path="/features" element={<Features />} />
            <Route path="/how-it-works" element={<HowItWorks />} />
            <Route path="/partners" element={<Partners />} />
            <Route path="/courses" element={<Navigate to="/partners" replace />} />
            <Route path="/faqs" element={<Faqs />} />
            <Route path="/login" element={<Login />} />
          </Route>
          <Route path="/student" element={<Guard roles={['student']}><PortalLayout kind="student" /></Guard>}>
            <Route index element={<Dashboard />} />
            <Route path="assistant" element={<Assistant />} />
            <Route path="path" element={<StudyPath />} />
            <Route path="path/:code/:topicId" element={<Chapter />} />
            <Route path="practice" element={<Navigate to="/student/path" replace />} />
            <Route path="plan" element={<Navigate to="/student/path" replace />} />
          </Route>
          <Route path="/staff" element={<Guard roles={['staff', 'admin']}><PortalLayout kind="staff" /></Guard>}>
            <Route index element={<StaffHome />} />
            <Route path="conversations" element={<Perm p="conversations:view"><Conversations /></Perm>} />
            <Route path="records" element={<Perm p="records:view"><Records /></Perm>} />
            <Route path="records/:id" element={<Perm p="records:view"><RecordDetail /></Perm>} />
            <Route path="escalations" element={<Perm p="escalations:view"><Escalations /></Perm>} />
            <Route path="gaps" element={<Perm p="knowledge:view"><Gaps /></Perm>} />
            <Route path="knowledge" element={<Perm p="knowledge:view"><KnowledgeBase /></Perm>} />
            <Route path="mock-exams" element={<Perm p="knowledge:view"><MockExams /></Perm>} />
            <Route path="analytics" element={<Perm p="analytics:view"><Analytics /></Perm>} />
            <Route path="reports" element={<Perm p="reports:view"><Reports /></Perm>} />
            <Route path="payments" element={<Perm p="payments:view"><Payments /></Perm>} />
            <Route path="audit" element={<Perm p="audit:view"><Audit /></Perm>} />
            <Route path="users" element={<Perm p="users:view"><Users /></Perm>} />
            <Route path="console" element={<Perm p="conversations:create"><Console /></Perm>} />
            <Route path="students" element={<Navigate to="/staff/records?kind=student" replace />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
