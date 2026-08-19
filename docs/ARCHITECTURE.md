# Oorigoo Backend Architecture

This document orients a new contributor around `backend/app/services/` --
30+ modules that have grown organically as Oorigoo picked up real CS
techniques (Merkle trees, BM25/HNSW hybrid search, PageRank, circuit
breakers, etc.) and agent-engineering concepts (harnesses, tool
registries, evals, tracing). It is grouped by what each module is
*for*, not alphabetically, so the shape of the system is visible at a
glance. Individual modules carry their own detailed docstrings; this file
is the map, not the territory.

For the `agents/` directory specifically (one `SKILL.md` per built-in
archetype), see [`AGENTS.md`](./AGENTS.md).

## Request flow, top to bottom

```
JD / document upload
        |
        v
  bi_engine.py            AST parse (Merkle-hashed sections) -> BusinessRoleSchema
        |
        v
  [ optional: consultation.py -- pre-decision chat about the roster/risk
    posture, held BEFORE a WorkforceTeam is ever generated; opt-in, see
    "Pre-decision consultation" below ]
        |
        v
  workforce_generator.py  role research brief + agent roster + rationale
        |                 -> WorkforceTeam (architecture_status=PENDING_APPROVAL)
        v
  [ human approves the proposed architecture; readiness_scorer.py gives a
    deterministic 0-100 pre-flight score to inform that decision ]
        |
        v
  workflow_engine.py      LangGraph StateGraph: one node per agent, executed
        |                 in order, paused (interrupt_before) at Human Review
        v
  governance.py           approve / modify / reject -- hash-chained audit log
        |
        v
  integrations.py         approved output delivered to Slack/email/webhooks
```

### Pre-decision consultation

`consultation.py` fills a gap the flow above otherwise has: every existing
human checkpoint is *post-hoc* -- reviewing a `WorkforceTeam` that already
exists (`PENDING_APPROVAL`), or a live run paused at Human Review. There
was no way to discuss the roster *before* the first proposal is even
generated. A `ConsultationSession` is a short-lived chat scoped to one
`BusinessRoleSchema`: a small deterministic keyword parser extracts
explicit directives ("add compliance", "exclude documentation",
"risk-gate this") and applies them to a `ConsultationPreferences` object
in real time, while a grounded free-text reply (via the existing
`llm_provider` chain -- no new resilience/routing code) explains
tradeoffs or answers questions. Resolving a session hands its
`forced_include`/`forced_exclude`/`risk_gated_approval` straight into
`workforce_generator.generate_workforce()` (via
`/api/workforce/generate?consultation_session_id=...`), so the
negotiation actually shapes the generated roster -- not just cosmetic
chat bolted onto an unrelated generation call. Entirely opt-in: omitting
`consultation_session_id` generates exactly as it always has.

## Core domain services

| Module | What it owns |
|---|---|
| `bi_engine.py` | Parses uploaded documents into a `BusinessRoleSchema`. AST-style section parsing, SHA-256/Merkle change detection, content-addressed version history, inverted-index clause search, PageRank clause ranking, MinHash near-duplicate dedup. Falls back to sentence/clause-level classification for free-form prompts with no markdown structure at all, so a pasted conversational description (not just a structured JD) still extracts real responsibilities/KPIs/rules. |
| `workforce_generator.py` | Turns a role into an `AgentDefinition` pipeline. Keyword-triggered archetype selection (with optional forced include/exclude from a resolved consultation), per-agent rationale, risk-scored human-in-the-loop gating, the architecture-approval lifecycle (`PENDING_APPROVAL` -> `APPROVED`). Prefers each archetype's own `agents/<name>/agent.py` (see `agent_loader.py` / `AGENTS.md`) over its built-in dict tables, falling back gracefully if one is missing or broken. |
| `consultation.py` | Pre-decision chat about the proposed roster/risk posture, held before a `WorkforceTeam` exists. Deterministic directive parsing + grounded free-text replies via the existing `llm_provider` chain. See "Pre-decision consultation" above. |
| `readiness_scorer.py` | Deterministic (no LLM) 0-100 deployment-readiness score for an already-generated `WorkforceTeam` across four pillars (Role Fit, Security, Operational, Economics), computed from the team's own fields -- reproducible, not a model's self-assessment. |
| `workflow_engine.py` | The LangGraph execution engine: builds/compiles the `StateGraph` per run, knapsack-budgeted context assembly, skill activation, every guardrail (architecture approval, team budget, output verification) checked per step -- and, per agent, a real ReAct loop (`react_core.py` + `agents/<name>/base_agent.py`) rather than a single-shot LLM call. |
| `state_graph_engine.py` | Models each agent's real internal execution lifecycle (the same control flow `workflow_engine._make_node()` runs) as an inspectable 10-state node/edge graph, plus the team-level pipeline graph, a standalone-Python export, and a side-effect-free dry-run simulator. Backs the State Graph Studio UI. |
| `governance.py` | The human approval queue and its audit trail: hash-chained (tamper-evident) log, Bloom-filter existence checks, interval-tree "what was open at time T" queries, LSM-style archival, FTS5 search. |
| `integrations.py` | Post-approval delivery (Slack/webhook/email), outbox pattern (durable intent before send) + idempotency guard against double-delivery. |
| `learning.py` | Human "Modify" corrections -> reusable guidance. Cosine-similarity retrieval of past corrections, Myers-diff-based guideline distillation, conversion into exportable Agent Skills. |
| `company.py` | The client organization's own structure (orgs/teams/employees/users) -- distinct from AI `WorkforceTeam`s. |

## Retrieval & memory

