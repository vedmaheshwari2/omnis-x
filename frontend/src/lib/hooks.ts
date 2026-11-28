import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { useApp } from './store'

/** Fetch hook with loading/error state; re-runs when deps or the global data version change. */
export function useApi<T = any>(path: string | null, deps: unknown[] = []) {
  const { version } = useApp()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [restricted, setRestricted] = useState<any>(null)
  const [loading, setLoading] = useState<boolean>(!!path)
  const seq = useRef(0)
  const load = useCallback(async () => {
    if (!path) { setLoading(false); return }
    const n = ++seq.current
    setLoading(true)
    try {
      const d = await api.get<T>(path)
      if (n === seq.current) { setData(d); setError(null); setRestricted(null) }
    } catch (e: any) {
      if (n === seq.current) { setError(e.message || 'Request failed'); setRestricted(e.restricted || null) }
    } finally {
      if (n === seq.current) setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, version, ...deps])
  useEffect(() => { load() }, [load])
  return { data, error, loading, reload: load, setData, restricted }
}

export function useQuery(): URLSearchParams {
  return new URLSearchParams(window.location.search)
}
