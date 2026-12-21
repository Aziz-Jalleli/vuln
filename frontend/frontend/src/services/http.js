import axios from 'axios';
import { env } from '../config/env';
import { tokens } from './tokens';

export const http = axios.create({ baseURL: env.apiUrl, timeout: 60_000 });

http.interceptors.request.use((cfg) => {
  const token = tokens.getAccess();
  if (token && !cfg.skipAuth) cfg.headers.Authorization = `Bearer ${token}`;
  return cfg;
});

let refreshing = null;
/** Single-flight: parallel 401s share one refresh, because refresh tokens work only once. */
export function refreshSession() {
  if (!refreshing) {
    const refreshToken = tokens.getRefresh();
    if (!refreshToken) return Promise.reject(new Error('No refresh token'));
    refreshing = http
      .post('/api/auth/refresh', { refreshToken }, { skipAuth: true, skipRefresh: true })
      .then((r) => { tokens.setPair(r.data.accessToken, r.data.refreshToken); return r.data; })
      .catch((e) => { tokens.clear(); window.dispatchEvent(new Event('auth:expired')); throw e; })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

/** The services answer in different shapes: {error,message}, {status,error,timestamp}, or an empty body from the gateway. */
function describe(err) {
  const res = err.response;
  if (!res) {
    return err.code === 'ECONNABORTED'
      ? 'The request timed out.'
      : 'Cannot reach the server. Check that the gateway is running.';
  }
  const d = res.data;
  if (d && typeof d === 'object') {
    if (typeof d.message === 'string' && d.message) return d.message;
    if (typeof d.error === 'string' && d.status) return d.error;
    if (typeof d.detail === 'string') return d.detail;
  }
  const byStatus = {
    400: 'The request was not valid.',
    401: 'Your session has expired. Sign in again.',
    403: 'You do not have permission to do that.',
    404: 'Not found.',
    429: 'Too many attempts. Wait a moment and try again.',
    502: 'A backend service returned an invalid response.',
    503: 'A backend service is unavailable.',
  };
  return byStatus[res.status] || `Request failed (${res.status}).`;
}

http.interceptors.response.use(
  (r) => r,
  async (err) => {
    const cfg = err.config;
    if (err.response?.status === 401 && cfg && !cfg.skipAuth && !cfg.skipRefresh) {
      if (!cfg._retry && tokens.getRefresh()) {
        cfg._retry = true;
        try { await refreshSession(); return http(cfg); } catch { /* fall through to the error below */ }
      } else if (!tokens.getRefresh()) {
        tokens.clear();
        window.dispatchEvent(new Event('auth:expired'));
      }
    }
    err.userMessage = describe(err);
    err.code_ = err.response?.data?.error;
    return Promise.reject(err);
  },
);

export const data = (p) => p.then((r) => r.data);
