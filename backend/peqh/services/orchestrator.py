"""Run orchestrator (03 §3.3): state machine, timeout/cancel wiring, evidence
preservation on cancel, SSE publish/subscribe, batch execution.

One asyncio task per run. Concurrency is bounded by the API layer (sequential
batches); metered concurrency limits arrive with Phase 3. All child processes
are killed by process group on cancel/timeout via ProcessRunner.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from peqh.adapters.environment import collect_environment, fingerprint_hash, probe_capabilities
from peqh.catalog.registry import Catalog
from peqh.config import Settings
from peqh.domain.capability import Capability
from peqh.domain.run import BatchState, RunState, can_transition
from peqh.errors import (
    AuthorizationRequired,
    BudgetExceeded,
    CapabilityMissing,
    InvalidState,
    NotFound,
    PeqhError,
    RunCancelled,
    UnsupportedCapability,
    ValidationFailed,
)
from peqh.execution.cancellation import CancellationToken
from peqh.execution.process_runner import ProcessRunner
from peqh.execution.puku_cli_driver import PukuCliDriver
from peqh.logging import get_logger
from peqh.services.handlers import HANDLERS, AuditContext, build_estimators
from peqh.services.handlers2 import HANDLERS2, build_estimators2
from peqh.services.handlers3 import HANDLERS3, build_estimators3
from peqh.services.planner import Planner

HANDLERS.update(HANDLERS2)
HANDLERS.update(HANDLERS3)
from peqh.storage.evidence_store import EvidenceStore
from peqh.storage.models import BatchRow, EnvironmentRow, RunRow, new_id, now

log = get_logger("peqh.orchestrator")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Orchestrator:
    def __init__(
        self,
        *,
        session_factory,
        catalog: Catalog,
        settings: Settings,
        driver: PukuCliDriver | None = None,
        runner: ProcessRunner | None = None,
        evidence_store: EvidenceStore | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._catalog = catalog
        self._settings = settings
        self._runner = runner or ProcessRunner()
        self._driver = driver or PukuCliDriver(self._runner, binary=settings.puku_cli_bin)
        self._evidence = evidence_store or EvidenceStore(settings.evidence_dir)
        self._planner = Planner(
            estimators={**build_estimators(settings), **build_estimators2(), **build_estimators3(settings)}
        )
        self._capabilities_cache: tuple[float, list[Capability]] | None = None
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self._tokens: dict[str, CancellationToken] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._batch_tasks: dict[str, asyncio.Task] = {}
        self._batch_cancel_requested: set[str] = set()
        self._current_child_by_batch: dict[str, str] = {}
        self._batch_by_run: dict[str, str] = {}

    @property
    def driver(self) -> PukuCliDriver:
        return self._driver

    @property
    def runner(self) -> ProcessRunner:
        return self._runner

    @property
    def catalog(self) -> Catalog:
        return self._catalog

    @property
    def settings(self) -> Settings:
        return self._settings

    # -- environment / capabilities ----------------------------------------
    async def capabilities(self, *, refresh: bool = False) -> list[Capability]:
        cached = self._capabilities_cache
        if cached is not None and not refresh and (time.monotonic() - cached[0]) < 300:
            return cached[1]
        caps = await probe_capabilities(self._driver, self._runner, self._settings)
        self._capabilities_cache = (time.monotonic(), caps)
        return caps

    async def probe_environment(self) -> EnvironmentRow:
        payload = await collect_environment(self._driver, self._settings)
        digest = fingerprint_hash(payload)
        with self._session_factory() as session:
            existing = session.scalar(select(EnvironmentRow).where(EnvironmentRow.fingerprint_hash == digest))
            if existing is not None:
                return existing
            row = EnvironmentRow(id=new_id(), fingerprint_hash=digest, payload=payload)
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def latest_environment(self) -> EnvironmentRow | None:
        with self._session_factory() as session:
            return session.scalar(select(EnvironmentRow).order_by(EnvironmentRow.captured_at.desc()).limit(1))

    # -- SSE bus -------------------------------------------------------------
    def subscribe(self, key: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subscribers.setdefault(key, set()).add(queue)
        return queue

    def unsubscribe(self, key: str, queue: asyncio.Queue) -> None:
        subs = self._subscribers.get(key)
        if subs:
            subs.discard(queue)

    def publish(self, event_type: str, key: str, data: dict[str, Any]) -> None:
        event = {"type": event_type, "ts": _utcnow().isoformat(), **data}
        targets = {key}
        batch_id = self._batch_by_run.get(key)
        if batch_id:
            targets.add(batch_id)
        for target in targets:
            for queue in list(self._subscribers.get(target, set())):
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    pass  # slow SSE client: drop live events, full log is in artifacts

    # -- run creation ---------------------------------------------------------
    def _next_run_key(self, session) -> str:
        count = session.scalar(select(func.count()).select_from(RunRow)) or 0
        return f"run-{_utcnow():%Y%m%d}-{(count + 1):04d}"

    def _next_batch_key(self, session) -> str:
        count = session.scalar(select(func.count()).select_from(BatchRow)) or 0
        return f"batch-{_utcnow():%Y%m%d}-{(count + 1):04d}"

    async def create_run(
        self,
        *,
        audit_key: str,
        audit_version: str | None = None,
        parameters: dict[str, Any] | None = None,
        budget_ceiling_usd: str | None = None,
        triggered_by: str = "operator",
    ) -> RunRow:
        definition = self._catalog.get(audit_key, audit_version)
        capabilities = await self.capabilities()
        plan = self._planner.plan(definition, parameters or {}, capabilities, budget_ceiling_usd=budget_ceiling_usd)
        with self._session_factory() as session:
            run = RunRow(
                id=new_id(),
                run_key=self._next_run_key(session),
                audit_key=definition.audit_key,
                audit_version=definition.version,
                state=RunState.PLANNED.value,
                execution_mode=definition.execution_mode,
                parameters=parameters or {},
                plan=plan.to_dict(),
                estimated_cost_usd=plan.estimated_cost_usd,
                budget_ceiling_usd=str(budget_ceiling_usd) if budget_ceiling_usd is not None else None,
                triggered_by=triggered_by,
            )
            session.add(run)
            session.commit()
            session.refresh(run)
            return run

    async def create_batch(
        self,
        *,
        selections: list[dict[str, Any]] | None = None,
        preset_key: str | None = None,
        name: str = "",
        budget_ceiling_usd: str | None = None,
        execution_order: str = "sequential",
        triggered_by: str = "operator",
    ) -> BatchRow:
        if execution_order not in {"sequential"}:
            raise ValidationFailed(
                "parallel-bounded batches are not available in Phase 1; use sequential",
                {"execution_order": execution_order},
            )
        resolved: list[dict[str, Any]] = list(selections or [])
        preset_name = name
        if preset_key:
            preset = self._catalog.preset(preset_key)
            if not resolved:
                resolved = [{"audit_key": key, "parameters": {}} for key in preset.get("audits", [])]
            preset_name = preset_name or str(preset.get("key", preset_key))
        if not resolved:
            raise ValidationFailed("batch needs at least one audit selection (or a preset_key)")

        capabilities = await self.capabilities()
        planned: list[dict[str, Any]] = []
        total_estimate = Decimal("0")
        for selection in resolved:
            audit_key = str(selection.get("audit_key", ""))
            if not audit_key:
                raise ValidationFailed("each batch selection needs an audit_key", {"selection": selection})
            definition = self._catalog.get(audit_key, selection.get("audit_version"))
            parameters = selection.get("parameters") or {}
            try:
                plan = self._planner.plan(definition, parameters, capabilities, budget_ceiling_usd=None)
                total_estimate += Decimal(plan.estimated_cost_usd)
                planned.append({"definition": definition, "parameters": parameters, "plan": plan.to_dict(), "unsupported_reason": None, "missing": []})
            except UnsupportedCapability as exc:
                planned.append({"definition": definition, "parameters": parameters, "plan": {"blocked_reason": exc.message, "status": definition.status}, "unsupported_reason": exc.message, "missing": []})
            except CapabilityMissing as exc:
                missing = list(exc.details.get("missing", []))
                planned.append({"definition": definition, "parameters": parameters, "plan": {"missing_capabilities": missing}, "unsupported_reason": exc.message, "missing": missing})

        if budget_ceiling_usd is not None and total_estimate > Decimal(str(budget_ceiling_usd)):
            raise BudgetExceeded(
                f"Batch estimated ${total_estimate} exceeds shared budget ceiling ${budget_ceiling_usd}",
                {"estimated_cost_usd": str(total_estimate), "budget_ceiling_usd": str(budget_ceiling_usd)},
            )

        with self._session_factory() as session:
            batch = BatchRow(
                id=new_id(),
                batch_key=self._next_batch_key(session),
                name=preset_name,
                preset_key=preset_key,
                budget_ceiling_usd=str(budget_ceiling_usd) if budget_ceiling_usd is not None else None,
                execution_order=execution_order,
                state=BatchState.PLANNED.value,
                triggered_by=triggered_by,
            )
            session.add(batch)
            session.flush()
            for item in planned:
                definition = item["definition"]
                state = RunState.UNSUPPORTED.value if item["unsupported_reason"] else RunState.PLANNED.value
                run = RunRow(
                    id=new_id(),
                    run_key=self._next_run_key(session),
                    batch_id=batch.id,
                    audit_key=definition.audit_key,
                    audit_version=definition.version,
                    state=state,
                    execution_mode=definition.execution_mode,
                    parameters=item["parameters"],
                    plan=item["plan"],
                    estimated_cost_usd=str(item["plan"].get("estimated_cost_usd", "0")),
                    budget_ceiling_usd=str(budget_ceiling_usd) if budget_ceiling_usd is not None else None,
                    failure_class="UNSUPPORTED_CAPABILITY" if item["unsupported_reason"] else None,
                    failure_detail=item["unsupported_reason"],
                    finished_at=now() if item["unsupported_reason"] else None,
                    triggered_by=triggered_by,
                )
                session.add(run)
                session.flush()
                self._batch_by_run[run.id] = batch.id
            session.commit()
            session.refresh(batch)
            return batch

    # -- execution -------------------------------------------------------------
    def _set_state(self, session, run: RunRow, target: RunState, *, extra: dict[str, Any] | None = None) -> None:
        current = RunState(run.state)
        if current != target and not can_transition(current, target):
            raise InvalidState(f"illegal run transition {current.value} -> {target.value}", {"run_key": run.run_key})
        run.state = target.value
        if extra:
            for key, value in extra.items():
                setattr(run, key, value)
        session.commit()
        self.publish("state", run.id, {"run_key": run.run_key, "state": target.value})

    async def _ensure_environment(self, session, run: RunRow) -> None:
        if run.environment_id:
            return
        latest = session.scalar(select(EnvironmentRow).order_by(EnvironmentRow.captured_at.desc()).limit(1))
        if latest is None:
            row = await self.probe_environment()
            latest = row
        if latest is not None:
            run.environment_id = latest.id
            session.commit()

    async def _execute(self, run_id: str, token: CancellationToken) -> None:
        started_mono = time.monotonic()
        with self._session_factory() as session:
            run = session.get(RunRow, run_id)
            if run is None:
                raise NotFound(f"run {run_id} not found")
            try:
                definition = self._catalog.get(run.audit_key, run.audit_version)
                handler = HANDLERS.get(run.audit_key)
                if handler is None:
                    if definition.status == "available":
                        raise UnsupportedCapability(f"no handler registered for audit '{run.audit_key}' (implementation pending)", {"audit_key": run.audit_key})
                    raise UnsupportedCapability(definition.blocked_reason or "audit unavailable", {"audit_key": run.audit_key})

                self._set_state(session, run, RunState.PREFLIGHT)
                await self._ensure_environment(session, run)
                self._set_state(session, run, RunState.RUNNING, extra={"started_at": _utcnow()})

                ctx = AuditContext(
                    session=session,
                    run=run,
                    parameters=run.parameters or {},
                    driver=self._driver,
                    runner=self._runner,
                    evidence_store=self._evidence,
                    settings=self._settings,
                    token=token,
                    publish=self.publish,
                )
                result = await handler(ctx)
                session.refresh(run)
                self._set_state(session, run, RunState.COLLECTING)
                run.verification = result
                self._set_state(session, run, RunState.VERIFYING)
                self._set_state(session, run, RunState.SCORING)
                run.actual_cost_usd = "0" if definition.cost_model == "free" else run.actual_cost_usd
                run.duration_ms = (time.monotonic() - started_mono) * 1000.0
                run.finished_at = _utcnow()
                self._set_state(session, run, RunState.COMPLETED)
                self.publish("done", run.id, {"run_key": run.run_key, "state": "COMPLETED"})
            except RunCancelled as exc:
                # Partial evidence was committed by ctx helpers as it was produced.
                try:
                    session.refresh(run)
                except Exception:
                    pass
                run.state = RunState.CANCELLED.value
                run.failure_class = "CANCELLED"
                run.failure_detail = exc.message
                run.finished_at = _utcnow()
                run.duration_ms = (time.monotonic() - started_mono) * 1000.0
                session.commit()
                self.publish("state", run.id, {"run_key": run.run_key, "state": "CANCELLED"})
                self.publish("done", run.id, {"run_key": run.run_key, "state": "CANCELLED"})
            except PeqhError as exc:
                log.warning("run_failed", run_key=run.run_key, code=exc.code, detail=exc.message)
                run.state = RunState.FAILED.value
                run.failure_class = exc.code
                run.failure_detail = exc.message
                run.finished_at = _utcnow()
                run.duration_ms = (time.monotonic() - started_mono) * 1000.0
                session.commit()
                self.publish("state", run.id, {"run_key": run.run_key, "state": "FAILED"})
                self.publish("done", run.id, {"run_key": run.run_key, "state": "FAILED"})
            except Exception as exc:  # never swallow: record and surface
                log.error("run_crashed", run_key=run.run_key, error=f"{type(exc).__name__}: {exc}")
                run.state = RunState.FAILED.value
                run.failure_class = "INTERNAL_ERROR"
                run.failure_detail = f"{type(exc).__name__}: {exc}"
                run.finished_at = _utcnow()
                run.duration_ms = (time.monotonic() - started_mono) * 1000.0
                session.commit()
                self.publish("state", run.id, {"run_key": run.run_key, "state": "FAILED"})
                self.publish("done", run.id, {"run_key": run.run_key, "state": "FAILED"})

    async def start_run(self, run_id: str, *, approved: bool = False, approved_by: str | None = None) -> dict[str, Any]:
        with self._session_factory() as session:
            run = session.get(RunRow, run_id)
            if run is None:
                raise NotFound(f"run {run_id} not found")
            if run.state != RunState.PLANNED.value:
                raise InvalidState(f"run is {run.state}; only PLANNED runs can start", {"run_key": run.run_key, "state": run.state})
            plan = run.plan or {}
            if plan.get("requires_approval") and not approved:
                raise AuthorizationRequired(
                    "This run requires approval (privileged/destructive tier) before it can start",
                    {"run_key": run.run_key, "approval_tier": plan.get("approval_tier")},
                )
            if approved:
                run.plan = {**plan, "approved": True, "approved_by": approved_by or "operator", "approved_at": _utcnow().isoformat()}
                session.commit()
        token = CancellationToken()
        self._tokens[run_id] = token
        task = asyncio.ensure_future(self._execute(run_id, token))
        self._tasks[run_id] = task
        return {"run_id": run_id, "state": "RUNNING (queued)", "approved": approved}

    async def _execute_batch(self, batch_id: str, *, approved: bool, approved_by: str | None) -> None:
        with self._session_factory() as session:
            batch = session.get(BatchRow, batch_id)
            if batch is None:
                return
            batch.state = BatchState.RUNNING.value
            session.commit()
            child_runs = session.scalars(
                select(RunRow).where(RunRow.batch_id == batch_id).order_by(RunRow.created_at, RunRow.run_key)
            ).all()
            child_ids = [r.id for r in child_runs]
        self.publish("state", batch_id, {"batch_id": batch_id, "state": "RUNNING"})

        outcomes: list[str] = []
        for child_id in child_ids:
            if batch_id in self._batch_cancel_requested:
                break
            with self._session_factory() as session:
                child = session.get(RunRow, child_id)
                if child is None:
                    continue
                child_state = child.state
            if child_state == RunState.UNSUPPORTED.value:
                outcomes.append("UNSUPPORTED")
                continue
            if child_state != RunState.PLANNED.value:
                outcomes.append(child_state)
                continue
            self._current_child_by_batch[batch_id] = child_id
            try:
                await self.start_run(child_id, approved=approved, approved_by=approved_by)
                task = self._tasks.get(child_id)
                if task is not None:
                    await task
            except AuthorizationRequired:
                outcomes.append("AUTHORIZATION_REQUIRED")
                continue
            finally:
                self._current_child_by_batch.pop(batch_id, None)
            with self._session_factory() as session:
                child = session.get(RunRow, child_id)
                outcomes.append(child.state if child else "FAILED")

        with self._session_factory() as session:
            batch = session.get(BatchRow, batch_id)
            if batch is None:
                return
            if batch_id in self._batch_cancel_requested:
                batch.state = BatchState.CANCELLED.value
            elif outcomes and all(o == "COMPLETED" for o in outcomes):
                batch.state = BatchState.COMPLETED.value
            elif any(o == "COMPLETED" for o in outcomes):
                batch.state = BatchState.PARTIAL.value
            elif outcomes:
                batch.state = BatchState.FAILED.value
            else:
                batch.state = BatchState.CANCELLED.value
            batch.finished_at = _utcnow()
            session.commit()
            final_state = batch.state
        self.publish("state", batch_id, {"batch_id": batch_id, "state": final_state})
        self.publish("done", batch_id, {"batch_id": batch_id, "state": final_state})

    async def start_batch(self, batch_id: str, *, approved: bool = False, approved_by: str | None = None) -> dict[str, Any]:
        with self._session_factory() as session:
            batch = session.get(BatchRow, batch_id)
            if batch is None:
                raise NotFound(f"batch {batch_id} not found")
            if batch.state != BatchState.PLANNED.value:
                raise InvalidState(f"batch is {batch.state}; only PLANNED batches can start", {"batch_id": batch.batch_key, "state": batch.state})
        self._batch_cancel_requested.discard(batch_id)
        task = asyncio.ensure_future(self._execute_batch(batch_id, approved=approved, approved_by=approved_by))
        self._batch_tasks[batch_id] = task
        return {"batch_id": batch_id, "state": "RUNNING (queued)"}

    # -- cancellation ---------------------------------------------------------
    def cancel_run(self, run_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            run = session.get(RunRow, run_id)
            if run is None:
                raise NotFound(f"run {run_id} not found")
            if run.state in {s.value for s in (RunState.COMPLETED, RunState.FAILED, RunState.CANCELLED, RunState.UNSUPPORTED)}:
                raise InvalidState(f"run already terminal ({run.state})", {"run_key": run.run_key})
            token = self._tokens.get(run_id)
            if token is not None:
                token.request()
                return {"run_id": run_id, "state": "CANCELLING", "run_key": run.run_key}
            # PLANNED but not started: cancel directly.
            run.state = RunState.CANCELLED.value
            run.failure_class = "CANCELLED"
            run.failure_detail = "cancelled before start"
            run.finished_at = _utcnow()
            session.commit()
            self.publish("state", run_id, {"run_key": run.run_key, "state": "CANCELLED"})
            return {"run_id": run_id, "state": "CANCELLED", "run_key": run.run_key}

    def cancel_batch(self, batch_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            batch = session.get(BatchRow, batch_id)
            if batch is None:
                raise NotFound(f"batch {batch_id} not found")
            if batch.state in {BatchState.COMPLETED.value, BatchState.PARTIAL.value, BatchState.FAILED.value, BatchState.CANCELLED.value}:
                raise InvalidState(f"batch already terminal ({batch.state})", {"batch_id": batch.batch_key})
        self._batch_cancel_requested.add(batch_id)
        child_id = self._current_child_by_batch.get(batch_id)
        if child_id:
            token = self._tokens.get(child_id)
            if token is not None:
                token.request()
        return {"batch_id": batch_id, "state": "CANCELLING"}
