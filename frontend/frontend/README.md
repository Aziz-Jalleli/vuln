# Vulnexus frontend

React 18 + Vite + React Router + React Three Fiber, talking to the Vulnexus api-gateway.

## Run

```bash
# Run the full stack, including the frontend container (from repository root)
docker compose --profile scan up -d --build         # add --profile rag for the assistant
# open http://localhost:5173
```

The production frontend container serves the built SPA with Nginx and proxies `/api` to the gateway on the Compose
network. For local hot-reload development, run `npm ci && npm run dev` from this directory; Vite proxies `/api` to
`VITE_GATEWAY_URL` (default `http://localhost:8085`), so no CORS setup is needed.
For a separate deployment set `VITE_API_URL` and configure `FRONTEND_ORIGIN` for the gateway.

## Structure

```
src/
  components/ui/          Button, Input, Select, Modal, DataTable, Tabs, Badge, Pagination, ...
  components/layout/      AppLayout, Sidebar, TopNavbar, PageHeader, Breadcrumbs, Footer
  components/common/      ErrorBoundary, LoadingScreen, RequireAuth, AuthShell, GoogleButton
  components/animations/  ThreeDScene, AnimatedNetwork, ParticleBackground, DataFlowAnimation,
                          TerminalAnimation, DependencyGraph3D (all lazy-loaded, WebGL + reduced-motion fallbacks)
  components/assistant/   ChatMessage (markdown, copy code, sources), FloatingAssistant
  services/               http.js (axios, token refresh, error normalising) + one file per backend area
  store/                  authStore, assistantStore (Zustand)
  pages/                  Landing, Login, Register, VerifyEmail, Dashboard, Projects, ProjectDetail, NewScan,
                          ScanDetail, GraphPage, VulnerabilityLookup, Assistant, AdminUsers, AdminRoles, Account
```

## How it talks to the backend

- Access tokens (15 min) stay in memory; the single-use refresh token is kept in `sessionStorage`. Parallel 401s share
  one refresh call.
- Menu items, routes and buttons are gated by the `permissions` returned by `/api/auth/me`; the gateway still enforces them.
- Scans are polled every 2.5 s until `COMPLETED` or `FAILED`, with a toast on completion.
- Google sign-in appears when `VITE_GOOGLE_CLIENT_ID` is set.

## Known limits

See the last table in `BACKEND_PATCHES.md`: no streaming or chat memory in the assistant, graph edges only from the project
to direct dependencies, no list of all scans. Code blocks in assistant answers have a copy button but no syntax colouring.
