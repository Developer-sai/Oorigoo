"""Harness engineering: the explicit boundary of what an agent step is
allowed to touch -- which memory collection it can query, which tools (see
app.services.agent_tools) it may call, and hard ceilings on how much
context/output it can consume/produce. Previously this was implicit and
scattered across workflow_engine.py's `_make_node` closure (whatever the
closure happened to reach was, de facto, in scope); making it an explicit
object means the boundary is inspectable, testable, and the same shape for
every agent regardless of archetype, instead of "whatever the code
happens to do."
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.core.schemas import AgentArchetype

# Which tool names each archetype's harness is scoped to. An archetype not
# listed gets no tools -- a harness is a default-deny boundary, not a
# default-allow one with exceptions carved out.
_ARCHETYPE_TOOLS: dict[AgentArchetype, list[str]] = {
    # web_search is real but not free -- see app.services.web_search --
    # granted only to the two archetypes whose job is plausibly served by
    # current, real-world context. It's a no-op tool call (a clear error,
    # not a crash) for any run where the operator hasn't configured it.
    AgentArchetype.RESEARCH: ["search_memory", "web_search"],
    AgentArchetype.ANALYST: ["search_memory", "lookup_kpi"],
    AgentArchetype.QUALITY: ["search_memory"],
    AgentArchetype.COMPLIANCE: ["search_memory", "impact_analysis"],
    AgentArchetype.ROOT_CAUSE: ["search_memory", "impact_analysis"],
    AgentArchetype.SECURITY: ["search_memory", "impact_analysis"],
    AgentArchetype.SPECIALIST: ["search_memory", "web_search"],
    AgentArchetype.OPERATIONS: ["search_memory"],
    AgentArchetype.REPORTING: ["search_memory"],
    AgentArchetype.DOCUMENTATION: ["search_memory"],
    AgentArchetype.HUMAN_REVIEW: [],  # presents output for approval; calls no tools itself
}

# Hard ceilings, independent of the token-budget knapsack packing (that
# picks *what* goes in; this bounds *how much* regardless of what's picked).
_DEFAULT_MAX_CONTEXT_CHARS = 4000
_DEFAULT_MAX_OUTPUT_CHARS = 8000


@dataclass(frozen=True)
class AgentHarness:
    """The sandboxed surface a single agent-step execution runs inside."""

    agent_id: str
    archetype: AgentArchetype
    memory_collection: str
    allowed_tools: tuple[str, ...] = field(default_factory=tuple)
    max_context_chars: int = _DEFAULT_MAX_CONTEXT_CHARS
    max_output_chars: int = _DEFAULT_MAX_OUTPUT_CHARS

    def can_use_tool(self, tool_name: str) -> bool:
        return tool_name in self.allowed_tools

    def clamp_context(self, context: str) -> str:
        return context[: self.max_context_chars]

    def clamp_output(self, output: str) -> str:
        return output[: self.max_output_chars]


def build_harness(agent_id: str, archetype: AgentArchetype, memory_collection: str) -> AgentHarness:
    return AgentHarness(
        agent_id=agent_id,
        archetype=archetype,
        memory_collection=memory_collection,
        allowed_tools=tuple(_ARCHETYPE_TOOLS.get(archetype, [])),
    )
