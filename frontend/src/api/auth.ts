import { request } from './http'

export interface UserProfile {
  id: string
  username: string
  display_name: string
  email: string | null
  department: string | null
  role: string
  roles: string[]
  permissions: string[]
}

export interface LoginResult {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
  user: UserProfile
}

export function login(username: string, password: string) {
  return request<LoginResult>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

export function getMe() {
  return request<UserProfile>('/api/auth/me')
}

export function logout() {
  return request<{ status: string }>('/api/auth/logout', {
    method: 'POST',
  })
}
