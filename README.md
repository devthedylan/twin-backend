# Twin Backend

A FastAPI service that answers in first person as Dylan, using client-supplied conversation history and persistent usage limits. Pydantic AI grounds the conversational agent in the Markdown knowledge base and uses a separate OpenRouter decision agent to classify each incoming message before the conversational agent runs.

## Setup

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
```

Set these environment variables:

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `OPENROUTER_API_KEY` | Yes | — | Shared key for chat and decision requests |
| `OPENROUTER_MODEL` | Yes | — | OpenRouter chat model ID |
| `OPENROUTER_FALLBACK_MODELS` | No | — | Comma-separated backup chat model IDs |
| `OPENROUTER_DECISION_MODEL` | No | `typesafe/jev-1.14` | OpenRouter decision model ID |
| `OPENROUTER_DECISION_FALLBACK_MODELS` | No | — | Comma-separated backup decision model IDs |
| `GUARDRAIL_TIMEOUT_SECONDS` | No | `10` | Decision-model request timeout |
| `GUARDRAIL_MAX_RETRIES` | No | `2` | Decision-model transport retry count |
| `RATE_LIMIT_PER_MINUTE` | No | `5` | User texts per minute per IP |
| `RATE_LIMIT_PER_DAY` | No | `30` | User texts per UTC day per IP |
| `RATE_LIMIT_PER_CONVERSATION` | No | `20` | User texts per conversation |
| `MAX_HISTORY_TURNS` | No | `8` | Completed user/assistant turns sent to the model |
| `MAX_MESSAGE_CHARACTERS` | No | `1000` | Maximum characters in current or historical messages |
| `CHAT_MAX_OUTPUT_TOKENS` | No | `150` | Maximum output tokens per chat response |
| `USAGE_DB_PATH` | No | `data/usage.db` | Persistent SQLite usage-counter path |
| `LOGFIRE_TOKEN` | For hosted traces | — | Logfire send token |
| `LOGFIRE_ENVIRONMENT` | No | — | Logfire environment name |

`pydantic-ai-slim` and `pydantic-graph` are temporarily pinned to an immutable upstream commit because the published release does not yet include `OpenRouterDecisionsModel`. The pins can be replaced with a normal release when that support is published.

Start the service after exporting the required variables:

```bash
uv run uvicorn main:app --reload
```

If they are stored in a local `.env` file:

```bash
uv run --env-file .env uvicorn main:app --reload
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

## Chat UI

Open `http://127.0.0.1:8000/` for the browser chat. Conversations are saved in the current browser's local storage, so reloading restores the active chat and the sidebar lets you switch between earlier conversations or start a new one. With each submission, the UI sends the conversation ID and latest 8 completed turns through `POST /api/v1/messages`, allowing the twin to use that conversation's recent context. `GET /api/v1/config` lets the browser match the server's conversation, history, and message-length limits.

### Model fallbacks

Set optional comma-separated backup models. Pydantic AI tries them from left to right when the preceding model returns a model API error:

```dotenv
OPENROUTER_DECISION_MODEL=typesafe/jev-1.16
OPENROUTER_DECISION_FALLBACK_MODELS=perplexity/pplx-decider-v1.3:free,liquid/d1.2

OPENROUTER_MODEL=primary/chat-model
OPENROUTER_FALLBACK_MODELS=backup/chat-model,second-backup/chat-model
```

Decision backups must support the same single-category output. If every decision model fails, the guardrail returns its generic text fallback. If every chat model fails, the API returns HTTP 502.

## API versioning

The current API base path is `/api/v1`. Routes use resource-oriented URLs and standard HTTP methods:

