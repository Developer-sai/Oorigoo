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
  workforce_generator.py  role research brief + agent roster + rationale
        |                 -> WorkforceTeam (architecture_status=PENDING_APPROVAL)
        v
  [ human approves the proposed architecture ]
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

## Core domain services

| Module | What it owns |
|---|---|
| `bi_engine.py` | Parses uploaded documents into a `BusinessRoleSchema`. AST-style section parsing, SHA-256/Merkle change detection, content-addressed version history, inverted-index clause search, PageRank clause ranking, MinHash near-duplicate dedup. |
| `workforce_generator.py` | Turns a role into an `AgentDefinition` pipeline. Keyword-triggered archetype selection, per-agent rationale, risk-scored human-in-the-loop gating, the architecture-approval lifecycle (`PENDING_APPROVAL` -> `APPROVED`). |
| `workflow_engine.py` | The LangGraph execution engine: builds/compiles the `StateGraph` per run, bounded self-correction retries, knapsack-budgeted context assembly, skill activation, and every guardrail (architecture approval, team budget, output verification) checked per step. |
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
| `model_router.py` | Complexity classification -> cheap/premium model routing. |
| `cost_ledger.py` | Token counting, per-model pricing, 0/1 knapsack context budgeting, EMA cost-trend + anomaly detection. |
| `team_budget.py` | Hard per-team monthly spend cap, enforced inside `workflow_engine` before each step. |
| `output_verifier.py` | Code/JSON syntax checks, unresolved-placeholder detection -- the real acceptance check behind the self-correction loop. |
| `resilience.py` | Generic primitives (`CircuitBreaker`, `Bulkhead`, `TokenBucket`, `ReplayBuffer`, `IdempotencyCache`) used across the above. |
| `metrics.py` | Aggregates the above into the ROI dashboard -- ROI figures are computed from real subsystem data, not tracked separately. |

## Generation & diagrams

| Module | What it owns |
|---|---|
| `diagram_layout.py` | Sugiyama layered layout (hierarchies) + Barnes-Hut force-directed layout (general graphs), Mermaid round-trip validator. |
| `iac_generator.py` | Structured Terraform-shaped IaC generation, symbolic security checking (port-overlap via interval tree, transitive exposure via BFS), topological dependency ordering. |
| `langgraph_code_generator.py` | Exports an approved workforce as standalone, runnable `langgraph.graph.StateGraph` Python -- real code, not a description of it. |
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
`skills_router`. Domain logic lives in `services/`; a router's job is
request/response shaping and turning domain exceptions into the right
HTTP status code (e.g. `ArchitectureNotApprovedError` -> 409,
`BudgetExceededError` -> 402).

## Persistence

A single SQLite file (`backend/data/oorigoo.db`, WAL mode) with two kinds
of tables: typed relational tables for organizations/teams/users/
employees, and generic `(id, parent_id, data JSON, created_at)` "document"
tables for everything else (see `app/core/db.py`). No ORM -- every service
owns its own load-at-startup + explicit `doc_upsert`/`doc_all` calls.
