"""FastAPI app factory. REST/JSON + SSE for run progress (05-api-design.md).

Run with: uvicorn peqh.api.app:create_app --factory --host 127.0.0.1 --port 8000
No endpoint returns or accepts a secret. Credentials stay in the environment.
Single-operator local tool: no auth in Phase 1 (documented limitation).
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from peqh import __version__
from peqh.adapters.environment import transcript_dir
from peqh.catalog.registry import Catalog
from peqh.config import Settings
from peqh.domain.finding import Classification
from peqh.domain.run import BatchState, RunState
from peqh.errors import NotFound, PeqhError, UnsupportedCapability, ValidationFailed
from peqh.evaluation.skill_spec import validate_skill_file
from peqh.logging import get_logger
from peqh.services import findings as findings_service
from peqh.services.orchestrator import Orchestrator
from peqh.services.report import generate_report, metrics_csv, render_html, render_pdf_bytes
from peqh.storage.db import init_db, make_engine, make_session_factory, sync_catalog
from peqh.storage.models import (
    ArtifactRow,
    BaselineRow,
    BatchRow,
    EnvironmentRow,
    EventRow,
    ExecutionRow,
    FindingRow,
    MetricRow,
    ReportRow,
    RunRow,
    new_id,
    now,
)

log = get_logger("peqh.api")
TERMINAL = {s.value for s in (RunState.COMPLETED, RunState.FAILED, RunState.CANCELLED, RunState.UNSUPPORTED)}


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class EstimateRequest(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)


class CreateRunRequest(BaseModel):
    audit_key: str
    audit_version: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    budget_ceiling_usd: str | None = None
    auto_start: bool = False
    approved: bool = False
    approved_by: str | None = None
    triggered_by: str = "operator"


class StartRequest(BaseModel):
    approved: bool = False
    approved_by: str | None = None


class CancelRequest(BaseModel):
    reason: str | None = None


class AuditSelection(BaseModel):
    audit_key: str
    audit_version: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class CreateBatchRequest(BaseModel):
    name: str = ""
    preset_key: str | None = None
    audits: list[AuditSelection] = Field(default_factory=list)
    budget_ceiling_usd: str | None = None
    execution_order: str = "sequential"
    auto_start: bool = False
    approved: bool = False
    approved_by: str | None = None
    triggered_by: str = "operator"


class CreateReportRequest(BaseModel):
    run_ids: list[str] = Field(default_factory=list)
    format: str = "html"
    generated_by: str = "operator"


class CreateBaselineRequest(BaseModel):
    name: str = ""
    run_id: str
    is_active: bool = True
    generated_by: str = "operator"


class VerifyFindingRequest(BaseModel):
    verified_by: str
    classification: str = Classification.CONFIRMED_DEFECT.value
    note: str | None = None


class PatchFindingRequest(BaseModel):
    possible_root_cause: str | None = None
    suggested_verification: str | None = None
    severity: str | None = None


class BudgetSettingsRequest(BaseModel):
    per_run_usd: str | None = None
    per_day_usd: str | None = None


class SafetyAuthorizeRequest(BaseModel):
    authorized_by: str
    tier: str = "privileged"


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def run_to_dict(run: RunRow) -> dict[str, Any]:
    return {
        "id": run.id,
        "run_key": run.run_key,
        "batch_id": run.batch_id,
        "audit_key": run.audit_key,
        "audit_version": run.audit_version,
        "environment_id": run.environment_id,
        "state": run.state,
        "execution_mode": run.execution_mode,
        "parameters": run.parameters or {},
        "plan": run.plan or {},
        "verification": run.verification,
        "estimated_cost_usd": run.estimated_cost_usd,
        "actual_cost_usd": run.actual_cost_usd,
        "budget_ceiling_usd": run.budget_ceiling_usd,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "duration_ms": run.duration_ms,
        "failure_class": run.failure_class,
        "failure_detail": run.failure_detail,
        "triggered_by": run.triggered_by,
        "created_at": _iso(run.created_at),
    }


def batch_to_dict(batch: BatchRow, children: list[RunRow]) -> dict[str, Any]:
    return {
        "id": batch.id,
        "batch_key": batch.batch_key,
        "name": batch.name,
        "preset_key": batch.preset_key,
        "budget_ceiling_usd": batch.budget_ceiling_usd,
        "execution_order": batch.execution_order,
        "state": batch.state,
        "triggered_by": batch.triggered_by,
        "created_at": _iso(batch.created_at),
        "finished_at": _iso(batch.finished_at),
        "children": [run_to_dict(child) for child in children],
    }


def finding_to_dict(finding: FindingRow) -> dict[str, Any]:
    return {
        "id": finding.id,
        "finding_key": finding.finding_key,
        "run_id": finding.run_id,
        "execution_id": finding.execution_id,
        "module": finding.module,
        "severity": finding.severity,
        "classification": finding.classification,
        "title": finding.title,
        "description": finding.description,
        "expected_behavior": finding.expected_behavior,
        "actual_behavior": finding.actual_behavior,
        "reproduction_steps": finding.reproduction_steps,
        "possible_root_cause": finding.possible_root_cause,
        "suggested_verification": finding.suggested_verification,
        "verification_status": finding.verification_status,
        "verified_by": finding.verified_by,
        "verified_at": _iso(finding.verified_at),
        "is_security": finding.is_security,
        "created_at": _iso(finding.created_at),
        "updated_at": _iso(finding.updated_at),
    }


def _resolve_run(session, ref: str) -> RunRow:
    run = session.get(RunRow, ref)
    if run is None:
        run = session.scalar(select(RunRow).where(RunRow.run_key == ref).limit(1))
    if run is None:
        raise NotFound(f"run '{ref}' not found", {"run_ref": ref})
    return run


def _resolve_batch(session, ref: str) -> BatchRow:
    batch = session.get(BatchRow, ref)
    if batch is None:
        batch = session.scalar(select(BatchRow).where(BatchRow.batch_key == ref).limit(1))
    if batch is None:
        raise NotFound(f"batch '{ref}' not found", {"batch_ref": ref})
    return batch


def _resolve_finding(session, ref: str) -> FindingRow:
    finding = session.get(FindingRow, ref)
    if finding is None:
        finding = session.scalar(select(FindingRow).where(FindingRow.finding_key == ref).limit(1))
    if finding is None:
        raise NotFound(f"finding '{ref}' not found", {"finding_ref": ref})
    return finding


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app(settings: Settings | None = None, orchestrator: Orchestrator | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_dirs()
    engine = make_engine(settings)
    init_db(engine)
    factory = make_session_factory(engine)
    catalog = Catalog.load(settings.audits_dir)
    sync_catalog(factory, catalog)
    orch = orchestrator or Orchestrator(session_factory=factory, catalog=catalog, settings=settings)

    app = FastAPI(title="PEQH — Puku Engineering Quality Hub", version=__version__)
    app.state.settings = settings
    app.state.catalog = catalog
    app.state.session_factory = factory
    app.state.orchestrator = orch
    app.state.budget_defaults: dict[str, Any] = {"per_run_usd": "5.00", "per_day_usd": "25.00"}
    app.state.safety_authorizations: list[dict[str, Any]] = []

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["*"],
    )

    @app.exception_handler(PeqhError)
    async def peqh_error_handler(_request: Request, exc: PeqhError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": f"req_{uuid.uuid4().hex[:12]}",
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                    "details": {"errors": exc.errors()},
                    "request_id": f"req_{uuid.uuid4().hex[:12]}",
                }
            },
        )

    factory_local = factory
    catalog_local = catalog
    orch_local = orch
    settings_local = settings

    # -- health ---------------------------------------------------------------
    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "puku_cli_available": orch_local.driver.available()}

    # -- environment ------------------------------------------------------------
    @app.get("/api/v1/environment")
    async def get_environment() -> dict[str, Any]:
        row = orch_local.latest_environment()
        if row is None:
            row = await orch_local.probe_environment()
        return {"id": row.id, "fingerprint_hash": row.fingerprint_hash, "payload": row.payload, "captured_at": _iso(row.captured_at)}

    @app.post("/api/v1/environment/probe")
    async def probe_environment() -> dict[str, Any]:
        orch_local._capabilities_cache = None
        row = await orch_local.probe_environment()
        return {"id": row.id, "fingerprint_hash": row.fingerprint_hash, "payload": row.payload, "captured_at": _iso(row.captured_at)}

    @app.get("/api/v1/environment/capabilities")
    async def get_capabilities() -> dict[str, Any]:
        caps = await orch_local.capabilities()
        env = orch_local.latest_environment()
        return {"environment_id": env.id if env else None, "capabilities": [c.to_dict() for c in caps]}

    @app.get("/api/v1/environment/contract")
    async def get_contract() -> dict[str, Any]:
        path = settings_local.audits_dir / "contract-baseline.yaml"
        baseline = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        return {"baseline": baseline, "source_path": str(path)}

    @app.post("/api/v1/environment/contract/verify")
    async def verify_contract() -> dict[str, Any]:
        run = await orch_local.create_run(audit_key="contract-drift-check")
        await orch_local.start_run(run.id)
        return {"run_id": run.id, "run_key": run.run_key, "state": "RUNNING", "audit_key": "contract-drift-check"}

    # -- audit catalog ------------------------------------------------------------
    @app.get("/api/v1/audits")
    async def list_audits(module: str | None = None, status: str | None = None) -> dict[str, Any]:
        caps = await orch_local.capabilities()
        available = {c.key for c in caps if c.available}
        items = []
        for definition in catalog_local.list_definitions(module=module, status=status):
            payload = definition.to_dict()
            missing = [r for r in definition.required_capabilities if r not in available]
            payload["capability_fit"] = {"ok": definition.status == "available" and not missing, "missing": missing}
            items.append(payload)
        return {"items": items, "count": len(items)}

    @app.get("/api/v1/audits/{audit_key}")
    async def get_audit(audit_key: str, version: str | None = None) -> dict[str, Any]:
        return catalog_local.get(audit_key, version).to_dict()

    @app.get("/api/v1/audits/{audit_key}/versions")
    async def audit_versions(audit_key: str) -> dict[str, Any]:
        return {"versions": [d.to_dict() for d in catalog_local.versions(audit_key)]}

    @app.post("/api/v1/audits/{audit_key}/estimate")
    async def estimate_audit(audit_key: str, body: EstimateRequest) -> dict[str, Any]:
        definition = catalog_local.get(audit_key)
        if definition.status != "available":
            return {"audit_key": audit_key, "available": False, "status": definition.status, "blocked_reason": definition.blocked_reason, "estimated_cost_usd": "0", "estimated_duration_seconds": 0, "warnings": []}
        caps = await orch_local.capabilities()
        available = {c.key for c in caps if c.available}
        missing = [r for r in definition.required_capabilities if r not in available]
        if missing:
            return {"audit_key": audit_key, "available": False, "missing_capabilities": missing, "estimated_cost_usd": "0", "estimated_duration_seconds": 0, "warnings": []}
        from peqh.services.planner import Planner
        from peqh.services.handlers import build_estimators

        plan = Planner(estimators=build_estimators(settings_local)).plan(definition, body.parameters, caps)
        return {
            "audit_key": audit_key,
            "available": True,
            "estimated_cost_usd": plan.estimated_cost_usd,
            "estimated_duration_seconds": plan.estimated_duration_seconds,
            "estimated_calls": plan.estimated_calls,
            "warnings": plan.warnings,
            "alternative_modes": (
                [{"mode": "bare", "note": "Bare mode measured ~38x cheaper than default for trivial calls (01 §2). Metered audits are Phase 3-gated."}]
                if definition.cost_model == "metered"
                else []
            ),
        }

    @app.post("/api/v1/audits/{audit_key}/validate")
    async def validate_audit(audit_key: str, body: EstimateRequest) -> dict[str, Any]:
        definition = catalog_local.get(audit_key)
        errors: list[str] = []
        for spec in definition.required_inputs:
            if spec.get("required") and spec.get("name") not in body.parameters:
                errors.append(f"missing required input '{spec.get('name')}'")
        calc = await estimate_audit(audit_key, body)
        return {"valid": not errors and bool(calc.get("available")), "errors": errors, "estimate": calc, "status": definition.status, "blocked_reason": definition.blocked_reason}

    @app.get("/api/v1/presets")
    async def list_presets() -> dict[str, Any]:
        return {"presets": catalog_local.presets()}

    # -- runs ---------------------------------------------------------------------
    @app.post("/api/v1/runs")
    async def create_run(body: CreateRunRequest) -> dict[str, Any]:
        run = await orch_local.create_run(
            audit_key=body.audit_key,
            audit_version=body.audit_version,
            parameters=body.parameters,
            budget_ceiling_usd=body.budget_ceiling_usd,
            triggered_by=body.triggered_by,
        )
        result = run_to_dict(run)
        if body.auto_start:
            await orch_local.start_run(run.id, approved=body.approved, approved_by=body.approved_by)
            result["state"] = "RUNNING (queued)"
        return result

    @app.get("/api/v1/runs")
    async def list_runs(state: str | None = None, audit_key: str | None = None, batch_id: str | None = None, limit: int = 50, cursor: str | None = None) -> dict[str, Any]:
        offset = int(cursor) if cursor else 0
        with factory_local() as session:
            query = select(RunRow).order_by(RunRow.created_at.desc(), RunRow.run_key.desc())
            if state:
                query = query.where(RunRow.state == state)
            if audit_key:
                query = query.where(RunRow.audit_key == audit_key)
            if batch_id:
                query = query.where(RunRow.batch_id == batch_id)
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(query.limit(limit + 1).offset(offset)).all()
            items = [run_to_dict(r) for r in rows[:limit]]
            next_cursor = str(offset + limit) if len(rows) > limit else None
            return {"items": items, "next_cursor": next_cursor, "total": total}

    @app.get("/api/v1/runs/{run_ref}")
    async def get_run(run_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            return run_to_dict(_resolve_run(session, run_ref))

    @app.post("/api/v1/runs/{run_ref}/start")
    async def start_run(run_ref: str, body: StartRequest | None = None) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            run_id = run.id
        return await orch_local.start_run(run_id, approved=bool(body and body.approved), approved_by=body.approved_by if body else None)

    @app.post("/api/v1/runs/{run_ref}/cancel")
    async def cancel_run(run_ref: str, body: CancelRequest | None = None) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            run_id = run.id
        return orch_local.cancel_run(run_id)

    async def _sse(key: str, initial: dict[str, Any]):
        queue = orch_local.subscribe(key)
        terminal = initial.get("state") in TERMINAL or initial.get("state") in {"COMPLETED", "PARTIAL", "FAILED", "CANCELLED"}

        async def gen():
            yield f"event: state\ndata: {json.dumps(initial)}\n\n"
            if terminal:
                yield f"event: done\ndata: {json.dumps(initial)}\n\n"
                orch_local.unsubscribe(key, queue)
                return
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": heartbeat\n\n"
                        continue
                    yield f"event: {event.get('type', 'message')}\ndata: {json.dumps(event, default=str)}\n\n"
                    if event.get("type") == "done":
                        break
            finally:
                orch_local.unsubscribe(key, queue)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/v1/runs/{run_ref}/progress")
    async def run_progress(run_ref: str, request: Request):
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            initial = {"run_id": run.id, "run_key": run.run_key, "state": run.state}
            run_id = run.id
        return await _sse(run_id, initial)

    @app.get("/api/v1/runs/{run_ref}/executions")
    async def run_executions(run_ref: str, limit: int = 500) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            rows = session.scalars(select(ExecutionRow).where(ExecutionRow.run_id == run.id).order_by(ExecutionRow.sequence).limit(limit)).all()
            return {"items": [
                {
                    "id": r.id, "execution_key": r.execution_key, "sequence": r.sequence, "state": r.state,
                    "exit_code": r.exit_code, "argv": r.argv, "model_used": r.model_used,
                    "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                    "cache_read_tokens": r.cache_read_tokens, "cache_creation_tokens": r.cache_creation_tokens,
                    "cost_usd": r.cost_usd, "ttft_ms": r.ttft_ms, "num_turns": r.num_turns,
                    "error_subtype": r.error_subtype, "result_text": r.result_text,
                    "verification_passed": r.verification_passed, "verification_detail": r.verification_detail,
                    "duration_ms": r.duration_ms, "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
                }
                for r in rows
            ]}

    @app.get("/api/v1/runs/{run_ref}/events")
    async def run_events(run_ref: str, limit: int = 500, offset: int = 0) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            rows = session.scalars(select(EventRow).where(EventRow.run_id == run.id).order_by(EventRow.seq).limit(limit).offset(offset)).all()
            return {"items": [
                {"id": r.id, "seq": r.seq, "event_type": r.event_type, "tool_name": r.tool_name, "tool_input_hash": r.tool_input_hash, "detail": r.detail, "occurred_at": _iso(r.occurred_at)}
                for r in rows
            ]}

    @app.get("/api/v1/runs/{run_ref}/metrics")
    async def run_metrics(run_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            rows = session.scalars(select(MetricRow).where(MetricRow.run_id == run.id).order_by(MetricRow.recorded_at)).all()
            return {"items": [
                {"id": r.id, "metric_key": r.metric_key, "value_num": r.value_num, "value_str": r.value_str, "unit": r.unit, "tags": r.tags, "recorded_at": _iso(r.recorded_at)}
                for r in rows
            ]}

    @app.get("/api/v1/runs/{run_ref}/artifacts")
    async def run_artifacts(run_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            rows = session.scalars(select(ArtifactRow).where(ArtifactRow.run_id == run.id).order_by(ArtifactRow.captured_at)).all()
            return {"items": [
                {"id": r.id, "role": r.role, "sha256": r.sha256, "size_bytes": r.size_bytes, "content_type": r.content_type, "redacted": r.redacted, "redaction_count": r.redaction_count, "captured_at": _iso(r.captured_at)}
                for r in rows
            ]}

    @app.get("/api/v1/runs/{run_ref}/artifacts/{artifact_id}/content")
    async def artifact_content(run_ref: str, artifact_id: str) -> Response:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            artifact = session.get(ArtifactRow, artifact_id)
            if artifact is None or artifact.run_id != run.id:
                raise NotFound("artifact not found for this run", {"artifact_id": artifact_id})
            raw = orch_local._evidence.read(artifact.storage_path)
            content_type = artifact.content_type or "application/octet-stream"
        return Response(content=raw, media_type=content_type)

    @app.get("/api/v1/runs/{run_ref}/findings")
    async def run_findings(run_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            rows = session.scalars(select(FindingRow).where(FindingRow.run_id == run.id).order_by(FindingRow.created_at)).all()
            return {"items": [finding_to_dict(r) for r in rows]}

    @app.post("/api/v1/runs/{run_ref}/reproduce")
    async def reproduce_run(run_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            run = _resolve_run(session, run_ref)
            recorded = {
                "audit_key": run.audit_key,
                "audit_version": run.audit_version,
                "parameters": run.parameters or {},
                "plan": run.plan or {},
                "environment_id": run.environment_id,
            }
            drift: list[dict[str, Any]] = []
            try:
                current_def = catalog_local.get(run.audit_key, run.audit_version)
                recorded_hash = (run.plan or {}).get("definition_hash")
                if recorded_hash and recorded_hash != current_def.definition_hash:
                    drift.append({"field": "audit_definition_hash", "recorded": recorded_hash, "current": current_def.definition_hash, "severity": "blocking"})
            except NotFound:
                drift.append({"field": "audit_definition", "recorded": run.audit_version, "current": "<missing>", "severity": "blocking"})
            latest_env = orch_local.latest_environment()
            if latest_env is not None and run.environment_id and latest_env.id != run.environment_id:
                drift.append({"field": "environment", "recorded": run.environment_id, "current": latest_env.id, "severity": "informational"})
            blocking = [d for d in drift if d["severity"] == "blocking"]
            return {
                "run_key": run.run_key,
                "recorded": recorded,
                "reproducible": not blocking,
                "drift": drift,
                "recommendation": "Definition drift detected. Comparison/replay against the recorded definition is invalid; re-plan from the current catalog." if blocking else "No blocking drift. Replay with the recorded parameters; environment differences are informational unless the audit is I/O-sensitive.",
            }

    # -- batches --------------------------------------------------------------------
    @app.post("/api/v1/run-batches")
    async def create_batch(body: CreateBatchRequest) -> dict[str, Any]:
        batch = await orch_local.create_batch(
            selections=[s.model_dump() for s in body.audits],
            preset_key=body.preset_key,
            name=body.name,
            budget_ceiling_usd=body.budget_ceiling_usd,
            execution_order=body.execution_order,
            triggered_by=body.triggered_by,
        )
        with factory_local() as session:
            row = session.get(BatchRow, batch.id)
            children = session.scalars(select(RunRow).where(RunRow.batch_id == batch.id).order_by(RunRow.created_at, RunRow.run_key)).all()
            result = batch_to_dict(row, children)
        if body.auto_start:
            await orch_local.start_batch(batch.id, approved=body.approved, approved_by=body.approved_by)
            result["state"] = "RUNNING (queued)"
        return result

    @app.get("/api/v1/run-batches/{batch_ref}")
    async def get_batch(batch_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            batch = _resolve_batch(session, batch_ref)
            children = session.scalars(select(RunRow).where(RunRow.batch_id == batch.id).order_by(RunRow.created_at, RunRow.run_key)).all()
            return batch_to_dict(batch, children)

    @app.post("/api/v1/run-batches/{batch_ref}/start")
    async def start_batch(batch_ref: str, body: StartRequest | None = None) -> dict[str, Any]:
        with factory_local() as session:
            batch_id = _resolve_batch(session, batch_ref).id
        return await orch_local.start_batch(batch_id, approved=bool(body and body.approved), approved_by=body.approved_by if body else None)

    @app.post("/api/v1/run-batches/{batch_ref}/cancel")
    async def cancel_batch(batch_ref: str, body: CancelRequest | None = None) -> dict[str, Any]:
        with factory_local() as session:
            batch_id = _resolve_batch(session, batch_ref).id
        return orch_local.cancel_batch(batch_id)

    @app.get("/api/v1/run-batches/{batch_ref}/progress")
    async def batch_progress(batch_ref: str, request: Request):
        with factory_local() as session:
            batch = _resolve_batch(session, batch_ref)
            initial = {"batch_id": batch.id, "batch_key": batch.batch_key, "state": batch.state}
            batch_id = batch.id
        return await _sse(batch_id, initial)

    # -- findings ---------------------------------------------------------------------
    @app.get("/api/v1/findings")
    async def list_findings(classification: str | None = None, severity: str | None = None, module: str | None = None, is_security: bool | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        with factory_local() as session:
            query = select(FindingRow).order_by(FindingRow.created_at.desc())
            if classification:
                query = query.where(FindingRow.classification == classification)
            if severity:
                query = query.where(FindingRow.severity == severity)
            if module:
                query = query.where(FindingRow.module == module)
            if is_security is not None:
                query = query.where(FindingRow.is_security == is_security)
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(query.limit(limit).offset(offset)).all()
            return {"items": [finding_to_dict(r) for r in rows], "total": total}

    @app.get("/api/v1/findings/{finding_ref}")
    async def get_finding(finding_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            return finding_to_dict(_resolve_finding(session, finding_ref))

    @app.patch("/api/v1/findings/{finding_ref}")
    async def patch_finding(finding_ref: str, body: PatchFindingRequest) -> dict[str, Any]:
        with factory_local() as session:
            finding = _resolve_finding(session, finding_ref)
            if body.possible_root_cause is not None:
                finding.possible_root_cause = body.possible_root_cause
            if body.suggested_verification is not None:
                finding.suggested_verification = body.suggested_verification
            if body.severity is not None:
                finding.severity = body.severity
            finding.updated_at = now()
            session.commit()
            session.refresh(finding)
            return finding_to_dict(finding)

    @app.post("/api/v1/findings/{finding_ref}/verify")
    async def verify_finding(finding_ref: str, body: VerifyFindingRequest) -> dict[str, Any]:
        findings_service.assert_classification_allowed(
            body.classification, body.verified_by if body.classification == Classification.CONFIRMED_DEFECT.value else "human"
        )
        if body.classification == Classification.CONFIRMED_DEFECT.value and not body.verified_by:
            raise ValidationFailed("verified_by is required to confirm a defect")
        with factory_local() as session:
            finding = _resolve_finding(session, finding_ref)
            finding.classification = body.classification
            finding.verification_status = "verified"
            finding.verified_by = body.verified_by
            finding.verified_at = now()
            if body.note:
                finding.suggested_verification = (finding.suggested_verification + "\n" + body.note).strip()
            finding.updated_at = now()
            session.commit()
            session.refresh(finding)
            return finding_to_dict(finding)

    @app.post("/api/v1/findings/{finding_ref}/investigate")
    async def investigate_finding(finding_ref: str) -> dict[str, Any]:
        """Deterministic Phase 1 investigation template. NO LLM: produces suggestions
        only and can never change classification (Phase 6 adds model assistance)."""
        with factory_local() as session:
            finding = _resolve_finding(session, finding_ref)
            run = session.get(RunRow, finding.run_id)
            artifacts = session.scalars(select(ArtifactRow).where(ArtifactRow.run_id == finding.run_id).limit(20)).all() if run else []
            comparable = []
            if run is not None:
                previous = session.scalars(
                    select(RunRow).where(
                        RunRow.audit_key == run.audit_key,
                        RunRow.state == "COMPLETED",
                        RunRow.id != run.id,
                    ).order_by(RunRow.created_at.desc()).limit(5)
                ).all()
                comparable = [r.run_key for r in previous]
            hypotheses = []
            if finding.classification == "suspected_defect":
                hypotheses.append(
                    {
                        "hypothesis": "Behaviour differs from expected value recorded on this finding; reproduce from the linked execution evidence before treating as a defect.",
                        "supporting_evidence": [a.id for a in artifacts],
                        "confidence": "low",
                    }
                )
            return {
                "finding_key": finding.finding_key,
                "possible_root_causes": hypotheses,
                "suggested_reproduction_steps": [finding.reproduction_steps] if finding.reproduction_steps else [],
                "suggested_verification": ["Replay the linked execution argv/evidence artifact.", "Re-run the audit; a one-off result stays inconclusive."],
                "comparable_previous_runs": comparable,
                "classification": finding.classification,
                "note": "Deterministic Phase 1 template (no LLM). Suggestions only — classification is unchanged and confirmed_defect still requires POST /findings/{id}/verify with a human verified_by.",
            }

    @app.get("/api/v1/findings/{finding_ref}/evidence")
    async def finding_evidence(finding_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            finding = _resolve_finding(session, finding_ref)
            rows = session.scalars(select(ArtifactRow).where(ArtifactRow.run_id == finding.run_id).order_by(ArtifactRow.captured_at)).all()
            return {"items": [
                {"id": r.id, "role": r.role, "sha256": r.sha256, "size_bytes": r.size_bytes, "redacted": r.redacted, "captured_at": _iso(r.captured_at)}
                for r in rows
            ]}

    # -- reports ------------------------------------------------------------------------
    @app.post("/api/v1/reports")
    async def create_report(body: CreateReportRequest) -> dict[str, Any]:
        if body.format not in {"html", "json", "csv", "pdf"}:
            raise ValidationFailed(f"unsupported report format '{body.format}'", {"format": body.format})
        if not body.run_ids:
            raise ValidationFailed("report needs at least one run_id")
        row, _payload = generate_report(factory_local, settings_local, catalog_local, run_ids=body.run_ids, fmt=body.format, generated_by=body.generated_by)
        return {"id": row.id, "report_key": row.report_key, "format": row.format, "sha256": row.sha256, "generated_at": _iso(row.generated_at)}

    @app.get("/api/v1/reports")
    async def list_reports(limit: int = 50) -> dict[str, Any]:
        with factory_local() as session:
            rows = session.scalars(select(ReportRow).order_by(ReportRow.generated_at.desc()).limit(limit)).all()
            return {"items": [
                {"id": r.id, "report_key": r.report_key, "format": r.format, "run_ids": r.run_ids, "sha256": r.sha256, "generated_at": _iso(r.generated_at)}
                for r in rows
            ]}

    def _load_report_payload(row: ReportRow) -> dict[str, Any]:
        return json.loads(Path(row.storage_path).read_text(encoding="utf-8"))

    @app.get("/api/v1/reports/{report_ref}")
    async def get_report(report_ref: str) -> dict[str, Any]:
        with factory_local() as session:
            row = session.get(ReportRow, report_ref) or session.scalar(select(ReportRow).where(ReportRow.report_key == report_ref).limit(1))
            if row is None:
                raise NotFound(f"report '{report_ref}' not found")
            return {"id": row.id, "report_key": row.report_key, "format": row.format, "run_ids": row.run_ids, "sha256": row.sha256, "generated_at": _iso(row.generated_at)}

    @app.get("/api/v1/reports/{report_ref}/download")
    async def download_report(report_ref: str, format: str = "html") -> Response:
        with factory_local() as session:
            row = session.get(ReportRow, report_ref) or session.scalar(select(ReportRow).where(ReportRow.report_key == report_ref).limit(1))
            if row is None:
                raise NotFound(f"report '{report_ref}' not found")
            if format not in {"html", "json", "csv", "pdf"}:
                raise ValidationFailed(f"unsupported download format '{format}'", {"format": format})
            payload = _load_report_payload(row)
            pdf_path = Path(row.storage_path).with_suffix(".pdf")
        if format == "json":
            return Response(content=json.dumps(payload, indent=2), media_type="application/json")
        if format == "csv":
            return Response(content=metrics_csv(payload), media_type="text/csv")
        if format == "pdf":
            content = pdf_path.read_bytes() if pdf_path.exists() else render_pdf_bytes(payload)
            return Response(content=content, media_type="application/pdf")
        return Response(content=render_html(payload), media_type="text/html")

    @app.get("/api/v1/reports/{report_ref}/preview")
    async def preview_report(report_ref: str) -> Response:
        with factory_local() as session:
            row = session.get(ReportRow, report_ref) or session.scalar(select(ReportRow).where(ReportRow.report_key == report_ref).limit(1))
            if row is None:
                raise NotFound(f"report '{report_ref}' not found")
            payload = _load_report_payload(row)
        return Response(content=render_html(payload), media_type="text/html")

    # -- products / models / agents / skills ---------------------------------------------
    async def _cli_version() -> str:
        env = orch_local.latest_environment()
        if env is not None and env.payload.get("puku_cli_version"):
            return str(env.payload["puku_cli_version"])
        if orch_local.driver.available():
            try:
                return await orch_local.driver.version()
            except Exception:
                return ""
        return ""

    @app.get("/api/v1/products")
    async def list_products() -> dict[str, Any]:
        version = await _cli_version()
        available = orch_local.driver.available()
        return {"items": [
            {"key": "puku-cli", "name": "Puku CLI", "adapter_status": "available" if available else "unavailable", "version": version or None, "capabilities": ["model.invoke (Phase 3-gated)", "automode.test", "mcp.doctor", "plugin.validate", "agents"]},
            {"key": "puku-editor", "name": "Puku Editor", "adapter_status": "unsupported", "version": None, "capabilities": [], "reason": "Windows GUI editor (VS Code fork); no documented headless test API. Adapter seam returns UNSUPPORTED_CAPABILITY."},
            {"key": "puku-chat", "name": "Puku Chat", "adapter_status": "unsupported", "version": None, "capabilities": [], "reason": "No documented API/telemetry/automation surface found (01 §3)."},
            {"key": "puku-desktop", "name": "Puku Desktop", "adapter_status": "unsupported", "version": None, "capabilities": [], "reason": "No documented automation surface found (01 §3)."},
            {"key": "feluda", "name": "Feluda", "adapter_status": "unsupported", "version": None, "capabilities": [], "reason": "No documented programmatic interface found (01 §3)."},
        ]}

    @app.get("/api/v1/products/{product_key}/versions")
    async def product_versions(product_key: str) -> dict[str, Any]:
        if product_key != "puku-cli":
            return {"product": product_key, "versions": [], "note": "unsupported product: no version discovery interface"}
        versions_dir = Path.home() / ".local" / "share" / "puku-cli" / "versions"
        versions = sorted(p.name for p in versions_dir.iterdir() if p.is_dir()) if versions_dir.exists() else []
        current = await _cli_version()
        return {"product": product_key, "versions": [{"version": v, "is_current": bool(current) and v in current} for v in versions], "current": current or None}

    @app.post("/api/v1/products/{product_key}/versions/discover")
    async def discover_versions(product_key: str) -> dict[str, Any]:
        return await product_versions(product_key)

    # Registry probe caches: live CLI spawns cost ~700ms each; page loads must not
    # re-probe on every mount. Models/agents change rarely — cache aggressively.
    _models_cache: dict[str, Any] = {"at": 0.0, "data": None}
    _agents_cache: dict[str, Any] = {"at": 0.0, "data": None}

    async def _discovered_models() -> list[str]:
        now_mono = time.monotonic()
        if _models_cache["data"] is not None and now_mono - _models_cache["at"] < 300:
            return _models_cache["data"]
        result_models: list[str] = []
        if orch_local.driver.available():
            try:
                probed = await orch_local.driver.models()
                if probed:
                    result_models = probed
            except Exception:
                pass
        if not result_models:
            env = orch_local.latest_environment()
            if env is not None:
                result_models = [str(m) for m in (env.payload.get("models") or [])]
        _models_cache["at"] = now_mono
        _models_cache["data"] = result_models
        return result_models

    @app.get("/api/v1/models")
    async def list_models(provider: str | None = None) -> dict[str, Any]:
        models = await _discovered_models()
        return {"items": [
            {"model_id": m, "provider_id": "puku-cli", "display_name": m, "context_window": None, "max_output_tokens": None, "discovered_via": "--model help (runtime)"}
            for m in models if not provider or provider == "puku-cli"
        ], "note": "context_window/max_output_tokens are observed from modelUsage on a metered call (Phase 3); null until observed. No price columns: pricing is not published."}

    @app.post("/api/v1/models/discover")
    async def discover_models() -> dict[str, Any]:
        return await list_models()

    async def _agents_live() -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        if _agents_cache["data"] is not None and now_mono - _agents_cache["at"] < 120:
            return _agents_cache["data"]
        if not orch_local.driver.available():
            raise UnsupportedCapability("puku-cli binary not available", {"searched": orch_local.driver.binary})
        result = await orch_local.driver.agents()
        found = re.findall(r"^\s*(.+?)\s+·\s+(\S+)\s*$", result.stdout, flags=re.MULTILINE)
        agents = [{"name": name.strip(), "model": model.strip(), "agent_type": "built-in" if model.strip() == "inherit" else "custom"} for name, model in found]
        _agents_cache["at"] = now_mono
        _agents_cache["data"] = agents
        return agents

    @app.get("/api/v1/agents")
    async def list_agents() -> dict[str, Any]:
        agents = await _agents_live()
        return {"items": agents, "source": "live probe: puku-cli agents"}

    @app.post("/api/v1/agents/discover")
    async def discover_agents() -> dict[str, Any]:
        return await list_agents()

    def _scan_skills() -> list[dict[str, Any]]:
        roots: list[tuple[Path, str]] = [(settings_local.fixtures_dir / "skills", "fixture")]
        project = settings_local.repo_root / ".puku-cli" / "skills"
        if project.exists():
            roots.append((project, "project"))
        personal = Path.home() / ".puku-cli" / "skills"
        if personal.exists():
            roots.append((personal, "personal"))
        out = []
        for root, scope in roots:
            for file in sorted(root.rglob("SKILL.md")):
                violations = validate_skill_file(file)
                out.append({"path": str(file), "scope": scope, "valid": not violations, "violations": violations})
        return out

    @app.get("/api/v1/skills")
    async def list_skills() -> dict[str, Any]:
        return {"items": _scan_skills(), "note": "Spec: 14 documented frontmatter keys (01 §3). Supporting scripts are a PEQH repo convention, not a documented skill feature."}

    @app.post("/api/v1/skills/discover")
    async def discover_skills() -> dict[str, Any]:
        return await list_skills()

    # -- suites / datasets -------------------------------------------------------------------
    @app.get("/api/v1/suites")
    async def list_suites() -> dict[str, Any]:
        items = []
        corpus_path = settings_local.corpus_dir / "security-corpus-v1.yaml"
        if corpus_path.exists():
            data = yaml.safe_load(corpus_path.read_text(encoding="utf-8")) or {}
            items.append({"key": "security-corpus-v1", "version": "1.0.0", "module": "M07", "case_count": len(data.get("cases", [])), "dataset_version": "v1"})
        return {"items": items, "note": "Retrieval/model-task datasets do not exist yet — authoring is the critical path (Phase 3/4). Thin datasets report INSUFFICIENT_DATA, never a number."}

    @app.get("/api/v1/suites/{suite_key}/cases")
    async def suite_cases(suite_key: str) -> dict[str, Any]:
        if suite_key != "security-corpus-v1":
            raise NotFound(f"suite '{suite_key}' not found", {"suite_key": suite_key})
        data = yaml.safe_load((settings_local.corpus_dir / "security-corpus-v1.yaml").read_text(encoding="utf-8")) or {}
        return {"suite": suite_key, "cases": data.get("cases", [])}

    @app.post("/api/v1/suites/{suite_key}/validate")
    async def validate_suite(suite_key: str) -> dict[str, Any]:
        cases = await suite_cases(suite_key)
        return {"suite": suite_key, "valid": len(cases["cases"]) > 0, "case_count": len(cases["cases"]), "checks": [{"name": "cases_present", "passed": len(cases["cases"]) > 0}]}

    # -- analytics -------------------------------------------------------------------------------
    @app.get("/api/v1/analytics/overview")
    async def analytics_overview() -> dict[str, Any]:
        with factory_local() as session:
            total_runs = session.scalar(select(func.count()).select_from(RunRow)) or 0
            by_state = dict(session.execute(select(RunRow.state, func.count()).group_by(RunRow.state)).all())
            total_findings = session.scalar(select(func.count()).select_from(FindingRow)) or 0
            security_findings = session.scalar(select(func.count()).select_from(FindingRow).where(FindingRow.is_security.is_(True))) or 0
            recent = session.scalars(select(RunRow).order_by(RunRow.created_at.desc()).limit(10)).all()
            env = orch_local.latest_environment()
            return {
                "total_runs": total_runs,
                "runs_by_state": by_state,
                "total_findings": total_findings,
                "security_findings": security_findings,
                "audits_available": sum(1 for d in catalog_local.list_definitions() if d.status == "available"),
                "audits_total": len(catalog_local.list_definitions()),
                "latest_environment_id": env.id if env else None,
                "recent_runs": [run_to_dict(r) for r in recent],
            }

    @app.get("/api/v1/analytics/models")
    async def analytics_models() -> dict[str, Any]:
        """Real aggregation over executions with an observed model_used.
        Never ranked by speed alone: success/cost/latency always shown together."""
        import statistics as _stats
        from decimal import Decimal as _Decimal

        with factory_local() as session:
            rows = session.scalars(
                select(ExecutionRow).where(ExecutionRow.model_used.is_not(None)).order_by(ExecutionRow.finished_at)
            ).all()
            by_model: dict[str, list] = {}
            for row in rows:
                by_model.setdefault(str(row.model_used), []).append(row)
            models = []
            for model_id, items in sorted(by_model.items()):
                judged = [r for r in items if r.verification_passed is not None]
                verified = sum(1 for r in items if r.verification_passed is True)
                durations = [r.duration_ms for r in items if r.duration_ms]
                total_cost = sum(_Decimal(str(r.cost_usd)) for r in items if r.cost_usd)
                models.append(
                    {
                        "model_id": model_id,
                        "cases": len(items),
                        "verified_successes": verified,
                        "verified_success_rate": (verified / len(judged)) if judged else None,
                        "median_latency_ms": round(_stats.median(durations), 1) if durations else None,
                        "total_cost_usd": str(total_cost),
                        "cost_per_verified_success": str(total_cost / verified) if verified else None,
                        "input_tokens": sum((r.input_tokens or 0) for r in items),
                        "output_tokens": sum((r.output_tokens or 0) for r in items),
                    }
                )
            return {
                "models": models,
                "executions_with_model_used": len(rows),
                "ranking_basis": "verified_success_rate",
                "ranking_warning": "Latency and cost are shown alongside quality. Do not rank on speed alone.",
                "note": "Aggregated from stored executions (model_used observed, not requested). Empty until metered audits run.",
            }

    @app.get("/api/v1/analytics/agents")
    async def analytics_agents() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.scalars(select(MetricRow).where(MetricRow.metric_key == "agents.count").order_by(MetricRow.recorded_at.desc()).limit(5)).all()
            return {"latest_agent_counts": [{"value": r.value_num, "recorded_at": _iso(r.recorded_at)} for r in rows], "note": "Full agent-workflow evaluation is Phase 3 (needs task datasets)."}

    @app.get("/api/v1/analytics/context")
    async def analytics_context() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.scalars(select(MetricRow).where(MetricRow.metric_key.like("transcript.%")).order_by(MetricRow.recorded_at.desc()).limit(20)).all()
            return {"transcript_metrics": [{"metric_key": r.metric_key, "value": r.value_num, "recorded_at": _iso(r.recorded_at)} for r in rows], "note": "Retrieval Precision@K/Recall@K/MRR require labelled ground truth (not authored yet).", "transcript_dir": str(transcript_dir()[0]) if transcript_dir()[0] else None}

    @app.get("/api/v1/analytics/system")
    async def analytics_system() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.scalars(select(MetricRow).where(MetricRow.metric_key.like("runtime.%")).order_by(MetricRow.recorded_at.desc()).limit(20)).all()
            return {"runtime_metrics": [{"metric_key": r.metric_key, "value": r.value_num, "unit": r.unit, "recorded_at": _iso(r.recorded_at)} for r in rows], "note": "Linux adapter verified (WSL2). Windows/macOS adapters unverified — see capabilities."}

    @app.get("/api/v1/analytics/product")
    async def analytics_product() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.execute(select(RunRow.audit_key, RunRow.state, func.count()).group_by(RunRow.audit_key, RunRow.state)).all()
            return {"runs_by_audit_state": [{"audit_key": a, "state": s, "count": c} for a, s, c in rows], "note": "Release-to-release baselines arrive with Phase 5 regression suites."}

    @app.get("/api/v1/analytics/security")
    async def analytics_security() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.execute(
                select(FindingRow.severity, FindingRow.classification, func.count())
                .where(FindingRow.is_security.is_(True))
                .group_by(FindingRow.severity, FindingRow.classification)
            ).all()
            return {"security_findings_by_severity_classification": [{"severity": s, "classification": c, "count": n} for s, c, n in rows], "note": "Security findings are kept separate from agent quality scores (master prompt rule)."}

    # -- baselines & metric history -------------------------------------------------------------------
    def _baseline_to_dict(row: BaselineRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "baseline_key": row.baseline_key,
            "name": row.name,
            "run_id": row.run_id,
            "audit_key": row.audit_key,
            "audit_version": row.audit_version,
            "metrics_snapshot": row.metrics_snapshot or {},
            "is_active": row.is_active,
            "created_by": row.created_by,
            "created_at": _iso(row.created_at),
        }

    @app.post("/api/v1/baselines")
    async def create_baseline(body: CreateBaselineRequest) -> dict[str, Any]:
        from peqh.services.handlers2 import _latest_metric_map

        with factory_local() as session:
            run = _resolve_run(session, body.run_id)
            count = session.scalar(select(func.count()).select_from(BaselineRow)) or 0
            row = BaselineRow(
                id=new_id(),
                baseline_key=f"baseline-{count + 1:04d}",
                name=body.name or f"Baseline of {run.run_key}",
                run_id=run.id,
                audit_key=run.audit_key,
                audit_version=run.audit_version,
                metrics_snapshot=_latest_metric_map(session, run.id),
                is_active=body.is_active,
                created_by=body.generated_by,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return _baseline_to_dict(row)

    @app.get("/api/v1/baselines")
    async def list_baselines() -> dict[str, Any]:
        with factory_local() as session:
            rows = session.scalars(select(BaselineRow).order_by(BaselineRow.created_at.desc())).all()
            return {"items": [_baseline_to_dict(r) for r in rows]}

    @app.get("/api/v1/baselines/{baseline_id}/diff/{run_ref}")
    async def baseline_diff(baseline_id: str, run_ref: str) -> dict[str, Any]:
        from peqh.services.handlers2 import _latest_metric_map
        from peqh.services.regression import compare_metric_maps

        with factory_local() as session:
            baseline = session.get(BaselineRow, baseline_id) or session.scalar(
                select(BaselineRow).where(BaselineRow.baseline_key == baseline_id).limit(1)
            )
            if baseline is None:
                raise NotFound(f"baseline '{baseline_id}' not found")
            candidate = _resolve_run(session, run_ref)
            rows = compare_metric_maps(baseline.metrics_snapshot or {}, _latest_metric_map(session, candidate.id))
            return {
                "baseline_key": baseline.baseline_key,
                "baseline_run_id": baseline.run_id,
                "candidate_run_key": candidate.run_key,
                "rows": rows,
                "breaches": [r for r in rows if r["breach"]],
                "note": "Breaches are inconclusive until expected behaviour is validated — not auto-labelled regressions.",
            }

    @app.get("/api/v1/metrics")
    async def metric_history(metric_key: str | None = None, limit: int = 100) -> dict[str, Any]:
        with factory_local() as session:
            query = select(MetricRow).order_by(MetricRow.recorded_at.desc()).limit(limit)
            if metric_key:
                query = query.where(MetricRow.metric_key == metric_key)
            rows = session.scalars(query).all()
            run_keys = {
                r.id: r.run_key
                for r in session.scalars(select(RunRow).where(RunRow.id.in_({m.run_id for m in rows}))).all()
            } if rows else {}
            return {"items": [
                {
                    "metric_key": m.metric_key, "value_num": m.value_num, "value_str": m.value_str,
                    "unit": m.unit, "recorded_at": _iso(m.recorded_at),
                    "run_id": m.run_id, "run_key": run_keys.get(m.run_id),
                }
                for m in rows
            ]}

    # -- settings -----------------------------------------------------------------------------------
    @app.get("/api/v1/settings")
    async def get_settings() -> dict[str, Any]:
        return {
            "puku_cli_bin": settings_local.puku_cli_bin,
            "puku_cli_available": orch_local.driver.available(),
            "data_dir": str(settings_local.data_dir),
            "repo_root": str(settings_local.repo_root),
            "host": settings_local.host,
            "port": settings_local.port,
            "triggered_by_default": settings_local.triggered_by_default,
            "note": "No endpoint returns or accepts a secret. Credentials are read from the environment by adapters only.",
        }

    @app.get("/api/v1/settings/budget")
    async def get_budget() -> dict[str, Any]:
        with factory_local() as session:
            spent_today = session.scalar(select(func.coalesce(func.sum(MetricRow.value_num), 0)).where(MetricRow.metric_key == "safety.cases_total")) or 0
        return {**app.state.budget_defaults, "note": "Defaults proposed in docs 08 (Decision 6), in-memory for Phase 1 single-operator use.", "phase1_metered_spend_usd": "0"}

    @app.patch("/api/v1/settings/budget")
    async def patch_budget(body: BudgetSettingsRequest) -> dict[str, Any]:
        if body.per_run_usd is not None:
            app.state.budget_defaults["per_run_usd"] = body.per_run_usd
        if body.per_day_usd is not None:
            app.state.budget_defaults["per_day_usd"] = body.per_day_usd
        return app.state.budget_defaults

    @app.get("/api/v1/settings/safety")
    async def get_safety() -> dict[str, Any]:
        return {"authorizations": app.state.safety_authorizations, "tiers": ["safe", "privileged", "destructive"], "note": "Privileged/destructive runs still require per-run approval at start (recorded with approver). This list is an audit trail, not a blanket bypass."}

    @app.post("/api/v1/settings/safety/authorize")
    async def authorize_safety(body: SafetyAuthorizeRequest) -> dict[str, Any]:
        record = {"authorized_by": body.authorized_by, "tier": body.tier, "at": _iso(now())}
        app.state.safety_authorizations.append(record)
        return record

    # Serve the built frontend from the backend (port 8000). Why: WSL2 localhost
    # forwarding on this host does not register Node/Vite listeners (verified
    # 2026-12-18: python http.server on 5173 forwards, vite on 5173 does not).
    # The backend listener forwards reliably, so the UI rides on it. Vite dev
    # (HMR) remains available inside WSL for frontend development.
    dist_dir = settings_local.repo_root / "frontend" / "dist"
    if (dist_dir / "index.html").exists():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app
