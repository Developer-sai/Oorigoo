"""Workflow Planner & Conversational Graph Engineer: turns a natural-
language prompt into a WorkflowGraphDSL, and lets a human revise an
existing DSL by describing the change in plain English.

── Deterministic by design, same philosophy as app.services.
   workforce_generator/consultation/workflow_editor ──────────────────────
Topology (which nodes exist, how they're wired, where the conditional
branches and human checkpoints are) is always produced by a small,
inspectable, keyword-matched template library -- never invented token-by-
token by an LLM. This is the literal "Deterministic Compiler (Zero
Hallucinations)" principle from the product brief: a workflow's structure
must be reproducible and testable regardless of which model is configured,
the same reason app.services.workforce_generator picks archetypes by
keyword trigger rather than asking an LLM to invent a roster from scratch.

An LLM (via app.services.llm_provider, defaulting to the zero-dependency
heuristic provider -- works with no API key) is used only to *enrich
prose* -- a node's prompt text -- never to decide graph structure.

edit_workflow_conversational() reuses the same "small deterministic
regex parser, not free-form NLU" approach as app.services.consultation's
_parse_directives / app.services.workflow_editor: exactly what changed is
inspectable and testable, and a DSL can never be silently rewritten into
a topology the parser didn't explicitly recognize.
─────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import re

from app.core.schemas import (
    DeepResearchResponse,
    DSLConditionalEdge,
    DSLEdge,
    DSLNode,
    GraphDiff,
    WorkflowGraphDSL,
)
from app.core.utils import now_iso as _now
from app.services import bi_engine, llm_provider

START = "__start__"
END = "__end__"


# ---------------------------------------------------------------------------
# Template library -- one hand-authored WorkflowGraphDSL per department,
# selected by keyword score against the prompt. `role_title` is spliced
# into node prompts so the generated workflow reads as built for *this*
# prompt, not a generic label.
# ---------------------------------------------------------------------------

def _support_triage_template(role_title: str) -> WorkflowGraphDSL:
    return WorkflowGraphDSL(
        name=f"{role_title} Ticket Triage",
        description="Triages incoming tickets, searches documentation, drafts a response, and escalates low-confidence answers to a human.",
        category="Customer Support",
        state_schema={
            "ticket": "string", "customer_tier": "string", "documents": "array[string]",
            "confidence_score": "number", "draft_answer": "string", "critic_feedback": "string", "final_answer": "string",
        },
        nodes=[
            DSLNode(id="classify_ticket", name="Classify Ticket & Sentiment", type="llm",
                    prompt=f"Classify this support ticket's intent, urgency, and customer tier for a {role_title}.",
                    input_keys=["ticket"], output_keys=["customer_tier"]),
            DSLNode(id="search_docs", name="Search Documentation", type="tool", tool="search_memory",
                    prompt="Search the knowledge base for documentation relevant to this ticket.",
                    input_keys=["ticket"], output_keys=["documents"]),
            DSLNode(id="draft_response", name="Draft Empathetic Response", type="react_agent", tool="search_memory",
                    prompt=f"Draft a resolution for this ticket using retrieved documentation, in the voice of a {role_title}.",
                    input_keys=["ticket", "documents", "critic_feedback"], output_keys=["draft_answer"]),
            DSLNode(id="critic_eval", name="Critic & Verification", type="llm",
                    prompt="Evaluate whether draft_answer factually resolves the ticket. Output a confidence score 0.0-1.0.",
                    input_keys=["draft_answer", "documents", "ticket"], output_keys=["confidence_score", "critic_feedback"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt="A human reviews and, if needed, edits the response before it's sent.",
                    input_keys=["draft_answer", "critic_feedback", "ticket"], output_keys=["final_answer"]),
        ],
        edges=[
            DSLEdge(source=START, target="classify_ticket"),
            DSLEdge(source="classify_ticket", target="search_docs"),
            DSLEdge(source="search_docs", target="draft_response"),
            DSLEdge(source="draft_response", target="critic_eval"),
        ],
        conditional_edges=[
            DSLConditionalEdge(source="critic_eval", condition_name="check_confidence", condition_key="confidence_score",
                                operator="gte", threshold=0.8, routes={"true": END, "false": "human_review"}),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


def _sales_sdr_template(role_title: str) -> WorkflowGraphDSL:
    return WorkflowGraphDSL(
        name=f"{role_title} Lead Qualification",
        description="Researches an inbound lead, scores fit, drafts outreach, and requires human approval before sending.",
        category="Sales",
        state_schema={
            "lead": "string", "company_context": "string", "fit_score": "number",
            "draft_outreach": "string", "final_outreach": "string",
        },
        nodes=[
            DSLNode(id="research_lead", name="Research Lead & Company", type="tool", tool="web_search",
                    prompt=f"Look up public information about this lead's company for a {role_title}.",
                    input_keys=["lead"], output_keys=["company_context"]),
            DSLNode(id="score_fit", name="Score ICP Fit", type="llm",
                    prompt="Score how well this lead fits the ideal customer profile, 0.0-1.0.",
                    input_keys=["lead", "company_context"], output_keys=["fit_score"]),
            DSLNode(id="draft_outreach", name="Draft Outreach", type="react_agent", tool="web_search",
                    prompt=f"Draft a personalized first-touch outreach message as a {role_title}.",
                    input_keys=["lead", "company_context", "fit_score"], output_keys=["draft_outreach"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt="A human reviews the outreach draft before it's sent.",
                    input_keys=["draft_outreach"], output_keys=["final_outreach"]),
        ],
        edges=[
            DSLEdge(source=START, target="research_lead"),
            DSLEdge(source="research_lead", target="score_fit"),
        ],
        conditional_edges=[
            DSLConditionalEdge(source="score_fit", condition_name="check_fit", condition_key="fit_score",
                                operator="gte", threshold=0.4, routes={"true": "draft_outreach", "false": END}),
        ],
        fixed_edges=[
            DSLEdge(source="draft_outreach", target="human_review"),
            DSLEdge(source="human_review", target=END),
        ],
        interrupt_before=["human_review"],
    )


def _devops_incident_template(role_title: str) -> WorkflowGraphDSL:
    """The one template with a genuine parallel fan-out (log + metric
    diagnosis run independently off the same triage step, then merge into
    root-cause synthesis) -- demonstrates the DSL's real branching support,
    not just a straight line with one conditional gate."""
    return WorkflowGraphDSL(
        name=f"{role_title} Incident Response",
        description="Triages an incident, diagnoses logs and metrics in parallel, synthesizes a root cause, and pages a human before any remediation.",
        category="DevOps",
        state_schema={
            "incident": "string", "severity": "string", "log_findings": "string",
            "metric_findings": "string", "root_cause": "string", "remediation_approved": "boolean",
        },
        nodes=[
            DSLNode(id="triage_incident", name="Triage Incident", type="llm",
                    prompt=f"Classify this incident's severity and blast radius for a {role_title}.",
                    input_keys=["incident"], output_keys=["severity"]),
            DSLNode(id="diagnose_logs", name="Diagnose Logs", type="tool", tool="search_memory",
                    prompt="Search recent logs for errors correlated with this incident.",
                    input_keys=["incident"], output_keys=["log_findings"]),
            DSLNode(id="diagnose_metrics", name="Diagnose Metrics", type="tool", tool="impact_analysis",
                    prompt="Check which downstream systems are impacted by this incident.",
                    input_keys=["incident"], output_keys=["metric_findings"]),
            DSLNode(id="root_cause_synthesis", name="Root Cause Synthesis", type="react_agent",
                    prompt=f"Synthesize log and metric findings into a root-cause hypothesis, as a {role_title}.",
                    input_keys=["log_findings", "metric_findings"], output_keys=["root_cause"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt="A human approves the root-cause finding and any proposed remediation before it's applied.",
                    input_keys=["root_cause"], output_keys=["remediation_approved"]),
        ],
        edges=[
            DSLEdge(source=START, target="triage_incident"),
            # Fan-out: both diagnosis nodes run off the same predecessor.
            DSLEdge(source="triage_incident", target="diagnose_logs"),
            DSLEdge(source="triage_incident", target="diagnose_metrics"),
            # Fan-in: synthesis waits on both branches (LangGraph runs a
            # node once every incoming edge's source has completed).
            DSLEdge(source="diagnose_logs", target="root_cause_synthesis"),
            DSLEdge(source="diagnose_metrics", target="root_cause_synthesis"),
            DSLEdge(source="root_cause_synthesis", target="human_review"),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


def _invoice_processing_template(role_title: str) -> WorkflowGraphDSL:
    return WorkflowGraphDSL(
        name=f"{role_title} Invoice Processing",
        description="Extracts invoice line items, validates against PO records, flags anomalies, and requires human approval above a risk threshold.",
        category="Finance",
        state_schema={
            "invoice": "string", "line_items": "array[string]", "anomaly_score": "number", "approved": "boolean",
        },
        nodes=[
            DSLNode(id="extract_line_items", name="Extract Line Items", type="llm",
                    prompt="Extract structured line items (vendor, amount, date, PO number) from this invoice.",
                    input_keys=["invoice"], output_keys=["line_items"]),
            DSLNode(id="validate_against_po", name="Validate Against PO", type="tool", tool="search_memory",
                    prompt="Look up the matching purchase order record for these line items.",
                    input_keys=["line_items"], output_keys=["anomaly_score"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt=f"A human {role_title} approves any invoice flagged as anomalous before payment.",
                    input_keys=["line_items", "anomaly_score"], output_keys=["approved"]),
        ],
        edges=[
            DSLEdge(source=START, target="extract_line_items"),
            DSLEdge(source="extract_line_items", target="validate_against_po"),
        ],
        conditional_edges=[
            DSLConditionalEdge(source="validate_against_po", condition_name="check_anomaly", condition_key="anomaly_score",
                                operator="lt", threshold=0.3, routes={"true": END, "false": "human_review"}),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


def _hr_recruiter_template(role_title: str) -> WorkflowGraphDSL:
    return WorkflowGraphDSL(
        name=f"{role_title} Candidate Screening",
        description="Screens an inbound resume against the role's requirements, scores fit, and requires human approval before advancing a candidate.",
        category="HR",
        state_schema={
            "resume": "string", "job_requirements": "string", "fit_score": "number", "advance": "boolean",
        },
        nodes=[
            DSLNode(id="parse_resume", name="Parse Resume", type="llm",
                    prompt="Extract skills, experience, and education from this resume.",
                    input_keys=["resume"], output_keys=["job_requirements"]),
            DSLNode(id="score_candidate", name="Score Candidate Fit", type="react_agent", tool="search_memory",
                    prompt=f"Score this candidate's fit against the role's requirements, as a {role_title}.",
                    input_keys=["resume", "job_requirements"], output_keys=["fit_score"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt="A human recruiter decides whether to advance this candidate.",
                    input_keys=["fit_score"], output_keys=["advance"]),
        ],
        edges=[
            DSLEdge(source=START, target="parse_resume"),
            DSLEdge(source="parse_resume", target="score_candidate"),
            DSLEdge(source="score_candidate", target="human_review"),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


def _legal_review_template(role_title: str) -> WorkflowGraphDSL:
    return WorkflowGraphDSL(
        name=f"{role_title} Contract Review",
        description="Reviews a contract against standard clauses and known risk patterns, then requires human legal sign-off before anything is sent externally.",
        category="Legal",
        state_schema={
            "contract": "string", "flagged_clauses": "array[string]", "risk_score": "number", "signed_off": "boolean",
        },
        nodes=[
            DSLNode(id="extract_clauses", name="Extract Clauses", type="llm",
                    prompt="Extract and categorize each clause in this contract.",
                    input_keys=["contract"], output_keys=["flagged_clauses"]),
            DSLNode(id="check_risk", name="Check Risk Patterns", type="tool", tool="impact_analysis",
                    prompt="Check flagged clauses against known risk patterns and prior negotiated positions.",
                    input_keys=["flagged_clauses"], output_keys=["risk_score"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt=f"A human {role_title} signs off before this contract is sent externally.",
                    input_keys=["flagged_clauses", "risk_score"], output_keys=["signed_off"]),
        ],
        edges=[
            DSLEdge(source=START, target="extract_clauses"),
            DSLEdge(source="extract_clauses", target="check_risk"),
            DSLEdge(source="check_risk", target="human_review"),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


def _research_synthesizer_template(role_title: str) -> WorkflowGraphDSL:
    """The generic fallback template -- broad enough to fit any prompt that
    doesn't clearly match a more specific vertical."""
    return WorkflowGraphDSL(
        name=f"{role_title} Research Synthesizer",
        description="Gathers context on a topic, drafts a synthesis, and routes low-confidence output to a human before publishing.",
        category="Research",
        state_schema={
            "topic": "string", "findings": "string", "confidence_score": "number", "final_report": "string",
        },
        nodes=[
            DSLNode(id="gather_context", name="Gather Context", type="tool", tool="web_search",
                    prompt=f"Research background context on this topic for a {role_title}.",
                    input_keys=["topic"], output_keys=["findings"]),
            DSLNode(id="synthesize", name="Synthesize Findings", type="react_agent", tool="web_search",
                    prompt=f"Draft a synthesis report on this topic, as a {role_title}.",
                    input_keys=["topic", "findings"], output_keys=["final_report", "confidence_score"]),
            DSLNode(id="human_review", name="Human Review Checkpoint", type="human_review", requires_human_approval=True,
                    prompt="A human reviews the synthesis before it's published.",
                    input_keys=["final_report"], output_keys=["final_report"]),
        ],
        edges=[
            DSLEdge(source=START, target="gather_context"),
            DSLEdge(source="gather_context", target="synthesize"),
        ],
        conditional_edges=[
            DSLConditionalEdge(source="synthesize", condition_name="check_confidence", condition_key="confidence_score",
                                operator="gte", threshold=0.7, routes={"true": END, "false": "human_review"}),
        ],
        fixed_edges=[DSLEdge(source="human_review", target=END)],
        interrupt_before=["human_review"],
    )


