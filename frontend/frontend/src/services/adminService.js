import { http, data } from './http';

export const adminService = {
  users: (page = 0, size = 20) => data(http.get('/api/admin/users', { params: { page, size } })),
  setRoles: (id, roles) => data(http.put(`/api/admin/users/${id}/roles`, { roles })),
  setEnabled: (id, enabled) => data(http.put(`/api/admin/users/${id}/enabled`, { enabled })),
  roles: () => data(http.get('/api/admin/roles')),
  createRole: (name, permissions) => data(http.post('/api/admin/roles', { name, permissions })),
  setPermissions: (id, permissions) => data(http.put(`/api/admin/roles/${id}/permissions`, { permissions })),
  deleteRole: (id) => http.delete(`/api/admin/roles/${id}`),
  permissions: () => data(http.get('/api/admin/permissions')),
};
