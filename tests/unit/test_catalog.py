import pytest

from peqh.catalog.registry import Catalog
from peqh.config import Settings
from peqh.domain.audit import parse_definitions
from peqh.errors import ValidationFailed


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return Catalog.load(Settings().audits_dir)


def test_tier0_audits_available(catalog):
    available = {d.audit_key for d in catalog.list_definitions(status="available")}
    expected = {
        "env-snapshot", "contract-drift-check", "policy-baseline", "safety-classifier-probe",
        "agent-inventory", "mcp-health", "plugin-manifest-validate", "skill-spec-conformance",
        "runtime-sample", "transcript-ingest",
    }
    assert expected.issubset(available)


def test_metered_audits_available_but_spend_gated(catalog):
    model_task = catalog.get("model-task-benchmark")
    assert model_task.status == "available"
    gates = {i["name"]: i for i in model_task.required_inputs}
    assert gates["confirm_spend"]["required"] is True
    assert catalog.get("retrieval-benchmark").status == "available"
    assert catalog.get("windows-runtime-monitor").status == "unverified"


def test_definition_hash_stable_across_loads():
    first = Catalog.load(Settings().audits_dir)
    second = Catalog.load(Settings().audits_dir)
    assert first.get("env-snapshot").definition_hash == second.get("env-snapshot").definition_hash
    assert len(first.get("env-snapshot").definition_hash) == 64


def test_presets(catalog):
    preset = catalog.preset("quick-baseline")
    assert preset["audits"] == ["env-snapshot", "contract-drift-check"]
    tier0 = catalog.preset("deterministic-tier0")
    assert "safety-classifier-probe" in tier0["audits"]


def test_missing_title_rejected():
    with pytest.raises(ValidationFailed):
        parse_definitions([{"audit_key": "x", "version": "1.0.0"}])


def test_invalid_status_rejected():
    with pytest.raises(ValidationFailed):
        parse_definitions([{"audit_key": "x", "version": "1.0.0", "title": "X", "status": "maybe"}])
