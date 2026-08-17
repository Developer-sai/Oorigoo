"""Pre-decision workforce consultation -- a multi-turn chat about the
proposed archetype roster and risk posture, held *before*
workforce_generator.generate_workforce() is ever called.

This is the piece Oorigoo's existing human-in-the-loop design genuinely
lacked: today, a human only ever reviews a workforce *after* it has
already been generated (WorkforceTeam.architecture_status =
PENDING_APPROVAL, approved or edited post-hoc) or *during* a live run
(the Human Review interrupt). Neither lets someone negotiate the roster
before the first proposal is even produced. Adapted from the "Agent 5.5
consultation gate" idea in the SolsArch reference architecture -- but not
a literal port: SolsArch needs an asyncio.Event pause because its
pipeline runs as a long-lived background task that can be mid-flight
when a human needs to weigh in. generate_workforce() is a fast,
synchronous call with nothing running in the background to pause, so the
"gate" here is simply: don't call generate_workforce() until the human
is done talking to session.resolve().

── Design ───────────────────────────────────────────────────────────────
- Directive parsing is a small, deterministic, keyword-based parser (not
  free-form NLU) so exactly what changed is inspectable and testable
  without an LLM in the loop -- "add compliance" always does the same
  thing regardless of which model is configured.
- The free-text reply (explaining tradeoffs, answering a question) goes
  through app.services.llm_provider's existing provider chain, so it
  inherits circuit-breaker/backoff/model-routing/cost-ledger for free --
  no new resilience code needed here.
- Every reply is grounded in this role's own actual data (responsibilities,
  risk_score, the currently-projected roster) via workforce_generator.
  preview_archetypes(), not an ungrounded chat.
─────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import re

from app.core import db as _db
from app.core.schemas import (
    AgentArchetype,
    BusinessRoleSchema,
    ConsultationMessage,
    ConsultationPreferences,
    ConsultationRole,
    ConsultationSession,
)
from app.core.sanitize import sanitize_text
from app.core.utils import now_iso as _now
from app.services import llm_provider, workforce_generator

_MANDATORY_ARCHETYPES = {AgentArchetype.SPECIALIST, AgentArchetype.HUMAN_REVIEW}

# User-facing aliases -> the archetype they refer to. Deliberately broader
# than the enum's own values ("ops", "docs", "root cause" with a space)
# since that's how a human actually types these in chat.
_ARCHETYPE_ALIASES: dict[str, AgentArchetype] = {
    "analyst": AgentArchetype.ANALYST, "analytics": AgentArchetype.ANALYST,
    "research": AgentArchetype.RESEARCH,
    "quality": AgentArchetype.QUALITY, "qa": AgentArchetype.QUALITY,
    "operations": AgentArchetype.OPERATIONS, "ops": AgentArchetype.OPERATIONS,
    "compliance": AgentArchetype.COMPLIANCE,
    "reporting": AgentArchetype.REPORTING, "report": AgentArchetype.REPORTING,
    "root cause": AgentArchetype.ROOT_CAUSE, "root-cause": AgentArchetype.ROOT_CAUSE,
    "documentation": AgentArchetype.DOCUMENTATION, "docs": AgentArchetype.DOCUMENTATION,
    "security": AgentArchetype.SECURITY,
    "specialist": AgentArchetype.SPECIALIST,
    "human review": AgentArchetype.HUMAN_REVIEW, "human-review": AgentArchetype.HUMAN_REVIEW,
}
# Longest alias first, so "root cause" matches before a hypothetical
# shorter substring would.
_ALIAS_PATTERN = "|".join(sorted((re.escape(a) for a in _ARCHETYPE_ALIASES), key=len, reverse=True))
_ADD_RE = re.compile(rf"\b(?:add|include|force[- ]?include)\b[^.,;\n]{{0,24}}?\b({_ALIAS_PATTERN})\b", re.IGNORECASE)
_REMOVE_RE = re.compile(rf"\b(?:remove|exclude|skip|drop)\b[^.,;\n]{{0,24}}?\b({_ALIAS_PATTERN})\b", re.IGNORECASE)
_RISK_GATE_ON_RE = re.compile(
    r"\b(?:risk[- ]?gate|require approval|human checkpoint|gate compliance|gate security|risk[- ]?gated)\b",
    re.IGNORECASE,
)
_RISK_GATE_OFF_RE = re.compile(r"\b(?:no risk gate|disable risk gate|remove risk gate|ungate)\b", re.IGNORECASE)


def _parse_directives(text: str) -> tuple[list[AgentArchetype], list[AgentArchetype], bool | None, list[str]]:
    """Deterministic directive extraction. Returns (include, exclude,
    risk_gated_override, human_readable_descriptions) -- never raises,
    never calls an LLM; a message with no directives just returns empty
    lists and None."""
    includes = [_ARCHETYPE_ALIASES[m.group(1).lower()] for m in _ADD_RE.finditer(text)]
    excludes = [_ARCHETYPE_ALIASES[m.group(1).lower()] for m in _REMOVE_RE.finditer(text)]

    risk_override: bool | None = None
    if _RISK_GATE_OFF_RE.search(text):
        risk_override = False
    elif _RISK_GATE_ON_RE.search(text):
        risk_override = True

    descriptions: list[str] = []
    for a in includes:
        descriptions.append(f"included {a.value}")
    for a in excludes:
        if a in _MANDATORY_ARCHETYPES:
            descriptions.append(f"kept {a.value} (mandatory -- cannot be excluded)")
        else:
            descriptions.append(f"excluded {a.value}")
    if risk_override is True:
        descriptions.append("enabled risk-gated human approval for Compliance/Security")
    elif risk_override is False:
        descriptions.append("disabled risk-gated human approval")

    return includes, excludes, risk_override, descriptions


def _apply_directives(
    prefs: ConsultationPreferences, includes: list[AgentArchetype], excludes: list[AgentArchetype],
    risk_override: bool | None,
) -> None:
    for a in includes:
        if a in prefs.forced_exclude:
            prefs.forced_exclude.remove(a)
        if a not in prefs.forced_include:
            prefs.forced_include.append(a)
    for a in excludes:
        if a in _MANDATORY_ARCHETYPES:
            continue  # never actually excludable -- see _parse_directives' description text
        if a in prefs.forced_include:
            prefs.forced_include.remove(a)
        if a not in prefs.forced_exclude:
            prefs.forced_exclude.append(a)
    if risk_override is not None:
        prefs.risk_gated_approval = risk_override


def _grounded_reply(session: ConsultationSession, user_message: str, directive_descriptions: list[str]) -> str:
    roster = workforce_generator.preview_archetypes(
        session.role, forced_include=session.preferences.forced_include, forced_exclude=session.preferences.forced_exclude,
    )
    risk = workforce_generator.risk_score(session.role)
    history = "\n".join(f"{m.role.value}: {m.content}" for m in session.messages[-6:])

    prompt = (
        f"You are consulting with a human about the AI agent roster proposed for a "
        f"{session.role.role_title} role in the {session.role.industry} industry, before it is generated. "
        f"Current projected roster: {', '.join(a.value for a in roster)}. "
        f"Computed risk score: {risk:.2f} (0-1, higher means more regulatory/compliance risk). "
        f"Risk-gated human approval is currently {'ON' if session.preferences.risk_gated_approval else 'OFF'}. "
        f"Respond in 1-3 short sentences, grounded in this specific role's data -- explain tradeoffs or "
        f"answer the question, don't just restate the roster."
    )
    if directive_descriptions:
        prompt += f" You just applied: {'; '.join(directive_descriptions)}."
    prompt += f"\n\nHuman: {user_message}"

    context = f"Conversation so far:\n{history}" if history else ""
    reply = llm_provider.get_provider_chain().complete(prompt, context)
    return sanitize_text(reply, max_len=1500)


def start_session(role: BusinessRoleSchema) -> ConsultationSession:
    session = ConsultationSession(role=role)
    roster = workforce_generator.preview_archetypes(role)
    opening = (
        f"Based on the {role.role_title} role, I'd propose: {', '.join(a.value for a in roster)}. "
        "Tell me if you'd like to add/exclude an archetype (e.g. \"add compliance\", \"exclude documentation\") "
        "or turn on risk-gated human approval, or just ask why something is or isn't included."
    )
    session.messages.append(ConsultationMessage(role=ConsultationRole.AGENT, content=opening))
    _persist(session)
    return session


def send_message(session_id: str, user_message: str) -> ConsultationSession | None:
    session = get_session(session_id)
    if session is None or session.resolved:
        return None

    clean_message = sanitize_text(user_message, max_len=2000)
    session.messages.append(ConsultationMessage(role=ConsultationRole.USER, content=clean_message))

    includes, excludes, risk_override, descriptions = _parse_directives(clean_message)
    _apply_directives(session.preferences, includes, excludes, risk_override)

    reply_text = _grounded_reply(session, clean_message, descriptions)
    session.messages.append(
        ConsultationMessage(role=ConsultationRole.AGENT, content=reply_text, applied_directives=descriptions)
    )
    session.updated_at = _now()
    _persist(session)
    return session


def resolve_session(session_id: str) -> ConsultationSession | None:
    session = get_session(session_id)
    if session is None:
        return None
    session.resolved = True
    session.updated_at = _now()
    _persist(session)
    return session


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------

_DOC_TABLE = "consultation_sessions"
_sessions: dict[str, ConsultationSession] = {}


def _load() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            session = ConsultationSession.model_validate(raw)
            _sessions[session.id] = session
        except Exception:
            continue


def _persist(session: ConsultationSession) -> None:
    _sessions[session.id] = session
    _db.doc_upsert(_DOC_TABLE, session.id, session.model_dump(), created_at=session.created_at)


_load()


def get_session(session_id: str) -> ConsultationSession | None:
    return _sessions.get(session_id)
