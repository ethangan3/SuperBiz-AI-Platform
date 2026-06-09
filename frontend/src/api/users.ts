import { request } from './http'

export interface UserListItem {
  id: string
  username: string
  display_name: string
  email: string | null
  department: string | null
  status: string
  role: string
  roles: string[]
}

export interface UserCreatePayload {
  username: string
  password: string
  display_name: string
  email?: string | null
  department?: string | null
  role_codes: string[]
}

export function listUsers() {
  return request<UserListItem[]>('/api/users')
}

export function createUser(payload: UserCreatePayload) {
  return request<UserListItem>('/api/users', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateUser(
  userId: string,
  payload: Partial<{
    display_name: string
    email: string | null
    department: string | null
    status: string
    role_codes: string[]
  }>,
) {
  return request<UserListItem>(`/api/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function resetUserPassword(userId: string, password: string) {
  return request<{ status: string }>(`/api/users/${userId}/reset-password`, {
    method: 'POST',
    body: JSON.stringify({ password }),
  })
}
