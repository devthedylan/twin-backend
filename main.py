import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import logfire
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from twin.agent import (
    build_guarded_prompt,
    build_message_history,
    create_agent,
    create_guarded_agent,
)
from twin.guardrails import Guardrail
from twin.knowledge import load_knowledge_snapshot
from twin.schemas import (
    MAX_HISTORY_TURNS,
    MAX_MESSAGE_CHARACTERS,
    ChatRequest,
    TwinResponse,
)
from twin.usage import UsageLimiter

logfire.configure(service_name="twin-backend")

import random

CONVERSATION_LIMIT_MESSAGES = [
    "We've hit the {limit}-message mark for this chat! Mind starting a fresh thread?",
    "This thread is getting pretty long ({limit} texts max). Spin up a new chat and let's keep going!",
    "Reached the {limit}-message limit here—start a new conversation if you want to keep chatting!",
]

DAILY_LIMIT_MESSAGES = [
    "My social battery is officially at 0% for today. Catch you tomorrow?",
    "I'm logging off for the day to recharge my brain. Let's pick this up tomorrow!",
    "I've hit my daily limit—time for me to rest. Hit me up tomorrow!",
]

RATE_LIMIT_MESSAGES = [
    "Whoa, slow down a bit! Give me a few seconds to catch up.",
    "You're typing faster than I can read—try again in a moment!",
    "Hold on, too many texts at once! Let's take a quick breather and try again shortly.",
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.knowledge_snapshot = load_knowledge_snapshot()
    app.state.usage_limiter = UsageLimiter()
    app.state.agent = create_agent(app.state.knowledge_snapshot)
    app.state.guarded_agent = create_guarded_agent()
    app.state.guardrail = Guardrail()
    logfire.info(
        "Application started",
        chat_model=os.environ["OPENROUTER_MODEL"].strip(),
        decision_model=app.state.guardrail.decision_model,
        knowledge_document_count=len(app.state.knowledge_snapshot.source_paths),
        knowledge_snapshot_characters=len(app.state.knowledge_snapshot.text),
    )
    yield


app = FastAPI(lifespan=lifespan)
api_v1 = APIRouter(prefix="/api/v1")
logfire.instrument_fastapi(app)
logfire.instrument_pydantic_ai()

FRONTEND_DIR = Path(__file__).parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

LEGACY_ROUTE_SUCCESSORS = {
    "/agent": "/api/v1/messages",
    "/config": "/api/v1/config",
    "/health": "/api/v1/health",
    "/knowledge-snapshot": "/api/v1/knowledge-snapshot",
}


@app.middleware("http")
async def mark_legacy_routes(request: Request, call_next):
    response = await call_next(request)
    successor = LEGACY_ROUTE_SUCCESSORS.get(request.url.path)
    if successor:
        response.headers["Deprecation"] = "true"
        response.headers["Link"] = f'<{successor}>; rel="successor-version"'
    return response


@app.get("/", include_in_schema=False)
async def chat_frontend() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@api_v1.post("/messages", response_model=TwinResponse, status_code=201)
async def create_message(chat: ChatRequest, request: Request) -> TwinResponse:
    usage_limiter = request.app.state.usage_limiter
    subject = request.client.host if request.client else "unknown"
    usage = usage_limiter.check_and_record(subject, chat.conversation_id)
    if not usage.allowed:
        if usage.reason == "conversation":
            detail = random.choice(CONVERSATION_LIMIT_MESSAGES).format(
                limit=usage_limiter.limits.per_conversation
            )
        elif usage.reason == "day":
            detail = random.choice(DAILY_LIMIT_MESSAGES)
        else:
            detail = random.choice(RATE_LIMIT_MESSAGES)
        headers = (
            {"Retry-After": str(usage.retry_after)}
            if usage.retry_after is not None
            else None
        )
        raise HTTPException(status_code=429, detail=detail, headers=headers)

    decision = await request.app.state.guardrail.check(chat.message)
    if decision.category == "fallback":
        return TwinResponse(bubbles=list(decision.responses))

    is_safe = decision.category == "safe"
    agent = request.app.state.agent if is_safe else request.app.state.guarded_agent
    prompt = (
        chat.message
        if is_safe
        else build_guarded_prompt(chat.message, decision.category, decision.responses)
    )

    try:
        result = await agent.run(
            prompt,
            message_history=build_message_history(chat.history),
        )
    except Exception as error:
        logfire.error(
            "Twin model request failed",
            error_type=type(error).__name__,
            error=str(error)[:500],
        )
        raise HTTPException(
            status_code=502, detail="The twin model could not generate a response"
        ) from error
    return result.output


@api_v1.get("/config")
async def get_config(request: Request):
    return {
        "max_history_turns": MAX_HISTORY_TURNS,
        "max_message_characters": MAX_MESSAGE_CHARACTERS,
        "max_texts_per_conversation": request.app.state.usage_limiter.limits.per_conversation,
    }


@api_v1.get("/health")
async def health_check():
    return {"status": "ok"}


@api_v1.get("/knowledge-snapshot")
async def get_knowledge_snapshot(request: Request):
    return request.app.state.knowledge_snapshot


@app.post("/agent", response_model=TwinResponse, include_in_schema=False)
async def legacy_run_agent(chat: ChatRequest, request: Request) -> TwinResponse:
    return await create_message(chat, request)


@app.get("/config", include_in_schema=False)
async def legacy_get_config(request: Request):
    return await get_config(request)


@app.get("/health", include_in_schema=False)
async def legacy_health_check():
    return await health_check()


@app.get("/knowledge-snapshot", include_in_schema=False)
async def legacy_get_knowledge_snapshot(request: Request):
    return await get_knowledge_snapshot(request)


app.include_router(api_v1)
