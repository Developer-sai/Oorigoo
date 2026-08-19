# `agents/` -- Oorigoo's Built-in Agent Skills

This directory holds one folder per Oorigoo agent archetype, each
containing **six** files:

- `SKILL.md` -- written to the open [agentskills.io](https://agentskills.io)
  specification (frontmatter + progressive-disclosure body).
- `agent.py` -- roster-composition logic: the code that builds an
  `AgentDefinition` (name, goal, instructions, rationale) for a given
  role, plus its `TRIGGERS` keyword list used during workforce
  generation. Used when *proposing* a workforce, before anything runs.
- `config.py` -- this archetype's `ReActConfig` (real tool list, max
  iterations) for its *execution* agent below.
- `state.py` -- re-exports the shared ReAct state/result shape from
  `app.services.react_core`; the place to add archetype-specific state if
  a future archetype ever needs it.
- `base_agent.py` -- the archetype's real, executable ReAct agent: a
  thin subclass of `app.services.react_core.BaseReActAgent`. Used when a
  workforce actually *runs*.
- `run.py` -- a standalone CLI to run this one archetype's agent against
  a goal/context in isolation, independent of a full Oorigoo workflow.

```
agents/
├── specialist/{SKILL.md, agent.py, config.py, state.py, base_agent.py, run.py}
├── analyst/{...}
├── research/{...}
├── quality/{...}
├── operations/{...}
├── compliance/{...}
├── reporting/{...}
├── root-cause/{...}
├── documentation/{...}
├── security/{...}
└── human-review/{...}
```

## Why this exists

Every one of Oorigoo's default archetypes used to be instructions buried
in Python dicts inside `workforce_generator.py` (`_AGENT_GOALS`,
`_AGENT_RATIONALES`, `_ARCHETYPE_TRIGGERS`). Those dicts still exist, as a
**fallback** (see "How agent.py loads" below) -- but each archetype's real
source of truth is now its own `agent.py`: inspectable, editable without
touching `workforce_generator.py`, diffable in a PR as a self-contained
unit, one folder per agent instead of five keyed dict lookups. `SKILL.md`
adds a second, standard-format representation alongside it: directly
exportable to any other agentskills.io-compatible tool (Claude Code,
Cursor, Copilot, Goose) via the Skills Hub UI.

## `agent.py` contract

Each `agent.py` exports:

```python
ARCHETYPE: AgentArchetype                # e.g. AgentArchetype.ANALYST
TRIGGERS: list[str]                      # keyword triggers; [] for archetypes
                                          # that are always included (specialist,
                                          # human-review), never keyword-matched
def build(role: BusinessRoleSchema, order: int, requires_human_approval: bool = False) -> AgentDefinition: ...
```

`requires_human_approval` is *computed by the caller* --
`workforce_generator.py` owns the risk-gating policy (which archetypes are
gatable, at what risk score threshold) and passes in the final bool, so
that policy stays in one place instead of being re-derived inside nine
different `agent.py` files. `human-review/agent.py` ignores the incoming
value and always returns `True`: unlike Compliance/Security, that
checkpoint is never risk-gated, only ever on.

## How `agent.py` loads

`app.services.agent_loader` dynamically loads each `agents/<name>/agent.py`
by file path (`importlib.util.spec_from_file_location`, not a normal
package import -- `agents/` sits outside the `backend/app` package root by
design). `workforce_generator.py`'s `_select_archetypes()` and
`_build_agent()` call into it first and fall back to their own built-in
dict tables only if:

- `agents/` isn't present at all (e.g. a minimal deploy that didn't copy
  it in), or
- a specific archetype's `agent.py` is missing, fails to import, or its
  `build()` raises.

Either way, workforce generation itself never fails because of this --
the fallback exists specifically so a broken or absent `agent.py` degrades
silently to the original behavior instead of breaking the product. See
`app/tests/test_agent_loader.py` for the coverage of this contract
(caching, missing files, broken files, missing `build`, exceptions inside
`build`).

## Real ReAct execution (`base_agent.py`)

