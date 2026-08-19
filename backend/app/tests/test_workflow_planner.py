from app.core.schemas import DeepResearchResponse
from app.services import dsl_validator, workflow_planner

# ---------------------------------------------------------------------------
# Template selection -- deterministic keyword scoring across departments.
# ---------------------------------------------------------------------------

def test_support_prompt_selects_support_triage_template():
    dsl = workflow_planner.plan_workflow_from_prompt("Customer support ticket triage with helpdesk escalation")
    assert dsl.category == "Customer Support"
    assert dsl_validator.validate(dsl).is_valid


def test_sales_prompt_selects_sdr_template():
    dsl = workflow_planner.plan_workflow_from_prompt("Qualify inbound sales leads and draft SDR outreach")
    assert dsl.category == "Sales"


def test_devops_prompt_selects_incident_response_template():
    dsl = workflow_planner.plan_workflow_from_prompt("On-call incident response with root cause postmortem")
    assert dsl.category == "DevOps"


def test_finance_prompt_selects_invoice_processing_template():
    dsl = workflow_planner.plan_workflow_from_prompt("Process vendor invoices against purchase order records")
    assert dsl.category == "Finance"


def test_hr_prompt_selects_recruiter_template():
    dsl = workflow_planner.plan_workflow_from_prompt("Screen candidate resumes for an open recruiting requisition")
    assert dsl.category == "HR"


def test_legal_prompt_selects_contract_review_template():
    dsl = workflow_planner.plan_workflow_from_prompt("Legal review of contract clauses before an NDA is signed")
    assert dsl.category == "Legal"


def test_generic_prompt_falls_back_to_research_synthesizer():
    dsl = workflow_planner.plan_workflow_from_prompt("Something completely unrelated to any specific department")
    assert dsl.category == "Research"


def test_every_template_is_independently_valid():
    for _keywords, builder in workflow_planner._TEMPLATES:
        dsl = builder("Test Role")
        result = dsl_validator.validate(dsl)
        assert result.is_valid, f"{builder.__name__} produced an invalid DSL: {result.issues}"


def test_devops_template_has_a_real_parallel_fan_out():
    dsl = workflow_planner._devops_incident_template("SRE")
    sources_from_triage = {e.target for e in dsl.edges if e.source == "triage_incident"}
    assert sources_from_triage == {"diagnose_logs", "diagnose_metrics"}
    targets_into_synthesis = {e.source for e in dsl.edges if e.target == "root_cause_synthesis"}
    assert targets_into_synthesis == {"diagnose_logs", "diagnose_metrics"}


def test_plan_enriches_node_prompts_when_deep_research_available():
    research = DeepResearchResponse(available=True, summary="Reddit users report Zendesk is the dominant tool.")
    dsl = workflow_planner.plan_workflow_from_prompt("Customer support ticket triage", deep_research=research)
    non_human_nodes = [n for n in dsl.nodes if n.type.value != "human_review"]
    assert all(len(n.prompt) > 0 for n in non_human_nodes)


def test_plan_skips_enrichment_when_deep_research_unavailable():
    prompt_text = "Customer support ticket triage"
    baseline = workflow_planner.plan_workflow_from_prompt(prompt_text)
    with_unavailable_research = workflow_planner.plan_workflow_from_prompt(
        prompt_text, deep_research=DeepResearchResponse(available=False),
    )
    baseline_prompts = {n.id: n.prompt for n in baseline.nodes}
    assert all(n.prompt == baseline_prompts[n.id] for n in with_unavailable_research.nodes)


# ---------------------------------------------------------------------------
# Conversational editing -- deterministic regex command parser.
# ---------------------------------------------------------------------------

def _fresh_dsl():
    return workflow_planner._support_triage_template("Support Lead")


def test_add_node_after_inserts_and_rewires():
    dsl = _fresh_dsl()
    before_ids = {n.id for n in dsl.nodes}

    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "Add a critic node after draft response")

    assert diff.understood
    new_ids = {n.id for n in dsl.nodes} - before_ids
    assert len(new_ids) == 1
    new_id = next(iter(new_ids))
    # draft_response no longer points straight to critic_eval -- it now
    # points to the newly inserted node instead.
    assert not any(e.source == "draft_response" and e.target == "critic_eval" for e in dsl.edges)
    assert any(e.source == "draft_response" and e.target == new_id for e in dsl.edges)
    assert dsl_validator.validate(dsl).is_valid


def test_add_human_review_before_sets_requires_approval_and_interrupt():
    dsl = _fresh_dsl()
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "Require human review before classify ticket")

    assert diff.understood
    node = next(n for n in dsl.nodes if n.id == "classify_ticket")
    assert node.requires_human_approval is True
    assert "classify_ticket" in dsl.interrupt_before


def test_make_parallel_creates_real_fan_out_fan_in():
    dsl = _fresh_dsl()
    # classify_ticket -> search_docs -> draft_response is currently linear.
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "Make search docs and draft response parallel")

    assert diff.understood
    assert not any(e.source == "search_docs" and e.target == "draft_response" for e in dsl.edges)
    # Both now share the same predecessor (classify_ticket) and successor (critic_eval).
    assert any(e.source == "classify_ticket" and e.target == "search_docs" for e in dsl.edges)
    assert any(e.source == "classify_ticket" and e.target == "draft_response" for e in dsl.edges)
    assert any(e.source == "search_docs" and e.target == "critic_eval" for e in dsl.edges)
    assert any(e.source == "draft_response" and e.target == "critic_eval" for e in dsl.edges)


def test_conditional_loop_back_adds_a_conditional_edge():
    dsl = _fresh_dsl()
    before_count = len(dsl.conditional_edges)
    dsl, diff = workflow_planner.edit_workflow_conversational(
        dsl, "If confidence_score < 0.5, loop back to search docs, else route to human review",
    )

    assert diff.understood
    assert len(dsl.conditional_edges) == before_count + 1
    added = dsl.conditional_edges[-1]
    assert added.condition_key == "confidence_score"
    assert added.operator == "lt"
    assert added.threshold == 0.5
    assert added.routes["false"] == "search_docs"


def test_remove_node_reconnects_predecessors_to_successors():
    dsl = _fresh_dsl()
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "remove the search docs node")

    assert diff.understood
    assert not any(n.id == "search_docs" for n in dsl.nodes)
    # classify_ticket now connects directly to draft_response.
    assert any(e.source == "classify_ticket" and e.target == "draft_response" for e in dsl.edges)
    assert dsl_validator.validate(dsl).is_valid


def test_remove_human_review_is_refused():
    dsl = _fresh_dsl()
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "remove the human review checkpoint node")
    assert diff.understood is False
    assert any(n.type.value == "human_review" for n in dsl.nodes)


def test_add_node_after_unknown_target_is_not_understood():
    dsl = _fresh_dsl()
    before = [n.id for n in dsl.nodes]
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "Add a summary node after nonexistent step")
    assert diff.understood is False
    assert [n.id for n in dsl.nodes] == before


def test_plain_question_is_not_understood():
    dsl = _fresh_dsl()
    before_nodes = [n.id for n in dsl.nodes]
    before_edges = [(e.source, e.target) for e in dsl.edges]
    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, "why does this workflow have five steps?")
    assert diff.understood is False
    assert [n.id for n in dsl.nodes] == before_nodes
    assert [(e.source, e.target) for e in dsl.edges] == before_edges
