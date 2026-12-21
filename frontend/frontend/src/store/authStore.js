import { create } from 'zustand';
import { authService } from '../services/authService';
import { refreshSession } from '../services/http';
import { tokens } from '../services/tokens';

let started = false;

export const useAuth = create((set) => ({
  user: null,
  ready: false,

  async init() {
    if (started) return;
    started = true;
    try {
      if (!tokens.getAccess() && tokens.getRefresh()) await refreshSession();
      if (tokens.getAccess()) set({ user: await authService.me() });
    } catch {
      tokens.clear();
    } finally {
      set({ ready: true });
    }
  },
  async login(credentials) {
    const d = await authService.login(credentials);
    tokens.setPair(d.accessToken, d.refreshToken);
    set({ user: d.user });
    return d.user;
  },
  async loginWithGoogle(idToken) {
    const d = await authService.google(idToken);
    tokens.setPair(d.accessToken, d.refreshToken);
    set({ user: d.user });
    return d.user;
  },
  async logout() {
    const refresh = tokens.getRefresh();
    try { if (refresh) await authService.logout(refresh); } catch { /* the local session ends either way */ }
    tokens.clear();
    set({ user: null });
  },
  async logoutEverywhere() {
    await authService.logoutAll();
    tokens.clear();
    set({ user: null });
  },
  reset() {
    tokens.clear();
    set({ user: null });
  },
  async refreshUser() {
    set({ user: await authService.me() });
  },
}));

export const usePermission = (permission) => useAuth((s) => !!s.user?.permissions?.includes(permission));
