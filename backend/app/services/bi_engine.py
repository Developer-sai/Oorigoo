"""Business Intelligence Engine.

Parses ingested company documents (job descriptions, SOPs, policies,
reports) and extracts a structured BusinessRoleSchema: responsibilities,
tasks, KPIs, business rules, required skills, data dependencies and risks.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from app.core.schemas import BusinessRoleSchema, TaskItem

_SECTION_ALIASES = {
    "responsibilities": ["responsibilit", "duties", "what you'll do", "you will"],
    "tasks": ["tasks", "activities", "key actions"],
    "kpis": ["kpi", "key performance", "metrics", "success measure"],
    "business_rules": ["polic", "rule", "sop", "procedure", "must", "shall"],
    "required_skills": ["skill", "qualification", "requirement", "experience"],
    "data_dependencies": ["data source", "system", "integration", "input"],
    "risks": ["risk", "compliance", "regulat", "audit"],
}

_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)")


# --------------------------------------------------------------------------
# Text extraction
# --------------------------------------------------------------------------

def extract_text(filename: str, raw_bytes: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(raw_bytes)
    if suffix == ".docx":
        return _extract_docx(raw_bytes)
    return raw_bytes.decode("utf-8", errors="ignore")


def _extract_pdf(raw_bytes: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _extract_docx(raw_bytes: bytes) -> str:
    import docx

    document = docx.Document(io.BytesIO(raw_bytes))
    return "\n".join(p.text for p in document.paragraphs)


# --------------------------------------------------------------------------
# Structural analysis
# --------------------------------------------------------------------------

def _classify_line(line: str) -> str | None:
    lowered = line.lower()
    for field, aliases in _SECTION_ALIASES.items():
        if any(alias in lowered for alias in aliases):
            return field
    return None


def _extract_bullets(lines: list[str], start: int) -> tuple[list[str], int]:
    bullets = []
    i = start
    while i < len(lines):
        match = _BULLET_RE.match(lines[i])
        if match:
            bullets.append(match.group(1).strip())
            i += 1
        elif not lines[i].strip():
            i += 1
        elif _classify_line(lines[i]):
            break
        elif bullets:
            break
        else:
            i += 1
    return bullets, i


def _guess_role_title(text: str, filename: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().strip("#").strip()
        if 3 < len(stripped) < 80 and not _classify_line(stripped) and not _BULLET_RE.match(line):
            return stripped
    return Path(filename).stem.replace("_", " ").title()


def _guess_industry(text: str) -> str:
    lowered = text.lower()
    industries = {
        "Insurance": ["insurance", "claim", "policyholder", "underwrit"],
        "Banking": ["bank", "loan", "credit", "transaction"],
        "Healthcare": ["patient", "clinical", "healthcare", "hipaa"],
        "Manufacturing": ["manufactur", "production line", "defect"],
        "Retail": ["retail", "inventory", "storefront", "sku"],
    }
    for industry, keywords in industries.items():
        if any(k in lowered for k in keywords):
            return industry
    return "General"


def analyze_document(filename: str, text: str) -> BusinessRoleSchema:
    lines = text.splitlines()
    sections: dict[str, list[str]] = {field: [] for field in _SECTION_ALIASES}

    i = 0
    while i < len(lines):
        field = _classify_line(lines[i])
        if field:
            bullets, next_i = _extract_bullets(lines, i + 1)
            if not bullets and i + 1 < len(lines) and lines[i + 1].strip():
                bullets = [lines[i + 1].strip()]
                next_i = i + 2
            sections[field].extend(bullets)
            i = max(next_i, i + 1)
        else:
            i += 1

    tasks = [
        TaskItem(name=t, description=t, est_hours_per_week=2.0)
        for t in (sections["tasks"] or sections["responsibilities"][:6])
    ]

    return BusinessRoleSchema(
        source_document=filename,
        role_title=_guess_role_title(text, filename),
        industry=_guess_industry(text),
        responsibilities=sections["responsibilities"] or sections["tasks"],
        tasks=tasks,
        kpis=sections["kpis"],
        business_rules=sections["business_rules"],
        required_skills=sections["required_skills"],
        data_dependencies=sections["data_dependencies"],
        risks=sections["risks"],
        raw_text_excerpt=text[:1200],
    )


def _dedup(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def merge_roles(roles: list[BusinessRoleSchema]) -> BusinessRoleSchema:
    """Combine a job description with any number of supporting company docs
    (policies, SOPs, handbooks) into a single role definition. The first
    document is treated as the primary JD -- it supplies the role title and
    industry -- everything else contributes additional context (most useful
    for policy/business-rule text)."""
    if len(roles) == 1:
        return roles[0]

    primary = roles[0]
    return BusinessRoleSchema(
        source_document=", ".join(r.source_document for r in roles),
        role_title=primary.role_title,
        industry=primary.industry,
        responsibilities=_dedup([r for role in roles for r in role.responsibilities]),
        tasks=[t for role in roles for t in role.tasks],
        kpis=_dedup([k for role in roles for k in role.kpis]),
        business_rules=_dedup([b for role in roles for b in role.business_rules]),
        required_skills=_dedup([s for role in roles for s in role.required_skills]),
        data_dependencies=_dedup([d for role in roles for d in role.data_dependencies]),
        risks=_dedup([r for role in roles for r in role.risks]),
        raw_text_excerpt="\n\n".join(r.raw_text_excerpt for r in roles)[:1200],
    )
