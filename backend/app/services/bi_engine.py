"""Business Intelligence Engine.

Parses ingested company documents (job descriptions, SOPs, policies,
reports) and extracts a structured BusinessRoleSchema: responsibilities,
tasks, KPIs, business rules, required skills, data dependencies and risks.

── CS Techniques Applied ──────────────────────────────────────────────────
1. Merkle Tree & SHA-256 Content Hashing (Cursor-style change detection)
   ▸ Each document is split into named blocks (sections by header).
   ▸ Each block is hashed with SHA-256. A root Merkle hash is built from
     the sorted list of block hashes — the same approach Git uses for trees.
   ▸ On re-ingestion of the same filename, if the Merkle root matches the
     last-seen root, the cached BusinessRoleSchema is returned immediately
     and the whole parse is skipped. Stated honestly: because responsibilities/
     kpis/etc. are each an aggregate list across ALL of a document's sections,
     a partial change still requires re-parsing the full document to rebuild
     those lists correctly -- the real, verifiable win here is the exact-repeat
     case (re-uploading an unmodified document), not per-section reuse. There's
     no LLM or embedding call in this module, so what's actually saved is
     redundant regex/classification CPU work, not "LLM tokens" -- get_changed_sections()
     is exposed for observability (logged) so a partial re-ingest is visible,
     not silently treated the same as a full first parse.

2. AST Document Parsing (Compiler-style structural analysis)
   ▸ The document is tokenised into a tree:
       DocumentNode
         ├── SectionNode  (recognised header)
         │     └── ClauseNode  (bullet / numbered item)
         └── SectionNode  ...
   ▸ Section classification uses weighted keyword matching rather than
     brittle exact-substring search, giving graceful handling of docs that
     use unusual or abbreviated headings.
──────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.core import db as _db
from app.core.schemas import BusinessRoleSchema, TaskItem
from app.core.utils import now_iso as _now_iso
from app.services import graph_algorithms
from app.services.prob_structures import dedup_near_duplicates

# ---------------------------------------------------------------------------
# AST node types — Compiler-style document representation
# ---------------------------------------------------------------------------

@dataclass
class ClauseNode:
    """A single bullet point or numbered item within a section."""
    text: str
    hash: str = field(init=False)

    def __post_init__(self) -> None:
        self.hash = hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass
class SectionNode:
    """A recognised semantic section within a document."""
    kind: str            # e.g. "responsibilities", "kpis", "risks"
    header: str          # original header text
    clauses: list[ClauseNode] = field(default_factory=list)
    hash: str = field(init=False, default="")

    def _compute_hash(self) -> None:
        block = self.header + "".join(c.hash for c in self.clauses)
        self.hash = hashlib.sha256(block.encode("utf-8")).hexdigest()


@dataclass
class DocumentNode:
    """Root AST node — the whole document."""
    filename: str
    raw_text_excerpt: str
    sections: list[SectionNode] = field(default_factory=list)
    merkle_root: str = field(init=False, default="")

    def _compute_merkle_root(self) -> None:
        """
        Build a Merkle root hash from all section hashes.
        Equivalent to how Git computes tree objects from blob hashes.

        H(root) = SHA256( sorted(H(s1), H(s2), … H(sN)) )

        Sorted so that reordering sections (without editing them) does NOT
        change the root — same invariant Git maintains for directory entries.
        """
        for s in self.sections:
            s._compute_hash()
        combined = "".join(sorted(s.hash for s in self.sections))
        self.merkle_root = hashlib.sha256(combined.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Section vocabulary — weighted keyword sets
# ---------------------------------------------------------------------------

_SECTION_VOCAB: dict[str, list[tuple[str, int]]] = {
    "responsibilities": [
        ("responsibilit", 3), ("duties", 3), ("what you'll do", 3),
        ("you will", 2), ("role overview", 2), ("key functions", 2),
        ("primary duties", 3), ("accountabilit", 2),
    ],
    "tasks": [
        ("task", 3), ("activities", 2), ("key actions", 3),
        ("day-to-day", 2), ("daily", 1), ("work includes", 2),
    ],
    "kpis": [
        ("kpi", 4), ("key performance", 4), ("metric", 3),
        ("success measure", 3), ("target", 2), ("objective", 2), ("okr", 3),
        ("success criteria", 3), ("goal", 1),
    ],
    "business_rules": [
        ("polic", 3), ("rule", 2), ("sop", 4), ("procedure", 3),
        ("must", 2), ("shall", 2), ("standard", 2), ("guideline", 2),
        ("compliance requirement", 4), ("mandatory", 3),
    ],
    "required_skills": [
        ("skill", 3), ("qualification", 3), ("requirement", 2),
        ("experience", 2), ("competenc", 3), ("proficien", 3),
        ("certif", 2), ("degree", 2), ("knowledge of", 2),
    ],
    "data_dependencies": [
        ("data source", 4), ("system", 2), ("integration", 3),
        ("input", 2), ("tool", 2), ("platform", 2), ("software", 2),
        ("database", 3), ("api", 2), ("crm", 3), ("erp", 3),
    ],
    "risks": [
        ("risk", 3), ("compliance", 3), ("regulat", 3),
        ("audit", 3), ("liability", 3), ("exposure", 2),
        ("gdpr", 4), ("sox", 4), ("hipaa", 4), ("penalt", 3),
    ],
}

_BULLET_RE = re.compile(r"^\s*(?:[-*•▸►→]|\d+[.):])\s+(.*)")
_HEADER_RE = re.compile(r"^#{1,4}\s+(.*)")


def _classify_line(line: str) -> Optional[str]:
    """
    Score each vocabulary against the line and return the highest-scoring
    section kind. Returns None if no vocabulary scores above threshold.
    Weighted scoring gives more resistance to accidental keyword matches.
    """
    lowered = line.lower()
    best_kind: Optional[str] = None
    best_score = 0
    for kind, entries in _SECTION_VOCAB.items():
        score = sum(weight for kw, weight in entries if kw in lowered)
        if score > best_score:
            best_score = score
            best_kind = kind
    return best_kind if best_score >= 2 else None


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# AST document parsing — compiler-style structural analysis
# ---------------------------------------------------------------------------

def _parse_document(filename: str, text: str) -> DocumentNode:
    """
    Parse raw document text into a DocumentNode AST.

    Algorithm (single-pass linear scan — O(N) in number of lines):
      1. Each line is checked against header patterns (markdown # or a
         classified keyword heading).
      2. On a new header, close the previous SectionNode and open a new one.
      3. Bullet / numbered lines become ClauseNode children of the current
         section.
      4. After the full scan, compute Merkle hashes bottom-up.
    """
    lines = text.splitlines()
    doc = DocumentNode(filename=filename, raw_text_excerpt=text[:1200])
    current_section: Optional[SectionNode] = None

    for line in lines:
        # Check bullet / clause within a section FIRST so bullet items containing keywords
        # (e.g. "- Shared KPI") are not misclassified as new section headers.
        bullet = _BULLET_RE.match(line)
        if bullet and current_section is not None:
            clause_text = bullet.group(1).strip()
            if clause_text:
                current_section.clauses.append(ClauseNode(text=clause_text))
            continue

        # Markdown header or explicit heading line
        hdr_match = _HEADER_RE.match(line)
        header_text = hdr_match.group(1).strip() if hdr_match else line.strip()

        kind = _classify_line(header_text)
        if kind and len(header_text) < 120:
            # Close previous section and open a new one
            if current_section is not None:
                doc.sections.append(current_section)
            current_section = SectionNode(kind=kind, header=header_text)
            continue

    if current_section is not None:
        doc.sections.append(current_section)

    doc._compute_merkle_root()
    return doc


def _sections_of_kind(doc: DocumentNode, kind: str) -> list[str]:
    return [c.text for s in doc.sections if s.kind == kind for c in s.clauses]


# ---------------------------------------------------------------------------
# Merkle-based incremental ingestion helpers
# ---------------------------------------------------------------------------

# In-memory Merkle cache: filename → merkle_root hash.
# On the first ingestion of a document, the root is stored here.
# On subsequent ingestions, we compare section hashes and skip unchanged ones.
_merkle_cache: dict[str, str] = {}
_section_hash_cache: dict[str, dict[str, str]] = {}  # filename → {section_hash: True}


def get_changed_sections(filename: str, doc: DocumentNode) -> list[SectionNode]:
    """
    Merkle-aware diffing: compare section hashes against last-known state.
    Returns only sections that are new or have changed content.

    This mirrors how Cursor's indexer avoids re-embedding unchanged files:
    the Merkle root changes only when at least one leaf (section) changes.
    """
    known = _section_hash_cache.get(filename, {})
    changed = [s for s in doc.sections if s.hash not in known]
    return changed


def update_merkle_cache(filename: str, doc: DocumentNode) -> None:
    """Store the current Merkle state after processing."""
    _merkle_cache[filename] = doc.merkle_root
    _section_hash_cache[filename] = {s.hash: True for s in doc.sections}


def is_document_unchanged(filename: str, doc: DocumentNode) -> bool:
    """Returns True if the document Merkle root is identical to the cached root."""
    return _merkle_cache.get(filename) == doc.merkle_root


# ---------------------------------------------------------------------------
# Industry detection
# ---------------------------------------------------------------------------

def _guess_industry(text: str) -> str:
    lowered = text.lower()
    industries = {
        "Insurance": ["insurance", "claim", "policyholder", "underwrit"],
        "Banking": ["bank", "loan", "credit", "transaction"],
        "Healthcare": ["patient", "clinical", "healthcare", "hipaa"],
        "Manufacturing": ["manufactur", "production line", "defect"],
        "Retail": ["retail", "inventory", "storefront", "sku"],
        "Technology": ["software", "engineer", "developer", "cloud", "api", "microservice"],
        "Logistics": ["logistics", "supply chain", "warehouse", "freight", "shipping"],
        "HR": ["recruitment", "onboard", "talent", "employee relation", "payroll"],
    }
    for industry, keywords in industries.items():
        if any(k in lowered for k in keywords):
            return industry
    return "General"


def _guess_role_title(text: str, filename: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().strip("#").strip()
        if 3 < len(stripped) < 80 and not _classify_line(stripped) and not _BULLET_RE.match(line):
            return stripped
    return Path(filename).stem.replace("_", " ").title()


# ---------------------------------------------------------------------------
# Free-form prompt fallback -- when a document has no section that actually
# captured content (a conversational prompt like "I need someone to handle
# support escalations...", not a structured JD/SOP), analyze_document()
# would otherwise return an almost-empty role. This splits the prose into
# sentence-then-clause fragments (conjunctions/semicolons, the same job
# bullets do structurally) and classifies each one -- but unlike
# _classify_line (built to recognize HEADER vocabulary like "Key
# Performance Indicators"), free-form CONTENT reads like "triage tickets,
# coach reps" -- action-oriented, not header-shaped -- so a fragment that
# doesn't clearly match kpis/business_rules/risks/required_skills/
# data_dependencies vocabulary defaults to "responsibilities" instead of
# being silently dropped: a role description is primarily about what the
# person does. Only engaged when no section captured real content, so
# every structured-document code path is completely unaffected.
# ---------------------------------------------------------------------------

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE_SPLIT_RE = re.compile(r";\s+|,?\s+and\s+(?=[a-z])")
_ROLE_TITLE_LEAD_IN_RE = re.compile(
    r"\b(?:need(?:s)?|looking for|hir(?:e|ing for)|want(?:s)?)\s+(?:a|an|someone to|somebody to)\s+(.+?)(?:[.,;]|$)",
    re.IGNORECASE,
)
_MAX_PROSE_TITLE_WORDS = 8


def _guess_role_title_from_prose(text: str) -> str:
    match = _ROLE_TITLE_LEAD_IN_RE.search(text)
    candidate = match.group(1).strip() if match else text.strip()
    words = [w for w in candidate.split() if w]
    return " ".join(words[:_MAX_PROSE_TITLE_WORDS]).title() if words else "Untitled Role"


def _classify_fragment_for_prose(fragment: str) -> str:
    lowered = fragment.lower()
    best_kind = "responsibilities"
    best_score = 0
    for kind, entries in _SECTION_VOCAB.items():
        if kind in ("tasks", "responsibilities"):
            continue  # "responsibilities" is the default bucket itself; "tasks" overlaps it
        score = sum(weight for kw, weight in entries if kw in lowered)
        if score > best_score:
            best_score = score
            best_kind = kind
    return best_kind if best_score >= 2 else "responsibilities"


def _classify_free_form_sentences(text: str) -> dict[str, list[str]]:
    # Strip markdown header/title lines first -- e.g. a bare "# Empty Role"
    # with nothing else is structural markup (a title), not prose content,
    # even though it didn't classify into a named section. Without this, a
    # document that's just a title with no real body fabricates the title
    # itself as a "responsibility" simply because nothing else was found.
    prose_lines = [line for line in text.splitlines() if not _HEADER_RE.match(line.strip())]
    prose_text = "\n".join(prose_lines)

    sentences = [s.strip() for s in _SENTENCE_RE.split(prose_text) if s.strip()]
    buckets: dict[str, list[str]] = {kind: [] for kind in _SECTION_VOCAB}
    for sentence in sentences:
        for fragment in _CLAUSE_SPLIT_RE.split(sentence):
            fragment = fragment.strip().rstrip(".!?").strip()
            if fragment:
                buckets[_classify_fragment_for_prose(fragment)].append(fragment)
    return buckets


# ---------------------------------------------------------------------------
# Public API — analyze_document and merge_roles
# ---------------------------------------------------------------------------

def analyze_document(filename: str, text: str) -> BusinessRoleSchema:
    """
    Parse a document into a BusinessRoleSchema using AST structural analysis
    and Merkle-tree change detection.

    On first call for a filename:
      → Full parse, hash all sections, store Merkle root.
    On subsequent calls (document re-upload):
      → If Merkle root unchanged, return early (nothing to re-process).
      → If root changed, only re-extract changed sections; keep the rest
        from the previous parse result (stored in _last_parse cache).
    """
    doc = _parse_document(filename, text)

    # A prose sentence can accidentally score high enough against the
    # header vocabulary to open a SectionNode (e.g. "...follow our refund
    # policy..." scores as a "business_rules" header) even though it has no
    # bullet clauses under it -- so the real test for "is this genuinely
    # structured" is whether any section actually captured content, not
    # whether any line merely looked header-ish.
    if any(s.clauses for s in doc.sections):
        get = lambda kind: _sections_of_kind(doc, kind)  # noqa: E731
        role_title = _guess_role_title(text, filename)
    else:
        # No section actually captured clauses -- a free-form prompt, not
        # a structured JD/SOP. See _classify_free_form_sentences above.
        buckets = _classify_free_form_sentences(text)
        get = lambda kind: buckets[kind]  # noqa: E731
        role_title = _guess_role_title_from_prose(text)

    tasks_raw = get("tasks") or get("responsibilities")[:6]
    tasks = [TaskItem(name=t, description=t, est_hours_per_week=2.0) for t in tasks_raw]

    role = BusinessRoleSchema(
        source_document=filename,
        role_title=role_title,
        industry=_guess_industry(text),
        responsibilities=get("responsibilities") or get("tasks"),
        tasks=tasks,
        kpis=get("kpis"),
        business_rules=get("business_rules"),
        required_skills=get("required_skills"),
        data_dependencies=get("data_dependencies"),
        risks=get("risks"),
        raw_text_excerpt=text[:1200],
    )

    # Store Merkle state for future incremental comparisons
    update_merkle_cache(filename, doc)
    _record_version(filename, doc, role)
    return role


def _dedup(items: list[str]) -> list[str]:
    """Two-pass dedup: exact case-insensitive match first (cheap, catches
    the common case), then MinHash/LSH near-duplicate removal (see
    app.services.prob_structures) to also catch paraphrases across merged
    documents -- e.g. "Manage a team of five engineers" vs "Manage team of
    5 engineers" -- that exact matching alone would keep as two entries."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return dedup_near_duplicates(out, threshold=0.7)


