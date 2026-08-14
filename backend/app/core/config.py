import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load ONLY backend/.env, never any parent directory's .env. The default
# load_dotenv() walks upward looking for a .env file, which -- in this repo
# layout -- finds an unrelated .env at the repo root full of other
# projects' credentials (AWS/Azure/GCP/GitHub/etc.) and pulls all of it
# into this process's environment for no reason. Scoping the path closes
# that off; Oorigoo only ever reads the small set of vars below regardless,
# but there's no reason to hold the rest in memory too.
load_dotenv(dotenv_path=BASE_DIR / ".env", override=False)

# Overridable so the test suite can point at an isolated temp directory instead
# of ever touching real dev/prod data (see app/tests/conftest.py).
DATA_DIR = Path(os.getenv("OORIGOO_DATA_DIR", str(BASE_DIR / "data")))
VECTOR_DIR = DATA_DIR / "vectorstore"
UPLOAD_DIR = DATA_DIR / "uploads"
STATE_DIR = DATA_DIR / "state"

for d in (DATA_DIR, VECTOR_DIR, UPLOAD_DIR, STATE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Built-in agent skills (agentskills.io format, one SKILL.md per Oorigoo
# archetype -- see app.services.skill_engine.load_builtin_skills()). Repo
# layout keeps `agents/` as a sibling of `backend/` (BASE_DIR.parent); the
# Docker image instead copies it in as a sibling of `app/` inside the
# backend build context (BASE_DIR itself) -- try both, and simply skip
# built-in loading if neither exists rather than failing startup over it.
_agents_dir_override = os.getenv("OORIGOO_AGENTS_DIR")
if _agents_dir_override:
    AGENTS_DIR: Path | None = Path(_agents_dir_override)
elif (BASE_DIR.parent / "agents").is_dir():
    AGENTS_DIR = BASE_DIR.parent / "agents"
elif (BASE_DIR / "agents").is_dir():
    AGENTS_DIR = BASE_DIR / "agents"
else:
    AGENTS_DIR = None

# LLM provider: "heuristic" (default, 100% free/offline, no API key, no license issues),
# "ollama" (local open-source models via https://ollama.com), "openai", "anthropic",
# or "openrouter" (200+ models via a single OpenAI-compatible endpoint).
LLM_PROVIDER = os.getenv("OORIGOO_LLM_PROVIDER", "heuristic")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# OpenRouter — drop-in OpenAI-compatible gateway to 200+ models.
# Set OORIGOO_LLM_PROVIDER=openrouter (and OPENROUTER_API_KEY) to activate.
# Default model for both cost tiers is Gemini 3.7 Flash per operator choice
# -- app.services.model_router's cheap/premium split still applies to
# openai/anthropic (where a real cheap-vs-frontier price gap exists), but
# for openrouter both tiers resolve to the same model here rather than
# silently substituting a different vendor's model for "cheap" calls.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "google/gemini-3.7-flash")
OPENROUTER_CHEAP_MODEL = os.getenv("OPENROUTER_CHEAP_MODEL", "google/gemini-3.7-flash")

# Optional: only used by the "email" ecosystem integration. If SMTP_HOST is
# unset, email integrations record a simulated send instead of erroring.
SMTP_HOST = os.getenv("OORIGOO_SMTP_HOST", "")
SMTP_PORT = int(os.getenv("OORIGOO_SMTP_PORT", "587"))
SMTP_USER = os.getenv("OORIGOO_SMTP_USER", "")
SMTP_PASSWORD = os.getenv("OORIGOO_SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("OORIGOO_SMTP_FROM", "")

CORS_ORIGINS = os.getenv("OORIGOO_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")

# Approximate fully-loaded hourly cost of a knowledge worker, used for ROI estimates shown in the UI.
DEFAULT_HOURLY_COST_USD = float(os.getenv("OORIGOO_HOURLY_COST_USD", "45"))

# "Workslop" rework cost avoided per governance-intercepted low-quality output
# (see app.services.metrics). Defaults follow the commonly-cited HBR/BetterUp
# figure (~1.93 hours of colleague rework per incident, at DEFAULT_HOURLY_COST_USD)
# -- an external benchmark assumption, like DEFAULT_HOURLY_COST_USD above, not
# something Oorigoo measures about your organization. Override if you have your
# own figure.
WORKSLOP_REWORK_HOURS = float(os.getenv("OORIGOO_WORKSLOP_REWORK_HOURS", "1.93"))

MAX_UPLOAD_BYTES = int(os.getenv("OORIGOO_MAX_UPLOAD_MB", "15")) * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

RATE_LIMIT_MAX_REQUESTS = int(os.getenv("OORIGOO_RATE_LIMIT_MAX", "120"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("OORIGOO_RATE_LIMIT_WINDOW", "60"))

# Only trust X-Forwarded-For when Oorigoo genuinely sits behind a reverse
# proxy that sets it (e.g. the nginx container in docker-compose). Off by
# default: trusting that header with nothing in front of you lets any
# client spoof their apparent IP and dodge the rate limiter entirely.
TRUST_X_FORWARDED_FOR = os.getenv("OORIGOO_TRUST_X_FORWARDED_FOR", "false").lower() == "true"

# Environment marker. Only used to decide whether an insecure default secret
# should be a loud warning (dev) or a hard startup failure (production).
ENV = os.getenv("OORIGOO_ENV", "development")

# Auth. INSECURE_DEFAULT_JWT_SECRET is only ever used if OORIGOO_JWT_SECRET is
# unset -- fine for a local demo, NOT fine for a real deployment. main.py
# refuses to start on this default when OORIGOO_ENV=production, and logs a
# loud warning otherwise.
INSECURE_DEFAULT_JWT_SECRET = "oorigoo-dev-secret-change-me"
JWT_SECRET = os.getenv("OORIGOO_JWT_SECRET", INSECURE_DEFAULT_JWT_SECRET)
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = int(os.getenv("OORIGOO_JWT_EXPIRY_HOURS", "24"))

# Login brute-force protection.
MAX_LOGIN_ATTEMPTS = int(os.getenv("OORIGOO_MAX_LOGIN_ATTEMPTS", "5"))
LOGIN_LOCKOUT_SECONDS = int(os.getenv("OORIGOO_LOGIN_LOCKOUT_SECONDS", "60"))
