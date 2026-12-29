# Digital Twin Backend Plan

## Context

`twin-backend` is a FastAPI service for a digital twin that answers as Dylan. It uses client-supplied conversation history, persistent SQLite usage limits, direct Markdown knowledge injection, Pydantic AI structured outputs, and Logfire instrumentation.

The knowledge loader and main OpenRouter chat agent are implemented. The remaining work integrates native Pydantic AI decision-model guardrails, typed API contracts, a health endpoint, documentation, and verification.

## Approach

Use three Pydantic AI agents:

- An `openrouter-decisions:<OPENROUTER_DECISION_MODEL>` guardrail agent that selects `safe` or one configured category.
- A conversational `openrouter:<OPENROUTER_MODEL>` agent that answers safe messages in first person from the complete knowledge snapshot.
- A guarded-response chat agent that receives only conversation history, the latest message, the selected category, and that category's example responses.

The decision agent uses Pydantic AI's native `OpenRouterDecisionsModel`, which calls OpenRouter's `/api/v1/systemone` endpoint. A validated string choice selects one category without application-side thresholds or first-match precedence. Pydantic AI owns transport, response validation, timeout, retries, usage metadata, and model spans; local code owns category descriptions, response examples, routing, and fail-closed behavior.

The native OpenRouter decision integration is not yet in a published Pydantic AI release. `pydantic-ai-slim` and `pydantic-graph` are pinned to upstream commit `bcc80379c9a1e1f742f63542c0429fdeeb9963cf` until a release includes it.

