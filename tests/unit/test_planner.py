import pytest

from peqh.catalog.registry import Catalog
from peqh.config import Settings
from peqh.domain.audit import AuditDefinition
from peqh.domain.capability import Capability
from peqh.errors import CapabilityMissing, UnsupportedCapability
from peqh.services.planner import Planner


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return Catalog.load(Settings().audits_dir)


def _caps(*keys: str) -> list[Capability]:
    return [Capability(key=k, available=True, source="probe") for k in keys]


def test_plan_free_audit_ok(catalog):
    definition = catalog.get("env-snapshot")
    plan = Planner().plan(definition, {}, _caps("subprocess.exec", "puku-cli.available"))
    assert plan.estimated_cost_usd == "0"
    assert not plan.requires_approval
    assert plan.steps[0]["key"] == "preflight"


def test_blocked_audit_refused(catalog):
    definition = catalog.get("windows-runtime-monitor")
    with pytest.raises(UnsupportedCapability):
        Planner().plan(definition, {}, _caps("metrics.windows"))


def test_confirm_spend_gate(catalog):
    from peqh.errors import ValidationFailed

    definition = catalog.get("model-task-benchmark")
    caps = _caps("subprocess.exec", "puku-cli.available", "model.invoke")
    with pytest.raises(ValidationFailed):
        Planner().plan(definition, {"models": ["m"]}, caps)
    with pytest.raises(ValidationFailed):
        Planner().plan(definition, {"models": ["m"], "confirm_spend": False}, caps)
    plan = Planner().plan(definition, {"models": ["m"], "confirm_spend": True}, caps)
    assert plan.audit_key == "model-task-benchmark"


def test_missing_capability_refused():
    definition = AuditDefinition.from_dict(
        {
            "audit_key": "needs-cap",
            "version": "1.0.0",
            "title": "Needs capability",
            "required_capabilities": ["nope.cap"],
            "status": "available",
        }
    )
    with pytest.raises(CapabilityMissing) as excinfo:
        Planner().plan(definition, {}, _caps("subprocess.exec"))
    assert excinfo.value.details["missing"] == ["nope.cap"]
