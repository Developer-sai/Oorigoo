from app.core.schemas import BusinessRoleSchema, IntegrationConfig, IntegrationKind, WorkforceTeam
from app.services import iac_generator as iac


def _team(name="IaC Test Team", with_webhook=False):
    role = BusinessRoleSchema(role_title="Ops", industry="Technology")
    integrations = []
    if with_webhook:
        integrations.append(IntegrationConfig(kind=IntegrationKind.GENERIC_WEBHOOK, name="wh", target="https://real-target.example.io/hook"))
    return WorkforceTeam(name=name, source_role=role, integrations=integrations)


def test_generate_iac_produces_bucket_sg_and_role():
    resources = iac.generate_iac(_team())
    kinds = {r.kind for r in resources}
    assert kinds == {"aws_s3_bucket", "aws_security_group", "aws_iam_role"}


def test_generate_iac_sanitizes_resource_names():
    team = _team(name="My Team!! With Spaces")
    resources = iac.generate_iac(team)
    bucket = next(r for r in resources if r.kind == "aws_s3_bucket")
    ok, bad_index = iac.validate_resource_name(bucket.name)
    assert ok, f"generated name '{bucket.name}' invalid at index {bad_index}"


def test_webhook_integration_opens_port_443():
    resources = iac.generate_iac(_team(with_webhook=True))
    sg = next(r for r in resources if r.kind == "aws_security_group")
    assert any(rule["from_port"] == 443 for rule in sg.attributes["ingress"])


def test_no_integrations_means_no_ingress_rules():
    resources = iac.generate_iac(_team(with_webhook=False))
    sg = next(r for r in resources if r.kind == "aws_security_group")
    assert sg.attributes["ingress"] == []


def test_resolve_creation_order_respects_dependencies():
    resources = iac.generate_iac(_team())
    order = iac.resolve_creation_order(resources)
    ids_by_kind = {r.kind: r.id for r in resources}
    assert order.index(ids_by_kind["aws_s3_bucket"]) < order.index(ids_by_kind["aws_security_group"])
    assert order.index(ids_by_kind["aws_security_group"]) < order.index(ids_by_kind["aws_iam_role"])


def test_resolve_creation_order_none_for_cyclic_dependency():
    a = iac.IaCResource(id="a", kind="x", name="a", depends_on=["b"])
    b = iac.IaCResource(id="b", kind="x", name="b", depends_on=["a"])
    assert iac.resolve_creation_order([a, b]) is None


def test_check_security_flags_open_ingress():
    sg = iac.IaCResource(
        id="sg1", kind="aws_security_group", name="open-sg",
        attributes={"ingress": [{"from_port": 22, "to_port": 22, "cidr": "0.0.0.0/0", "protocol": "tcp"}]},
    )
    findings = iac.check_security([sg])
    assert any("0.0.0.0/0" in f for f in findings)


def test_check_security_flags_overlapping_port_ranges():
    sg = iac.IaCResource(
        id="sg1", kind="aws_security_group", name="overlap-sg",
        attributes={"ingress": [
            {"from_port": 20, "to_port": 100, "cidr": "10.0.0.0/8", "protocol": "tcp"},
            {"from_port": 50, "to_port": 150, "cidr": "10.0.0.0/8", "protocol": "tcp"},
        ]},
    )
    findings = iac.check_security([sg])
    assert any("overlaps" in f for f in findings)


def test_check_security_flags_transitive_exposure():
    open_sg = iac.IaCResource(
        id="sg_open", kind="aws_security_group", name="open-sg",
        attributes={"ingress": [{"from_port": 22, "to_port": 22, "cidr": "0.0.0.0/0", "protocol": "tcp"}]},
    )
    inner_sg = iac.IaCResource(
        id="sg_inner", kind="aws_security_group", name="inner-sg",
        attributes={"ingress": [{"from_port": 22, "to_port": 22, "cidr": "", "protocol": "tcp", "source_sg": "sg_open"}]},
    )
    findings = iac.check_security([open_sg, inner_sg])
    assert any("transitively exposed" in f for f in findings)


def test_generate_iac_idempotent_flags_unchanged_generation():
    team = _team(name="Idempotent Team")
    _, first_unchanged = iac.generate_iac_idempotent(team)
    _, second_unchanged = iac.generate_iac_idempotent(team)
    assert first_unchanged is False
    assert second_unchanged is True


def test_plan_preview_detects_added_changed_removed():
    old = [iac.IaCResource(id="a", kind="x", name="a", attributes={"v": 1})]
    new = [
        iac.IaCResource(id="a", kind="x", name="a", attributes={"v": 2}),
        iac.IaCResource(id="b", kind="x", name="b", attributes={}),
    ]
    preview = iac.plan_preview(old, new)
    assert preview["add"] == ["b"]
    assert preview["change"] == ["a"]
    assert preview["destroy"] == []
