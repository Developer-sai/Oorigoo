# Oorigoo — SolsArch Agentic Architecture Adoption Plan

> **Objective**: Transform Oorigoo from a service-layer-coordinated agent system into a production-grade, **phase-based LangGraph pipeline** mirroring SolsArch's architecture — with 16 autonomous agents, a mandatory human-in-the-loop consultation gate, self-correcting artifact generation, deterministic scoring, and enterprise-grade resilience — adapted to Oorigoo's AI Workforce domain.

---

## 1. Executive Summary

### What SolsArch Does That Oorigoo Doesn't (Yet)

| Capability | SolsArch Has | Oorigoo Today | Gap |
| :--- | :--- | :--- | :--- |
| **Phase-based LangGraph DAG** | ✅ 8 sequential phases with `asyncio.gather()` parallelism inside each | ❌ Linear agent-by-agent `StateGraph` per workforce | **Major** — no phase grouping, no parallel execution |
| **SharedAnalysisState TypedDict** | ✅ 815-line typed contract across all 16 agents | ❌ Minimal `GraphState(run_id, outputs, context)` — 3 fields | **Major** — agents can't read each other's structured outputs |
| **Distributed Agent Loading** | ✅ `load_standalone_agent()` with `_alias_shared_infra()` to prevent drift | ❌ `agent_loader.py` with `importlib` but no drift protection | **Medium** — loader exists but lacks SolsArch's anti-drift aliasing |
| **Agent 5.5 (HITL Consultation Gate)** | ✅ Mandatory pre-decision `asyncio.Event` pause + multi-turn grounded chat | ⚠️ `interrupt_before` on Human Review but no pre-decision consultation | **Major** — no interactive pre-architecture-commit discussion |
| **Hermes Self-Correction Loop** | ✅ AST/YAML/Mermaid validation → re-invoke up to 3× with error context | ❌ `output_verifier.py` exists but no automatic re-invocation loop | **Medium** — verification exists, re-run loop doesn't |
| **Multi-Provider Model Router** | ✅ OpenRouter → Anthropic → OpenAI → Groq → Ollama → Gemini fallback chain, per-agent `AGENT_N_MODEL` overrides, circuit breaker, rate limiter | ⚠️ Single `llm_provider.py` with `ProviderInvoker` circuit breaker | **Medium** — resilience primitives exist, routing granularity doesn't |
| **Narration Engine** | ✅ Per-phase LLM narration broadcast via SSE as structured JSON | ❌ WebSocket `step_update` events but no narrative framing | **Minor** — plumbing exists, narration layer doesn't |
| **Deterministic Readiness Score** | ✅ 4-pillar 0–100 non-LLM score with deployment threshold | ❌ No aggregate scoring across agents | **Medium** |
| **MCP Tool Pool** | ✅ Unified MCP client for AWS/GCP/Azure/Vercel/Cloudflare/Netlify pricing | ❌ No MCP integration | **Minor** — not needed for MVP but valuable for Slack/Jira/GitHub delivery |
| **Canary Token / Prompt Injection Detection** | ✅ Injected canary tokens, exposure checks per agent call | ⚠️ `sanitize.py` input sanitization but no canary injection | **Minor** |

### What Oorigoo Has That SolsArch Doesn't

These existing Oorigoo strengths will be **preserved and strengthened**, not replaced:

