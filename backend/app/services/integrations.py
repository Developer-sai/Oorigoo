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
"""
from __future__ import annotations

from datetime import datetime, timezone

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

_DOC_TABLE = "integration_results"
_results: dict[str, list[IntegrationResult]] = {}

_TIMEOUT_SECONDS = 6
_PLACEHOLDER_HOSTS = ("example.com", "example.org", "your-webhook", "localhost:0")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def _record(run_id: str, result: IntegrationResult) -> IntegrationResult:
    _results.setdefault(run_id, []).append(result)
    _db.doc_upsert(_DOC_TABLE, result.id, result.model_dump(), parent_id=run_id, created_at=result.timestamp)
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


def execute_for_run(run: WorkflowRun, team: WorkforceTeam) -> list[IntegrationResult]:
    results = []
    for integration in team.integrations:
        if not integration.enabled:
            continue
        if integration.kind == IntegrationKind.EMAIL:
            status, detail = _send_email(integration, run.final_report, run)
        else:
            status, detail = _send_webhook(integration, run.final_report, run)

        results.append(
            _record(
                run.id,
                IntegrationResult(
                    run_id=run.id,
                    integration_id=integration.id,
                    integration_name=integration.name,
                    kind=integration.kind,
                    status=status,
                    detail=detail,
                ),
            )
        )
    return results
