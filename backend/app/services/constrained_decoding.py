"""Constrained decoding: validates generated text against a declared
grammar by walking an explicit finite automaton character-by-character --
the same mechanism libraries like Outlines/Guidance use to mask invalid
next-tokens during live token-by-token generation. Oorigoo's providers
return whole completions rather than exposing per-token logits, so this is
applied as a post-hoc accept/reject gate with a precise "first invalid
character" diagnostic, instead of live masking -- strictly more general
than a hand-written BNF checker, since any regular grammar can be
expressed as a transition table.

Concrete use: validating IaC resource names (app.services.iac_generator)
against AWS-style naming rules before they're ever emitted, so a malformed
name (e.g. inherited verbatim from a team name with spaces/uppercase) is
caught and fixed at generation time instead of failing later at `apply`.
"""
from __future__ import annotations

import re


class ResourceNameDFA:
    """Explicit finite automaton for cloud-resource-style names: lowercase
    letters/digits/hyphens only, 3-63 characters, must start and end with
    a letter or digit (no leading/trailing hyphen). Three states plus an
    implicit dead state is enough to express the whole grammar.
    """

    START, ALNUM, HYPHEN, REJECT = "start", "alnum", "hyphen", "reject"

    @staticmethod
    def _is_alnum(ch: str) -> bool:
        return ch.isdigit() or (ch.isalpha() and ch.islower())

    def _step(self, state: str, ch: str) -> str:
        is_alnum = self._is_alnum(ch)
        is_hyphen = ch == "-"
        if state == self.START:
            return self.ALNUM if is_alnum else self.REJECT
        if state in (self.ALNUM, self.HYPHEN):
            if is_alnum:
                return self.ALNUM
            if is_hyphen:
                return self.HYPHEN
            return self.REJECT
        return self.REJECT

    def validate(self, name: str) -> tuple[bool, int | None]:
        """Returns (accepted, first_invalid_index). first_invalid_index is
        None when accepted, or the index of the first character (or 0 for
        a length violation) where the name diverges from the grammar."""
        if not (3 <= len(name) <= 63):
            return False, 0
        state = self.START
        for i, ch in enumerate(name):
            state = self._step(state, ch)
            if state == self.REJECT:
                return False, i
        return state == self.ALNUM, None if state == self.ALNUM else len(name) - 1


_resource_name_dfa = ResourceNameDFA()


def validate_resource_name(name: str) -> tuple[bool, int | None]:
    return _resource_name_dfa.validate(name)


_INVALID_CHARS_RE = re.compile(r"[^a-z0-9-]")
_REPEAT_HYPHEN_RE = re.compile(r"-{2,}")


def sanitize_resource_name(raw: str) -> str:
    """Best-effort fix-up so generated names satisfy ResourceNameDFA by
    construction: lowercase, invalid characters collapsed to a single
    hyphen, leading/trailing hyphens trimmed, length clamped to [3, 63]."""
    slug = _INVALID_CHARS_RE.sub("-", raw.lower())
    slug = _REPEAT_HYPHEN_RE.sub("-", slug).strip("-")
    slug = slug[:63]
    if len(slug) < 3:
        slug = (slug + "-res")[:63]
    return slug
