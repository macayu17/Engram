# Engram

[![CI](https://github.com/macayu17/Engram/actions/workflows/ci.yml/badge.svg)](https://github.com/macayu17/Engram/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/engramd)](https://www.npmjs.com/package/engramd)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A self-hostable memory layer for LLM apps. Engram sits between your app and the model provider: it recalls approved facts about the user, injects them into the prompt, forwards the request, and extracts new facts afterwards for you to review.

[Website & docs](https://engram.ayushh.in) · MCP server on npm: [`engramd`](https://www.npmjs.com/package/engramd)

```
app ──▶ Engram proxy ──▶ OpenAI · Anthropic · Gemini · Ollama
           │    ▲
     recall│    │extract (background, pending review)
           ▼    │
     PostgreSQL + pgvector
```

One memory backend, three ways in:

- **Proxy**: `POST /v1/chat`, or the OpenAI-compatible `POST /v1/chat/completions`, with streaming
- **REST API**: memories, review, history, logs, users and projects
- **MCP server**: seven tools for Claude, Codex and other agents, over stdio or authenticated HTTP

Nothing reaches a prompt without approval. Extracted facts start as **pending**; changes to an approved fact arrive as proposals you accept or reject, and every version can be restored.

## Quick start

```bash
cp .env.example .env        # set POSTGRES_PASSWORD and OPENAI_API_KEY
docker compose up -d
```

Create a user. The API key is shown once and stored only as a hash.

```bash
curl -X POST localhost:8000/users -H "Content-Type: application/json" \
  -d '{"external_id": "user_1"}'
```

Chat through the proxy:

```bash
curl -X POST localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -H "X-Engram-Key: ek_..." -H "X-Engram-User-ID: user_1" -H "X-Engram-Provider: openai" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "I use FastAPI for backends."}]}'
```

A few seconds later the extracted fact is waiting in review. Approve it at `localhost:3001/review` (save the key in Settings first) or through the API:

```bash
curl "localhost:8000/memories?status=pending" -H "X-Engram-Key: ek_..."
curl -X PATCH localhost:8000/memories/<id> -H "X-Engram-Key: ek_..." \
  -H "Content-Type: application/json" -d '{"status": "approved"}'
```

The next chat that asks about backends gets that fact injected.

## Using the proxy

Existing OpenAI SDKs work by changing the base URL. The Engram key goes in the standard `Authorization` header:

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="ek_...")
client.chat.completions.create(model="gpt-4o-mini", messages=[{"role": "user", "content": "What stack should I use?"}])
```

Optional headers on `/v1/chat`:

| Header | Purpose |
| --- | --- |
| `X-Engram-Provider` | `openai`, `anthropic`, `gemini` or `ollama` |
| `X-Engram-Namespace` | Project to recall from and extract into (default `default`) |
| `X-Engram-Provider-Key` | Per-request provider key, never stored |
| `X-Engram-Disable-Injection` / `-Extraction` | Skip either half of the loop |

Engram strips its own headers and the caller's provider credentials before forwarding. `engram_memory_token_budget` in the request body caps the injected memory block for one call; the per-user default is set in Settings. If retrieval or logging fails, the request is still forwarded without memories.

## MCP

```bash
claude mcp add engram -e ENGRAM_API_KEY=ek_... -- npx -y engramd
```

Tools: `search_memories`, `add_memory`, `update_memory`, `delete_memory`, `list_memories`, `capture_conversation`, `get_retrieval_log`. Set `ENGRAM_API_URL` to use your own API.

`--transport http` serves Streamable HTTP at `/mcp` and SSE at `/sse` on `MCP_PORT` (default 3000). Remote connections use OAuth with PKCE and dynamic client registration. Each grant is limited to one project, cannot read personal memories, and can be revoked from the dashboard's Connections page.

Claude Code and Codex plugins, including the optional `engram-auto` plugin that recalls and captures on every turn, are in [`plugins/`](plugins/README.md).

## How it works

- **Recall** embeds the recent messages locally with `BAAI/bge-small-en-v1.5`, then one SQL query ranks approved memories by meaning, keywords, pinning and recency, then injects only those close to the best match. It is always scoped to the user, workspace and project. `python -m api.eval.retrieval_eval` scores it against a golden set (recall@5 0.969, precision 0.745); run it before changing any ranking weight.
- **Extraction** runs as PostgreSQL-backed jobs with leases and retries, so it survives restarts. New facts are deduplicated, then reconciled against existing memories: each becomes a new fact, an update proposal, a conflict to resolve, or nothing.
- **Logs** record every retrieval with the injected facts and their scores, which the dashboard's Playground and Logs pages show.

## Configuration

Everything is set through environment variables; [`.env.example`](.env.example) lists them and [`api/config.py`](api/config.py) holds the defaults.

| Variable | Purpose |
| --- | --- |
| `EXTRACTION_PROVIDER`, `EXTRACTION_MODEL` | Model used to extract facts |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OLLAMA_BASE_URL` | Server provider credentials (self-hosted mode) |
| `ENGRAM_PROVIDER_KEY_ENCRYPTION_KEY` | Fernet key for provider keys users save in Settings |
| `ENGRAM_SERVICE_KEY` | Enables hosted mode: dashboard sign-in provisions keys, public `POST /users` is disabled |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` | Dashboard sign-in through Clerk (hosted mode) |
| `WORKSPACE_MEMBER_LIMIT`, `WORKSPACE_MEMORY_LIMIT`, `WORKSPACE_MONTHLY_RETRIEVAL_LIMIT` | Per-workspace limits (5 / 2,000 / 10,000); over-limit requests get `429` |
| `API_PUBLIC_URL`, `MCP_PUBLIC_URL`, `DASHBOARD_URL`, `CORS_ORIGINS` | Public origins for OAuth and the browser |

In hosted mode every workspace brings its own provider key; the server's keys are never used.

## Deployment

The services deploy separately: the dashboard on Vercel, the API and MCP server on any container host (the hosted instance uses Azure Container Apps), and Postgres anywhere with pgvector, such as Supabase.

- **API and MCP**: CI publishes `ghcr.io/macayu17/engram-api` and `ghcr.io/macayu17/engram-mcp` when `api/` or `mcp/` changes on `main`.
- **Dashboard**: on Vercel, set the Root Directory to `dashboard` and set `NEXT_PUBLIC_API_URL`, the Clerk keys and the same `ENGRAM_SERVICE_KEY` as the API.
- **Supabase**: enable the `vector` extension, point `DATABASE_URL` at the Session pooler, and use `docker-compose.supabase.yml` in place of the local Postgres. If you use the Transaction pooler (port 6543), set `DATABASE_STATEMENT_CACHE_SIZE=0`.

The API applies the schema on startup. To apply it by hand: `python -m api.apply_schema`.

## Development

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up    # hot reload for all services
```

| Area | Checks |
| --- | --- |
| API | `python -m pytest api` (set `ENGRAM_TEST_DATABASE_URL` to a disposable pgvector database and run `python -m api.apply_schema` first, or the database tests skip) |
| MCP | `cd mcp && npm run build && npm run verify:defaults && npm run verify:auth && npm run verify:plugins` |
| Dashboard | `cd dashboard && npm run verify:clerk && npm run verify:logic && npm run build` |
| End to end | `python scripts/verify_full_flow.py`: full Compose stack with a mock provider, proxy, extraction, injection, database-outage fallback and every MCP tool |

`scripts/verify_workspace_isolation.py` and `npm run verify:browser` (in `dashboard/`) cover workspace boundaries and the dashboard in a real browser; both create and delete their own test accounts and must only point at local services.

Contributor notes are in [CONTRIBUTING.md](CONTRIBUTING.md), and the code conventions are in [AGENTS.md](AGENTS.md).

## License

[MIT](LICENSE)
