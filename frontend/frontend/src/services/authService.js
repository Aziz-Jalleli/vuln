import { http, data } from './http';

const pub = { skipAuth: true, skipRefresh: true };

export const authService = {
  register: (body) => data(http.post('/api/auth/register', body, pub)),
  login: (body) => data(http.post('/api/auth/login', body, pub)),
  google: (idToken) => data(http.post('/api/auth/google', { idToken }, pub)),
  verifyEmail: (token) => data(http.post('/api/auth/verify-email', { token }, pub)),
  resend: (email) => data(http.post('/api/auth/resend-verification', { email }, pub)),
  logout: (refreshToken) => data(http.post('/api/auth/logout', { refreshToken }, pub)),
  logoutAll: () => data(http.post('/api/auth/logout-all')),
  me: () => data(http.get('/api/auth/me')),
};
