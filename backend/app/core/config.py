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
# Set OORIGOO_LLM_PROVIDER=openrouter to activate.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")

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
