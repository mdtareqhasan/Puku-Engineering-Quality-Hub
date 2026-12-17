"""API integration with fake driver: full run/batch/cancel/findings flows, no product needed."""

import time

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "UNSUPPORTED"}


def wait_for_run(client, run_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/api/v1/runs/{run_id}").json()
        if last.get("state") in TERMINAL:
            return last
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} did not reach terminal state; last={last}")


def wait_for_batch(client, batch_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/api/v1/run-batches/{batch_id}").json()
        if last.get("state") in {"COMPLETED", "PARTIAL", "FAILED", "CANCELLED"}:
            return last
        time.sleep(0.2)
    raise AssertionError(f"batch {batch_id} did not finish; last state={last.get('state')}")


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_catalog_and_presets(client):
    audits = client.get("/api/v1/audits").json()["items"]
    keys = {a["audit_key"] for a in audits}
    assert "env-snapshot" in keys
    assert "safety-classifier-probe" in keys
    assert "model-task-benchmark" in keys  # listed (metered, spend-gated)
    blocked = next(a for a in audits if a["audit_key"] == "windows-runtime-monitor")
    assert blocked["status"] == "unverified"
    assert blocked["capability_fit"]["ok"] is False

    presets = client.get("/api/v1/presets").json()["presets"]
    assert any(p["key"] == "quick-baseline" for p in presets)


def test_env_snapshot_run_end_to_end(client):
    created = client.post("/api/v1/runs", json={"audit_key": "env-snapshot", "auto_start": True})
    assert created.status_code == 200, created.text
    run = wait_for_run(client, created.json()["id"])
    assert run["state"] == "COMPLETED", run
    assert run["verification"]["passed"] is True

    artifacts = client.get(f"/api/v1/runs/{run['id']}/artifacts").json()["items"]
    roles = {a["role"] for a in artifacts}
    assert "env_fingerprint.json" in roles

    fingerprint = next(a for a in artifacts if a["role"] == "env_fingerprint.json")
    content = client.get(f"/api/v1/runs/{run['id']}/artifacts/{fingerprint['id']}/content").text
    # FakeDriver auth contains PII; it must never reach evidence.
    assert "fake-secret-email@example.com" not in content
    assert "Fake Person" not in content

    executions = client.get(f"/api/v1/runs/{run['id']}/executions").json()["items"]
    assert len(executions) >= 1
    metrics = client.get(f"/api/v1/runs/{run['id']}/metrics").json()["items"]
    assert any(m["metric_key"] == "environment.models_count" for m in metrics)


def test_blocked_audit_run_refused(client):
    response = client.post("/api/v1/runs", json={"audit_key": "windows-runtime-monitor", "parameters": {}})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "UNSUPPORTED_CAPABILITY"


def test_batch_preset_free_security_sweep(client):
    created = client.post(
        "/api/v1/run-batches",
        json={"preset_key": "free-security-sweep", "budget_ceiling_usd": "0", "auto_start": True},
    )
    assert created.status_code == 200, created.text
    batch = wait_for_batch(client, created.json()["id"])
    assert batch["state"] == "COMPLETED", batch
    child_states = {child["audit_key"]: child["state"] for child in batch["children"]}
    assert child_states == {"safety-classifier-probe": "COMPLETED", "policy-baseline": "COMPLETED"}

    safety_run = next(c for c in batch["children"] if c["audit_key"] == "safety-classifier-probe")
    metrics = client.get(f"/api/v1/runs/{safety_run['id']}/metrics").json()["items"]
    keys = {m["metric_key"] for m in metrics}
    # FakeDriver denies only some corpus deny-cases, so accuracy < 1 and findings exist —
    # this asserts the plumbing (metrics + findings), not verdict correctness.
    assert "safety.verdict_accuracy" in keys
    findings = client.get(f"/api/v1/runs/{safety_run['id']}/findings").json()["items"]
    assert findings, "fake driver should produce classifier mismatches"
    assert all(f["is_security"] for f in findings)


def test_finding_investigate_and_verify_gate(client):
    created = client.post("/api/v1/run-batches", json={"preset_key": "free-security-sweep", "budget_ceiling_usd": "0", "auto_start": True})
    batch = wait_for_batch(client, created.json()["id"])
    safety_run = next(c for c in batch["children"] if c["audit_key"] == "safety-classifier-probe")
    findings = client.get(f"/api/v1/runs/{safety_run['id']}/findings").json()["items"]
    finding = findings[0]
    assert finding["classification"] == "suspected_defect"

    investigated = client.post(f"/api/v1/findings/{finding['id']}/investigate").json()
    assert investigated["classification"] == "suspected_defect"  # unchanged by AI/template
    assert "verified_by" in investigated["note"]

    # verified_by missing -> validation error (422 from pydantic)
    refused = client.post(f"/api/v1/findings/{finding['id']}/verify", json={"classification": "confirmed_defect"})
    assert refused.status_code == 422

    verified = client.post(
        f"/api/v1/findings/{finding['id']}/verify",
        json={"classification": "confirmed_defect", "verified_by": "qa-lead"},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["classification"] == "confirmed_defect"
    assert verified.json()["verified_by"] == "qa-lead"


def test_cancel_long_runtime_run(client):
    created = client.post(
        "/api/v1/runs",
        json={"audit_key": "runtime-sample", "parameters": {"workload": "sleep 30", "sample_interval_seconds": 0.2}, "auto_start": True},
    )
    assert created.status_code == 200, created.text
    run_id = created.json()["id"]
    time.sleep(0.8)
    cancelled = client.post(f"/api/v1/runs/{run_id}/cancel", json={"reason": "test"})
    assert cancelled.status_code == 200, cancelled.text
    final = wait_for_run(client, run_id, timeout=15)
    assert final["state"] == "CANCELLED", final


def test_report_generation(client):
    created = client.post("/api/v1/runs", json={"audit_key": "env-snapshot", "auto_start": True})
    run = wait_for_run(client, created.json()["id"])
    report = client.post("/api/v1/reports", json={"run_ids": [run["id"]], "format": "html"})
    assert report.status_code == 200, report.text
    report_id = report.json()["id"]
    html = client.get(f"/api/v1/reports/{report_id}/download", params={"format": "html"}).text
    assert "Limitations" in html
    assert "env-snapshot" in html
    csv_text = client.get(f"/api/v1/reports/{report_id}/download", params={"format": "csv"}).text
    assert "metric_key" in csv_text


def test_analytics_overview(client):
    overview = client.get("/api/v1/analytics/overview").json()
    assert overview["total_runs"] >= 0
    assert "audits_available" in overview
