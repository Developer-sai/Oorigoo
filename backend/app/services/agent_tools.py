"""Tool design: a small, safe tool-calling framework. An agent is only as
capable as the tools it's handed, and only as safe as their worst edge
case -- so every call here goes through the same gate regardless of which
tool or which agent: permission check against the caller's AgentHarness,
parameter validation against a declared schema, a hard timeout, and any
exception caught and turned into a bounded ToolResult instead of ever
propagating up and crashing the pipeline.
"""
from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, field
from typing import Any, Callable

from app.services.agent_harness import AgentHarness

_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool-call")


@dataclass
class ToolResult:
    ok: bool
    tool_name: str
    output: Any = None
    error: str = ""


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, type]  # param name -> expected type
    handler: Callable[..., Any]
    timeout_seconds: float = 5.0
    required: tuple[str, ...] = field(default_factory=tuple)

    def validate(self, args: dict) -> list[str]:
        errors = []
        for param in self.required:
            if param not in args:
                errors.append(f"missing required parameter '{param}'")
        for key, value in args.items():
            expected = self.params.get(key)
            if expected is not None and not isinstance(value, expected):
                errors.append(f"parameter '{key}' expected {expected.__name__}, got {type(value).__name__}")
        return errors


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def call(self, tool_name: str, args: dict, harness: AgentHarness) -> ToolResult:
        if not harness.can_use_tool(tool_name):
            return ToolResult(ok=False, tool_name=tool_name, error=f"'{harness.agent_id}' is not permitted to call '{tool_name}'")

        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolResult(ok=False, tool_name=tool_name, error=f"no such tool: '{tool_name}'")

        errors = tool.validate(args)
        if errors:
            return ToolResult(ok=False, tool_name=tool_name, error="; ".join(errors))

        future = _EXECUTOR.submit(tool.handler, **args)
        try:
            output = future.result(timeout=tool.timeout_seconds)
            return ToolResult(ok=True, tool_name=tool_name, output=output)
        except concurrent.futures.TimeoutError:
            future.cancel()
            return ToolResult(ok=False, tool_name=tool_name, error=f"'{tool_name}' timed out after {tool.timeout_seconds}s")
        except Exception as exc:  # noqa: BLE001 - a tool's own failure must never crash the pipeline
            return ToolResult(ok=False, tool_name=tool_name, error=f"{type(exc).__name__}: {exc}"[:300])


def _search_memory(collection: str, query: str, n_results: int = 3) -> list[str]:
    from app.services import memory_store

    return memory_store.query(collection, query, n_results=n_results)


def _lookup_kpi(kpis: list[str], keyword: str) -> list[str]:
    lowered = keyword.lower()
    return [k for k in kpis if lowered in k.lower()]


def _impact_analysis(label: str, kind: str = "rule", max_depth: int = 3) -> list[dict]:
    from app.services import knowledge_graph

    return knowledge_graph.impact_analysis(knowledge_graph.node_id(kind, label), max_depth=max_depth)


def _web_search(query: str) -> str:
    from app.services import web_search

    result = web_search.search(query)
    if result is None:
        raise RuntimeError(
            "Web search is not configured (requires OORIGOO_LLM_PROVIDER=openrouter and "
            "OPENROUTER_API_KEY) or the search itself failed"
        )
    return result


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(Tool(
        name="search_memory", description="Semantic+keyword search over this workforce's ingested documents",
        params={"collection": str, "query": str, "n_results": int}, required=("collection", "query"),
        handler=_search_memory, timeout_seconds=3.0,
    ))
    registry.register(Tool(
        name="lookup_kpi", description="Filter a role's KPI list by keyword",
        params={"kpis": list, "keyword": str}, required=("kpis", "keyword"),
        handler=_lookup_kpi, timeout_seconds=1.0,
    ))
    registry.register(Tool(
        name="impact_analysis", description="Which org-graph nodes are affected if this rule/KPI/skill changes",
        params={"label": str, "kind": str, "max_depth": int}, required=("label",),
        handler=_impact_analysis, timeout_seconds=3.0,
    ))
    registry.register(Tool(
        name="web_search",
        description="General web search (via OpenRouter's web plugin, when configured) for current, real-world context",
        params={"query": str}, required=("query",),
        handler=_web_search, timeout_seconds=20.0,
    ))
    return registry


registry = default_registry()