# (keywords, builder) -- scored against the prompt text; highest score
# wins, ties broken by list order, zero matches falls back to the last
# entry (Research Synthesizer), the intentionally generic template.
_TEMPLATES: list[tuple[list[str], callable]] = [
    (["ticket", "support", "customer service", "helpdesk", "escalation", "csat"], _support_triage_template),
    (["lead", "sdr", "outreach", "prospect", "sales", "qualify", "icp"], _sales_sdr_template),
    (["incident", "outage", "on-call", "oncall", "devops", "root cause", "postmortem", "pager"], _devops_incident_template),
    (["invoice", "purchase order", "accounts payable", "payment", "vendor bill"], _invoice_processing_template),
    (["resume", "candidate", "recruit", "hiring", "applicant", "screen candidate"], _hr_recruiter_template),
    (["contract", "clause", "legal review", "redline", "nda", "compliance review"], _legal_review_template),
    (["research", "synthesis", "report", "summarize", "analysis"], _research_synthesizer_template),
]


def _select_template(prompt_text: str) -> callable:
    lowered = prompt_text.lower()
    best_score = 0
    best_builder = _TEMPLATES[-1][1]
    for keywords, builder in _TEMPLATES:
        score = sum(1 for kw in keywords if kw in lowered)
        if score > best_score:
            best_score = score
            best_builder = builder
    return best_builder


