from app.core.schemas import DSLConditionalEdge, DSLEdge, DSLNode, WorkflowGraphDSL
from app.services import dsl_validator


def _support_triage_dsl(**overrides) -> WorkflowGraphDSL:
    defaults = {
        "name": "support_ticket_triage_flow",
        "state_schema": {
            "question": "string", "documents": "array[string]", "confidence_score": "number",
            "draft_answer": "string", "final_answer": "string",
        },
        "nodes": [
            DSLNode(id="classify_ticket", name="Classify Ticket", type="llm", input_keys=["question"], output_keys=["confidence_score"]),
            DSLNode(id="search_docs", name="Search Docs", type="tool", tool="web_search", input_keys=["question"], output_keys=["documents"]),
            DSLNode(id="draft_response", name="Draft Response", type="react_agent", input_keys=["question", "documents"], output_keys=["draft_answer"]),
            DSLNode(id="critic_eval", name="Critic", type="llm", input_keys=["draft_answer"], output_keys=["confidence_score"]),
            DSLNode(id="human_review", name="Human Review", type="human_review", requires_human_approval=True, input_keys=["draft_answer"], output_keys=["final_answer"]),
        ],
        "edges": [
            DSLEdge(source="__start__", target="classify_ticket"),
            DSLEdge(source="classify_ticket", target="search_docs"),
            DSLEdge(source="search_docs", target="draft_response"),
            DSLEdge(source="draft_response", target="critic_eval"),
        ],
        "conditional_edges": [
            DSLConditionalEdge(source="critic_eval", condition_key="confidence_score", operator="gte", threshold=0.8, routes={"true": "__end__", "false": "human_review"}),
        ],
        "fixed_edges": [DSLEdge(source="human_review", target="__end__")],
        "interrupt_before": ["human_review"],
    }
    defaults.update(overrides)
    return WorkflowGraphDSL(**defaults)


def test_well_formed_dsl_is_valid_with_no_issues():
    result = dsl_validator.validate(_support_triage_dsl())
    assert result.is_valid
    assert result.issues == []


def test_empty_node_list_is_invalid():
    result = dsl_validator.validate(_support_triage_dsl(nodes=[], edges=[], conditional_edges=[], fixed_edges=[]))
    assert not result.is_valid
    assert any(i.code == "no_nodes" for i in result.issues)


def test_dangling_edge_reference_is_an_error():
    dsl = _support_triage_dsl()
    dsl.edges.append(DSLEdge(source="classify_ticket", target="does_not_exist"))
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "unknown_target" for i in result.issues)


def test_unconditional_cycle_in_direct_edges_is_an_error():
    dsl = _support_triage_dsl()
    # search_docs -> draft_response already exists; add the reverse as a
    # *direct* (unconditional) edge, creating a true deadlock cycle.
    dsl.edges.append(DSLEdge(source="draft_response", target="search_docs"))
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "unconditional_cycle" for i in result.issues)


def test_conditional_loop_back_is_allowed_not_flagged_as_a_cycle():
    dsl = _support_triage_dsl()
    # A conditional loop-back (the deliberate "retry" pattern) must not
    # trip the unconditional-cycle check.
    dsl.conditional_edges.append(
        DSLConditionalEdge(source="human_review", condition_key="confidence_score", operator="lt", threshold=0.3, routes={"true": "classify_ticket", "false": "__end__"})
    )
    result = dsl_validator.validate(dsl)
    assert not any(i.code == "unconditional_cycle" for i in result.issues)


def test_orphan_node_unreachable_from_start_is_flagged():
    dsl = _support_triage_dsl()
    dsl.nodes.append(DSLNode(id="orphan", name="Orphan", type="llm"))
    dsl.edges.append(DSLEdge(source="orphan", target="__end__"))  # has an outgoing edge, but nothing points to it
    result = dsl_validator.validate(dsl)
    assert any(i.code == "unreachable_node" and i.node_id == "orphan" for i in result.issues)


def test_dead_end_node_with_no_outgoing_edge_is_an_error():
    dsl = _support_triage_dsl()
    dsl.nodes.append(DSLNode(id="dead_end_node", name="Dead End", type="llm"))
    dsl.edges.append(DSLEdge(source="classify_ticket", target="dead_end_node"))
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "dead_end" and i.node_id == "dead_end_node" for i in result.issues)


def test_unknown_tool_reference_is_an_error():
    dsl = _support_triage_dsl()
    dsl.nodes[1].tool = "scrape_reddit_directly"
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "unknown_tool" for i in result.issues)


def test_unbound_input_key_is_a_warning_not_fatal():
    dsl = _support_triage_dsl()
    dsl.nodes[0].input_keys.append("never_produced_key")
    result = dsl_validator.validate(dsl)
    assert result.is_valid  # warnings don't block validity
    issue = next(i for i in result.issues if i.code == "unbound_input_key")
    assert issue.severity == "warning"


def test_human_checkpoint_missing_from_interrupt_before_is_a_warning():
    dsl = _support_triage_dsl(interrupt_before=[])
    result = dsl_validator.validate(dsl)
    assert result.is_valid
    issue = next(i for i in result.issues if i.code == "missing_interrupt")
    assert issue.node_id == "human_review"


def test_duplicate_node_ids_are_an_error():
    dsl = _support_triage_dsl()
    dsl.nodes.append(DSLNode(id="classify_ticket", name="Duplicate", type="llm"))
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "duplicate_node_id" for i in result.issues)


def test_unknown_conditional_operator_is_an_error():
    dsl = _support_triage_dsl()
    dsl.conditional_edges[0].operator = "not_a_real_operator"
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "unknown_operator" for i in result.issues)


def test_no_path_from_start_to_end_is_an_error():
    dsl = _support_triage_dsl(fixed_edges=[])  # human_review no longer connects to __end__
    dsl.conditional_edges[0].routes["false"] = "human_review"  # still routes into a dead end
    result = dsl_validator.validate(dsl)
    assert not result.is_valid
    assert any(i.code == "dead_end" and i.node_id == "human_review" for i in result.issues)
