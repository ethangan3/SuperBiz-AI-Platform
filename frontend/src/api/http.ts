export interface ApiResponse<T> {
  code: number
  message: string
  data: T
  request_id: string | null
}

export interface PageMeta {
  page: number
  page_size: number
  total: number
  total_pages: number
  has_next: boolean
  has_previous: boolean
  offset: number
  limit: number
}

export interface PageResponse<T> {
  items: T[]
  meta: PageMeta
}

export const ACCESS_TOKEN_KEY = 'superbiz_access_token'
export const REFRESH_TOKEN_KEY = 'superbiz_refresh_token'

export function getAccessToken() {
  return localStorage.getItem(ACCESS_TOKEN_KEY)
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_TOKEN_KEY)
}

export function setTokens(accessToken: string, refreshToken: string) {
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken)
  localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
}

export function clearTokens() {
  localStorage.removeItem(ACCESS_TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
}

async function refreshAccessToken() {
  const refreshToken = getRefreshToken()

  if (!refreshToken) {
    return false
  }

  const response = await fetch('/api/auth/refresh', {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })

  if (!response.ok) {
    clearTokens()
    return false
  }

  const body = (await response.json()) as ApiResponse<{
    access_token: string
    refresh_token: string
  }>

  if (body.code !== 0) {
    clearTokens()
    return false
  }

  setTokens(body.data.access_token, body.data.refresh_token)
  return true
}

async function doRequest<T>(url: string, init?: RequestInit): Promise<ApiResponse<T>> {
  const headers = new Headers(init?.headers)
  headers.set('Accept', 'application/json')

  if (init?.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const token = getAccessToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const response = await fetch(url, {
    ...init,
    headers,
  })

  let body: ApiResponse<T>
  try {
    body = (await response.json()) as ApiResponse<T>
  } catch {
    throw new Error(`Request failed: HTTP ${response.status}`)
  }

  if (!response.ok || body.code !== 0) {
    const requestId = body.request_id ? ` (request_id: ${body.request_id})` : ''
    throw new Error(`${body.message || `Request failed: ${response.status}`}${requestId}`)
  }

  return body
}

export async function request<T>(url: string, init?: RequestInit): Promise<ApiResponse<T>> {
  try {
    return await doRequest<T>(url, init)
  } catch (error) {
    if (error instanceof Error && error.message.includes('Token expired')) {
      const refreshed = await refreshAccessToken()

      if (refreshed) {
        return doRequest<T>(url, init)
      }
    }

    throw error
  }
}