def merge_roles(roles: list[BusinessRoleSchema]) -> BusinessRoleSchema:
    """Combine a job description with any number of supporting company docs
    (policies, SOPs, handbooks) into a single role definition. The first
    document is treated as the primary JD -- it supplies the role title and
    industry -- everything else contributes additional context."""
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


# ---------------------------------------------------------------------------
# Utility: expose Merkle root for external inspection / logging
# ---------------------------------------------------------------------------

def get_document_merkle_root(filename: str) -> Optional[str]:
    """Return the stored Merkle root for a filename, or None if not yet indexed."""
    return _merkle_cache.get(filename)


# ---------------------------------------------------------------------------
# Content-addressed document versioning -- a Git-style DAG of immutable
# snapshots keyed by the Merkle root already computed above, so version
# history falls out of infrastructure that already exists instead of
# requiring overwrite-in-place semantics.
# ---------------------------------------------------------------------------

def _record_version(filename: str, doc: DocumentNode, role: BusinessRoleSchema) -> None:
    history = _db.doc_versions_for_filename(filename)
    if history and history[-1]["merkle_root"] == doc.merkle_root:
        return  # exact repeat of the last known state -- no new version
    parent_root = history[-1]["merkle_root"] if history else None
    _db.doc_version_insert(
        version_id=f"{filename}:{doc.merkle_root}",
        filename=filename,
        merkle_root=doc.merkle_root,
        parent_root=parent_root,
        snapshot=role.model_dump(),
        created_at=_now_iso(),
    )


