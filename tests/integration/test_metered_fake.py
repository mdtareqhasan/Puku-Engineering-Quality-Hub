"""Metered audit plumbing with the fake driver: spend gate + one text-gen task."""

import time

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "UNSUPPORTED"}


def wait_for_run(client, run_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/api/v1/runs/{run_id}").json()
        if last.get("state") in TERMINAL:
            return last
        time.sleep(0.3)
    raise AssertionError(f"run {run_id} not terminal; last={last.get('state')}")


def test_confirm_spend_required(client):
    refused = client.post(
        "/api/v1/runs",
        json={"audit_key": "model-task-benchmark", "parameters": {"models": ["fake-model"], "suite": "v1", "tasks_limit": 1}, "budget_ceiling_usd": "1.00"},
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "VALIDATION_ERROR"


def test_model_task_with_fake_driver(client):
    created = client.post(
        "/api/v1/runs",
        json={
            "audit_key": "model-task-benchmark",
            "parameters": {"models": ["fake-model"], "suite": "v1", "tasks_limit": 1, "repeats": 1, "execution_mode": "bare", "confirm_spend": True},
            "budget_ceiling_usd": "1.00",
            "auto_start": True,
        },
    )
    assert created.status_code == 200, created.text
    run = wait_for_run(client, created.json()["id"])
    assert run["state"] == "COMPLETED", run.get("failure_detail")
    metrics = {m["metric_key"]: m["value_num"] for m in client.get(f"/api/v1/runs/{run['id']}/metrics").json()["items"]}
    assert metrics.get("model.cases_total") == 1.0
    # FakeDriver returns extractable code and FakeRunner passes tests -> success 1.0
    assert metrics.get("model.fake-model.success_rate") == 1.0
    assert metrics.get("model.spent_usd") == 0.003
