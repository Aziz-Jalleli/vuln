# Vulnexus AI Assistant (RAG)

Optional Spring Boot service for answering questions from indexed project evidence. It uses Ollama for chat and embeddings, PostgreSQL/pgvector for retrieval, Eureka for discovery, and the API gateway for access control. It does not replace or retrain the maintenance-risk model.

## Requirements

- Docker Compose and the Vulnexus `.env` configured from `.env.example`.
- An Ollama server reachable from Docker at `http://host.docker.internal:11434` by default.
- A chat model (default `llama3.1:8b`) and an embedding model that returns 768 dimensions (default `nomic-embed-text`).

Pull the embedding model into the existing Ollama container. The chat model can be changed through `.env` if needed:

```powershell
docker exec -it archi-agent-ollama-1 ollama pull nomic-embed-text
```

Add or update these settings in the project `.env`:

```dotenv
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_CHAT_MODEL=llama3.1:8b
OLLAMA_EMBED_MODEL=nomic-embed-text
```

## Start

From the repository root:

```powershell
docker compose --profile rag up -d --build
```

The `rag` profile starts PostgreSQL, the auth database and service, Redis, Eureka, the gateway, and this assistant. The RAG service itself has no published host port; requests go through the gateway at `http://localhost:8085`. To keep the feature off, omit `--profile rag`.

## Index evidence

Send source text through the gateway with an access token that has `rag:use`. Reusing a `sourceId` replaces that source's previous chunks within its scope.

```http
POST http://localhost:8085/api/assistant/v1/knowledge
Authorization: Bearer <access-token-with-rag-use>
Content-Type: application/json
```

```json
{
  "sourceId": "scan-123:OSV-2026-1234",
  "title": "OSV advisory OSV-2026-1234",
  "content": "Paste the advisory description and relevant evidence here.",
  "projectId": null,
  "shared": false
}
```

## Ask with retrieved context

```http
POST http://localhost:8085/api/assistant/v1/ask
Authorization: Bearer <access-token-with-rag-use>
Content-Type: application/json
```

```json
{
  "question": "Why was this dependency flagged?",
  "topK": 5,
  "projectId": null
}
```

The response contains the generated answer and the retrieved source IDs, excerpts, and similarity values. The assistant is constrained to answer from retrieved text and should report when the indexed evidence is insufficient. Treat generated explanations as summaries; verify conclusions against the cited advisory and scan report.

## User and project scope

Knowledge submitted through the form is private to the signed-in user by default. It can instead be attached to a project; only the project owner (or an administrator) may add project knowledge. Administrators may explicitly mark a document as globally shared. During retrieval, users see only their own private knowledge, globally shared documents, and documents for the project they selected.

Selecting a project in the Assistant also requests its latest three completed scans from `analyse-depot` through the API Gateway. The Gateway validates the user's JWT and project permission before the analysis service returns scan evidence. The assistant uses this live project context for the answer and lists each scan as a source. Scan content is fetched when asked; it is not copied into the shared vector index. Set `shared` to `true` to create globally visible knowledge; only administrators may do that.

Older `rag_chunks` rows have no owner or project metadata. The scoped search intentionally excludes those unassigned rows rather than exposing them to every user. Re-add any old source with the right private, project, or globally shared scope.

## Configuration note

The RAG table uses `vector(768)`. If you change the embedding model, it must produce 768-dimensional vectors or the table and index must be migrated to match. The project's existing OSV `advisories.embedding` column is 384-dimensional and is intentionally not reused.