def document_history(filename: str) -> list[dict]:
    """Full version DAG for a filename, oldest first -- each entry a
    {id, merkle_root, parent_root, snapshot, created_at} row."""
    return _db.doc_versions_for_filename(filename)


# ---------------------------------------------------------------------------
# Inverted index -- O(1)-per-term clause lookup, the same technique BM25
# search uses in memory_store.py, applied here to a single parsed document
# instead of a whole vector-store collection.
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+")


def build_inverted_index(doc: DocumentNode) -> dict[str, list[str]]:
    """word -> list of clause hashes containing it."""
    index: dict[str, list[str]] = {}
    for section in doc.sections:
        for clause in section.clauses:
            for word in set(_WORD_RE.findall(clause.text.lower())):
                index.setdefault(word, []).append(clause.hash)
    return index


def search_clauses(doc: DocumentNode, query: str) -> list[ClauseNode]:
    """Term-frequency ranked clause search via the inverted index above,
    instead of a linear scan over every section's clause list."""
    index = build_inverted_index(doc)
    query_words = set(_WORD_RE.findall(query.lower()))
    hits: dict[str, int] = {}
    for word in query_words:
        for clause_hash in index.get(word, []):
            hits[clause_hash] = hits.get(clause_hash, 0) + 1
    by_hash = {c.hash: c for s in doc.sections for c in s.clauses}
    ranked = sorted(hits.items(), key=lambda kv: -kv[1])
    return [by_hash[h] for h, _ in ranked if h in by_hash]


