"""Ecosystem Integrations: the "Execution" step after human approval.

Oorigoo stays the control plane (generation + governance); this module is
where an approved run's output actually leaves the platform -- posted to
Slack, delivered to any webhook-based tool (CRM, Jira, ticketing -- most
expose a webhook or generic REST endpoint), or emailed out.

Safe by default: nothing here requires a paid SDK or vendor account. An
integration that isn't configured (no real webhook/SMTP target) records a
"simulated" result instead of raising, so approvals never break in a demo
or offline environment. requests/smtplib are the only dependencies, both
already in use / stdlib.

── CS techniques applied ───────────────────────────────────────────────────
1. Outbox pattern: the intended side effect is durably recorded with
   status=PENDING *before* the network call is attempted, then updated to
   SENT/FAILED/SIMULATED afterward. A crash between those two steps used
   to mean the delivery attempt (and its result) just vanished; now the
   PENDING row survives a restart and retry_pending() can retry it.
2. Idempotency cache (app.services.resilience.IdempotencyCache): guards
   against double-sending the same (run_id, integration_id) delivery if
   execute_for_run() is ever invoked twice for the same run.
"""
from __future__ import annotations

import requests

from app.core import config
from app.core import db as _db
from app.core.schemas import (
    IntegrationConfig,
    IntegrationExecutionStatus,
    IntegrationKind,
    IntegrationResult,
    WorkflowRun,
    WorkforceTeam,
)
from app.services.resilience import IdempotencyCache

_DOC_TABLE = "integration_results"
_results: dict[str, list[IntegrationResult]] = {}
_delivered = IdempotencyCache(max_size=4096)

_TIMEOUT_SECONDS = 6
_PLACEHOLDER_HOSTS = ("example.com", "example.org", "your-webhook", "localhost:0")


def _load() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            result = IntegrationResult.model_validate(raw)
            _results.setdefault(result.run_id, []).append(result)
        except Exception:
            continue


_load()


def results_for_run(run_id: str) -> list[IntegrationResult]:
    return _results.get(run_id, [])


def pending_results() -> list[IntegrationResult]:
    """Outbox rows left PENDING by a process that crashed between recording
    intent and completing delivery -- candidates for retry_pending()."""
    return [r for results in _results.values() for r in results if r.status == IntegrationExecutionStatus.PENDING]


def _record(run_id: str, result: IntegrationResult) -> IntegrationResult:
    _results.setdefault(run_id, []).append(result)
    _db.doc_upsert(_DOC_TABLE, result.id, result.model_dump(), parent_id=run_id, created_at=result.timestamp)
    return result


def _update(result: IntegrationResult, status: IntegrationExecutionStatus, detail: str) -> IntegrationResult:
    result.status = status
    result.detail = detail
    _db.doc_upsert(_DOC_TABLE, result.id, result.model_dump(), parent_id=result.run_id, created_at=result.timestamp)
    return result


def _looks_like_placeholder(target: str) -> bool:
    return any(host in target.lower() for host in _PLACEHOLDER_HOSTS)


def _send_webhook(integration: IntegrationConfig, text: str, run: WorkflowRun) -> tuple[IntegrationExecutionStatus, str]:
    if not integration.target or _looks_like_placeholder(integration.target):
        return IntegrationExecutionStatus.SIMULATED, "No real webhook URL configured -- simulated delivery."
    try:
        payload = (
            {"text": text} if integration.kind == IntegrationKind.SLACK_WEBHOOK
            else {"run_id": run.id, "team_name": run.team_name, "report": text}
        )
        resp = requests.post(integration.target, json=payload, timeout=_TIMEOUT_SECONDS)
        if resp.ok:
            return IntegrationExecutionStatus.SENT, f"HTTP {resp.status_code}"
        return IntegrationExecutionStatus.FAILED, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except requests.RequestException as exc:
        return IntegrationExecutionStatus.FAILED, str(exc)[:200]


def _send_email(integration: IntegrationConfig, text: str, run: WorkflowRun) -> tuple[IntegrationExecutionStatus, str]:
    if not config.SMTP_HOST:
        return IntegrationExecutionStatus.SIMULATED, "SMTP not configured -- simulated send."
    try:
        import smtplib
        from email.mime.text import MIMEText

        msg = MIMEText(text)
        msg["Subject"] = f"Oorigoo report: {run.team_name}"
        msg["From"] = config.SMTP_FROM or config.SMTP_USER
        msg["To"] = integration.target

        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=_TIMEOUT_SECONDS) as server:
            if config.SMTP_USER:
                server.starttls()
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.sendmail(msg["From"], [integration.target], msg.as_string())
        return IntegrationExecutionStatus.SENT, f"Emailed to {integration.target}"
    except Exception as exc:  # noqa: BLE001 - surface any SMTP failure as a recorded result, not a crash
        return IntegrationExecutionStatus.FAILED, str(exc)[:200]


def _deliver(integration: IntegrationConfig, run: WorkflowRun) -> tuple[IntegrationExecutionStatus, str]:
    if integration.kind == IntegrationKind.EMAIL:
        return _send_email(integration, run.final_report, run)
    return _send_webhook(integration, run.final_report, run)


def execute_for_run(run: WorkflowRun, team: WorkforceTeam) -> list[IntegrationResult]:
    results = []
    for integration in team.integrations:
        if not integration.enabled:
            continue

        idempotency_key = f"{run.id}:{integration.id}"
        cached = _delivered.get(idempotency_key)
        if cached is not None:
            results.append(cached)  # already delivered for this run -- don't send twice
            continue

        # Outbox pattern: record the intent to deliver *before* attempting
        # the network call, so a crash mid-send leaves a PENDING row that
        # retry_pending() can pick back up, instead of the attempt (and its
        # outcome) simply vanishing.
        result = _record(
            run.id,
            IntegrationResult(
                run_id=run.id, integration_id=integration.id, integration_name=integration.name,
                kind=integration.kind, status=IntegrationExecutionStatus.PENDING, detail="queued for delivery",
            ),
        )

        status, detail = _deliver(integration, run)
        result = _update(result, status, detail)
        _delivered.put(idempotency_key, result)
        results.append(result)
    return results


def retry_pending(get_run, get_team) -> list[IntegrationResult]:
    """Retries every outbox row left PENDING by a previous process that
    crashed between recording delivery intent and completing it. `get_run`
    ((run_id) -> WorkflowRun | None) and `get_team` ((team_id) -> WorkforceTeam
    | None) are injected rather than imported directly, since
    workflow_engine/workforce_generator already import this module --
    importing back would be circular.
    """
    retried: list[IntegrationResult] = []
    for result in pending_results():
        run = get_run(result.run_id)
        team = get_team(run.team_id) if run is not None else None
        integration = next((i for i in team.integrations if i.id == result.integration_id), None) if team else None

        if run is None or integration is None:
            retried.append(_update(
                result, IntegrationExecutionStatus.FAILED, "source run/integration no longer exists -- cannot retry"
            ))
            continue

        status, detail = _deliver(integration, run)
        retried.append(_update(result, status, detail))
    return retried
