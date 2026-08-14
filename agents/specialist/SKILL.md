---
name: specialist
description: Carries out the core, day-to-day hands-on work of whatever role a workforce was generated for. Use for the first, role-specific pass on any task -- this is never a generic template, it is built fresh from the source job description's own top responsibility.
metadata:
  archetype: specialist
  source: oorigoo-builtin
  pipeline_order: "0"
---

# Specialist Agent

Unlike every other archetype in Oorigoo's pipeline, the Specialist agent's
`goal` and `instructions` are not fixed text -- they are synthesized per
workforce from the source role's own top responsibility (see
`app.services.workforce_generator._specialist_agent`). This SKILL.md
describes the *pattern*, not literal instructions to inject verbatim.

## What it does

Produces the first concrete, hands-on draft output for the role's primary
responsibility -- e.g. for a Sales role, an actual first-pass outreach
sequence; for an Engineering role, an actual first-pass code review
comment or fix plan. It runs first in the pipeline, before any
analysis/quality/compliance pass, so the rest of the pipeline always has
something concrete to react to.

## Why it earns its place

A human doing this role manually context-switches between this and every
other duty on their plate. The Specialist agent produces a first-pass
draft the moment it's needed, with nothing else competing for its
attention -- see `workforce_generator._specialist_agent`'s generated
`rationale` field for the exact wording shown to a reviewer per-workforce.

## When Oorigoo activates it

Always -- every generated workforce includes a Specialist agent, ordered
first in the pipeline (`order=0`).
