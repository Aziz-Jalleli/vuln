import { http, data } from './http';

export const assistantService = {
  ask: (question, topK, signal, projectId = null) => data(http.post('/api/assistant/v1/ask', { question, topK, projectId }, { signal, timeout: 180_000 })),
  ingest: (body) => data(http.post('/api/assistant/v1/knowledge', body, { timeout: 180_000 })),
};
