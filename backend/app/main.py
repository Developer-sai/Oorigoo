from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import config
from app.core.logging_config import configure_logging
from app.core.middleware import RateLimitMiddleware, RequestLoggingMiddleware, SecurityHeadersMiddleware
from app.routers import (
    auth_router,
    budget_router,
    company_router,
    consultation_router,
    documents,
    dsl_router,
    governance_router,
    insights,
    metrics_router,
    skills_router,
    state_graph_router,
    workflows,
    workforce,
)

configure_logging()
logger = logging.getLogger("oorigoo")

# Fail fast rather than silently run an internal tool wide open: refuse to
# start with the built-in JWT secret once OORIGOO_ENV=production is set. In
# any other environment this is a loud warning, not a hard stop, so local
# dev and the seeded demo keep working with zero setup.
if config.ENV == "production" and config.JWT_SECRET == config.INSECURE_DEFAULT_JWT_SECRET:
    print(
        "FATAL: OORIGOO_ENV=production but OORIGOO_JWT_SECRET is unset. "
        "Refusing to start with a forgeable, publicly-known signing secret. "
        "Set OORIGOO_JWT_SECRET to a real random value.",
        file=sys.stderr,
    )
    raise SystemExit(1)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Oorigoo backend starting | llm_provider=%s | env=%s", config.LLM_PROVIDER, config.ENV)
    if config.JWT_SECRET == config.INSECURE_DEFAULT_JWT_SECRET:
        logger.warning(
            "OORIGOO_JWT_SECRET is not set -- using the insecure built-in default. "
            "Fine for a local demo, NOT fine for any real deployment."
        )
    yield


app = FastAPI(
    title="Oorigoo AI Workforce Operating System",
    description="Transform business knowledge into intelligent, human-governed AI workforces.",
    version="0.1.0",
    lifespan=lifespan,
)

# Order matters: outermost added last runs first. Rate limit before logging so
# throttled requests don't spam the request log at high volume.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    RateLimitMiddleware,
    max_requests=config.RATE_LIMIT_MAX_REQUESTS,
    window_seconds=config.RATE_LIMIT_WINDOW_SECONDS,
)

app.include_router(auth_router.router)
app.include_router(company_router.router)
app.include_router(documents.router)
app.include_router(workforce.router)
app.include_router(workflows.router)
app.include_router(governance_router.router)
app.include_router(insights.router)
app.include_router(metrics_router.router)
app.include_router(budget_router.router)
app.include_router(skills_router.router)
app.include_router(state_graph_router.router)
app.include_router(consultation_router.router)
app.include_router(dsl_router.router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "oorigoo-backend"}
