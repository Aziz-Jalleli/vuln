# Backend changes for the Vulnexus frontend

None of these block local development (the Vite dev server proxies `/api` to the gateway). Items 1 to 3 are small and
recommended; item 4 lists features the UI is ready for but the backend does not offer yet.

## 1. Email confirmation link should open the frontend (docker-compose.yml, auth-service)

The link in the email currently opens `GET /api/auth/verify-email?token=...`, which answers with raw JSON.

```yaml
VERIFY_URL_TEMPLATE: ${VERIFY_URL_TEMPLATE:-http://localhost:5173/verify-email?token=%s}
```

The `/verify-email` page reads the token and calls `POST /api/auth/verify-email` (public in the gateway rules).

## 2. `project:read-all` and `scan:read-all` do not exist (auth-service `BootstrapData.java`)

`ProjectService` and `ScanAccess` check these permissions, but they are not in the permission catalogue, so no role
can hold them and an administrator cannot see other people's projects or scans. Add them:

```java
PERMISSIONS.put("project:read-all", "View every user's projects");
PERMISSIONS.put("scan:read-all", "View every user's scans");
```

ADMIN receives every permission at start-up, so it picks them up automatically. The gateway rules already require only
`project:read` / `scan:read` to reach the endpoints, so no rule change is needed.

## 3. CORS for a deployed frontend (api-gateway `application.yml`)

Only needed when the frontend is served from a different origin than the gateway. `JwtAuthGatewayFilter` already lets
`OPTIONS` requests through.

```yaml
spring:
  cloud:
    gateway:
      globalcors:
        cors-configurations:
          '[/**]':
            allowedOrigins: ["https://your-frontend.example"]
            allowedMethods: [GET, POST, PUT, DELETE, OPTIONS]
            allowedHeaders: ["Authorization", "Content-Type"]
```

Then build the frontend with `VITE_API_URL=https://your-gateway.example`.

## 4. Features the UI cannot offer without backend support

| Feature | What is missing | Suggested change |
|---|---|---|
| Streaming assistant answers | `OllamaClient.answer` calls `/api/chat` with `stream:false`; no SSE endpoint | Add `POST /v1/ask/stream` returning `text/event-stream`, forwarding Ollama's NDJSON tokens |
| Conversation memory and page context | `AskRequest` is only `question` + `topK` | Accept a `messages` array and an optional `context` object (project id, scan id, vulnerability id) |
| Transitive dependency graph | `ExtractedDependency` and `ScanResponse` carry no parent links, so the graph has edges only from the project to direct dependencies | Record `parent` per dependency in the extractor and return `edges` in `ScanResponse` |
| "All my scans" view | Scans can only be listed per project | Add `GET /v1/scans` (owner's scans, paged) |
| Risk prediction screen | `/api/ai/**` endpoints were not shared | Share the FastAPI routes and the UI can call them directly |