def _guess_role_title(prompt_text: str) -> str:
    role = bi_engine.analyze_document("prompt.txt", prompt_text)
    return role.role_title


def plan_workflow_from_prompt(
    prompt_text: str, industry: str = "General", deep_research: DeepResearchResponse | None = None,
) -> WorkflowGraphDSL:
    """Deterministic template selection (see module docstring) + optional
    LLM prose enrichment of node prompts using deep_research context, if
    provided. Structure never changes based on the LLM's output."""
    role_title = _guess_role_title(prompt_text)
    builder = _select_template(prompt_text)
    dsl = builder(role_title)
    dsl.industry = industry

    if deep_research and deep_research.available and deep_research.summary:
        enrichment_prompt = (
            f"Given this research context about a {role_title} role, add one short sentence of concrete, "
            "practical guidance to the following workflow step description. Keep it to one sentence."
        )
        for node in dsl.nodes:
            if node.type.value == "human_review":
                continue
            addition = llm_provider.get_provider_chain().complete(
                f"{enrichment_prompt}\n\nStep: {node.prompt}", deep_research.summary,
            )
            node.prompt = f"{node.prompt} {addition}".strip()

    return dsl


# ---------------------------------------------------------------------------
# Conversational graph editing -- deterministic regex command parser, same
# design philosophy as consultation._parse_directives / workflow_editor.
# ---------------------------------------------------------------------------

