// Access token lives in memory only. The refresh token is kept in sessionStorage because the backend
// returns it in the JSON body (no httpOnly cookie option); it is single-use and rotates on every refresh.
const KEY = 'vnx.refresh';
let access = null;

export const tokens = {
  getAccess: () => access,
  getRefresh() {
    try { return sessionStorage.getItem(KEY); } catch { return null; }
  },
  setPair(a, r) {
    access = a;
    try { if (r) sessionStorage.setItem(KEY, r); } catch { /* storage unavailable */ }
  },
  clear() {
    access = null;
    try { sessionStorage.removeItem(KEY); } catch { /* storage unavailable */ }
  },
};
