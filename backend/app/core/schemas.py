"""Pydantic schemas shared across the Oorigoo backend."""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.utils import new_id as _id
from app.core.utils import now_iso as _now


# --------------------------------------------------------------------------
# Organization / Teams / Employees / Users -- the client company's own
# internal structure, distinct from a WorkforceTeam (an AI agent team).
# --------------------------------------------------------------------------

class Organization(BaseModel):
    id: str = Field(default_factory=_id)
    name: str
    domain: str = ""
    created_at: str = Field(default_factory=_now)


class Team(BaseModel):
    """An internal department/team within the client's organization
    (Engineering, HR, Sales, ...) -- not to be confused with WorkforceTeam."""
    id: str = Field(default_factory=_id)
    org_id: str
    name: str
    department_code: str = ""
    created_at: str = Field(default_factory=_now)


class EmployeeStatus(str, Enum):
    ACTIVE = "active"
    NEW_HIRE = "new_hire"


class Employee(BaseModel):
    id: str = Field(default_factory=_id)
    org_id: str
    team_id: Optional[str] = None
    full_name: str
    email: str = ""
    role_title: str = ""
    status: EmployeeStatus = EmployeeStatus.ACTIVE
    workforce_team_id: Optional[str] = None
    created_at: str = Field(default_factory=_now)


class UserRole(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"


class User(BaseModel):
    """Public-facing user record -- never carries the password hash."""
    id: str = Field(default_factory=_id)
    org_id: str
    email: str
    full_name: str
    role: UserRole = UserRole.EMPLOYEE
    team_id: Optional[str] = None
    created_at: str = Field(default_factory=_now)


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    user: User


class CreateUserRequest(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    full_name: str
    role: UserRole = UserRole.EMPLOYEE
    team_id: Optional[str] = None

    @field_validator("password")
    @classmethod
    def _password_complexity(cls, value: str) -> str:
        if not any(c.isupper() for c in value):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.isdigit() for c in value):
            raise ValueError("Password must contain at least one digit")
        return value


# --------------------------------------------------------------------------
# Business Intelligence Engine output
# --------------------------------------------------------------------------

class TaskItem(BaseModel):
    name: str
    description: str = ""
    frequency: str = "recurring"  # daily / weekly / recurring / ad-hoc
    est_hours_per_week: float = 1.0


class BusinessRoleSchema(BaseModel):
    id: str = Field(default_factory=_id)
    source_document: str = "manual"
    role_title: str
    industry: str = "General"
    responsibilities: list[str] = Field(default_factory=list)
    tasks: list[TaskItem] = Field(default_factory=list)
    kpis: list[str] = Field(default_factory=list)
    business_rules: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    data_dependencies: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    raw_text_excerpt: str = ""
    created_at: str = Field(default_factory=_now)


# --------------------------------------------------------------------------
# AI Workforce Generator output
# --------------------------------------------------------------------------

class AgentArchetype(str, Enum):
    SPECIALIST = "specialist"
    ANALYST = "analyst"
    RESEARCH = "research"
    QUALITY = "quality"
    OPERATIONS = "operations"
    COMPLIANCE = "compliance"
    REPORTING = "reporting"
    ROOT_CAUSE = "root_cause"
    DOCUMENTATION = "documentation"
    SECURITY = "security"
    HUMAN_REVIEW = "human_review"


class AgentDefinition(BaseModel):
    id: str = Field(default_factory=_id)
    name: str
    archetype: AgentArchetype
    goal: str
    instructions: str
    order: int
    requires_human_approval: bool = False
    # Why this agent belongs in the pipeline at all -- what it does faster/
    # more consistently than a human doing this role manually. Shown to the
    # user during architecture review, before they approve the design.
    rationale: str = ""


# --------------------------------------------------------------------------
# Ecosystem integrations -- external tools an approved workflow's output can
# be delivered to. Oorigoo stays the control plane (generation + governance);
# these are the pluggable execution targets referenced in the product spec's
# "Execution" step (AI Agent -> Recommendation -> Human Review -> Execution).
# --------------------------------------------------------------------------

class IntegrationKind(str, Enum):
    SLACK_WEBHOOK = "slack_webhook"
    GENERIC_WEBHOOK = "generic_webhook"
    EMAIL = "email"


class IntegrationConfig(BaseModel):
    id: str = Field(default_factory=_id)
    kind: IntegrationKind
    name: str
    target: str  # webhook URL for slack/generic_webhook, recipient address for email
    enabled: bool = True
    created_at: str = Field(default_factory=_now)


class IntegrationExecutionStatus(str, Enum):
    PENDING = "pending"
    SENT = "sent"
    SIMULATED = "simulated"
    FAILED = "failed"


class IntegrationResult(BaseModel):
    id: str = Field(default_factory=_id)
    run_id: str
    integration_id: str
    integration_name: str
    kind: IntegrationKind
    status: IntegrationExecutionStatus
    detail: str = ""
    timestamp: str = Field(default_factory=_now)


class ArchitectureStatus(str, Enum):
    """Gate between "here's the proposed agent architecture" and "this can
    actually be run": a freshly generated workforce starts PENDING_APPROVAL
    -- the user reviews the agent roster, goals, and rationale -- and only
    an explicit approve_architecture() call (see workforce_generator.py)
    moves it to APPROVED, which workflows.py requires before start_run().
    """
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"


class ConsultationRole(str, Enum):
    """Who authored a given ConsultationMessage."""
    USER = "user"
    AGENT = "agent"


class ConsultationMessage(BaseModel):
    id: str = Field(default_factory=_id)
    role: ConsultationRole
    content: str
    # Archetype directives this message applied (e.g. "add compliance"),
    # empty for a plain question/answer turn -- shown in the UI so the
    # human can see exactly what changed, not just read prose about it.
    applied_directives: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


class ConsultationPreferences(BaseModel):
    """Collected, structured output of a pre-architecture consultation --
    fed into workforce_generator.generate_workforce() so the negotiation
    actually shapes the generated roster, not just cosmetic chat."""
    forced_include: list[AgentArchetype] = Field(default_factory=list)
    forced_exclude: list[AgentArchetype] = Field(default_factory=list)
    risk_gated_approval: bool = False


class ConsultationSession(BaseModel):
    """A pre-decision consultation: a multi-turn chat about the proposed
    workforce's archetype roster and risk posture, held *before*
    generate_workforce() is ever called -- distinct from the post-hoc
    architecture review (WorkforceTeam.architecture_status) which only
    lets a human approve or edit a roster that already exists."""
    id: str = Field(default_factory=_id)
    role: BusinessRoleSchema
    messages: list[ConsultationMessage] = Field(default_factory=list)
    preferences: ConsultationPreferences = Field(default_factory=ConsultationPreferences)
    resolved: bool = False
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)


