"""Parser & validator for the agentskills.io open standard
(https://agentskills.io/specification): a SKILL.md file is YAML
frontmatter followed by a Markdown body.

Uses PyYAML's safe_load -- never `yaml.load` -- rather than a hand-rolled
parser: SKILL.md content is untrusted (potentially uploaded by any
operator), and YAML has enough real edge cases (the "Norway problem" where
unquoted `no`/`yes`/`on`/`off` become booleans, multi-line scalars,
anchors/aliases) that a bespoke parser would be a correctness and
security liability for content this app doesn't control. safe_load
specifically refuses to construct arbitrary Python objects, which is the
relevant security property for parsing untrusted YAML.

Validation rules below are transcribed verbatim from the spec's frontmatter
table (fetched 2026-08, https://agentskills.io/specification.md):
  name          Yes  Max 64 chars. Lowercase letters/numbers/hyphens only.
                     Must not start/end with a hyphen, no consecutive hyphens.
  description   Yes  Max 1024 chars, non-empty.
  license       No   Free-form string.
  compatibility No   Max 500 chars if provided.
  metadata      No   Map of string keys to string values.
  allowed-tools No   Space-separated string (experimental in the spec).
"""
from __future__ import annotations

import re

import yaml

from app.core.schemas import SkillFrontmatter, SkillValidationResult

# Matches the whole `name` constraint in one pattern: only lowercase
# alnum "words" joined by single hyphens -- which simultaneously enforces
# "no leading/trailing hyphen" and "no consecutive hyphens" (a hyphen must
# always be followed by another alnum-word, never end-of-string or another
# hyphen).
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_FRONTMATTER_RE = re.compile(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n?(.*)$", re.DOTALL)

_KNOWN_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}


def split_frontmatter(content: str) -> tuple[dict, str]:
    """Splits raw SKILL.md text into (frontmatter_dict, body). Raises
    ValueError (missing/malformed frontmatter block) or yaml.YAMLError
    (invalid YAML) -- callers should catch both."""
    match = _FRONTMATTER_RE.match(content)
    if not match:
        raise ValueError("SKILL.md must open with a '---' YAML frontmatter block terminated by '---'")

    raw_yaml, body = match.group(1), match.group(2)
    data = yaml.safe_load(raw_yaml)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        # ValueError, not TypeError: this validates the *content* of a
        # user-supplied SKILL.md file (malformed YAML shape), not a Python
        # API type contract -- and parse_skill_md()'s caller specifically
        # catches (ValueError, yaml.YAMLError), so TypeError would escape
        # uncaught and break that validation flow.
        raise ValueError("frontmatter must be a YAML mapping (key: value pairs), not a list or scalar")  # noqa: TRY004
    return data, body.strip()


def validate_frontmatter(data: dict, expected_dir_name: str | None = None) -> SkillValidationResult:
    errors: list[str] = []

    name = data.get("name")
    if not name or not isinstance(name, str):
        errors.append("'name' is required and must be a string")
    else:
        if not (1 <= len(name) <= 64):
            errors.append("'name' must be 1-64 characters")
        if not _NAME_RE.match(name):
            errors.append(
                "'name' may only contain lowercase letters, numbers, and hyphens; "
                "must not start/end with a hyphen; must not contain consecutive hyphens"
            )
        if expected_dir_name is not None and name != expected_dir_name:
            errors.append(f"'name' ({name!r}) must match the parent directory name ({expected_dir_name!r})")

    description = data.get("description")
    if not description or not isinstance(description, str):
        errors.append("'description' is required and must be a string")
    elif not (1 <= len(description) <= 1024):
        errors.append("'description' must be 1-1024 characters")

    compatibility = data.get("compatibility")
    if compatibility is not None and (not isinstance(compatibility, str) or not (1 <= len(compatibility) <= 500)):
        errors.append("'compatibility' must be a string of 1-500 characters if provided")

    metadata = data.get("metadata")
    if metadata is not None and (
        not isinstance(metadata, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in metadata.items())
    ):
        errors.append("'metadata' must be a map of string keys to string values")

    allowed_tools = data.get("allowed-tools")
    if allowed_tools is not None and not isinstance(allowed_tools, str):
        errors.append("'allowed-tools' must be a space-separated string")

    license_field = data.get("license")
    if license_field is not None and not isinstance(license_field, str):
        errors.append("'license' must be a string")

    return SkillValidationResult(is_valid=len(errors) == 0, errors=errors)


def parse_skill_md(
    content: str, expected_dir_name: str | None = None
) -> tuple[SkillFrontmatter | None, str, SkillValidationResult]:
    """Parses and validates a full SKILL.md file. Returns (frontmatter,
    body, validation_result) -- frontmatter is None when validation fails,
    even if the YAML itself parsed, so callers only ever get a
    SkillFrontmatter that's genuinely spec-compliant."""
    try:
        data, body = split_frontmatter(content)
    except (ValueError, yaml.YAMLError) as exc:
        return None, "", SkillValidationResult(is_valid=False, errors=[str(exc)])

    result = validate_frontmatter(data, expected_dir_name)
    if not result.is_valid:
        return None, body, result

    frontmatter = SkillFrontmatter.model_validate({
        "name": data["name"],
        "description": data["description"],
        "license": data.get("license"),
        "compatibility": data.get("compatibility"),
        "metadata": data.get("metadata") or {},
        "allowed-tools": data.get("allowed-tools") or "",
    })
    return frontmatter, body, result


def serialize_skill_md(frontmatter: SkillFrontmatter, body: str) -> str:
    """The inverse of parse_skill_md() -- rebuilds a valid SKILL.md file
    from a frontmatter model + body, used by skill export."""
    data: dict = {"name": frontmatter.name, "description": frontmatter.description}
    if frontmatter.license:
        data["license"] = frontmatter.license
    if frontmatter.compatibility:
        data["compatibility"] = frontmatter.compatibility
    if frontmatter.metadata:
        data["metadata"] = frontmatter.metadata
    if frontmatter.allowed_tools:
        data["allowed-tools"] = frontmatter.allowed_tools

    yaml_block = yaml.safe_dump(data, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{yaml_block}\n---\n\n{body.strip()}\n"
