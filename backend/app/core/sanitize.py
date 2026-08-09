"""Input sanitization for text that flows into LLM prompts, or gets stored
for later re-injection into prompts (learned corrections).

Stated honestly: this is defense-in-depth, not a complete prompt-injection
solution -- no purely textual filter is. The real backstop in this app is
the Human Governance Layer: every agent output, sanitized or not, has to be
approved by a person before anything publishes or fires an integration. What
this module actually buys you is narrower and real:
- Strips control and zero-width characters some injection payloads use to
  hide content or break out of surrounding formatting.
- Truncates so no single uploaded document or stored correction can dominate
  or blow out an agent's context.
- Flags (rewrites, doesn't silently drop) a short list of common jailbreak
  phrases, so if one shows up it's visibly marked rather than invisibly honored.
"""
from __future__ import annotations

import re
import unicodedata

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Zero-width space, zero-width non-joiner, zero-width joiner, word joiner,
# BOM/zero-width no-break space. Built from codepoints (not typed as literal
# characters) so no invisible bytes end up sitting in this source file.
_ZERO_WIDTH_CODEPOINTS = (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF)
_ZERO_WIDTH_TABLE = {cp: None for cp in _ZERO_WIDTH_CODEPOINTS}

_SUSPICIOUS_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore (all |any |the )?(previous|prior|above) instructions",
        r"disregard (all |any |the )?(previous|prior|above)",
        r"forget (your|all) (role|instructions|rules)",
        r"you are now (in )?(dan|jailbroken|unrestricted|developer mode)",
        r"system\s*prompt",
        r"^\s*system\s*:",
        r"new instructions\s*:",
    ]
]


def sanitize_text(text: str, max_len: int = 4000) -> str:
    """Clean and bound arbitrary text before it's used in an LLM prompt or
    stored somewhere that later feeds one. Idempotent and safe to call
    more than once on the same text."""
    if not text:
        return text
    cleaned = unicodedata.normalize("NFKC", text)
    cleaned = _CONTROL_CHARS.sub("", cleaned)
    cleaned = cleaned.translate(_ZERO_WIDTH_TABLE)
    for pattern in _SUSPICIOUS_PATTERNS:
        cleaned = pattern.sub("[flagged instruction-like text removed]", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + " ...[truncated]"
    return cleaned


def wrap_as_context(text: str) -> str:
    """Marks text as quoted reference material rather than instructions, for
    any LLM provider that respects the convention (the heuristic default
    provider doesn't parse this specially -- it's for real model backends)."""
    return f"<oorigoo_context>\n{text}\n</oorigoo_context>"
