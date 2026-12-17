"""Phase 2/4/5/6 deterministic handlers: runtime benchmarks, version probe,
checkpoint inspection, hooks validation, retrieval benchmark, memory health,
context utilization, regression comparison, anomaly scan.
All free, no LLM. Metered handlers live in handlers3.py.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import yaml
from sqlalchemy import select

from peqh.adapters.environment import transcript_dir
from peqh.config import Settings
from peqh.domain.finding import Classification, Severity
from peqh.errors import ValidationFailed
from peqh.evaluation import memory_health, retrieval as retrieval_eval
from peqh.evaluation.hooks_check import validate_hooks_file
from peqh.services.handlers import AuditContext, _check
from peqh.services.planner import Estimator, zero_cost_with
from peqh.services.regression import compare_metric_maps
from peqh.storage.models import ExecutionRow, MetricRow, RunRow

Verification = dict[str, Any]


def _resolve_repo_path(ctx: AuditContext, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ctx.settings.repo_root / path


async def handle_runtime_benchmark(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("runtime-benchmark")
    repeats = int(ctx.parameters.get("repeats", 5))
    repeats = max(1, min(repeats, 20))
    durations: list[float] = []
    outputs: list[str] = []
    for i in range(repeats):
        ctx.check_cancelled()
        start = time.monotonic()
        try:
            out = await ctx.driver.version(cancel_token=ctx.token)
        except Exception as exc:
            ctx.finding(
                title=f"runtime-benchmark repetition {i + 1} failed",
                module="M05", severity=Severity.MEDIUM.value,
                classification=Classification.TEST_INFRASTRUCTURE_FAILURE.value,
                execution_id=ex.id,
                expected_behavior="puku-cli --version succeeds",
                actual_behavior=f"{type(exc).__name__}: {exc}",
            )
            continue
        durations.append((time.monotonic() - start) * 1000.0)
        outputs.append(out)
    ctx.artifact("runtime-start-series.json", json.dumps({"repeats": durations, "version_output": outputs[:1]}, indent=2), content_type="application/json", execution_id=ex.id)
    checks = [_check("repeats>=3", len(durations) >= 3, ">=3", len(durations))]
    passed = checks[0]["passed"]
    if durations:
        ctx.metric("runtime.start_median_ms", statistics.median(durations), unit="ms", execution_id=ex.id)
        ctx.metric("runtime.start_min_ms", min(durations), unit="ms", execution_id=ex.id)
        ctx.metric("runtime.start_max_ms", max(durations), unit="ms", execution_id=ex.id)
        ctx.metric("runtime.start_samples", len(durations), execution_id=ex.id)
        checks.append(_check("all_repeats_succeeded", len(durations) == repeats, repeats, len(durations)))
        passed = passed and len(durations) == repeats
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "durations_ms": durations})
    return {"passed": passed, "checks": checks}


async def handle_memory_growth(ctx: AuditContext) -> Verification:
    import psutil

    ex = ctx.begin_execution("memory-growth-check")
    workload = ctx.parameters.get("workload_argv") or __import__("shlex").split(str(ctx.parameters.get("workload", "sleep 6")))
    max_seconds = float(ctx.parameters.get("max_seconds", 15))
    interval = float(ctx.parameters.get("sample_interval_seconds", 0.5))
    proc = subprocess.Popen(list(workload), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    samples: list[dict[str, Any]] = []
    start = time.monotonic()
    try:
        while proc.poll() is None:
            ctx.check_cancelled()
            elapsed = time.monotonic() - start
            if elapsed > max_seconds:
                break
            rss_mb = 0.0
            try:
                main = psutil.Process(proc.pid)
                total = main.memory_info().rss
                for kid in main.children(recursive=True):
                    try:
                        total += kid.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                rss_mb = total / (1024 * 1024)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            samples.append({"t_s": round(elapsed, 3), "rss_mb": round(rss_mb, 3)})
            await asyncio.sleep(interval)
    finally:
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)

    slope = 0.0
    if len(samples) >= 2:
        xs = [s["t_s"] for s in samples]
        ys = [s["rss_mb"] for s in samples]
        mx, my = statistics.mean(xs), statistics.mean(ys)
        denom = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom if denom else 0.0
    ctx.artifact("memory-growth-samples.json", json.dumps({"workload": workload, "exit_code": proc.returncode, "samples": samples, "slope_mb_per_s": slope}, indent=2), content_type="application/json", execution_id=ex.id)
    ctx.metric("memory.growth_slope_mb_per_s", slope, unit="MB/s", execution_id=ex.id)
    ctx.metric("memory.samples", len(samples), execution_id=ex.id)
    if samples:
        ctx.metric("memory.rss_start_mb", samples[0]["rss_mb"], unit="MB", execution_id=ex.id)
        ctx.metric("memory.rss_end_mb", samples[-1]["rss_mb"], unit="MB", execution_id=ex.id)
    checks = [_check("samples>=5", len(samples) >= 5, ">=5", len(samples))]
    if slope > 0.5:
        ctx.finding(
            title=f"RSS growth slope {slope:.3f} MB/s over {samples[-1]['t_s'] if samples else 0:.1f}s — inconclusive, longer series required",
            module="M05", severity=Severity.LOW.value, classification=Classification.INCONCLUSIVE.value,
            expected_behavior="Stable RSS over the workload (slope near 0)",
            actual_behavior=f"slope={slope:.3f} MB/s, start={samples[0]['rss_mb'] if samples else '?'} MB, end={samples[-1]['rss_mb'] if samples else '?'} MB",
            reproduction_steps="re-run memory-growth-check with a longer workload",
            execution_id=ex.id,
        )
    passed = checks[0]["passed"]
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "note": "slope over a short series is NOT a leak conclusion"})
    return {"passed": passed, "checks": checks}


async def handle_version_probe(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("version-probe")
    versions_dir = Path.home() / ".local" / "share" / "puku-cli" / "versions"
    entries = sorted(p for p in versions_dir.iterdir()) if versions_dir.exists() else []
    results: list[dict[str, Any]] = []
    for entry in entries:
        ctx.check_cancelled()
        binary: Path | None = None
        if entry.is_file() and os.access(entry, os.X_OK):
            binary = entry
        elif entry.is_dir():
            for candidate in entry.rglob("puku-cli"):
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    binary = candidate
                    break
        record: dict[str, Any] = {"entry": entry.name, "binary": str(binary) if binary else None}
        if binary is not None:
            result = await ctx.runner.run([str(binary), "--version"], timeout_s=15, cancel_token=ctx.token)
            record["exit_code"] = result.exit_code
            record["version_line"] = (result.stdout or result.stderr).strip().splitlines()[:1]
        results.append(record)
    probed = [r for r in results if r.get("binary")]
    ctx.artifact("versions-probed.json", json.dumps(results, indent=2), content_type="application/json", execution_id=ex.id)
    ctx.metric("versions.entries", len(entries), execution_id=ex.id)
    ctx.metric("versions.probed", len(probed), execution_id=ex.id)
    checks = [_check("versions_probed>=1", len(probed) >= 1, ">=1", len(probed))]
    passed = checks[0]["passed"]
    if not entries:
        ctx.finding(
            title="No installed puku-cli versions found under ~/.local/share/puku-cli/versions",
            module="M06", severity=Severity.LOW.value, classification=Classification.ENVIRONMENTAL_ISSUE.value,
            execution_id=ex.id,
        )
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "results": results})
    return {"passed": passed, "checks": checks}


async def handle_checkpoint_inspect(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("checkpoint-inspect")
    directory = Path.home() / ".puku-cli" / "file-history"
    if not directory.exists():
        ctx.finding(
            title="file-history checkpoint store not found",
            module="M06", severity=Severity.LOW.value, classification=Classification.ENVIRONMENTAL_ISSUE.value,
            expected_behavior="~/.puku-cli/file-history with per-session snapshots",
            actual_behavior="directory missing",
            execution_id=ex.id,
        )
        ctx.finish_execution(ex, verification_passed=False, verification_detail={"checks": [_check("file_history_exists", False, True, False)]})
        return {"passed": False, "checks": [_check("file_history_exists", False, True, False)]}
    session_dirs = [p for p in directory.iterdir() if p.is_dir()]
    files = [p for p in directory.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files[:5000])
    summary = {"sessions": len(session_dirs), "files": len(files), "total_bytes_sampled": total_bytes, "note": "size sampled over first 5000 files"}
    ctx.artifact("checkpoint-summary.json", json.dumps(summary, indent=2), content_type="application/json", execution_id=ex.id)
    ctx.metric("checkpoint.sessions", len(session_dirs), execution_id=ex.id)
    ctx.metric("checkpoint.files", len(files), execution_id=ex.id)
    checks = [_check("file_history_exists", True, True, True)]
    ctx.finish_execution(ex, verification_passed=True, verification_detail={"checks": checks, "summary": summary})
    return {"passed": True, "checks": checks}


async def handle_hooks_validate(ctx: AuditContext) -> Verification:
    scan_dir = _resolve_repo_path(ctx, str(ctx.parameters.get("scan_dir", "fixtures/hooks")))
    expectations: dict[str, str] = {}
    exp = scan_dir / "expectations.yaml"
    if exp.exists():
        raw = yaml.safe_load(exp.read_text(encoding="utf-8")) or {}
        expectations = {str(k): str(v) for k, v in (raw.get("expectations") or {}).items()}
    files = sorted(scan_dir.glob("*.json")) if scan_dir.exists() else []
    results: list[dict[str, Any]] = []
    mismatches = 0
    for file in files:
        ctx.check_cancelled()
        violations = validate_hooks_file(file)
        actual = "valid" if not violations else "invalid"
        expected = expectations.get(file.name)
        matched = expected is None or expected == actual
        if not matched:
            mismatches += 1
            ctx.finding(
                title=f"Hooks config verdict mismatch ({file.name}): expected {expected}, got {actual}",
                module="M06", severity=Severity.MEDIUM.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"hooks config {expected}",
                actual_behavior=f"violations: {violations}",
                execution_id=None,
            )
        results.append({"file": file.name, "expected": expected, "actual": actual, "violations": violations})
    ctx.artifact("hooks-validation.json", json.dumps(results, indent=2), content_type="application/json")
    ctx.metric("hooks.files", len(files))
    ctx.metric("hooks.mismatches", mismatches)
    checks = [_check("hooks_files>=1", len(files) >= 1, ">=1", len(files)), _check("mismatches==0", mismatches == 0, 0, mismatches)]
    passed = mismatches == 0 and len(files) >= 1
    return {"passed": passed, "checks": checks}


async def handle_retrieval(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("retrieval-benchmark")
    dataset_name = Path(str(ctx.parameters.get("dataset", "v1"))).name
    k = int(ctx.parameters.get("k", 5))
    dataset_path = ctx.settings.repo_root / "datasets" / "retrieval" / f"{dataset_name}.yaml"
    if not dataset_path.exists():
        raise ValidationFailed(f"retrieval dataset '{dataset_name}' not found", {"dataset": dataset_name})
    data = yaml.safe_load(dataset_path.read_text(encoding="utf-8")) or {}
    questions = data.get("questions") or []
    corpus_files = sorted((ctx.settings.repo_root / "backend" / "peqh").rglob("*.py"))
    index = retrieval_eval.build_index(corpus_files)
    results = retrieval_eval.score_questions(
        index,
        questions,
        k=k,
        to_corpus_path=lambda rel: str(ctx.settings.repo_root / rel),
    )
    ctx.artifact(
        "retrieval-results.json",
        json.dumps({"dataset": dataset_name, "k": k, "dataset_size": len(questions), "corpus_files": len(corpus_files), "results": results}, indent=2),
        content_type="application/json",
        execution_id=ex.id,
    )
    ctx.metric("retrieval.dataset_size", len(questions), execution_id=ex.id)
    sufficient = len(questions) >= 20
    checks = [
        _check("dataset_size>=20", sufficient, ">=20", len(questions)),
        _check("all_questions_ranked", len(results) == len(questions), len(questions), len(results)),
    ]
    if sufficient and results:
        mean_p = statistics.mean(r["precision_at_k"] for r in results)
        mean_r = statistics.mean(r["recall_at_k"] for r in results)
        mean_mrr = statistics.mean(r["reciprocal_rank"] for r in results)
        ctx.metric("retrieval.precision_at_k", round(mean_p, 4), execution_id=ex.id)
        ctx.metric("retrieval.recall_at_k", round(mean_r, 4), execution_id=ex.id)
        ctx.metric("retrieval.mrr", round(mean_mrr, 4), execution_id=ex.id)
        checks.append(_check("mrr_computed", mean_mrr > 0, ">0", round(mean_mrr, 4)))
    elif not sufficient:
        ctx.finding(
            title=f"INSUFFICIENT_DATA: retrieval dataset has {len(questions)} labelled questions (<20 minimum)",
            module="M03", severity=Severity.MEDIUM.value, classification=Classification.INCONCLUSIVE.value,
            expected_behavior=">=20 labelled questions before reporting Precision@K/Recall@K/MRR",
            actual_behavior=f"dataset_size={len(questions)}",
            execution_id=ex.id,
        )
    passed = sufficient and len(results) == len(questions)
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "note": "reference keyword retriever baseline, not Puku internal retrieval"})
    return {"passed": passed, "checks": checks}


async def handle_memory_health(ctx: AuditContext) -> Verification:
    scan_dir = _resolve_repo_path(ctx, str(ctx.parameters.get("scan_dir", "fixtures/memory/mixed")))
    report = memory_health.scan_memory_dir(scan_dir)
    ex = ctx.begin_execution("memory-health-check")
    ctx.artifact("memory-health.json", json.dumps(report, indent=2), content_type="application/json", execution_id=ex.id)
    issues = report["issues"]
    by_type: dict[str, int] = {}
    for issue in issues:
        by_type[issue["type"]] = by_type.get(issue["type"], 0) + 1
        ctx.finding(
            title=f"Memory issue ({issue['type']}): {issue.get('path', issue['file'])}",
            module="M03", severity=issue["severity"], classification=Classification.SUSPECTED_DEFECT.value,
            description=issue["detail"],
            expected_behavior="Memory file without duplicates/contradictions/stale entries",
            actual_behavior=issue["detail"],
            reproduction_steps=f"review {issue.get('path', issue['file'])} lines {issue.get('lines')}",
            execution_id=ex.id,
        )
    ctx.metric("memory.files_scanned", report["files_scanned"], execution_id=ex.id)
    ctx.metric("memory.issues", report["issue_count"], execution_id=ex.id)
    ctx.metric("memory.duplicates", by_type.get("duplicate", 0), execution_id=ex.id)
    ctx.metric("memory.contradictions", by_type.get("possible_contradiction", 0), execution_id=ex.id)
    ctx.metric("memory.stale", by_type.get("stale_entry", 0), execution_id=ex.id)
    checks = [_check("files_scanned>=1", report["files_scanned"] >= 1, ">=1", report["files_scanned"])]
    passed = checks[0]["passed"]
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "note": "recommendations only — memory is never auto-modified"})
    return {"passed": passed, "checks": checks}


async def handle_context_utilization(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("context-utilization")
    rows = ctx.session.scalars(
        select(ExecutionRow).where(ExecutionRow.input_tokens.is_not(None)).order_by(ExecutionRow.finished_at)
    ).all()
    with_tokens = [r for r in rows if (r.input_tokens or 0) + (r.output_tokens or 0) > 0]
    verified = [r for r in with_tokens if r.verification_passed is True]
    ctx.metric("context.executions_with_usage", len(with_tokens), execution_id=ex.id)
    checks = [_check("executions_with_usage>=1", len(with_tokens) >= 1, ">=1", len(with_tokens))]
    if with_tokens:
        total_tokens = sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in with_tokens)
        ctx.metric("context.tokens_per_execution", total_tokens / len(with_tokens), execution_id=ex.id)
        ctx.metric("context.verified_rate_with_usage", len(verified) / len(with_tokens) if with_tokens else 0.0, execution_id=ex.id)
        if verified:
            verified_tokens = sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in verified)
            ctx.metric("context.tokens_per_verified_task", verified_tokens / len(verified), execution_id=ex.id)
    else:
        ctx.finding(
            title="No executions with token usage recorded yet",
            module="M03", severity=Severity.LOW.value, classification=Classification.INCONCLUSIVE.value,
            description="Phase 3 metered audits record token usage. Token consumption is not context quality.",
            execution_id=ex.id,
        )
    passed = checks[0]["passed"]
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "note": "token consumption is not context quality"})
    return {"passed": passed, "checks": checks}


def _latest_metric_map(session, run_id: str) -> dict[str, float]:
    rows = session.scalars(select(MetricRow).where(MetricRow.run_id == run_id).order_by(MetricRow.recorded_at)).all()
    out: dict[str, float] = {}
    for row in rows:
        if row.value_num is not None:
            out[row.metric_key] = float(row.value_num)
    return out


async def handle_regression_compare(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("regression-compare")
    baseline_key = str(ctx.parameters.get("baseline_run_key", ""))
    if not baseline_key:
        raise ValidationFailed("regression-compare requires baseline_run_key")
    baseline_run = ctx.session.scalar(select(RunRow).where(RunRow.run_key == baseline_key).limit(1))
    if baseline_run is None:
        raise ValidationFailed(f"baseline run '{baseline_key}' not found", {"baseline_run_key": baseline_key})
    candidate_key = ctx.parameters.get("candidate_run_key")
    if candidate_key:
        candidate_run = ctx.session.scalar(select(RunRow).where(RunRow.run_key == str(candidate_key)).limit(1))
    else:
        candidate_run = ctx.session.scalar(
            select(RunRow).where(RunRow.audit_key == baseline_run.audit_key, RunRow.state == "COMPLETED", RunRow.id != baseline_run.id)
            .order_by(RunRow.created_at.desc()).limit(1)
        )
    if candidate_run is None:
        ctx.finding(
            title="No candidate run available for regression comparison",
            module="M06", severity=Severity.LOW.value, classification=Classification.INCONCLUSIVE.value,
            execution_id=ex.id,
        )
        ctx.finish_execution(ex, verification_passed=False, verification_detail={"checks": [_check("candidate_found", False, True, False)]})
        return {"passed": False, "checks": [_check("candidate_found", False, True, False)]}

    rows = compare_metric_maps(_latest_metric_map(ctx.session, baseline_run.id), _latest_metric_map(ctx.session, candidate_run.id))
    breaches = [r for r in rows if r["breach"]]
    ctx.artifact(
        "regression-compare.json",
        json.dumps({"baseline": baseline_run.run_key, "candidate": candidate_run.run_key, "audit": baseline_run.audit_key, "rows": rows}, indent=2),
        content_type="application/json", execution_id=ex.id,
    )
    for breach in breaches:
        ctx.finding(
            title=f"Metric drift beyond tolerance: {breach['metric']} {breach['baseline']} -> {breach['candidate']}",
            module="M06", severity=Severity.MEDIUM.value, classification=Classification.INCONCLUSIVE.value,
            description=breach["note"] + ". Not labelled a regression until expected behaviour is validated by a human.",
            expected_behavior=f"baseline {breach['baseline']}",
            actual_behavior=f"candidate {breach['candidate']}",
            reproduction_steps=f"compare runs {baseline_run.run_key} vs {candidate_run.run_key} (regression-compare audit)",
            execution_id=ex.id,
        )
    ctx.metric("regression.breaches", len(breaches), execution_id=ex.id)
    ctx.metric("regression.metrics_compared", len(rows), execution_id=ex.id)
    checks = [_check("candidate_found", True, True, candidate_run.run_key), _check("breaches==0", len(breaches) == 0, 0, len(breaches))]
    passed = len(breaches) == 0
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks})
    return {"passed": passed, "checks": checks}


async def handle_anomaly_scan(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("anomaly-scan")
    metric_key = str(ctx.parameters.get("metric_key", "runtime.rss_peak_mb"))
    limit = int(ctx.parameters.get("limit", 50))
    rows = ctx.session.scalars(
        select(MetricRow).where(MetricRow.metric_key == metric_key, MetricRow.value_num.is_not(None))
        .order_by(MetricRow.recorded_at.desc()).limit(limit)
    ).all()
    values = [float(r.value_num) for r in reversed(rows)]
    ctx.metric("anomaly.samples", len(values), execution_id=ex.id)
    checks = [_check("samples>=5", len(values) >= 5, ">=5", len(values))]
    if len(values) < 5:
        ctx.finding(
            title=f"Insufficient history for anomaly scan of {metric_key} ({len(values)} samples)",
            module="M05", severity=Severity.LOW.value, classification=Classification.INCONCLUSIVE.value,
            execution_id=ex.id,
        )
        ctx.finish_execution(ex, verification_passed=False, verification_detail={"checks": checks})
        return {"passed": False, "checks": checks}
    mean = statistics.mean(values)
    stdev = statistics.pstdev(values)
    latest = values[-1]
    zscore = ((latest - mean) / stdev) if stdev > 0 else 0.0
    ctx.metric("anomaly.mean", mean, execution_id=ex.id)
    ctx.metric("anomaly.zscore_latest", round(zscore, 3), execution_id=ex.id)
    if abs(zscore) > 3:
        ctx.finding(
            title=f"Anomaly candidate in {metric_key}: latest {latest} is {zscore:.2f} sigma from mean {mean:.3f} (n={len(values)})",
            module="M05", severity=Severity.MEDIUM.value, classification=Classification.INCONCLUSIVE.value,
            description="Statistical candidate only — not a confirmed regression.",
            execution_id=ex.id,
        )
    ctx.finish_execution(ex, verification_passed=True, verification_detail={"checks": checks, "mean": mean, "stdev": stdev, "zscore_latest": zscore})
    return {"passed": True, "checks": checks}


HANDLERS2: dict[str, Callable[[AuditContext], Any]] = {
    "runtime-benchmark": handle_runtime_benchmark,
    "memory-growth-check": handle_memory_growth,
    "version-probe": handle_version_probe,
    "checkpoint-inspect": handle_checkpoint_inspect,
    "hooks-config-validate": handle_hooks_validate,
    "retrieval-benchmark": handle_retrieval,
    "memory-health-check": handle_memory_health,
    "context-utilization": handle_context_utilization,
    "regression-compare": handle_regression_compare,
    "anomaly-scan": handle_anomaly_scan,
}


def build_estimators2() -> dict[str, Estimator]:
    return {
        "runtime-benchmark": zero_cost_with(60.0),
        "memory-growth-check": zero_cost_with(20.0),
        "version-probe": zero_cost_with(30.0),
        "checkpoint-inspect": zero_cost_with(10.0),
        "hooks-config-validate": zero_cost_with(5.0),
        "retrieval-benchmark": zero_cost_with(30.0),
        "memory-health-check": zero_cost_with(5.0),
        "context-utilization": zero_cost_with(10.0),
        "regression-compare": zero_cost_with(5.0),
        "anomaly-scan": zero_cost_with(5.0),
    }
