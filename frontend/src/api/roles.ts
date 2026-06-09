import { request } from './http'

export interface PermissionItem {
  id: string
  code: string
  name: string
  module: string
  description: string | null
}

export interface RoleItem {
  id: string
  code: string
  name: string
  description: string | null
  permissions: string[]
}

export interface RoleCreatePayload {
  code: string
  name: string
  description?: string | null
  permission_codes: string[]
}

export interface RoleUpdatePayload {
  name?: string
  description?: string | null
  permission_codes?: string[]
}

export function listRoles() {
  return request<RoleItem[]>('/api/roles')
}

export function listPermissions() {
  return request<PermissionItem[]>('/api/roles/permissions')
}

export function createRole(payload: RoleCreatePayload) {
  return request<RoleItem>('/api/roles', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateRole(roleId: string, payload: RoleUpdatePayload) {
  return request<RoleItem>(`/api/roles/${roleId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}