_ADD_NODE_RE = re.compile(
    r"\badd\s+(?:a|an)?\s*(?P<name>[\w\s]+?)\s+node\s+after\s+(?:the\s+)?(?P<after>[\w\s]+?)(?:\s+node)?[.!]?$",
    re.IGNORECASE,
)
_ADD_HUMAN_REVIEW_RE = re.compile(
    r"\b(?:add|route to|require)\s+human\s+review\s+(?:before|after)\s+(?:the\s+)?(?P<node>[\w\s]+?)(?:\s+node)?[.!]?$",
    re.IGNORECASE,
)
_MAKE_PARALLEL_RE = re.compile(
    r"\bmake\s+(?:the\s+)?(?P<a>[\w\s]+?)\s+and\s+(?:the\s+)?(?P<b>[\w\s]+?)\s+(?:run\s+)?parallel\b",
    re.IGNORECASE,
)
_CONDITIONAL_RE = re.compile(
    r"\bif\s+(?P<key>[\w]+)\s*(?P<op><=|>=|==|<|>)\s*(?P<threshold>[\d.]+),?\s*"
    r"(?:then\s*)?loop\s+back\s+to\s+(?:the\s+)?(?P<false_target>[\w\s]+?),?\s*"
    r"else\s*(?:route\s+to\s+)?(?:the\s+)?(?P<true_target>[\w\s]+?)(?:\s+before\s+[\w\s]+)?[.!]?$",
    re.IGNORECASE,
)
_REMOVE_NODE_RE = re.compile(r"\bremove\s+(?:the\s+)?(?P<name>[\w\s]+?)(?:\s+node)?[.!]?$", re.IGNORECASE)

