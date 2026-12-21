import { http, data } from './http';

export const scanService = {
  /** Paste mode: JSON body. */
  createFromText: ({ filename, content, projectName, scope, projectId }) =>
    data(http.post('/api/v1/scans', { filename, content, projectName: projectName || null, scope, projectId: projectId || null })),
  /** Upload mode: multipart with a "file" part. */
  createFromFile: ({ file, projectName, scope, projectId }) => {
    const form = new FormData();
    form.append('file', file);
    if (projectName) form.append('projectName', projectName);
    if (scope) form.append('scope', scope);
    if (projectId) form.append('projectId', projectId);
    return data(http.post('/api/v1/scans', form));
  },
  get: (id) => data(http.get(`/api/v1/scans/${id}`)),
  delete: (id) => data(http.delete(`/api/v1/scans/${id}`)),
};
