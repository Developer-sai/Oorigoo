"""Infrastructure-as-Code generation for a workforce team's minimal
execution environment (document storage, a scoped security group, an IAM
role) -- structured generation via a typed resource list + AST, not raw
LLM text, so every resource is checkable before it's ever emitted.

── CS techniques applied ───────────────────────────────────────────────────
1. IaC AST: resources -> attributes as a TreeNode tree (app.services.
   text_diff.TreeNode), a structured intermediate representation instead
   of a Terraform HCL string assembled by string concatenation.
2. Symbolic security rule checker: interval-tree port-range overlap
   detection per security group, plus BFS reachability over security-group
   references to catch *transitive* 0.0.0.0/0 exposure that a per-rule
   regex check would miss entirely.
3. Topological dependency resolver (Kahn's algorithm, reused from
   graph_algorithms) orders resource creation from `depends_on` edges and
   rejects a cyclic dependency graph instead of emitting one.
4. Tree-edit-distance diff (Zhang-Shasha, reused from text_diff) for a
   Terraform-`plan`-style add/change/destroy preview between two AST
   versions, plus a Merkle hash of the generated AST for idempotency --
   regenerating from an unchanged team/org shape produces the same hash,
   so a caller can skip re-emitting (and, with a real LLM generator, skip
   a wasted model call).
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from app.core.schemas import WorkforceTeam
from app.services import graph_algorithms
from app.services.constrained_decoding import sanitize_resource_name, validate_resource_name
from app.services.interval_tree import IntervalTree
from app.services.text_diff import TreeNode, tree_edit_distance


@dataclass
class IaCResource:
    id: str
    kind: str  # e.g. "aws_s3_bucket", "aws_security_group", "aws_iam_role"
    name: str
    attributes: dict = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate_iac(team: WorkforceTeam) -> list[IaCResource]:
    """A minimal, plausible execution environment for this team: storage
    for the documents it ingests, a security group scoped to whatever
    external integrations it's configured with, and a least-privilege IAM
    role -- not a general-purpose IaC authoring tool, but enough structure
    to demonstrate (and unit-test) the checks below on real-shaped data."""
    resources: list[IaCResource] = []

    bucket_id = f"bucket_{team.id}"
    # Team names are free-form user input (spaces, mixed case, punctuation)
    # and cloud resource names are not -- constrained decoding fixes this up
    # by construction (ResourceNameDFA is the grammar this must satisfy)
    # instead of emitting a name that would fail validation downstream.
    bucket_name = sanitize_resource_name(f"{team.name}-storage")
    resources.append(IaCResource(
        id=bucket_id, kind="aws_s3_bucket", name=bucket_name,
        attributes={"versioning": True},
    ))

    ingress_rules = []
    for integration in team.integrations:
        if integration.enabled and integration.kind.value in ("slack_webhook", "generic_webhook"):
            ingress_rules.append({"from_port": 443, "to_port": 443, "cidr": "0.0.0.0/0", "protocol": "tcp"})

    sg_id = f"sg_{team.id}"
    resources.append(IaCResource(
        id=sg_id, kind="aws_security_group", name=f"{team.name}-sg",
        attributes={"ingress": ingress_rules}, depends_on=[bucket_id],
    ))

    role_id = f"role_{team.id}"
    resources.append(IaCResource(
        id=role_id, kind="aws_iam_role", name=f"{team.name}-role",
        attributes={"policy": "least-privilege", "resources": [bucket_id]}, depends_on=[sg_id],
    ))

    return resources


_last_generation_hash: dict[str, str] = {}


def generate_iac_idempotent(team: WorkforceTeam) -> tuple[list[IaCResource], bool]:
    """Returns (resources, was_unchanged). was_unchanged is True when the
    generated AST's Merkle hash matches the last generation for this team
    -- the caller can skip re-emitting / re-applying."""
    resources = generate_iac(team)
    digest = ast_hash(to_ast(resources))
    was_unchanged = _last_generation_hash.get(team.id) == digest
    _last_generation_hash[team.id] = digest
    return resources, was_unchanged


# ---------------------------------------------------------------------------
# AST + Merkle hash
# ---------------------------------------------------------------------------

def to_ast(resources: list[IaCResource]) -> TreeNode:
    root = TreeNode(label="root")
    for resource in sorted(resources, key=lambda r: r.id):
        resource_node = TreeNode(label=f"{resource.kind}:{resource.name}")
        for key, value in sorted(resource.attributes.items()):
            resource_node.children.append(TreeNode(label=f"{key}={value}"))
        root.children.append(resource_node)
    return root


def ast_hash(root: TreeNode) -> str:
    def serialize(node: TreeNode) -> str:
        return node.label + "".join(serialize(c) for c in node.children)

    return hashlib.sha256(serialize(root).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Symbolic security rule checker
# ---------------------------------------------------------------------------

def check_security(resources: list[IaCResource]) -> list[str]:
    findings: list[str] = []

    for resource in resources:
        if resource.kind != "aws_s3_bucket":
            continue
        ok, bad_index = validate_resource_name(resource.name)
        if not ok:
            findings.append(f"{resource.name}: invalid resource name at index {bad_index} (see ResourceNameDFA)")

    security_groups = [r for r in resources if r.kind == "aws_security_group"]

    for sg in security_groups:
        rules = sg.attributes.get("ingress", [])

        for rule in rules:
            if rule.get("cidr") == "0.0.0.0/0":
                findings.append(
                    f"{sg.name}: open ingress to 0.0.0.0/0 on port {rule['from_port']}-{rule['to_port']}"
                )

        # Port-range overlap detection via interval tree: O(log n + k) per
        # insert instead of comparing every new rule against every existing
        # one by hand.
        tree = IntervalTree()
        for i, rule in enumerate(rules):
            overlapping = tree.query_overlap(rule["from_port"], rule["to_port"])
            if overlapping:
                findings.append(
                    f"{sg.name}: ingress {rule['from_port']}-{rule['to_port']} overlaps rule(s) {overlapping}"
                )
            tree.insert(rule["from_port"], rule["to_port"], i)

    # Transitive exposure: a security group that allows traffic from
    # another security group (via a rule's "source_sg" reference) that is
    # itself open to 0.0.0.0/0 is exposed too, even with no direct public
    # rule of its own -- a per-rule regex check can't see this, but BFS
    # reachability over the sg-references-sg graph does.
    openly_exposed = {sg.id for sg in security_groups if any(r.get("cidr") == "0.0.0.0/0" for r in sg.attributes.get("ingress", []))}
    adj = {
        sg.id: [r["source_sg"] for r in sg.attributes.get("ingress", []) if "source_sg" in r]
        for sg in security_groups
    }
    by_id = {sg.id: sg for sg in security_groups}
    for sg_id in adj:
        if sg_id in openly_exposed:
            continue
        reachable = graph_algorithms.bfs_reachable(adj, sg_id)
        exposed_via = openly_exposed & set(reachable)
        if exposed_via:
            findings.append(f"{by_id[sg_id].name}: transitively exposed via {sorted(exposed_via)}")

    return findings


# ---------------------------------------------------------------------------
# Topological dependency resolver
# ---------------------------------------------------------------------------

def resolve_creation_order(resources: list[IaCResource]) -> list[str] | None:
    """Valid resource creation order (prerequisites first), or None if the
    dependency graph has a cycle -- rejected before any IaC is emitted."""
    ids = [r.id for r in resources]
    edges = [(dep, r.id) for r in resources for dep in r.depends_on]
    adj = graph_algorithms.build_adjacency(ids, edges)
    return graph_algorithms.topological_sort(adj)


# ---------------------------------------------------------------------------
# Terraform-`plan`-style diff preview
# ---------------------------------------------------------------------------

def plan_preview(old_resources: list[IaCResource], new_resources: list[IaCResource]) -> dict:
    old_by_id = {r.id: r for r in old_resources}
    new_by_id = {r.id: r for r in new_resources}

    added = sorted(rid for rid in new_by_id if rid not in old_by_id)
    removed = sorted(rid for rid in old_by_id if rid not in new_by_id)
    changed = sorted(
        rid for rid in new_by_id
        if rid in old_by_id and old_by_id[rid].attributes != new_by_id[rid].attributes
    )

    return {
        "add": added,
        "change": changed,
        "destroy": removed,
        "tree_edit_distance": tree_edit_distance(to_ast(old_resources), to_ast(new_resources)),
    }
