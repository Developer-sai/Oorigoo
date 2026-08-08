from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import config
from app.core.logging_config import configure_logging
from app.core.middleware import RateLimitMiddleware, RequestLoggingMiddleware
from app.routers import aide_router, auth_router, company_router, documents, governance_router, insights, workflows, workforce

configure_logging()
logger = logging.getLogger("oorigoo")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Oorigoo backend starting | llm_provider=%s", config.LLM_PROVIDER)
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
    allow_methods=["*"],
    allow_headers=["*"],
)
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
app.include_router(aide_router.router)



@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "oorigoo-backend", "llm_provider": config.LLM_PROVIDER}