- **Multi-Archetype Workforce Generator** with keyword-triggered roster composition
- **Human Governance Layer** with hash-chained tamper-evident audit log, Bloom-filter dedup, FTS5 search
- **Learning Feedback Loop** (human "Modify" corrections → cosine-similarity retrieval → prompt injection on future runs)
- **Knowledge Graph** (PageRank centrality, BFS impact analysis, Kahn's topological sort)
- **Hybrid RAG Memory** (BM25 + HNSW approximate nearest-neighbor, Reciprocal Rank Fusion)
- **Content-Addressed Cache** (SHA-256 dedup of identical LLM calls)
- **Company Hub** (Orgs/Teams/Employees/New Hires linked to generated workforces)
- **Ecosystem Integrations** (Slack/Email/Webhook with outbox pattern + idempotency guard)

---

## 2. Architecture Design

### 2.1 The Oorigoo Pipeline (SolsArch-Style Phased DAG)

```
Agent 0    Orchestrator & Narration        ← coordinates the LangGraph StateGraph + narrates each phase
Agent 0.5  Document Intake & BI Engine     ← pre-flight: JD/SOP parsing, AST extraction, Merkle-hashed sections

Phase 0  ─┬─ Agent 1   Role Intelligence        ← deep responsibility breakdown, skill taxonomy, KPI extraction
          ├─ Agent 2   Industry & Market Research ← external benchmarks, regulatory context, competitor analysis
          ├─ Agent 3   Governance & Policy Scan   ← company policies, compliance docs, data classification
          └─ Agent 4   Historical Workforce Audit ← past workforce decisions, learning corrections, known patterns
Phase 1A ─── Agent 5   Workload & Throughput      ← task frequency modeling, cognitive load analysis, SLA targets
Phase 1B ─── Agent 5.5 OPDI (Workforce Consultation) ← MANDATORY human-in-the-loop pause — interactive grounded chat
         │   on roster composition, autonomy levels, and risk gates before Agent 6 locks the architecture
         └─ Agent 6   Workforce Architect         ← MCDA archetype selection, execution order, permission mapping
Phase 2  ─── Agent 7   Cost & ROI Ledger          ← token forecasting, human-vs-agent cost modeling, knapsack budget
Phase 3  ─── Agent 11  Governance & Safety Audit   ← prompt injection risk, data sensitivity, OWASP LLM Top-10, access scopes
Phase 4  ─── Agent 8   Org Topology Diagram       ← Sugiyama layout, Mermaid generation, team structure PNGs
         ├─ Agent 9   Executable Code Generator   ← standalone runnable LangGraph StateGraph Python export
         ├─ Agent 10  SOP & Runbook Writer        ← deployment SOPs, onboarding playbooks, executive guide
         └─ ⟳ Hermes self-correction loop         ← validates Python/Mermaid/JSON, re-runs Agent 9/8 (max 3×)
Phase 5  ─── Agent 12  Workforce Readiness Scorer  ← deterministic 0–100 across Role Fit, Security, Ops, Economics
Phase 6  ─── Agent 13  Executive Briefing          ← global summary, per-agent synthesis, delivery package
```

### 2.2 Shared State Contract (`SharedWorkforceState`)

Directly modeled after [SolsArch's `state.py`](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/state.py) — a single `TypedDict` flowing through every LangGraph node:

```python
class SharedWorkforceState(TypedDict):
    # Identity
    project_id: str
    run_id: str
    inputs: WorkforceInputs            # JD text, doc paths, org_id, team_id, user preferences

    # Phase 0 — Intelligence (Agents 1–4, parallel)
    role_result: Optional[RoleIntelligenceResult]
    research_result: Optional[ResearchResult]
    governance_result: Optional[GovernanceResult]
    historical_result: Optional[HistoricalWorkforceResult]

    # Phase 1 — Analytics → Consultation → Architecture
    workload_result: Optional[WorkloadResult]
    opdi_consultation_result: Optional[OPDIConsultationResult]  # Agent 5.5
    workforce_decider_result: Optional[WorkforceDeciderResult]   # Agent 6

    # Phase 2 — Economics
    cost_result: Optional[CostROIResult]

    # Phase 3 — Security
    security_result: Optional[SecurityResult]

    # Phase 4 — Generation (sequential with Hermes validation)
    diagram_result: Optional[DiagramResult]
    code_gen_result: Optional[CodeGenResult]
    docs_result: Optional[DocsResult]

    # Phase 5–6 — Validation & Summary
    readiness_result: Optional[ReadinessResult]
    summarizer_result: Optional[SummarizerResult]

    # Pipeline control
    agent_statuses: Annotated[Dict[str, AgentStatus], merge_statuses]
    errors: Annotated[List[AgentError], operator.add]
    sse_channel: str
    token_usage: int
    correction_loops: Optional[List[Dict[str, Any]]]
    completed_at: Optional[str]
    pipeline_duration_seconds: Optional[float]
```

Every field is a fully typed `TypedDict` (not `dict[str, Any]`), following SolsArch's pattern of 30+ typed result classes with explicit `Optional` markers and documented field semantics.

### 2.3 Distributed Agent Loading with Anti-Drift Aliasing

```python
# agents/Agent0(Orchestrator Narration)/orchestrator/agent.py

_STANDALONE_AGENT_MAP = {
    1:   ("Agent1(Role Intelligence)",          "role_intel",        "RoleIntelAgent"),
    2:   ("Agent2(Research)",                    "research",          "ResearchAgent"),
    3:   ("Agent3(Governance Policy)",           "governance",        "GovernanceScanAgent"),
    4:   ("Agent4(Historical Workforce)",        "historical",        "HistoricalAuditAgent"),
    5:   ("Agent5(Workload Analytics)",          "workload",          "WorkloadAgent"),
    5.5: ("Agent5.5(OPDI)",                      "opdi",              "OPDIAgent"),
    6:   ("Agent6(Workforce Architect)",         "architect",         "WorkforceArchitectAgent"),
    7:   ("Agent7(Cost ROI Ledger)",             "cost_roi",          "CostROIAgent"),
    8:   ("Agent8(Org Diagram)",                 "diagram",           "DiagramAgent"),
    9:   ("Agent9(Code Generator)",              "code_gen",          "CodeGenAgent"),
    10:  ("Agent10(SOP Documentation)",          "sop_docs",          "SOPDocAgent"),
    11:  ("Agent11(Governance Security)",        "security",          "SecurityAuditAgent"),
    12:  ("Agent12(Readiness Scorer)",           "readiness",         "ReadinessAgent"),
    13:  ("Agent13(Executive Briefing)",         "summarizer",        "SummarizerAgent"),
}

_SHARED_INFRA_MODULES = ("base_agent", "config", "model_router", "state")

def _alias_shared_infra(ns_base: str) -> None:
    """Prevents each agent's local base_agent/config/model_router/state
    from silently drifting from the canonical Agent0 copies — the exact
    real bug SolsArch found and fixed (2026-08-14)."""
    for name in _SHARED_INFRA_MODULES:
        if name in sys.modules:
            sys.modules[f"{ns_base}.{name}"] = sys.modules[name]
```

---

## 3. Open Questions

> [!IMPORTANT]
> **Q1: Agent Folder Naming Convention**
> Should we use uppercase `Agents/` (matching SolsArch) or lowercase `agents/` (existing Oorigoo)?
> **Recommendation**: Keep `agents/` lowercase but restructure internal folders to `Agent0(Orchestrator Narration)/`, `Agent5.5(OPDI)/`, etc. This preserves existing `SKILL.md` compatibility while adopting SolsArch's explicit naming.

> [!IMPORTANT]
> **Q2: OPDI Gate Timeout**
> SolsArch uses 1800s (30 min) for enterprise architecture decisions. Oorigoo's workforce roster decisions are typically lighter.
> **Recommendation**: Default to 300s (5 min) with `OPDI_GATE_TIMEOUT_SECONDS` env override.

> [!IMPORTANT]
> **Q3: Existing `workflow_engine.py` Refactor Strategy**
> Should we refactor the existing 494-line `workflow_engine.py` in-place, or create a new `pipeline_engine.py` alongside it and deprecate the old one?
> **Recommendation**: Create `pipeline_engine.py` as the new SolsArch-style phased engine. Keep `workflow_engine.py` operational for backward compatibility (existing workforce runs), but new runs use the pipeline engine.

---

## 4. Proposed Changes (File-by-File)

### Component 1: Canonical Agent Infrastructure

---

#### [NEW] `agents/Agent0(Orchestrator Narration)/base_agent.py`
Modeled after [SolsArch base_agent.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/base_agent.py) (686 lines):
- Abstract `BaseAgent` class: `agent_id`, `agent_name`, `task_type` (reasoning/extraction/generation), `response_format` (json/text).
- `execute(state, retries)` with exponential backoff, structured JSON parsing, timeout handling, partial-data error recovery.
- LLM fallback chain (F-013): on failure, try next provider in chain.
- Canary token injection (F-007): `generate_canary()` → inject into prompt → `check_canary_exposure()` on response.
- Per-instance `asyncio.Lock` for safe concurrent status updates.
- `safe_json_parse()` static method: regex-based JSON block extraction from markdown-wrapped LLM responses.
- Codebase profile classification (`derive_codebase_profile`) adapted for workforce domain → `derive_role_profile(state)`.

#### [NEW] `agents/Agent0(Orchestrator Narration)/state.py`
Modeled after [SolsArch state.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/state.py) (815 lines):
- `SharedWorkforceState` TypedDict (as specified in §2.2).
- ~25 fully typed result `TypedDict` classes (e.g., `RoleIntelligenceResult`, `WorkloadResult`, `OPDIConsultationResult`, `WorkforceDeciderResult`, `CostROIResult`, `SecurityResult`, `DiagramResult`, `ReadinessResult`, `SummarizerResult`).
- `AgentStatus` / `AgentError` TypedDicts with `Union[int, float]` agent_id for Agent 5.5 support.
- `merge_statuses()` LangGraph reducer for safe parallel branch merging.

#### [NEW] `agents/Agent0(Orchestrator Narration)/config.py`
Modeled after [SolsArch config.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/config.py) (275 lines):
- `AgentSettings` class reading all values from env vars.
- Per-agent model overrides: `AGENT_0_MODEL` through `AGENT_13_MODEL` + `AGENT_5_5_MODEL`.
- Default: `google/gemini-3.7-flash` via OpenRouter (configurable).
- Fallback support for Ollama (offline/free) matching Oorigoo's existing `OORIGOO_LLM_PROVIDER=ollama`.
- Pipeline settings: `OPDI_GATE_TIMEOUT_SECONDS`, `AGENT_TIMEOUT_SECONDS`, `AGENT_MAX_RETRIES`.
- Token budgets per plan tier (free/developer/pro/team/enterprise).

#### [NEW] `agents/Agent0(Orchestrator Narration)/model_router.py`
Modeled after [SolsArch model_router.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/model_router.py) (56,268 bytes):
- `ModelRouter` class: `call_llm_with_fallback(agent_id, task_type, messages, response_format)`.
- Provider registry with per-provider callers: `_call_openrouter()`, `_call_openai()`, `_call_anthropic()`, `_call_groq()`, `_call_ollama()`, `_call_gemini()`.
- Integration with Oorigoo's existing `resilience.py` (`CircuitBreaker`, `TokenBucket`, `Bulkhead`).
- Google Search Grounding support for Gemini models (used by Agent 5.5 OPDI for real-time context).
- Per-agent model resolution: reads `AGENT_{N}_MODEL` → resolves to provider + model name → calls the correct provider function.

#### [NEW] `agents/Agent0(Orchestrator Narration)/content_sanitizer.py`
- `generate_canary(run_id, agent_id)` → SHA-256-based unique token.
- `inject_canary(prompt, canary)` → invisible marker injection.
- `check_canary_exposure(response, canary)` → detects prompt leakage/injection.

#### [NEW] `agents/Agent0(Orchestrator Narration)/orchestrator/agent.py`
The main pipeline coordinator, modeled after [SolsArch orchestrator/agent.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent0%28Orchestrator%20Narration%29/orchestrator/agent.py) (1,983 lines):
- `SolsArchOrchestrator` class (renamed `OorigooOrchestrator`) → `_build_graph()` / `run()`.
- Phase node functions: `phase0_node()` through `phase6_node()`.
- `load_standalone_agent()` with `_alias_shared_infra()` anti-drift protection.
- `_narrate_phase()` — post-phase LLM narration → SSE broadcast via logging handler.
- `run_agent_with_summarizer()` — incremental per-agent summarization.
- `_build_opdi_consultation_payload()` — assembles pre-decision context for Agent 5.5.

#### [NEW] `agents/Agent0(Orchestrator Narration)/orchestrator/prompts.py`
- `ORCHESTRATOR_SYSTEM_PROMPT` — the narrator's persona and guardrails.
- `NARRATION_PROMPT_TEMPLATE` — per-phase narration prompt with structured JSON output.

---

### Component 2: The 16 Domain Agents

Each agent folder follows the exact SolsArch structure: `agents/AgentN(Name)/subpkg/agent.py` + `__init__.py` + optional `prompts.py` + `tests/`.

---

#### [NEW] `agents/Agent0.5(Document Intake BI)/intake/agent.py`
- Wraps existing `bi_engine.py` logic into a proper `BaseAgent` subclass.
- Produces `WorkforceInputs` and `RoleIntelligenceResult` for Phase 0.
- Merkle-hashed section parsing for incremental re-analysis on updated JDs.

#### [NEW] `agents/Agent1(Role Intelligence)/role_intel/agent.py`
- Deep responsibility decomposition → typed `RoleIntelligenceResult`.
- Skill taxonomy extraction, KPI identification, task dependency graph.

#### [NEW] `agents/Agent2(Research)/research/agent.py`
- Industry benchmarks, regulatory context, competitor workforce patterns.
- Uses Agent 5.5's Google Search Grounding for real-time market data when available.

#### [NEW] `agents/Agent3(Governance Policy)/governance/agent.py`
- Reads company policy documents (PDF/DOCX/XLSX via existing Oorigoo parsers).
- Produces compliance constraints, data classification, access control requirements.

#### [NEW] `agents/Agent4(Historical Workforce)/historical/agent.py`
- Reads past workforce decisions and learning corrections from Oorigoo's `learning.py`.
- Surfaces known patterns, past failures, and successful approaches.

#### [NEW] `agents/Agent5(Workload Analytics)/workload/agent.py`
- Task frequency modeling, cognitive load scoring, SLA target estimation.
- Determines which tasks are high-volume/repetitive (good for automation) vs. judgment-heavy (needs human-in-the-loop).

#### [NEW] `agents/Agent5.5(OPDI)/opdi/agent.py`
The centerpiece human-in-the-loop agent, modeled after [SolsArch Agent 5.5](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Agents/Agent5.5%28APDI%29/apdi/agent.py):
- `OPDIAgent(BaseAgent)` — `agent_id=5.5`, `enable_search_grounding=True`.
- `stream_turn()` method for multi-turn interactive chat, not one-shot prompt/response.
- Deliberately has NO local `base_agent.py`/`config.py`/`model_router.py`/`state.py` copies (anti-drift by omission, matching SolsArch's design).

#### [NEW] `agents/Agent6(Workforce Architect)/architect/agent.py`
- MCDA (Multi-Criteria Decision Analysis) scoring across candidate agent archetypes.
- Respects OPDI consultation overrides from Agent 5.5.
- Produces the final `WorkforceDeciderResult`: agent roster, execution order, permission gates.

#### [NEW] `agents/Agent7(Cost ROI Ledger)/cost_roi/agent.py`
- Integrates with Oorigoo's existing `cost_ledger.py` and `team_budget.py`.
- Token usage forecasting per agent, human-vs-agent labor cost comparison, ROI projection.

#### [NEW] `agents/Agent8(Org Diagram)/diagram/agent.py`
- Uses Oorigoo's existing `diagram_layout.py` (Sugiyama layered layout + Barnes-Hut force-directed).
- Produces Mermaid diagrams of the workforce team topology.

#### [NEW] `agents/Agent9(Code Generator)/code_gen/agent.py`
- Uses Oorigoo's existing `langgraph_code_generator.py` under the hood.
- Produces standalone, runnable `StateGraph` Python code for the approved workforce.

#### [NEW] `agents/Agent10(SOP Documentation)/sop_docs/agent.py`
- Generates deployment SOPs, onboarding playbooks, executive summary, and developer guide.
- Adapts to `documentation_length` preference (auto/low/medium/high).

#### [NEW] `agents/Agent11(Governance Security)/security/agent.py`
- OWASP LLM Top-10 risk assessment for generated agent prompts.
- Data sensitivity classification, access scope validation, prompt injection risk scoring.
- Produces `SecurityResult` with risk registry and remediation recommendations.

#### [NEW] `agents/Agent12(Readiness Scorer)/readiness/agent.py`
- **Deterministic** (no LLM) — computed from structured outputs of Agents 1–11:

```
Role Fit      (0–25)  Responsibilities covered + KPIs mapped + skill alignment
Security      (0–25)  Based on security_score × 0.35 − critical_findings × 2
Operational   (0–25)  Execution order valid + human gates placed + SLA achievable
Economics     (0–25)  Token budget within cap + ROI > 1.0 + cost projection stable

Total: 0–100   Deployment-ready when score ≥ 60 AND critical findings = 0
```

#### [NEW] `agents/Agent13(Executive Briefing)/summarizer/agent.py`
- Global executive summary synthesizing all agent outputs.
- Per-agent key findings, critical issues, and recommended actions.
- Incremental summarization support (called after each phase, not just at the end).

#### [NEW] `agents/simulate_workforce/`
- Built-in offline fixture roles for instant demo runs without real LLM calls.
- Example roles: "Senior Security Operations Engineer", "Sales Development Representative", "QA Automation Lead".

---

### Component 3: Backend Infrastructure Modules

---

#### [NEW] `backend/app/modules/__init__.py`
New modules directory (matching SolsArch's `Backend/modules/`).

#### [NEW] `backend/app/modules/decision_gate.py`
Modeled after [SolsArch decision_gate.py](file:///c:/Users/ranga/Downloads/Oorigoo/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/SolsArch-MVP-v0.1-feature-v0.1-Agent_5.5_APDI/Backend/modules/decision_gate.py):
- `PendingDecision` dataclass with `asyncio.Event`, resolution, final_override, state_context.
- Module-level `_pending: Dict[str, PendingDecision]` registry.
- `open_gate()`, `get_pending()`, `set_final_override()`, `resolve()`.
- Import path: `from modules import decision_gate` (package-qualified, never bare — prevents the real dual-module-instance bug SolsArch found).

#### [NEW] `backend/app/modules/opdi_chat.py`
Modeled after SolsArch's `apdi_chat.py` (22,967 bytes):
- Multi-turn LangGraph `MemorySaver` chat engine alongside durable SQLite persistence.
- `build_opdi_system_prompt()` — grounded in real project context from Phase 0 + Phase 1A.
- `stream_chat_turn_with_memory()` — yields text deltas for SSE streaming.
- `RECOMMENDATION` marker parsing — detects when the model suggests roster changes.

#### [MODIFY] `backend/app/services/workflow_engine.py`
- Add `use_pipeline_engine` flag to `start_run()` that routes to the new pipeline engine.
- Keep existing logic intact for backward compatibility.

#### [NEW] `backend/app/services/pipeline_engine.py`
The new SolsArch-style phased execution engine:
- Imports the orchestrator from `agents/Agent0(Orchestrator Narration)/orchestrator/agent.py`.
- `start_pipeline_run(team_id, run_id)` → `asyncio.create_task(orchestrator.run(initial_state))`.
- SSE broadcast via logging handler (same pattern as SolsArch's `SSELogHandler`).

#### [NEW] `backend/app/routers/opdi_router.py`
REST + SSE endpoints for Agent 5.5 OPDI:
- `POST /api/opdi/chat` — streamed multi-turn chat with the consultation agent.
- `POST /api/opdi/resolve` — approve recommendation or lock in user overrides.
- `GET /api/opdi/status/{run_id}` — poll gate state and pre-decision context.

#### [MODIFY] `backend/app/routers/workflows.py`
- Route new runs through `pipeline_engine.start_pipeline_run()` when the team's `use_phased_pipeline` flag is set.

---

### Component 4: Frontend Updates

---

#### [NEW] `frontend/src/components/OPDIConsultationModal.jsx`
Interactive modal for the Agent 5.5 OPDI gate:
- Receives the pre-decision consultation payload via SSE.
- Real-time streamed chat with the OPDI agent (SSE → rendered markdown).
- "Approve Recommendation" / "Lock in My Roster" / "Discuss Further" action buttons.
- Auto-dismiss timer (counting down from `OPDI_GATE_TIMEOUT_SECONDS`).

#### [MODIFY] `frontend/src/pages/ExecutionTracker.jsx`
- Add phase-grouped agent timeline visualization (8 phases, color-coded).
- Show narration text per phase as it arrives via SSE.
- Display readiness score gauge (0–100) with 4-pillar breakdown.

#### [MODIFY] `frontend/src/pages/WorkforceStudio.jsx`
- Add "Phase Pipeline View" tab showing the 16-agent DAG as a Mermaid-rendered diagram.
- Add toggle: "Classic Execution" vs "Phased Pipeline" for backward compatibility.

---

### Component 5: MCP Tool Pool (Optional — Phase 2)

---

#### [NEW] `MCPs/mcp_client.py`
Unified MCP client for external tool integrations:
- Slack MCP — post-run delivery of executive summaries to channels.
- GitHub MCP — create PRs with generated LangGraph code.
- Jira MCP — create onboarding tickets from SOP runbooks.
- Web Search MCP — real-time grounding for Agent 5.5 OPDI and Agent 2 Research.

#### [NEW] `MCPs/mcp_pool.py`
Connection pool with health checks, timeout handling, and graceful degradation.

---

## 5. Implementation Phases

### Phase A: Foundation (Week 1–2)
1. Create `agents/Agent0(Orchestrator Narration)/` with `base_agent.py`, `state.py`, `config.py`, `model_router.py`, `content_sanitizer.py`.
2. Implement `SharedWorkforceState` TypedDict with all result classes.
3. Create `orchestrator/agent.py` with `load_standalone_agent()`, `_alias_shared_infra()`, and the 8 phase node functions.
4. Create `backend/app/modules/decision_gate.py` and `opdi_chat.py`.
5. Create `backend/app/services/pipeline_engine.py` bridging the orchestrator to FastAPI.

### Phase B: Domain Agents (Week 2–3)
6. Implement Agents 0.5, 1–4 (Intelligence phase).
7. Implement Agent 5 (Workload Analytics) and Agent 5.5 OPDI (Consultation Gate).
8. Implement Agent 6 (Workforce Architect) and Agent 7 (Cost & ROI).
9. Implement Agents 8, 9, 10 (Generation phase) with Hermes self-correction loop.
10. Implement Agent 11 (Security), Agent 12 (Readiness Scorer), Agent 13 (Summarizer).

### Phase C: Integration & UI (Week 3–4)
11. Create `opdi_router.py` and wire SSE narration pipeline.
12. Build `OPDIConsultationModal.jsx` and update `ExecutionTracker.jsx`.
13. Update `WorkforceStudio.jsx` with pipeline toggle.
14. Create `agents/simulate_workforce/` for offline demo mode.

### Phase D: Testing & Hardening (Week 4)
15. Write per-agent unit tests (matching SolsArch's test coverage pattern).
16. End-to-end pipeline test with fixture roles.
17. Hermes self-correction stress test (deliberately malformed outputs).
18. OPDI gate timeout/race-condition testing.
19. Performance profiling and token budget optimization.

---

## 6. Verification Plan

### Automated Tests

```bash
# Per-agent unit tests
python -m pytest agents/Agent0(Orchestrator\ Narration)/tests/ -v

# Decision gate + OPDI chat tests
python -m pytest backend/app/modules/tests/ -v

# Hermes self-correction tests
python -m pytest agents/Agent0(Orchestrator\ Narration)/tests/test_hermes.py -v

# End-to-end pipeline simulation
python -m pytest backend/app/tests/test_pipeline_e2e.py -v

# Existing test suite (backward compatibility)
cd backend && python -m pytest -v
```

### Manual Verification
1. Upload a real JD (e.g., "Senior DevOps Engineer") via Document Ingestion.
2. Observe live SSE narration streaming through Phase 0 and Phase 1A.
3. Verify Phase 1B pauses and opens the **OPDI Consultation Modal** in the browser.
4. Engage in multi-turn chat with Agent 5.5 about the proposed roster.
5. Click "Lock in Custom Roster" and verify Agent 6 adopts the overrides.
6. Observe Hermes validation on Phase 4 generated artifacts.
7. Verify the deterministic readiness score (Agent 12) renders as a 4-pillar gauge.
8. Verify the executive summary (Agent 13) is delivered to the Governance Console.
9. Run the same JD through "Classic Execution" mode to confirm backward compatibility.

---

## 7. Risk Mitigation

| Risk | Mitigation |
| :--- | :--- |
| Existing workforce runs break during transition | New pipeline engine is opt-in per team; old `workflow_engine.py` remains operational |
| Agent shared-infra drift (the bug SolsArch found) | `_alias_shared_infra()` enforces single-source-of-truth; Agent 5.5 intentionally omits local copies |
| OPDI gate race conditions | `asyncio.Event` + `PendingDecision` dataclass with explicit `created_at` timestamps; gate auto-resolves on timeout |
| LLM provider quota exhaustion mid-pipeline | Multi-provider fallback chain (OpenRouter → Anthropic → OpenAI → Groq → Ollama → Heuristic); existing `CircuitBreaker` and `Bulkhead` from `resilience.py` |
| Token budget overrun | Knapsack context budgeting from existing `cost_ledger.py`; per-step `team_budget.is_exceeded()` check before each agent call |
