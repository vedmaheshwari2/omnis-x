import { lazy, Suspense, useEffect } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Shell } from './components/Shell'
import { Loading } from './components/ui'
import { useApp } from './lib/store'
import { CitizenLogin, CitizenRegister, Landing, OfficialLogin, OfficialRegister } from './pages/Auth'
import { CitizenReport, MyReports, Sessions } from './pages/Citizen'

const CommandCenter = lazy(() => import('./pages/CommandCenter'))
const Intake = lazy(() => import('./pages/Intake'))
const Lab = lazy(() => import('./pages/Lab'))
const IncidentDetail = lazy(() => import('./pages/IncidentDetail'))
const GraphPage = lazy(() => import('./pages/GraphPage'))
const DnaPage = lazy(() => import('./pages/DnaPage'))
const TimelinePage = lazy(() => import('./pages/TimelinePage'))
const Vault = lazy(() => import('./pages/Vault'))
const Challenge = lazy(() => import('./pages/Challenge'))
const Coincidence = lazy(() => import('./pages/Coincidence'))
const Missing = lazy(() => import('./pages/Missing'))
const Replay = lazy(() => import('./pages/Replay'))
const Impact = lazy(() => import('./pages/Impact'))
const Contradictions = lazy(() => import('./pages/Contradictions'))
const Community = lazy(() => import('./pages/Community'))
const Reports = lazy(() => import('./pages/Reports'))
const Analytics = lazy(() => import('./pages/Analytics'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const Academy = lazy(() => import('./pages/Academy'))
const Admin = lazy(() => import('./pages/Admin'))

const OFFICIAL_PATHS = ['/intake', '/lab', '/incidents', '/graph', '/dna', '/timeline', '/vault', '/challenge', '/coincidence', '/missing', '/replay', '/impact', '/contradictions', '/community', '/reports', '/analytics', '/settings', '/admin']

export default function App() {
  const { me, meLoaded, status } = useApp()
  const loc = useLocation()
  const nav = useNavigate()
  // First launch for officials: open the Academy once (completion/skip is persisted).
  useEffect(() => {
    if (me?.is_official && status?.settings?.tutorial_completed === false && loc.pathname === '/' && !sessionStorage.getItem('omnis.academy.seen')) {
      sessionStorage.setItem('omnis.academy.seen', '1')
      nav('/academy', { replace: true })
    }
  }, [me, status, loc.pathname, nav])
  if (!meLoaded) return <div className="p-10"><Loading rows={3} label="Starting OMNIS X…" /></div>
  const fallback = <Loading rows={4} label="Loading view…" />
  if (loc.pathname.startsWith('/academy')) return <Suspense fallback={fallback}><Academy /></Suspense>
  if (!me) {
    const p = loc.pathname
    return (
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<CitizenLogin />} />
        <Route path="/register" element={<CitizenRegister />} />
        <Route path="/login/official" element={<OfficialLogin />} />
        <Route path="/register/official" element={<OfficialRegister />} />
        <Route path="/report" element={<div className="p-6"><CitizenReport /></div>} />
        <Route path="*" element={<Navigate to={OFFICIAL_PATHS.some((x) => p.startsWith(x)) ? '/login/official' : '/login'} replace />} />
      </Routes>
    )
  }
  if (!me.is_official) {
    return (
      <Shell>
        <Routes>
          <Route path="/my" element={<MyReports />} />
          <Route path="/report" element={<CitizenReport />} />
          <Route path="/sessions" element={<Sessions />} />
          <Route path="*" element={<Navigate to="/my" replace />} />
        </Routes>
      </Shell>
    )
  }
  return (
    <Shell>
      <Suspense fallback={fallback}>
        <Routes>
          <Route path="/" element={me.role === 'admin' ? <Navigate to="/admin" replace /> : <CommandCenter />} />
          <Route path="/intake" element={<Intake />} />
          <Route path="/lab" element={<Lab />} />
          <Route path="/incidents/:id" element={<IncidentDetail />} />
          <Route path="/graph" element={<GraphPage />} />
          <Route path="/dna" element={<DnaPage />} />
          <Route path="/timeline" element={<TimelinePage />} />
          <Route path="/vault" element={<Vault />} />
          <Route path="/challenge" element={<Challenge />} />
          <Route path="/coincidence" element={<Coincidence />} />
          <Route path="/missing" element={<Missing />} />
          <Route path="/replay" element={<Replay />} />
          <Route path="/impact" element={<Impact />} />
          <Route path="/contradictions" element={<Contradictions />} />
          <Route path="/community" element={<Community />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/sessions" element={<Sessions />} />
          <Route path="/admin" element={['admin', 'supervisor', 'auditor'].includes(me.role) ? <Admin /> : <Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Shell>
  )
}