_OP_TO_DSL = {"<": "lt", "<=": "lte", ">": "gt", ">=": "gte", "==": "eq"}


def _find_node(dsl: WorkflowGraphDSL, fragment: str) -> DSLNode | None:
    frag = fragment.strip().lower()
    if not frag:
        return None
    for n in dsl.nodes:
        if frag == n.id.lower() or frag == n.name.lower():
            return n
    for n in dsl.nodes:
        if frag in n.id.lower() or frag in n.name.lower() or n.name.lower() in frag or n.id.lower().replace("_", " ") in frag:
            return n
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_") or "node"


def _rewire_after_insert(dsl: WorkflowGraphDSL, after_id: str, new_id: str) -> list[str]:
    """Splices `new_id` in immediately after `after_id`: every direct edge
    that used to leave `after_id` now leaves `new_id` instead, and a fresh
    edge connects `after_id` -> `new_id`."""
    touched: list[str] = []
    for edge in dsl.edges:
        if edge.source == after_id:
            touched.append(f"{after_id}->{edge.target}")
            edge.source = new_id
    for edge in dsl.fixed_edges:
        if edge.source == after_id:
            touched.append(f"{after_id}->{edge.target}")
            edge.source = new_id
    for ce in dsl.conditional_edges:
        if ce.source == after_id:
            ce.source = new_id
    dsl.edges.append(DSLEdge(source=after_id, target=new_id))
    return touched


