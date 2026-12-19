import { loadSession } from '../auth/auth.storage'

const BASE_URL = (process.env.API_URL || 'http://localhost:8000').replace(/\/+$/, '')

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

interface ApiConfig {
  getToken: () => string | null
  onUnauthorized: () => void
}

// Default to persisted Veil session so public site/collection routes also recognize
// signed-in users without mounting wallet adapters; AuthProvider overrides this in-app.
let config: ApiConfig = {
  getToken: () => loadSession()?.token ?? null,
  onUnauthorized: () => {},
}

export function configureApi(next: ApiConfig) {
  config = next
}

async function readError(res: Response): Promise<string> {
  try {
    const body = await res.json()
    // FastAPI: `detail` is a string for HTTPException, an array for 422s
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) {
      return body.detail.map((d: { msg: string }) => d.msg).join(', ')
    }
  } catch {
    // body wasn't JSON
  }
  return `Request failed (${res.status})`
}

export function apiBaseUrl(): string {
  return BASE_URL
}

export async function apiRawFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = config.getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const res = await fetch(`${BASE_URL}/${path.replace(/^\/+/, '')}`, { ...init, headers })

  if (!res.ok) {
    if (res.status === 401 && token) config.onUnauthorized()
    throw new ApiError(res.status, await readError(res))
  }

  return res
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await apiRawFetch(path, { ...init, headers })
  return res.json() as Promise<T>
}
