import { http, data } from './http';

export const projectService = {
  list: () => data(http.get('/api/v1/projects')),
  get: (id) => data(http.get(`/api/v1/projects/${id}`)),
  create: (body) => data(http.post('/api/v1/projects', body)),
  update: (id, body) => data(http.put(`/api/v1/projects/${id}`, body)),
  delete: (id) => data(http.delete(`/api/v1/projects/${id}`)),
  scans: (id) => data(http.get(`/api/v1/projects/${id}/scans`)),
};
