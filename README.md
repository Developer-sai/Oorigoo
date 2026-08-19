# Oorigoo — AI Workforce Operating System

[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB.svg)](https://reactjs.org/)
[![Vite](https://img.shields.io/badge/Vite-6.4-646CFF.svg)](https://vitejs.dev/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Workflow%20Engine-FF6F61.svg)](https://langchain-ai.github.io/langgraph/)
[![SQLite](https://img.shields.io/badge/SQLite-Persistence-003B57.svg)](https://www.sqlite.org/)

Not a JD-to-agents generator — that's just the first experience. Oorigoo reads how an
organization actually works (job descriptions, SOPs, policies, any department) and
automatically builds, deploys, and governs the AI workforce to run it.

A **Business Intelligence Engine** extracts a structured role from any uploaded document
(or a JD plus supporting company docs, merged into one). The **AI Workforce Generator**
picks from 11 agent archetypes — plus a role-specific **Specialist agent** built from that
JD's own top responsibility — so a Sales, Engineering, HR, or QA role each produce a
genuinely different, relevant pipeline, not a reused template. A **LangGraph** workflow
engine runs that team end to end with a real interrupt checkpoint before anything
high-impact. The **Human Governance Layer** approves, modifies, or rejects before
publication — and on approval, the **Ecosystem Integrations** layer can deliver the final
report to Slack, email, or any webhook-based tool. A **Knowledge Graph** connects every
role, document, KPI, rule, skill, workforce, and agent Oorigoo has ever generated. When a
human edits an agent's output via "Modify" in the Governance Console, that correction is
stored and fed back into that agent type's prompt on future runs — a real, verifiable
feedback loop (not fine-tuning or RLHF, but not fake either).

**Company Hub**: the client organization's own internal structure — Teams/Departments,
Employees, and New Hires — lives in Oorigoo too. Pick any employee or new hire, paste or
describe their role, and generate an AI workforce tailored to them, linked to their record.

Everything runs on free, open-source components with no required paid API keys and no
licensing exposure — the default LLM "provider" is a deterministic offline heuristic engine,
auth is JWT + stdlib password hashing (no vendor auth service), and persistence is SQLite
(no server to run, no license).

## Repository layout

```
agents/                       Built-in agentskills.io skill packages, one per archetype (see docs/AGENTS.md)
backend/                      FastAPI + LangGraph + SQLite service (Python, venv)
frontend/                     React + Vite operator console (Node)
docs/                         Architecture notes and supplementary documentation
miscellaneous/landing-page/   React + Vite marketing site (Node) -- not part of the core product
docker-compose.yml, */Dockerfile   Containerized deployment for backend/frontend/landing-page
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for a tour of the backend's `services/` layer.

## Backend

```bash
cd backend
python -m venv venv
./venv/Scripts/pip install -r requirements.txt   # Windows
# source venv/bin/activate && pip install -r requirements.txt   # macOS/Linux

./venv/Scripts/python -m app.create_admin --org "Your Company" --email admin@yourcompany.com \
    --password "a-real-password" --name "Your Name"    # one-time: creates your first admin account
./venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

- API docs: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/api/health
- Test suite (isolated from real data — see `app/tests/conftest.py`):
  `./venv/Scripts/pip install -r requirements-dev.txt && ./venv/Scripts/python -m pytest`
- Manual smoke script (don't run alongside a live server — see the file's docstring):
  `./venv/Scripts/python -m app.tests.manual_e2e_check`

### First login

There's no public self-registration endpoint (a company's internal tool shouldn't let
anyone sign themselves up), so `app/create_admin.py` is the one bootstrap path for a fresh
install. It creates exactly the organization and admin account you tell it to — no fake
org name, no synthetic employees or teams, no example data. Everything you see in the app
after that is real data you enter yourself. Once logged in, create further users via
`POST /api/auth/users`.

### Auth

Simple JWT auth, no vendor dependency. No public self-registration — a company's internal
tool shouldn't let anyone sign themselves up; new accounts are created by an admin via
`POST /api/auth/users`. Three roles: `admin` (full access, including user management),
`manager` (can create teams/employees, onboard employees), `employee` (read-only). Password
hashing is stdlib `pbkdf2_hmac`, tokens are `pyjwt` (both pure Python, no native deps).

Set `OORIGOO_JWT_SECRET` before any real deployment — the built-in default is logged as an
explicit warning on startup and is not meant to be used past a local demo.

### Database

SQLite (`backend/data/oorigoo.db`), replacing an earlier JSON-file store entirely.
Organizations/teams/users/employees are real relational tables; workforces, runs,
governance requests, audit log, learning records, and integration results are one-row-
per-item document tables (id + JSON blob + indexed parent id) — a deliberate, honest
middle ground between "everything in one JSON blob" and a full column-by-column schema for
deeply nested Pydantic models. See `app/core/db.py`.

Two limitations worth knowing before you rely on this for a real deployment:

1. A run that's mid-execution or paused-for-approval when the process restarts loses its
   in-memory LangGraph checkpoint. On restart it's automatically settled into a terminal
   `error` state with a clear explanation rather than left stuck forever — but it genuinely
   can't be resumed. Start a new run.
2. **Don't run two backend processes against the same `data/` directory** (e.g. a live
   `uvicorn` server plus `manual_e2e_check.py`, or multiple `uvicorn` workers). Each
   process's startup cleanup will mark the *other* process's still-active runs as orphaned.
   SQLite itself handles the concurrent access fine — this is about in-memory run state,
   not the database. The Dockerfile runs a single worker for this reason.

### LLM provider (optional upgrade)

Default is `heuristic` (free, offline, zero setup, and honestly pretty crude — it's a
sentence-extractor, not real reasoning). To use a real model, set env vars (e.g. in
`backend/.env`):

```
OORIGOO_LLM_PROVIDER=ollama        # or openai / anthropic
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1
```

### Ecosystem integrations (optional)

Add a Slack webhook, generic REST webhook (CRM/Jira/any tool), or email target to a
workforce from Workforce Studio. Nothing is required to configure — an integration with no
real target records a "simulated" delivery instead of failing. Email needs SMTP env vars
(`OORIGOO_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM`) to actually send.

## Frontend (operator console)

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, proxies /api to the backend on :8000
```

Pages: Dashboard, **Company Hub** (org/teams/employee directory, onboarding), Document
Ingestion, Workforce Studio, Governance Console, Execution Tracker, Knowledge Graph — see
`src/pages/`. Login is required for everything except the login screen itself; the JWT is
stored in `localStorage` and attached to every API call. WebSocket at
`/api/workflows/ws/{run_id}` streams live agent step events and integration delivery
results; since browsers can't set custom headers on a WS handshake, the same JWT travels as
a `?token=` query parameter and gets the same validation as any REST call (see Security
below).

## Landing page

React + Vite, same stack as the operator console:

```bash
cd miscellaneous/landing-page
npm install
npm run dev      # http://localhost:5500
```

## Docker

```bash
docker compose up --build
```

Backend on `:8000`, operator console on `:8080` (nginx, proxies `/api` to backend), landing
page on `:8081`. Backend data (including the SQLite file) persists in a named volume
(`oorigoo-data`). Written and reviewed carefully, but **not yet verified with a live
`docker build`** in this environment — check `backend/Dockerfile`, `frontend/Dockerfile`,
`miscellaneous/landing-page/Dockerfile` before trusting it blindly in production. Note the
backend service now builds from the repo root (`context: .` in `docker-compose.yml`), not
`./backend`, so it can also copy in `agents/` — see `backend/Dockerfile`.

## Security

What's actually hardened, in one place, so nothing here has to be taken on faith — every
item below has a test in `backend/app/tests/test_security.py` and was also exercised live
against a running server.

**Auth & session integrity**
- JWT auth (`pyjwt`), password hashing via stdlib `pbkdf2_hmac` — no vendor dependency.
- New passwords must be 8+ characters with at least one uppercase letter and one digit
  (`CreateUserRequest` validator in `app/core/schemas.py`).
- Every token carries a `token_version` claim checked against the user's current value in
  the database on every request. Changing a password or role, or deactivating a user, bumps
  that version — every outstanding token for that user is invalidated immediately, not just
  at next login (`app/core/auth.py`, `company.bump_token_version()`).
- Login brute-force lockout: 5 failed attempts for the same email within 60 seconds returns
  `429` and blocks further attempts until the window clears (`assert_not_locked_out()` in
  `app/core/auth.py`). Keyed by the attempted email, not source IP, so it can't be bypassed
  by rotating IPs.
- The WebSocket endpoint validates the same JWT (as a `?token=` query param, including the
  `token_version` check) before ever upgrading the connection — an unauthenticated client
  never joins the broadcast. Closing before `accept()` means uvicorn rejects the handshake
  outright (HTTP 403) rather than delivering a completed-then-closed connection.

**Prompt-injection defense-in-depth** (`app/core/sanitize.py`) — applied to any text that
flows into an LLM prompt or gets stored for later re-injection (learned corrections):
strips control and zero-width characters some payloads use to hide content, truncates so no
single document or correction can dominate an agent's context, and flags (rewrites visibly,
never silently drops) a short list of common jailbreak phrases like "ignore previous
instructions." Stated honestly: this is not a complete solution — no purely textual filter
is. The real backstop is the **Human Governance Layer**: every agent output, sanitized or
not, requires a person to approve, modify, or reject it before anything publishes or fires
an integration.

**Input & upload validation**
- Uploaded files are checked against an extension whitelist (`.pdf`, `.docx`, `.txt`, `.md`)
  and, for pdf/docx, their actual magic bytes — a renamed `.exe` doesn't get through just
  because someone changed the extension (`app/routers/documents.py`).
- Governance decisions cap `notes` (1000 chars) and `modified_output` (5000 chars); the
  "run not resumable" case returns a generic message to the client while logging the real
  detail server-side, so internal state isn't exposed in an error response.

**Transport & infra**
- `SecurityHeadersMiddleware` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, and a restrictive `Content-Security-Policy` on every
  response (this is a pure JSON API — no inline scripts/styles to allow).
- Sliding-window rate limiting per client IP; `X-Forwarded-For` is only trusted if
  `OORIGOO_TRUST_X_FORWARDED_FOR=1` is explicitly set (default off, since trusting it by
  default lets any client spoof their own rate-limit bucket).
- CORS allows only the configured frontend origins, with an explicit method/header
  allowlist (not `["*"]`).
- Startup refuses to run with the default JWT secret when `OORIGOO_ENV=production` —
  fails fast instead of silently deploying an insecure default.

**Known limitations** (same shape as the existing SQLite multi-process caveat above): the
rate limiter and login-lockout counters are in-memory and per-process. They work correctly
for this app's documented single-worker deployment but don't share state across multiple
`uvicorn` workers or processes — not a concern until this scales past one process, at which
point it'd need a shared store (Redis or similar).

## End-to-end flow

1. **Log in** at `/login` (seed a demo company first — see above).
2. **Company Hub** — see your organization's teams and employee directory. Pick any
   employee or new hire without a workforce yet, paste or describe their role, and click
   Generate — this runs the same BI Engine + Workforce Generator as Document Ingestion, then
   links the result to that employee's record.
3. **Workforce Studio** — the generated pipeline (a role-specific Specialist agent, then
   whichever of Research/Analyst/Root Cause/Quality/Security/Compliance/Documentation/
   Operations/Reporting the role's own text triggers, ending in **Human Review**), plus
   estimated hours/cost saved. Configure Slack/webhook/email integrations here too.
4. **Run Workflow** — LangGraph executes each agent in sequence and interrupts before the
   Human Review node. Agents whose archetype has past human corrections on file (same
   archetype + industry) get those corrections injected into their prompt.
5. **Governance Console** — approve, modify, or reject. Approving/modifying resumes the
   graph, produces the final report, fires any configured integrations, and — if modified —
   stores the correction for future runs to learn from. The reviewer identity comes from
   your authenticated session, not client input.
6. **Knowledge Graph** — every role, document, KPI, rule, skill, workforce, and agent
   generated so far, connected; departments view shows roles clustered by industry.

## Is this ready to show a real client?

**As a live-demo MVP for one company's internal use: yes**, with the caveats above (change
the seed password, set a real `OORIGOO_JWT_SECRET`, don't run two backend processes against
the same data dir).

**As a scaled, multi-client SaaS platform: no, and deliberately not attempted.** This
deployment is scoped to one organization (the client company), not a multi-tenant system
with an org-switcher and per-org data isolation across every endpoint — that's real
additional work, not something to fake. There's also no rate-limit tuning for 300
concurrent users, no email verification/password-reset flow, and no audit-log export for
compliance review. All addressable, none pretended away.

## Notes

- "Oorigoo" is an intended working brand name — the product vision doc flags that
  similar names exist in other industries, so run a trademark/domain search before
  investing further in branding.
- The landing page's "example workforces" (Software Architect/Coding/Testing/... for a
  Software Engineer JD, etc.) are illustrative product-vision copy, not a literal dump of
  the live agent archetypes — see `backend/app/services/workforce_generator.py` for what
  the running system actually generates today (verified via the test suite).
- Roadmap phases 3–4 (multi-department orchestration, workforce marketplace, self-improving
  *workflows* at the orchestration level, org-wide autonomy) are vision, not built. The
  Knowledge Graph (organization mapping) and per-agent learning-from-correction described
  above ARE built, in an intentionally honest, non-database-dependent form — see the
  Roadmap section on the landing page for the full picture of what's live vs. ahead.
