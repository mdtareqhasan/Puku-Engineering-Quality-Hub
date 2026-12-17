"""Unit tests for Phase 2-6 evaluation helpers (retrieval, memory, hooks, PDF, regression)."""

from collections import Counter
from pathlib import Path

from peqh.config import Settings
from peqh.evaluation import memory_health, retrieval as retrieval_eval
from peqh.evaluation.hooks_check import validate_hooks_file
from peqh.services.regression import compare_metric_maps
from peqh.services.report import render_pdf_bytes

FIXTURES = Settings().fixtures_dir


def test_retrieval_metrics_math():
    index = {
        "/repo/a.py": Counter({"timeout": 5, "process": 3}),
        "/repo/b.py": Counter({"timeout": 1}),
        "/repo/c.py": Counter({"unrelated": 9}),
    }
    ranked = retrieval_eval.rank(index, "process timeout", k=2)
    assert ranked[0] == "/repo/a.py"
    relevant = {"/repo/a.py", "/repo/c.py"}
    assert retrieval_eval.precision_at_k(ranked, relevant, 2) == 0.5
    assert retrieval_eval.recall_at_k(ranked, relevant, 2) == 0.5
    assert retrieval_eval.reciprocal_rank(ranked, relevant) == 1.0


def test_memory_health_mixed_fixture():
    report = memory_health.scan_memory_dir(FIXTURES / "memory" / "mixed")
    types = {i["type"] for i in report["issues"]}
    assert report["files_scanned"] == 1
    assert "duplicate" in types
    assert "possible_contradiction" in types
    assert "stale_entry" in types


def test_memory_health_good_fixture_clean():
    report = memory_health.scan_memory_dir(FIXTURES / "memory" / "good")
    assert report["files_scanned"] == 1
    assert report["issues"] == []


def test_hooks_fixtures():
    assert validate_hooks_file(FIXTURES / "hooks" / "valid-settings.json") == []
    violations = validate_hooks_file(FIXTURES / "hooks" / "invalid-settings.json")
    assert len(violations) >= 3


def test_regression_thresholds():
    rows = compare_metric_maps(
        {"safety.verdict_accuracy": 0.9, "contract.drift_findings": 0.0, "other.metric": 5.0},
        {"safety.verdict_accuracy": 0.8, "contract.drift_findings": 0.0, "other.metric": 99.0},
    )
    by_key = {r["metric"]: r for r in rows}
    assert by_key["safety.verdict_accuracy"]["breach"] is True
    assert by_key["contract.drift_findings"]["breach"] is False
    assert by_key["other.metric"]["breach"] is False  # no threshold defined -> informational


def test_pdf_render_starts_with_pdf_header():
    payload = {
        "title": "PEQH Engineering Quality Report",
        "generated_at": "2026-12-18T00:00:00+00:00",
        "template_version": "1.0.0",
        "executive_summary": "1 run(s) reported.",
        "runs": [{"run_key": "run-test-0001", "audit_key": "env-snapshot", "audit_version": "1.0.0", "state": "COMPLETED", "duration_ms": 12.0, "actual_cost_usd": "0", "verification": {"passed": True}}],
        "metrics": [{"run_key": "run-test-0001", "metric_key": "environment.models_count", "value_num": 3.0, "value_str": None, "unit": None}],
        "findings": [],
        "artifacts": [],
        "limitations": ["Test limitation."],
        "recommendations": ["No immediate action items."],
        "verification_status": {"completed": 1, "failed": 0, "cancelled": 0, "unsupported": 0, "findings_by_classification": {}},
        "environments": [],
    }
    data = render_pdf_bytes(payload)
    assert data.startswith(b"%PDF")
    assert len(data) > 1000