def edit_workflow_conversational(dsl: WorkflowGraphDSL, instruction: str) -> tuple[WorkflowGraphDSL, GraphDiff]:
    """Applies one recognized natural-language edit command to `dsl` in
    place and returns (dsl, GraphDiff). An instruction matching none of the
    recognized patterns leaves the DSL untouched and returns
    GraphDiff(understood=False) -- never guesses, never calls an LLM to
    restructure the graph."""
    text = instruction.strip()

    m = _ADD_NODE_RE.search(text)
    if m:
        after = _find_node(dsl, m.group("after"))
        if after is None:
            return dsl, GraphDiff(understood=False, summary=[f"No node matching '{m.group('after')}' found."])
        name = m.group("name").strip().title()
        new_id = _slug(name)
        while any(n.id == new_id for n in dsl.nodes):
            new_id += "_2"
        new_node = DSLNode(
            id=new_id, name=f"{name} Node", type="llm",
            prompt=f"{name} the output of {after.name} before it continues.",
            input_keys=list(after.output_keys), output_keys=[f"{new_id}_result"],
        )
        dsl.nodes.append(new_node)
        rewired = _rewire_after_insert(dsl, after.id, new_id)
        dsl.updated_at = _now()
        return dsl, GraphDiff(
            added_nodes=[new_id], added_edges=[f"{after.id}->{new_id}"], removed_edges=rewired,
            summary=[f"Added '{new_node.name}' after '{after.name}'"], understood=True,
        )

    m = _ADD_HUMAN_REVIEW_RE.search(text)
    if m:
        target = _find_node(dsl, m.group("node"))
        if target is None:
            return dsl, GraphDiff(understood=False, summary=[f"No node matching '{m.group('node')}' found."])
        target.requires_human_approval = True
        if target.id not in dsl.interrupt_before:
            dsl.interrupt_before.append(target.id)
        dsl.updated_at = _now()
        return dsl, GraphDiff(
            modified_nodes=[target.id],
            summary=[f"'{target.name}' now requires human approval (added to interrupt_before)"], understood=True,
        )

    m = _MAKE_PARALLEL_RE.search(text)
    if m:
        a = _find_node(dsl, m.group("a"))
        b = _find_node(dsl, m.group("b"))
        if a is None or b is None:
            missing = m.group("a") if a is None else m.group("b")
            return dsl, GraphDiff(understood=False, summary=[f"No node matching '{missing}' found."])
        # If b currently runs strictly after a (a straight-line a->b), make
        # them siblings instead: both fed by a's predecessor, both feeding
        # a's original successor -- a real fan-out/fan-in, not cosmetic.
        predecessors = [e.source for e in dsl.edges if e.target == a.id]
        successors = [e.target for e in dsl.edges if e.source == b.id] or [e.target for e in dsl.edges if e.source == a.id]
        dsl.edges = [e for e in dsl.edges if not (e.source == a.id and e.target == b.id)]
        added: list[str] = []
        for pred in predecessors:
            if not any(e.source == pred and e.target == b.id for e in dsl.edges):
                dsl.edges.append(DSLEdge(source=pred, target=b.id))
                added.append(f"{pred}->{b.id}")
        for succ in successors:
            if not any(e.source == a.id and e.target == succ for e in dsl.edges):
                dsl.edges.append(DSLEdge(source=a.id, target=succ))
                added.append(f"{a.id}->{succ}")
            if not any(e.source == b.id and e.target == succ for e in dsl.edges):
                dsl.edges.append(DSLEdge(source=b.id, target=succ))
                added.append(f"{b.id}->{succ}")
        dsl.updated_at = _now()
        return dsl, GraphDiff(
            modified_nodes=[a.id, b.id], added_edges=added,
            summary=[f"'{a.name}' and '{b.name}' now run in parallel (fan-out/fan-in)"], understood=True,
        )

    m = _CONDITIONAL_RE.search(text)
    if m:
        false_target = _find_node(dsl, m.group("false_target"))
        true_target_frag = m.group("true_target").strip()
        true_target = _find_node(dsl, true_target_frag) or (END if "end" in true_target_frag.lower() else None)
        key = m.group("key")
        if false_target is None or true_target is None:
            return dsl, GraphDiff(understood=False, summary=["Could not resolve one or both target nodes in the conditional instruction."])
        # The condition is evaluated on the *last* node in the graph's main
        # line (the most recent node with an outgoing direct edge to __end__
        # or with no existing conditional edge), a reasonable default for
        # "if <key> <op> <threshold>, ... else ..." with no explicit source.
        source_candidates = [n for n in dsl.nodes if n.type.value != "human_review"]
        source = source_candidates[-1] if source_candidates else None
        if source is None:
            return dsl, GraphDiff(understood=False, summary=["No suitable node found to attach the condition to."])
        true_id = true_target if isinstance(true_target, str) else true_target.id
        dsl.conditional_edges.append(DSLConditionalEdge(
            source=source.id, condition_name=f"check_{key}", condition_key=key,
            operator=_OP_TO_DSL.get(m.group("op"), "gte"), threshold=float(m.group("threshold")),
            routes={"true": true_id, "false": false_target.id},
        ))
        dsl.updated_at = _now()
        summary_line = (
            f"Added conditional: if {key} {m.group('op')} {m.group('threshold')} on '{source.name}', loop back to "
            f"'{false_target.name}', else route to '{true_id}'"
        )
        return dsl, GraphDiff(modified_nodes=[source.id], summary=[summary_line], understood=True)

    m = _REMOVE_NODE_RE.search(text)
    if m:
        target = _find_node(dsl, m.group("name"))
        if target is None:
            return dsl, GraphDiff(understood=False, summary=[f"No node matching '{m.group('name')}' found."])
        if target.type.value == "human_review":
            return dsl, GraphDiff(understood=False, summary=["The Human Review checkpoint cannot be removed."])
        predecessors = [e.source for e in dsl.edges if e.target == target.id]
        successors = [e.target for e in dsl.edges if e.source == target.id]
        dsl.nodes = [n for n in dsl.nodes if n.id != target.id]
        dsl.edges = [e for e in dsl.edges if e.source != target.id and e.target != target.id]
        dsl.fixed_edges = [e for e in dsl.fixed_edges if e.source != target.id and e.target != target.id]
        dsl.conditional_edges = [ce for ce in dsl.conditional_edges if ce.source != target.id]
        added: list[str] = []
        for pred in predecessors:
            for succ in successors:
                if not any(e.source == pred and e.target == succ for e in dsl.edges):
                    dsl.edges.append(DSLEdge(source=pred, target=succ))
                    added.append(f"{pred}->{succ}")
        dsl.interrupt_before = [i for i in dsl.interrupt_before if i != target.id]
        dsl.updated_at = _now()
        return dsl, GraphDiff(
            removed_nodes=[target.id], added_edges=added,
            summary=[f"Removed '{target.name}' and reconnected its predecessors to its successors"], understood=True,
        )

    return dsl, GraphDiff(understood=False, summary=["Didn't recognize an edit directive in that instruction."])