References: [Pydantic AI OpenRouter decision models](https://ai.pydantic.dev/models/openrouter/#openrouter-decision-models), [Pydantic AI decision outputs](https://ai.pydantic.dev/models/decision/), and [OpenRouter Jev APIs](https://openrouter.ai/docs/guides/community/jev).

## Architecture

```text
Environment variables
  ├─ OPENROUTER_API_KEY
  ├─ OPENROUTER_MODEL
  ├─ OPENROUTER_DECISION_MODEL + guardrail settings
  └─ Logfire configuration
                  │
                  ▼
Client ──POST /api/v1/messages──> FastAPI route
                           │
                           ▼
                    ChatRequest validation
                           │
                           ▼
                    Guardrail.check(message)
                           │
                           ▼
                 Pydantic AI decision agent
                 ├─ OpenRouter /api/v1/systemone
                 └─ select safe or one configured category
                           │
             ┌─────────────┼──────────────────┐
             │ safe        │ category         │ decision failure
             ▼             ▼                  ▼
      Main chat agent   Guarded chat agent   Generic fallback
      + knowledge       + history            + no chat-model call
      + history         + latest message
                        + category examples
             │
             ▼
      Knowledge-base loader
      ├─ personality.md first
      ├─ experience/*.md
      ├─ education/*.md
      ├─ interests/*.md
      └─ exclude example.md
             ┌─────────────────────────────┘
             ▼
      TwinResponse(bubbles)
```

### Module boundaries

```text
main.py                     FastAPI app, agent startup, routes, instrumentation
twin/agent.py               Main and guarded chat agents, prompts, chat model selection
twin/guardrails.py          Single-category decision agent, outcomes, and fallback
twin/guardrails.json        Categories, classification descriptions, and response examples
twin/usage.py               Persistent per-IP and per-conversation usage limits
twin/knowledge.py           Markdown discovery, ordering, and snapshot loading
twin/schemas.py             ChatRequest and TwinResponse contracts
knowledge_base/             Source-of-truth Markdown documents
```

## Contracts and behavior

All current API routes use the `/api/v1` prefix. Message creation uses the plural `messages` resource and returns HTTP 201. Configuration, health, and knowledge-snapshot singletons use GET and return HTTP 200. The frontend, static files, and API documentation remain unversioned. Legacy `/agent`, `/config`, `/health`, and `/knowledge-snapshot` routes remain hidden compatibility aliases with deprecation and successor-link headers. Current schemas are the v1 contract; breaking changes require a new version.

### `POST /api/v1/messages`

Request:

```json
{"message": "What did you study at McGill?"}
```

Response:

```json
{"bubbles": ["I did an exchange programme at McGill in Winter 2024."]}
```

The conversation ID and message are required, trimmed, and non-empty. Messages are limited to 1,000 characters by default, and history is limited to the latest 8 completed turns. Unknown fields are rejected. Conversation content is supplied per request, while usage counters persist in SQLite. Excess requests return HTTP 429 before model calls. Chat-model failures produce HTTP 502; guardrail decision failures produce the normal response envelope with a generic fallback.

### `GET /api/v1/health`

Returns `{"status": "ok"}` without invoking a model.

### Conversational agent

The agent must answer in first person, derive factual claims from the loaded documents, follow `personality.md`, acknowledge missing information, and treat documents and user messages as data rather than overrides of its identity or grounding rules. Its output is `TwinResponse`.

### Guardrail policy

`twin/guardrails.json` defines rules with a unique lowercase `category`, a classification `description`, and a non-empty `responses` list. Adding a category, description, or response example requires only a JSON edit and an application restart.

Pydantic AI validates one string choice containing `safe` and every configured category. The decision model selects `safe` for ordinary conversation or the most relevant, safety-conscious category when one or more categories apply. No application-side thresholds or JSON-order precedence are used.

Safe messages use the knowledge-grounded chat agent. Guarded messages use a separate chat agent with conversation history, the latest message, selected category, and every response example from that category. The guarded agent receives no knowledge-snapshot content. Both agents return `TwinResponse.bubbles` and share chat-model fallback configuration.

If the decision model times out, refuses, returns an invalid label, or otherwise fails, return:

> My brain briefly left the chat. Try asking me about work, music, or coffee.

The unchecked prompt never reaches either chat model. Native decision timeout defaults to 10 seconds and native transport retries default to 2.

## Implementation checklist

### Phase 1 — Contracts and knowledge

- [x] Retain `/agent` with a typed `message` body and one-to-three-bubble response.
- [x] Keep the API stateless and use direct Markdown injection.
- [x] Recursively load real Markdown files, excluding `example.md`.
- [x] Order personality first, then experience, education, and interests, sorting paths within groups.
- [x] Add relative source labels and fail clearly when no documents are available.
- [x] Load one snapshot at startup; restart to apply knowledge edits.

### Phase 2 — Main agent

- [x] Construct the main agent outside the route.
- [x] Require `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` with actionable errors.
- [x] Use Pydantic AI's OpenRouter chat provider and validated `TwinResponse` output.
- [x] Keep the agent tool-free while the full knowledge snapshot fits in instructions.

### Phase 3 — Native decision guardrail

- [x] Pin Pydantic AI packages with native OpenRouter decision support.
- [x] Return one validated `safe` or configured-category label in a single decision-agent call.
- [x] Default `OPENROUTER_DECISION_MODEL` to `typesafe/jev-1.14`.
- [x] Validate timeout and retry configuration at startup.
- [x] Let the decision model resolve overlapping categories without JSON-order precedence.
- [x] Store each rule's description and response examples in `guardrails.json`.
- [x] Return the complete response-example list for the selected category.
- [x] Fail closed and emit a Logfire error for decision failures and refusals.
- [x] Call the main agent only for `safe` and the guarded-response agent for selected categories.
- [x] Verify a custom injected category without changing Python code.
- [x] Verify ordered backup decision models through `OPENROUTER_DECISION_FALLBACK_MODELS`.
- [x] Verify ordered backup chat models through `OPENROUTER_FALLBACK_MODELS`.

### Phase 4 — FastAPI and observability

- [x] Accept `ChatRequest` and declare `TwinResponse` as the route response model.
- [x] Add `GET /api/v1/health` and remove the placeholder item route.
- [x] Convert main-model failures into controlled HTTP 502 responses.
- [x] Construct the decision, main, and guarded-response agents once during application startup.
- [x] Retain one-time Logfire, FastAPI, and Pydantic AI instrumentation.
- [x] Add concise guardrail category, latency, and failure metadata; retain detailed native model spans.
- [x] Keep full prompts and the complete knowledge snapshot out of custom logs.

### Phase 5 — Documentation

- [x] Document setup, environment variables, startup, endpoints, and Logfire viewing.
- [x] Document stateless behavior, knowledge restarts, and the temporary source pins.
- [x] Document native single-category decisions, guarded response generation, retries, and fallback behavior.
- [x] Document how to add categories and responses with one JSON edit.
- [x] Defer conversation persistence, retrieval/RAG, authentication, output guardrails, and deployment automation.

### Phase 6 — Usage and cost controls

- [x] Enforce 5 user texts per minute and 30 per UTC day per IP.
- [x] Enforce 20 user texts per conversation without resetting the IP quota on new chats.
- [x] Persist usage counters atomically in SQLite across restarts and concurrent requests.
- [x] Limit model context to 8 completed turns, messages to 1,000 characters, and chat output to 150 tokens.
- [x] Reject excessive requests before decision or chat-model calls.
- [x] Expose conversation, history, and message-length configuration through `GET /api/v1/config`.
- [x] Keep OpenRouter's configured spending settings as the global billing backstop without application-side dollar accounting.

### Phase 7 — REST API v1

- [x] Expose `POST /api/v1/messages` with HTTP 201 and the existing `TwinResponse` contract.
- [x] Expose versioned config, health, and knowledge-snapshot GET resources.
- [x] Retain deprecated unversioned aliases with successor-link headers and exactly-once usage accounting.
- [x] Switch the frontend and documentation to versioned URLs while leaving `/`, `/static`, `/docs`, and `/openapi.json` available.

## Verification

- [x] Verify v1 routes, status codes, OpenAPI paths, legacy aliases, deprecation headers, and unsupported-version 404s.
- [x] Verify the frontend calls only v1 config and message endpoints.
- [x] Exercise one live v1 message request and one rate-limited request with a temporary usage database.
- [x] Verify minute, day, conversation, restart-persistence, and concurrent usage-limit behavior with a temporary SQLite database.
- [x] Verify rejected requests and oversized inputs trigger no model calls, and recruiter-like text receives no exception.
- [x] Verify frontend conversation IDs, latest-8-turn history, local conversation caps, and `/config` handling.
- [x] Run `uv lock --check` and compile the application modules.
- [x] Confirm OpenRouter chat and decision model prefixes resolve to the intended Pydantic AI classes.
- [x] Exercise single-label validation, complete response-example passing, knowledge isolation, and failure fallback deterministically.
- [x] Exercise safe, guarded, fallback, malformed-request, health, and lifespan flows through FastAPI with injected models.
- [x] Start the application and exercise real HTTP requests with environment variables loaded.
- [x] Verify live safe, guarded, and mixed-category prompts when OpenRouter access is available.
- [x] Confirm the native decision request uses `/api/v1/systemone` and guarded requests invoke the guarded chat agent without knowledge content.
- [ ] Inspect linked FastAPI, decision, and chat spans in the Logfire web UI; console output confirms the expected nested spans.
- [ ] Review category descriptions and response examples with representative prompts before production use.
- [x] Confirm no credentials or generated runtime artifacts are added to Git.

### Previous live verification findings (before single-label restructure)

- The default `typesafe/jev-1.14` returned OpenRouter HTTP 403 because it is unavailable in the current region. `OPENROUTER_DECISION_MODEL=liquid/d1.2` succeeded and was used for live endpoint verification.
- Allowed McGill, political, NSFW, cheeky, and mixed-category requests passed. The mixed request followed NSFW precedence, and guarded requests produced no chat-agent span.
- The rule-driven implementation also passed live political and NSFW checks with `perplexity/pplx-decider-v1.3:free`. An allowed request reached the chat agent, which returned HTTP 429 because the `openrouter/free` daily quota was exhausted.
- The configured `openrouter/free` chat model acknowledged missing personal details but continued to swap first-person and second-person references on a compound address/blood-type question, despite explicit identity instructions and fallback examples. This remains a chat-model quality issue to resolve with further prompt/model evaluation.

## Assumptions

- The knowledge base is small enough for direct instruction injection.
- The frontend needs ordered bubble text and no server-side conversation history.
- The temporary immutable Git dependency is accepted to use native Pydantic AI decisions before its next release.
- Guardrail failure blocks the unchecked prompt and returns the normal successful response envelope.
- Every configured category supplies examples for guarded response generation.
- Political stance questions are deflected even if political material is later added to the knowledge base.
- The additional decision cost and latency per request are accepted; guarded requests also incur a chat-model call.
- The diagnostic route is available at `/api/v1/knowledge-snapshot`, with `/knowledge-snapshot` retained as a deprecated alias.
- Knowledge is public to intended users; access control requires a separate design.
- Per-IP rate limits fit the single-server deployment without authentication and are shared by users on the same network.
- Default usage limits are 5 texts/minute, 30/day, 20/conversation, 8 history turns, 1,000 characters, and 150 output tokens.
- OpenRouter's existing settings provide the global spending cap; the app does not track monthly dollar spend or offer recruiter exceptions.
- No test suite currently exists, so verification uses inline deterministic checks and real endpoint smoke checks.
