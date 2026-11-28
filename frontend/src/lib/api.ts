/** Typed API client. Every state-changing request carries the X-OMNIS-Client header (CSRF protection). */
export class ApiError extends Error {
  status: number
  restricted: any
  constructor(status: number, message: string, restricted: any = null) { super(message); this.status = status; this.restricted = restricted }
}

const TOKEN_KEY = 'omnis.token'
function authHeader(): Record<string, string> {
  try { const t = localStorage.getItem(TOKEN_KEY); return t ? { Authorization: `Bearer ${t}` } : {} } catch { return {} }
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = { ...authHeader() }
  if (method !== 'GET') headers['X-OMNIS-Client'] = 'web'
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`/api${path}`, { method, headers, credentials: 'same-origin', body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) })
  } catch {
    throw new ApiError(0, 'Cannot reach the OMNIS X backend. Is it running on port 8000?')
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    let restricted: any = null
    try {
      const j = await res.json()
      if (j.detail && typeof j.detail === 'object') { restricted = j.detail.restricted ? j.detail : null; msg = j.detail.message || msg } else msg = j.detail || msg
    } catch { /* ignore */ }
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new CustomEvent('omnis:unauthorized'))
    throw new ApiError(res.status, msg, restricted)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('application/json') ? res.json() : (res.text() as unknown)) as Promise<T>
}

export const api = {
  get: <T = any>(p: string) => request<T>('GET', p),
  post: <T = any>(p: string, b?: unknown) => request<T>('POST', p, b ?? {}),
  patch: <T = any>(p: string, b: unknown) => request<T>('PATCH', p, b),
  put: <T = any>(p: string, b: unknown) => request<T>('PUT', p, b),
  del: <T = any>(p: string) => request<T>('DELETE', p),
  form: <T = any>(p: string, f: FormData) => request<T>('POST', p, undefined, f),
  setToken: (t: string) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY) } catch { /* ignore */ } },
}

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const s = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
  return s ? `?${s}` : ''
}