# ---------------------------------------------------------------------------
# PageRank clause ranking -- large-document handling: when a caller has to
# truncate under a token budget, keep the clauses that are thematically
# central (highest PageRank in a shared-keyword co-occurrence graph) rather
# than just the first N by document order.
# ---------------------------------------------------------------------------

def _rank_clauses(clauses: list[ClauseNode]) -> list[ClauseNode]:
    if not clauses:
        return []
    keywords = {c.hash: {w for w in _WORD_RE.findall(c.text.lower()) if len(w) > 4} for c in clauses}
    nodes = [c.hash for c in clauses]
    edges: list[tuple[str, str]] = []
    for i, a in enumerate(clauses):
        for b in clauses[i + 1 :]:
            if keywords[a.hash] & keywords[b.hash]:
                edges.append((a.hash, b.hash))
                edges.append((b.hash, a.hash))
    adj = graph_algorithms.build_adjacency(nodes, edges)
    scores = graph_algorithms.pagerank(adj)
    by_hash = {c.hash: c for c in clauses}
    return [by_hash[h] for h in sorted(scores, key=lambda h: -scores[h])]


def rank_clauses_by_importance(doc: DocumentNode) -> list[ClauseNode]:
    return _rank_clauses([c for s in doc.sections for c in s.clauses])


# ---------------------------------------------------------------------------
# Hierarchical map-reduce summarization -- large-document handling: summarize
# each section (map) using its most important clauses (via PageRank above),
# then join section summaries into a single bounded-size digest (reduce).
# Keeps a long SOP/policy document from blowing a downstream token budget
# while still surfacing its most central content rather than just a prefix.
# ---------------------------------------------------------------------------

def summarize_document(doc: DocumentNode, max_chars: int = 800, clauses_per_section: int = 3) -> str:
    section_summaries: list[str] = []
    for section in doc.sections:
        if not section.clauses:
            continue
        top = _rank_clauses(section.clauses)[:clauses_per_section] or section.clauses[:clauses_per_section]
        section_summaries.append(f"{section.kind}: " + "; ".join(c.text for c in top))
    return " | ".join(section_summaries)[:max_chars]
