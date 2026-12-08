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
  getAccessToken: () => string | null
  tryRefresh: () => Promise<string | null>
  onUnauthorized: () => void
}

let config: ApiConfig = {
  getAccessToken: () => null,
  tryRefresh: async () => null,
  onUnauthorized: () => {},
}

export function configureAdminApi(next: ApiConfig) {
  config = next
}

async function readError(res: Response): Promise<string> {
  try {
    const body = await res.json()
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) {
      return body.detail.map((d: { msg: string }) => d.msg).join(', ')
    }
  } catch {
    // non-json error body
  }
  return `Request failed (${res.status})`
}

export async function adminApi<T>(
  path: string,
  init: RequestInit = {},
  retryOn401 = true,
): Promise<T> {
  const url = `${BASE_URL}/${path.replace(/^\/+/, '')}`
  const execute = async (token: string | null) => {
    const headers = new Headers(init.headers)
    if (!headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json')
    }
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    return fetch(url, { ...init, headers })
  }

  let token = config.getAccessToken()
  let res = await execute(token)

  if (res.status === 401 && retryOn401 && token && !path.includes('/admin/auth/refresh')) {
    const refreshed = await config.tryRefresh()
    if (refreshed) {
      res = await execute(refreshed)
      token = refreshed
    }
  }

  if (!res.ok) {
    if (res.status === 401 && token) {
      config.onUnauthorized()
    }
    throw new ApiError(res.status, await readError(res))
  }

  return res.json() as Promise<T>
}