| Module | What it owns |
|---|---|
| `memory_store.py` | Hybrid RAG: BM25 inverted index + HNSW-style approximate nearest-neighbor search, combined via Reciprocal Rank Fusion; sentence-boundary chunking. |
| `memory_policy.py` | TTL decay for long-term memory, immediate cleanup of a run's short-term seed context. |
| `knowledge_graph.py` | The org graph (roles/departments/agents/KPIs/rules/skills), persisted as an adjacency list. BFS impact analysis, Kahn's topological sort, PageRank centrality. |

## Agent runtime

| Module | What it owns |
|---|---|
| `agent_loader.py` | Dynamically loads each archetype's `agents/<name>/agent.py` (name/goal/instructions/rationale/triggers as real code, not dict entries), with a module cache and graceful fallback if a file is missing or broken. |
| `agent_harness.py` | Per-step sandbox: which tools/memory an agent may touch, hard context/output size ceilings. |
| `agent_tools.py` | Schema-validated, timeboxed tool calls that can never crash the pipeline. |
| `agent_evals.py` | Trajectory-level scoring of a whole run (not a single call): completeness, output quality, grounding, governance compliance. |
| `permissions.py` | Capability model -- only an approved Human Review step may trigger integrations. |
| `orchestration.py` | Named strategies (single-agent / linear / dependency-graph) with their documented failure modes. |
| `tracing.py` | Per-step structured spans (SQLite-backed) -- "what happened at step 14 of 30" is a query, not a log grep. |
| `skill_parser.py` / `skill_engine.py` | The agentskills.io integration: spec-compliant `SKILL.md` parsing/validation, progressive-disclosure registration/activation/resource loading. See `AGENTS.md`. |

## Resilience & cost

| Module | What it owns |
|---|---|
| `llm_provider.py` | Provider abstraction + `ProviderInvoker`: circuit breaker, exponential backoff with jitter, bulkhead, provider fallback chain, cost metering. |
| `web_search.py` | Real (not simulated) general web search behind a small `WebSearchProvider` fallback-chain abstraction, same shape as `llm_provider.py`'s. One provider today (OpenRouter's `:online` web plugin); `is_available()` gates every call site so it's a no-op, never an error, unless the operator has configured `OORIGOO_LLM_PROVIDER=openrouter` with an API key. `site` is honored best-effort via the `site:<domain>` operator; a future provider with real site-restricted search can honor it exactly without any caller changing. |
| `model_router.py` | Complexity classification -> cheap/premium model routing. |
| `cost_ledger.py` | Token counting, per-model pricing, 0/1 knapsack context budgeting, EMA cost-trend + anomaly detection. |
| `team_budget.py` | Hard per-team monthly spend cap, enforced inside `workflow_engine` before each step. |
| `output_verifier.py` | Code/JSON syntax checks, unresolved-placeholder detection -- the real acceptance check run on every ReAct loop's final output. |
| `react_core.py` | The real, shared Thought->Action->Observation loop every archetype's `agents/<name>/base_agent.py` subclasses -- one implementation, not eleven independently drifting copies. Parses a model's response into thought/action/action-input, calls real tools via `agent_tools`, guards against a stuck (identical-observation) loop, and bounds iterations per `agents/<name>/config.py`. |
| `resilience.py` | Generic primitives (`CircuitBreaker`, `Bulkhead`, `TokenBucket`, `ReplayBuffer`, `IdempotencyCache`) used across the above. |
| `metrics.py` | Aggregates the above into the ROI dashboard -- ROI figures are computed from real subsystem data, not tracked separately. |

## Generation & diagrams

| Module | What it owns |
|---|---|
| `diagram_layout.py` | Sugiyama layered layout (hierarchies) + Barnes-Hut force-directed layout (general graphs), Mermaid round-trip validator. |
| `iac_generator.py` | Structured Terraform-shaped IaC generation, symbolic security checking (port-overlap via interval tree, transitive exposure via BFS), topological dependency ordering. |
| `langgraph_code_generator.py` | Exports an approved workforce as standalone, runnable `langgraph.graph.StateGraph` Python -- real code, not a description of it. |
| `workflow_zip_exporter.py` | Wraps `langgraph_code_generator`'s output into a full runnable bundle: `workflow.py` (the code) + `app.py` (a small FastAPI test server) + `templates/index.html` (a self-contained test UI) + `requirements.txt`/`sample_input.json`/`README.md`. `pip install -r requirements.txt && python app.py` and it runs, zero dependency on Oorigoo itself. |
| `constrained_decoding.py` | A hand-built DFA validating generated resource names against cloud-provider naming rules. |

## Shared algorithm primitives

`graph_algorithms.py` (BFS/topological sort/PageRank), `text_diff.py`
(Myers diff, 3-way merge, Levenshtein, Zhang-Shasha tree edit distance),
`interval_tree.py`, `prob_structures.py` (Bloom filter, MinHash/LSH),
`content_cache.py` (SHA-256 content-addressed cache). These are
dependency-free and reused across the domain modules above rather than
each reimplementing its own version.

## Routers (`backend/app/routers/`)

Thin HTTP translation over the services above -- `auth_router`,
`company_router`, `documents`, `workforce`, `workflows`,
`governance_router`, `insights`, `metrics_router`, `budget_router`,
`skills_router`, `state_graph_router`, `consultation_router`. Domain
logic lives in `services/`; a router's job is request/response shaping
and turning domain exceptions into the right HTTP status code (e.g.
`ArchitectureNotApprovedError` -> 409, `BudgetExceededError` -> 402).

## Persistence

A single SQLite file (`backend/data/oorigoo.db`, WAL mode) with two kinds
of tables: typed relational tables for organizations/teams/users/
employees, and generic `(id, parent_id, data JSON, created_at)` "document"
tables for everything else (see `app/core/db.py`). No ORM -- every service
owns its own load-at-startup + explicit `doc_upsert`/`doc_all` calls.