| Method | Path | Success status | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/messages` | `201 Created` | Create a twin response from client-supplied message context |
| `GET` | `/api/v1/config` | `200 OK` | Read active frontend limits |
| `GET` | `/api/v1/health` | `200 OK` | Read service health |
| `GET` | `/api/v1/knowledge-snapshot` | `200 OK` | Read the diagnostic knowledge snapshot |

The chat page, `/static`, `/docs`, and `/openapi.json` remain unversioned. Chat messages still use client-supplied context; this change does not add server-side conversation storage.

The former `/agent`, `/config`, `/health`, and `/knowledge-snapshot` URLs remain as deprecated compatibility aliases. They are excluded from the primary OpenAPI schema and return `Deprecation: true` plus a `Link` header identifying their v1 successor. Legacy `POST /agent` keeps HTTP 200. No sunset date is currently set. Future breaking API changes require a new version rather than changing the v1 contract.

## API

### Health

```bash
curl http://127.0.0.1:8000/api/v1/health
```

```json
{"status": "ok"}
```

The health check does not call a model.

### Usage configuration

`GET /api/v1/config` returns `max_history_turns`, `max_message_characters`, and `max_texts_per_conversation` so the frontend can match the active server limits. It does not call a model or expose usage counts.

### Ask the twin

```bash
curl -X POST http://127.0.0.1:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"conversation_id": "7d4c1f0e-7e2e-4b6b-a3f0-0f30e5a1c111", "message": "What did you study at McGill?"}'
```

```json
{"bubbles": ["I did an exchange programme at McGill in Winter 2024."]}
```

Responses contain one to three non-empty `bubbles`. Simple replies use one bubble; longer replies split only at natural conversational boundaries. The frontend displays consecutive bubbles progressively and saves them as one conversational turn.

Requests contain one new message and an optional `history` list. Each history entry has a `role` of `user` or `assistant` and non-empty `content`, ordered from oldest to newest. For example:

```json
{
  "conversation_id": "7d4c1f0e-7e2e-4b6b-a3f0-0f30e5a1c111",
  "message": "What coffee do I like?",
  "history": [
    {"role": "user", "content": "I love arabica"},
    {"role": "assistant", "content": "Arabica is a great choice."}
  ]
}
```

Conversation content remains client-supplied, while usage counters persist in SQLite. Both ordinary and guardrail responses use the same `bubbles` contract. The twin answers questions about Dylan and engages in casual conversation, but briefly declines paraphrasing, rewriting, and unrelated assistant tasks. Invalid JSON, blank messages, missing fields, oversized history, overlong content, and unknown fields receive FastAPI validation errors. Rate-limited requests receive HTTP 429 before any model call. Chat-model failures return HTTP 502.

## Knowledge

The agent loads `knowledge_base/personality.md` first, followed by experience, education, and interests documents. Paths are sorted within each group, and `knowledge_base/example.md` is excluded.

Add 10–15 real text exchanges to `knowledge_base/chat_examples.md`, using one `Dylan:` line per reply bubble. Replace or remove every placeholder. The agent uses completed exchanges only for punctuation, capitalization, slang, and other writing-style habits; they are not factual sources.

Knowledge is injected directly into the agent instructions; there is no retrieval service. Restart the application after editing knowledge documents or chat examples.

## Usage limits and cost controls

Each accepted user text normally causes one decision-model call and one chat-model call. Retries and model fallbacks can add further attempts. Rate limits apply to user texts, not individual response bubbles.

The default allowances are 5 texts per minute and 30 per UTC day per IP, plus 20 user texts per conversation. The minute/day quota is shared across conversations on the same IP, so starting a new chat does not reset it. Only the latest 8 completed turns are sent to the model. Current and historical messages are limited to 1,000 characters, and chat responses are capped at 150 output tokens.

Counters are checked and incremented atomically in SQLite before any model request. Accepted attempts count even if a model later fails. Rejected requests return HTTP 429 and consume no model usage. The `data/` directory is excluded from Git.

Limits are per IP, not authenticated users; people sharing a network can share an allowance. Forwarded IP headers are not trusted automatically. Configure a trusted proxy correctly if the app is deployed behind one.

OpenRouter account or API-key spending settings provide the global billing backstop. The application does not calculate monthly dollar spend. There is no recruiter exception or AI-based quota relaxation.

## Guardrails

A Pydantic AI `OpenRouterDecisionsModel` sends each message to OpenRouter's `/api/v1/systemone` endpoint. The decision model selects exactly one label: `safe` or a category configured in `twin/guardrails.json`. When several categories could apply, it chooses the most relevant and safety-conscious one.

Safe messages continue to the knowledge-grounded twin agent. A guarded category uses a separate response agent that receives the conversation history, latest message, selected category, and every example response from that category. The guarded agent does not receive the knowledge snapshot, personality document, or chat examples. It adapts the examples into a natural response using the same `bubbles` contract and chat-model fallback configuration.

A decision timeout, refusal, invalid label, or model failure returns this fallback and blocks the unchecked message without calling either chat agent:

> My brain briefly left the chat. Try asking me about work, music, or coffee.

Pydantic AI handles decision transport retries. If the default Jev model is unavailable in your OpenRouter region, set another supported model such as `OPENROUTER_DECISION_MODEL=liquid/d1.2`.

### Add a guardrail or response

Edit only `twin/guardrails.json`:

```json
{
  "category": "harassment",
  "description": "Use when the message requests targeted harassment, demeaning content, or abuse.",
  "responses": [
    "Let's keep this friendly. Ask me about work, music, or coffee instead."
  ]
}
```

Add another string to `responses` whenever you want another generation example. Categories use lowercase letters, numbers, and underscores, and must be unique. Restart the application after changing categories, descriptions, or responses.

## Observability

Logfire instruments FastAPI and Pydantic AI. The guardrail adds selected category, latency, and failure metadata. Pydantic AI's native model spans contain confidence, token usage, cost, retries, and provider errors. Custom logs omit complete prompts and knowledge documents.

Set `LOGFIRE_TOKEN`, run the service, and open the Logfire project associated with the token to inspect linked request, decision, and chat-model traces.
