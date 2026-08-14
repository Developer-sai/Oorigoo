# `agents/` -- Oorigoo's Built-in Agent Skills

This directory holds one folder per Oorigoo agent archetype, each
containing **two** files:

- `SKILL.md` -- written to the open [agentskills.io](https://agentskills.io)
  specification (frontmatter + progressive-disclosure body).
- `agent.py` -- the archetype's actual construction logic: the code that
  builds an `AgentDefinition` (name, goal, instructions, rationale) for a
  given role, plus its `TRIGGERS` keyword list used during workforce
  generation.

```
agents/
├── specialist/{SKILL.md, agent.py}
├── analyst/{SKILL.md, agent.py}
├── research/{SKILL.md, agent.py}
├── quality/{SKILL.md, agent.py}
├── operations/{SKILL.md, agent.py}
├── compliance/{SKILL.md, agent.py}
├── reporting/{SKILL.md, agent.py}
├── root-cause/{SKILL.md, agent.py}
├── documentation/{SKILL.md, agent.py}
├── security/{SKILL.md, agent.py}
└── human-review/{SKILL.md, agent.py}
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

To change what an agent *does* when built (name, goal, instructions,
rationale, trigger keywords), edit `agents/<name>/agent.py` directly --
it's plain Python, no restart-triggered reparsing involved beyond the
normal backend restart. To change how an agent *describes itself* to
other agentskills.io tooling (progressive-disclosure summary, licensing,
compatibility notes), edit `agents/<name>/SKILL.md` and restart the
backend (or wait for the next scheduled reload, if one is added later).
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