class ReadinessPillarScore(BaseModel):
    label: str
    score: float
    max_score: float
    notes: list[str] = Field(default_factory=list)


class WorkforceReadinessScore(BaseModel):
    """Deterministic (no LLM call) 0-100 deployment-readiness score for an
    already-generated WorkforceTeam, computed purely from its own
    structured fields -- reproducible and inspectable, not a model's
    subjective opinion of itself."""
    team_id: str
    role_fit: ReadinessPillarScore
    security: ReadinessPillarScore
    operational: ReadinessPillarScore
    economics: ReadinessPillarScore
    total: float
    deployment_ready: bool
    computed_at: str = Field(default_factory=_now)


class WorkforceTeam(BaseModel):
    id: str = Field(default_factory=_id)
    name: str
    source_role: BusinessRoleSchema
    agents: list[AgentDefinition] = Field(default_factory=list)
    integrations: list[IntegrationConfig] = Field(default_factory=list)
    estimated_hours_saved_per_week: float = 0.0
    estimated_cost_saved_per_month_usd: float = 0.0
    # Background research brief on the role itself (typical day-to-day work,
    # common manual failure modes, where agents beat a human on speed/
    # consistency) -- generated once alongside the agent roster, shown next
    # to it during architecture review.
    role_research_summary: str = ""
    architecture_status: ArchitectureStatus = ArchitectureStatus.PENDING_APPROVAL
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None
    created_at: str = Field(default_factory=_now)


