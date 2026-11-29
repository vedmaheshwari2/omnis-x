import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api } from './api'

type Toast = { id: number; text: string; tone: 'info' | 'ok' | 'warn' | 'error' }
export type Me = { id: string; display_name: string; email: string; role: string; team: string | null; org: string | null; is_official: boolean; is_demo: boolean; mfa_enabled: boolean; pending_approvals?: number }
type Ctx = {
  me: Me | null
  meLoaded: boolean
  refreshMe: () => Promise<void>
  logout: () => Promise<void>
  can: (...roles: string[]) => boolean
  version: number
  bump: () => void
  settings: Record<string, any>
  setSetting: (k: string, v: any) => Promise<void>
  status: any
  investigationId: string
  setInvestigationId: (id: string) => void
  toast: (text: string, tone?: Toast['tone']) => void
  toasts: Toast[]
  assistantOpen: boolean
  setAssistantOpen: (v: boolean) => void
  assistantContext: { incident_id?: string }
  setAssistantContext: (c: { incident_id?: string }) => void
}

const AppCtx = createContext<Ctx>(null as unknown as Ctx)
export const useApp = () => useContext(AppCtx)

export function AppProvider({ children }: { children: ReactNode }) {
  const [version, setVersion] = useState(0)
  const [me, setMe] = useState<Me | null>(null)
  const [meLoaded, setMeLoaded] = useState(false)
  const refreshMe = useCallback(async () => { try { const r = await api.get('/auth/me'); setMe(r.user) } catch { setMe(null) } finally { setMeLoaded(true) } }, [])
  const logout = useCallback(async () => { try { await api.post('/auth/logout') } catch { /* ignore */ } setMe(null); window.location.href = '/' }, [])
  const can = useCallback((...roles: string[]) => !!me && roles.includes(me.role), [me])
  useEffect(() => { refreshMe() }, [refreshMe])
  useEffect(() => { const h = () => setMe(null); window.addEventListener('omnis:unauthorized', h); return () => window.removeEventListener('omnis:unauthorized', h) }, [])
  const [settings, setSettings] = useState<Record<string, any>>({})
  const [status, setStatus] = useState<any>(null)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [assistantOpen, setAssistantOpen] = useState(false)
  const [assistantContext, setAssistantContext] = useState<{ incident_id?: string }>({})
  const [investigationId, setInv] = useState<string>(() => { try { return localStorage.getItem('omnis.inv') || '' } catch { return '' } })
  const bump = useCallback(() => setVersion((v) => v + 1), [])
  const toast = useCallback((text: string, tone: Toast['tone'] = 'info') => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200)
  }, [])
  const setInvestigationId = (id: string) => { setInv(id); try { localStorage.setItem('omnis.inv', id) } catch { /* ignore */ } }

  useEffect(() => {
    api.get('/settings').then((r) => setSettings(r.settings)).catch(() => {})
    api.get('/system/status').then(setStatus).catch((e) => setStatus({ error: e.message }))
  }, [version])

  useEffect(() => {
    document.documentElement.classList.toggle('dark', (settings.theme || 'dark') === 'dark')
  }, [settings.theme])

  // keep the selected investigation valid
  useEffect(() => {
    if (!me?.is_official) return
    api.get<any[]>('/investigations').then((invs) => {
      if (!invs.length) { if (investigationId) setInvestigationId(''); return }
      if (!invs.find((v) => v.id === investigationId)) setInvestigationId(invs[0].id)
    }).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, me])

  const setSetting = async (k: string, v: any) => {
    setSettings((s) => ({ ...s, [k]: v }))
    if (!me?.is_official) return
    const r = await api.patch('/settings', { values: { [k]: v } })
    setSettings(r.settings)
  }
  return (
    <AppCtx.Provider value={{ me, meLoaded, refreshMe, logout, can, version, bump, settings, setSetting, status, investigationId, setInvestigationId, toast, toasts, assistantOpen, setAssistantOpen, assistantContext, setAssistantContext }}>
      {children}
    </AppCtx.Provider>
  )
}