Every archetype's `base_agent.py` runs a genuine Thought -> Action ->
Observation loop (`app.services.react_core.BaseReActAgent`) during a
live workflow run -- the model can choose to call a real, permission-
gated tool (`app.services.agent_tools`) and react to what it gets back,
not just receive pre-fetched context before one single-shot call. The
loop itself has exactly one implementation, shared by every archetype;
each `base_agent.py` is a thin subclass identifying itself and, only
where a tool's real parameters differ from the shared default mapping
(e.g. Analyst's `lookup_kpi`, which needs this role's actual KPI list),
overriding `build_tool_args()`.

`human-review/base_agent.py` is the one exception: its real job is to
present whatever the previous agent produced for a human to
approve/modify/reject, unchanged -- no reasoning, no tool calls, no
model call at all. It overrides `run()` entirely rather than pretending
to loop through steps it doesn't take.

`app.services.workflow_engine` uses `agent_loader.build_react_agent()`
to load and run these during a live workflow, falling back to a single
direct LLM call (pre-ReAct behavior) if a `base_agent.py` is missing or
broken -- same resilience contract as `agent.py`'s fallback below. Run
any archetype standalone via its `run.py`:

```bash
cd agents/analyst
python run.py "Analyze this quarter's win rate trend" "Win rate dropped from 42% to 35%."
```

## How `SKILL.md` loads

At backend startup, `app.services.skill_engine.load_builtin_skills()`
scans this directory, parses and validates each `SKILL.md` against the
real spec (`app.services.skill_parser`), and registers each as a skill
with `source="built-in"`. This is:

- **Idempotent by name** -- restarting the backend re-reads whatever is
  currently on disk and updates the matching skill in place; it does not
  create duplicates.
- **Non-destructive of operator config** -- if you've bound a built-in
  skill to specific archetypes via the Skills Hub, that binding survives
  a reload even though the skill's own frontmatter/body gets refreshed.
- **Fail-open** -- a malformed `SKILL.md` here is skipped with no effect
  on the rest, and a missing `agents/` directory (e.g. a minimal Docker
  image that didn't copy it in) just means zero built-ins load; nothing
  else about the backend depends on this directory existing.

Once registered, these built-ins go through the exact same progressive-
disclosure activation path as any operator-uploaded skill (see
`app.services.workflow_engine`'s per-step context assembly): only
name+description are ever resident by default, and the full body is
loaded into an agent's prompt only once its task actually matches.

## Editing an agent

To change what an agent's *proposed roster entry* looks like (name,
goal, instructions, rationale, trigger keywords), edit
`agents/<name>/agent.py`. To change what it *actually does when it
runs* (which tools it may call, how many ReAct iterations it gets, how
it maps a tool's free-text input to that tool's real parameters), edit
`agents/<name>/config.py` and `base_agent.py`. All plain Python, no
restart-triggered reparsing involved beyond the normal backend restart.
To change how an agent *describes itself* to other agentskills.io
tooling (progressive-disclosure summary, licensing, compatibility
notes), edit `agents/<name>/SKILL.md` and restart the backend (or wait
for the next scheduled reload, if one is added later).
Validate a `SKILL.md` edit against the spec before committing:

```bash
cd backend
./venv/Scripts/python -c "
from app.services.skill_parser import parse_skill_md
content = open('../agents/<name>/SKILL.md', encoding='utf-8').read()
_, _, result = parse_skill_md(content, expected_dir_name='<name>')
print('valid' if result.is_valid else result.errors)
"
```

`name` must match the parent directory name exactly (spec requirement) --
`root-cause/SKILL.md` has `name: root-cause` even though the underlying
Python archetype value is `root_cause` (the spec's `name` field forbids
underscores; the mapping is one Python-identifier-to-slug translation,
not two independently maintained names).

## Adding a new archetype

There is currently no dynamic-archetype support -- `AgentArchetype` in
`app/core/schemas.py` is a fixed enum, and `workforce_generator.py`'s
selection logic keys off it. Adding a `SKILL.md` here for a name that
isn't one of the existing archetypes registers it as a real, activatable
skill (bindable to any existing archetype via the Skills Hub), but does
not create a new pipeline archetype on its own.
