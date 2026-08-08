"""Pydantic schemas shared across the Oorigoo backend."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    password: str
    full_name: str
    role: UserRole = UserRole.EMPLOYEE
    team_id: Optional[str] = None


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


class WorkforceTeam(BaseModel):
    id: str = Field(default_factory=_id)
    name: str
    source_role: BusinessRoleSchema
    agents: list[AgentDefinition] = Field(default_factory=list)
    integrations: list[IntegrationConfig] = Field(default_factory=list)
    estimated_hours_saved_per_week: float = 0.0
    estimated_cost_saved_per_month_usd: float = 0.0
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
    created_at: str = Field(default_factory=_now)
    decided_at: Optional[str] = None


class AuditLogEntry(BaseModel):
    id: str = Field(default_factory=_id)
    run_id: str
    event: str
    detail: str = ""
    actor: str = "system"
    timestamp: str = Field(default_factory=_now)


class WSEvent(BaseModel):
    type: str
    run_id: str
    payload: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------
# AIDE (AI-Driven Enterprise) 30-Minute Startup Framework
# Inspired by Paul Cheek (MIT) methodology
# --------------------------------------------------------------------------

class AIDEGenerateRequest(BaseModel):
    idea_prompt: str
    industry: str = "Technology"
    target_market: str = "B2B SaaS"
    founder_notes: str = ""


class AIDEPersonaValidation(BaseModel):
    id: str = Field(default_factory=_id)
    persona_name: str
    role_title: str
    industry: str
    reaction: str
    key_objections: list[str] = Field(default_factory=list)
    desired_features: list[str] = Field(default_factory=list)
    willingness_to_pay_usd_monthly: float = 0.0
    sentiment_score: float = 0.85  # 0.0 to 1.0


class AIDEProForma(BaseModel):
    year1_revenue_usd: float
    year2_revenue_usd: float
    year3_revenue_usd: float
    year5_revenue_usd: float
    cac_usd: float
    ltv_usd: float
    gross_margin_percent: float
    payback_period_months: float
    headcount_year1: int
    headcount_year5: int


class AIDEBrandIdentity(BaseModel):
    company_name: str
    tagline: str
    brand_voice: str
    primary_color: str
    secondary_color: str
    accent_color: str
    logo_prompt: str


class AIDEPitchSlide(BaseModel):
    slide_number: int
    title: str
    key_takeaway: str
    bullet_points: list[str] = Field(default_factory=list)


class AIDEPitchDeck(BaseModel):
    title: str
    target_investor: str
    slides: list[AIDEPitchSlide] = Field(default_factory=list)


class AIDESalesCampaign(BaseModel):
    target_buyer_title: str
    ideal_customer_profile: str
    cold_email_subject: str
    cold_email_body: str
    followup_email_body: str
    estimated_lead_conversion_rate: float = 0.045


class AIDEProductSpec(BaseModel):
    mvp_name: str
    value_proposition: str
    core_features: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    vibecoding_prompt: str


class AIDEVenture(BaseModel):
    id: str = Field(default_factory=_id)
    title: str
    problem_statement: str
    reddit_pain_points: list[str] = Field(default_factory=list)
    central_brain_summary: str
    business_plan_summary: str
    tam_usd_billions: float = 1.5
    pricing_model: str = "$99/mo per seat"
    go_to_market_strategy: str = "Product-led growth + outbound cold email"
    brand: AIDEBrandIdentity
    pitch_deck: AIDEPitchDeck
    product_spec: AIDEProductSpec
    sales_campaign: AIDESalesCampaign
    pro_forma: AIDEProForma
    synthetic_validations: list[AIDEPersonaValidation] = Field(default_factory=list)
    workforce_team_id: Optional[str] = None
    created_at: str = Field(default_factory=_now)

