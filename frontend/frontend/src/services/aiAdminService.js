import { data, http } from './http';

const root = '/api/ai/v2/admin';
export const aiAdminService = {
  status: () => data(http.get(`${root}/status`)),
  candidates: () => data(http.get(`${root}/candidates`)),
  datasets: () => data(http.get(`${root}/datasets`)),
  collect: (ecosystem, limit) => data(http.post(`${root}/collect`, { ecosystem, limit })),
  buildDataset: (ecosystem) => data(http.post(`${root}/build-dataset`, { ecosystem })),
  trainCandidate: (ecosystem, datasetId) => data(http.post(`${root}/train-candidate`, { ecosystem, dataset_id: datasetId })),
  modelInfo: (ecosystem) => data(http.get('/api/ai/v2/model-info', { params: { ecosystem } })),
  evaluation: (ecosystem) => data(http.get('/api/ai/v2/model-evaluation', { params: { ecosystem } })),
};
