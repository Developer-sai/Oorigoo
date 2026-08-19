from app.services import skill_parser

VALID_MD = """---
name: pdf-processing
description: Extract PDF text, fill forms, merge files. Use when handling PDFs.
license: Apache-2.0
metadata:
  author: example-org
  version: "1.0"
---

# PDF Processing

Step-by-step instructions.
"""


def test_parse_valid_skill_md():
    frontmatter, body, result = skill_parser.parse_skill_md(VALID_MD)
    assert result.is_valid
    assert frontmatter.name == "pdf-processing"
    assert frontmatter.license == "Apache-2.0"
    assert frontmatter.metadata == {"author": "example-org", "version": "1.0"}
    assert "Step-by-step instructions." in body


def test_parse_minimal_skill_md():
    content = "---\nname: minimal-skill\ndescription: Does a minimal thing.\n---\nBody.\n"
    frontmatter, _body, result = skill_parser.parse_skill_md(content)
    assert result.is_valid
    assert frontmatter.name == "minimal-skill"


def test_missing_frontmatter_block_is_invalid():
    _fm, _body, result = skill_parser.parse_skill_md("Just a markdown file, no frontmatter.")
    assert not result.is_valid


def test_missing_required_fields_are_invalid():
    _fm, _body, result = skill_parser.parse_skill_md("---\nlicense: MIT\n---\nBody\n")
    assert not result.is_valid
    assert any("name" in e for e in result.errors)
    assert any("description" in e for e in result.errors)


def test_name_rejects_uppercase():
    _fm, _body, result = skill_parser.parse_skill_md("---\nname: PDF-Processing\ndescription: x\n---\n")
    assert not result.is_valid


def test_name_rejects_leading_hyphen():
    _fm, _body, result = skill_parser.parse_skill_md("---\nname: -pdf\ndescription: x\n---\n")
    assert not result.is_valid


def test_name_rejects_trailing_hyphen():
    _fm, _body, result = skill_parser.parse_skill_md("---\nname: pdf-\ndescription: x\n---\n")
    assert not result.is_valid


def test_name_rejects_consecutive_hyphens():
    _fm, _body, result = skill_parser.parse_skill_md("---\nname: pdf--processing\ndescription: x\n---\n")
    assert not result.is_valid


def test_name_rejects_too_long():
    _fm, _body, result = skill_parser.parse_skill_md(f"---\nname: {'a' * 65}\ndescription: x\n---\n")
    assert not result.is_valid


def test_name_must_match_expected_directory():
    content = "---\nname: pdf-processing\ndescription: x\n---\n"
    _fm, _body, result = skill_parser.parse_skill_md(content, expected_dir_name="other-name")
    assert not result.is_valid
    assert any("directory" in e for e in result.errors)


def test_description_rejects_too_long():
    content = f"---\nname: x\ndescription: {'a' * 1025}\n---\n"
    _fm, _body, result = skill_parser.parse_skill_md(content)
    assert not result.is_valid


def test_compatibility_within_limit_is_valid():
    content = "---\nname: x\ndescription: y\ncompatibility: Requires git, docker, jq, and network access.\n---\n"
    frontmatter, _body, result = skill_parser.parse_skill_md(content)
    assert result.is_valid
    assert frontmatter.compatibility.startswith("Requires")


def test_metadata_must_be_string_map():
    content = "---\nname: x\ndescription: y\nmetadata:\n  version: 1.0\n---\n"
    # YAML parses `1.0` as a float, not a string -- the spec requires string values.
    _fm, _body, result = skill_parser.parse_skill_md(content)
    assert not result.is_valid


def test_allowed_tools_round_trips():
    content = "---\nname: x\ndescription: y\nallowed-tools: 'Bash(git:*) Read'\n---\n"
    frontmatter, _body, result = skill_parser.parse_skill_md(content)
    assert result.is_valid
    assert frontmatter.allowed_tools == "Bash(git:*) Read"


def test_invalid_yaml_syntax_is_rejected_not_raised():
    _fm, _body, result = skill_parser.parse_skill_md("---\nname: [unterminated\n---\nbody")
    assert not result.is_valid
    assert result.errors


def test_serialize_and_reparse_round_trip():
    frontmatter, body, _ = skill_parser.parse_skill_md(VALID_MD)
    serialized = skill_parser.serialize_skill_md(frontmatter, body)
    frontmatter2, body2, result2 = skill_parser.parse_skill_md(serialized)
    assert result2.is_valid
    assert frontmatter2.name == frontmatter.name
    assert frontmatter2.metadata == frontmatter.metadata
    assert body2 == body.strip()
