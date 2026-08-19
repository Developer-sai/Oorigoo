"""REST surface for the Workflow DSL pipeline: prompt -> plan -> validate
-> (conversational edit)* -> compile (live run / standalone code / ZIP /
WorkforceTeam). Every endpoint is a thin pass-through to the underlying
service (app.services.workflow_planner/dsl_validator/dsl_compiler/
deep_researcher/dsl_store) -- no business logic lives here, same
convention as every other router in this app.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.schemas import (
    DeepResearchResponse,
    DSLValidationResult,
    GraphDiff,
    WorkflowGraphDSL,
    WorkforceTeam,
)
from app.services import deep_researcher, dsl_compiler, dsl_store, dsl_validator, workflow_planner, workforce_generator

router = APIRouter(prefix="/api/dsl", tags=["dsl"], dependencies=[Depends(get_current_user)])


@router.get("/templates")
async def list_templates() -> list[dict]:
    """The quick-start template gallery: one entry per department template
    in app.services.workflow_planner, described (not yet planned against a
    specific prompt) so the Studio can show a picker before the user types
    anything."""
    return [
        {
            "category": builder("").category, "name": builder("<role>").name,
            "description": builder("").description, "node_count": len(builder("").nodes),
            "keywords": keywords,
        }
        for keywords, builder in workflow_planner._TEMPLATES
    ]


class DeepResearchRequestBody(BaseModel):
    role_title: str = Field(min_length=1, max_length=200)
    industry: str = "General"
    focus: str = ""


@router.post("/deep-research", response_model=DeepResearchResponse)
async def run_deep_research(body: DeepResearchRequestBody) -> DeepResearchResponse:
    return deep_researcher.research_role(body.role_title, industry=body.industry, focus=body.focus)


class PlanFromPromptRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=5000)
    industry: str = "General"
    use_deep_research: bool = False


class PlanResponse(BaseModel):
    dsl: WorkflowGraphDSL
    validation: DSLValidationResult
    deep_research: DeepResearchResponse | None = None


@router.post("/plan-from-prompt", response_model=PlanResponse)
async def plan_from_prompt(body: PlanFromPromptRequest) -> PlanResponse:
    research: DeepResearchResponse | None = None
    if body.use_deep_research:
        # A short role-title guess for the research query -- the real,
        # fuller extraction happens inside plan_workflow_from_prompt itself;
        # this just needs something reasonable to search for.
        research = deep_researcher.research_role(body.prompt[:120], industry=body.industry)

    dsl = workflow_planner.plan_workflow_from_prompt(body.prompt, industry=body.industry, deep_research=research)
    dsl_store.save(dsl)
    return PlanResponse(dsl=dsl, validation=dsl_validator.validate(dsl), deep_research=research)


@router.get("", response_model=list[WorkflowGraphDSL])
async def list_dsls() -> list[WorkflowGraphDSL]:
    return dsl_store.list_all()


@router.get("/{dsl_id}", response_model=WorkflowGraphDSL)
async def get_dsl(dsl_id: str) -> WorkflowGraphDSL:
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    return dsl


class EditDSLRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class EditDSLResponse(BaseModel):
    dsl: WorkflowGraphDSL
    diff: GraphDiff
    validation: DSLValidationResult


@router.post("/{dsl_id}/edit", response_model=EditDSLResponse)
async def edit_dsl(dsl_id: str, body: EditDSLRequest) -> EditDSLResponse:
    """Conversational Graph Engineer: "add a critic node after research",
    "make X and Y parallel", "if confidence < 0.8 loop back to research,
    else route to human review" -- see app.services.workflow_planner.
    edit_workflow_conversational for the recognized command grammar."""
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")

    dsl, diff = workflow_planner.edit_workflow_conversational(dsl, body.instruction)
    dsl_store.save(dsl)
    return EditDSLResponse(dsl=dsl, diff=diff, validation=dsl_validator.validate(dsl))


@router.get("/{dsl_id}/validate", response_model=DSLValidationResult)
async def validate_dsl(dsl_id: str) -> DSLValidationResult:
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    return dsl_validator.validate(dsl)


@router.get("/{dsl_id}/state-graph")
async def get_state_graph(dsl_id: str) -> dict:
    """Node/edge/x/y shape compatible with the existing StateGraphCanvas.jsx
    component (same convention as app.services.state_graph_engine) -- the
    Studio's DAG view reuses that renderer rather than a bespoke one."""
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    return dsl_compiler.to_state_graph_view(dsl)


def _require_valid(dsl: WorkflowGraphDSL) -> None:
    result = dsl_validator.validate(dsl)
    if not result.is_valid:
        errors = "; ".join(i.message for i in result.issues if i.severity == "error")
        raise HTTPException(status_code=409, detail=f"Workflow is not valid: {errors}")


class RunDSLRequest(BaseModel):
    seed_state: dict = Field(default_factory=dict)


@router.post("/{dsl_id}/run")
async def run_dsl(dsl_id: str, body: RunDSLRequest) -> dict:
    """Actually executes the workflow -- real provider calls, real tool
    calls, real conditional branching -- not a simulation. Pauses (status
    "paused") if execution reaches a node in interrupt_before."""
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    _require_valid(dsl)

    thread_id = uuid.uuid4().hex
    return await dsl_compiler.run_dsl(dsl, body.seed_state, thread_id)


class ResumeDSLRequest(BaseModel):
    thread_id: str


@router.post("/{dsl_id}/resume")
async def resume_dsl(dsl_id: str, body: ResumeDSLRequest) -> dict:
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    try:
        return await dsl_compiler.resume_dsl(dsl, body.thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{dsl_id}/export-code")
async def export_code(dsl_id: str) -> Response:
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    _require_valid(dsl)

    code = dsl_compiler.generate_standalone_code(dsl, filename=f"{dsl.id}_workflow.py")
    return Response(
        content=code, media_type="text/x-python",
        headers={"Content-Disposition": f'attachment; filename="{dsl.id}_workflow.py"'},
    )


@router.get("/{dsl_id}/export-zip")
async def export_zip(dsl_id: str) -> Response:
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    _require_valid(dsl)

    zip_bytes = dsl_compiler.build_zip(dsl)
    return Response(
        content=zip_bytes, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{dsl.id}_workflow_bundle.zip"'},
    )


@router.post("/{dsl_id}/compile-to-workforce", response_model=WorkforceTeam)
async def compile_to_workforce(dsl_id: str) -> WorkforceTeam:
    """Linearizes the DSL into a WorkforceTeam and persists it through the
    normal workforce_generator lifecycle (PENDING_APPROVAL, requires
    architecture review like any other generated team) -- see
    dsl_compiler.to_workforce_team's module-level honesty note on what's
    lost (branching) versus kept (order, human-review gating) in that
    direction."""
    dsl = dsl_store.get(dsl_id)
    if not dsl:
        raise HTTPException(status_code=404, detail="Workflow DSL not found")
    _require_valid(dsl)

    team = dsl_compiler.to_workforce_team(dsl)
    return workforce_generator.register_team(team)