# --------------------------------------------------------------------------
# Workflow execution
# --------------------------------------------------------------------------

class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    MODIFIED = "modified"
    REJECTED = "rejected"
    COMPLETE = "complete"
    ERROR = "error"


class StepResult(BaseModel):
    agent_id: str
    agent_name: str
    archetype: AgentArchetype
    order: int
    status: StepStatus = StepStatus.PENDING
    output: str = ""
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class RunStatus(str, Enum):
    RUNNING = "running"
    PAUSED_FOR_APPROVAL = "paused_for_approval"
    COMPLETE = "complete"
    ERROR = "error"


class WorkflowRun(BaseModel):
    id: str = Field(default_factory=_id)
    team_id: str
    team_name: str
    status: RunStatus = RunStatus.RUNNING
    steps: list[StepResult] = Field(default_factory=list)
    current_step_index: int = 0
    final_report: str = ""
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)


# --------------------------------------------------------------------------
# Human Governance Layer
# --------------------------------------------------------------------------

class GovernanceDecision(str, Enum):
    APPROVE = "approve"
    MODIFY = "modify"
    REJECT = "reject"


class GovernanceStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    MODIFIED = "modified"
    REJECTED = "rejected"


class GovernanceRequest(BaseModel):
    id: str = Field(default_factory=_id)
    run_id: str
    step_agent_id: str
    step_agent_name: str
    recommendation: str
    producer_archetype: str = ""
    status: GovernanceStatus = GovernanceStatus.PENDING
    reviewer: Optional[str] = None
    decision_notes: str = ""
    modified_output: Optional[str] = None
    # Line-level Myers diff summary between `recommendation` and
    # `modified_output` (see app.services.governance.decide()) -- a
    # surgical record of exactly what the reviewer changed, instead of the
    # audit trail only ever showing two full-text blobs to compare by eye.
    diff_summary: str = ""
    created_at: str = Field(default_factory=_now)
    decided_at: Optional[str] = None


class AuditLogEntry(BaseModel):
    id: str = Field(default_factory=_id)
    run_id: str
    event: str
    detail: str = ""
    actor: str = "system"
    timestamp: str = Field(default_factory=_now)
    # Hash-chain (blockchain-style tamper evidence): entry_hash = SHA256(prev_hash +
    # this entry's payload). A gap or a modified historical entry breaks the
    # chain from that point forward -- see app.services.governance.verify_audit_chain().
    prev_hash: str = ""
    entry_hash: str = ""


class WSEvent(BaseModel):
    type: str
    run_id: str
    payload: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------
# Agent Skills (agentskills.io open standard) -- version-controlled skill
# folders (SKILL.md + optional scripts/references/assets) that agents load
# progressively: metadata always resident, full instructions only once a
# task activates the skill, resource files only when actually referenced.
# See app.services.skill_parser / skill_engine.
# --------------------------------------------------------------------------

class SkillFrontmatter(BaseModel):
    """The YAML frontmatter of a SKILL.md file, per the agentskills.io spec."""
    name: str
    description: str
    license: Optional[str] = None
    compatibility: Optional[str] = None
    metadata: dict[str, str] = Field(default_factory=dict)
    allowed_tools: str = Field(default="", alias="allowed-tools")

    model_config = {"populate_by_name": True}


class SkillValidationResult(BaseModel):
    is_valid: bool
    errors: list[str] = Field(default_factory=list)


class AgentSkillManifest(BaseModel):
    id: str = Field(default_factory=_id)
    frontmatter: SkillFrontmatter
    body: str  # the Markdown instructions after the frontmatter
    source: str = "uploaded"  # "uploaded" | "distilled"
    bound_archetypes: list[str] = Field(default_factory=list)  # empty = usable by every archetype
    resource_files: list[str] = Field(default_factory=list)  # relative paths under scripts/references/assets
    created_at: str = Field(default_factory=_now)


class SkillActivation(BaseModel):
    """One skill judged relevant to a specific agent step -- see
    app.services.skill_engine.activate_skills_for_task()."""
    skill_id: str
    skill_name: str
    matched_on: str
    score: float

