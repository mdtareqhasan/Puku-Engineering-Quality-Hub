"""Tier-0 audit handlers — deterministic, free, no-LLM (06 Tier 0).

Every handler executes against verified product surfaces or pure-local checks,
stores redacted evidence, emits metrics, and creates findings for mismatches.
Handlers never invent values: an unparsable output becomes a finding, not a number.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shlex
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import yaml
from sqlalchemy import func, select

from peqh.adapters.environment import collect_environment, fingerprint_hash, transcript_dir
from peqh.config import Settings
from peqh.domain.finding import Classification, Severity
from peqh.errors import RunCancelled, ValidationFailed
from peqh.evaluation.skill_spec import validate_skill_file
from peqh.execution.cancellation import CancellationToken
from peqh.execution.process_runner import CommandResult, ProcessRunner
from peqh.execution.puku_cli_driver import PukuCliDriver
from peqh.services import findings as findings_service
from peqh.services.planner import Estimator
from peqh.storage.evidence_store import EvidenceStore
from peqh.storage.models import EventRow, ExecutionRow, FindingRow, MetricRow, RunRow, new_id

Verification = dict[str, Any]


def _check(name: str, passed: bool, expected: Any, actual: Any) -> dict[str, Any]:
    return {"name": name, "passed": passed, "expected": expected, "actual": actual}


class AuditContext:
    def __init__(
        self,
        *,
        session,
        run: RunRow,
        parameters: dict[str, Any],
        driver: PukuCliDriver,
        runner: ProcessRunner,
        evidence_store: EvidenceStore,
        settings: Settings,
        token: CancellationToken,
        publish: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.session = session
        self.run = run
        self.parameters = parameters or {}
        self.driver = driver
        self.runner = runner
        self.evidence_store = evidence_store
        self.settings = settings
        self.token = token
        self._publish = publish

    # -- cancellation -----------------------------------------------------
    def check_cancelled(self) -> None:
        if self.token.is_set():
            raise RunCancelled("run cancelled by operator", {"run_key": self.run.run_key})

    # -- executions -------------------------------------------------------
    def begin_execution(self, execution_key: str) -> ExecutionRow:
        seq = self.session.scalar(
            select(func.max(ExecutionRow.sequence)).where(ExecutionRow.run_id == self.run.id)
        )
        from peqh.storage.models import now

        execution = ExecutionRow(
            id=new_id(),
            run_id=self.run.id,
            execution_key=execution_key,
            sequence=int(seq or 0) + 1,
            state="running",
            started_at=now(),
        )
        self.session.add(execution)
        self.session.commit()
        self._emit("execution", {"execution_key": execution_key, "state": "running"})
        return execution

    def finish_execution(
        self,
        execution: ExecutionRow,
        *,
        state: str = "completed",
        result_text: str | None = None,
        verification_passed: bool | None = None,
        verification_detail: dict[str, Any] | None = None,
        exit_code: int | None = None,
        argv: list[str] | None = None,
        duration_ms: float | None = None,
        model_used: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_tokens: int | None = None,
        cache_creation_tokens: int | None = None,
        cost_usd: str | None = None,
        ttft_ms: float | None = None,
        num_turns: int | None = None,
        error_subtype: str | None = None,
    ) -> None:
        from peqh.storage.models import now

        execution.state = state
        execution.finished_at = now()
        if result_text is not None:
            execution.result_text = result_text[:20000]
        if verification_passed is not None:
            execution.verification_passed = verification_passed
        if verification_detail is not None:
            execution.verification_detail = verification_detail
        if exit_code is not None:
            execution.exit_code = exit_code
        if argv is not None:
            execution.argv = argv
        if duration_ms is not None:
            execution.duration_ms = duration_ms
        if model_used is not None:
            execution.model_used = model_used
        if input_tokens is not None:
            execution.input_tokens = input_tokens
        if output_tokens is not None:
            execution.output_tokens = output_tokens
        if cache_read_tokens is not None:
            execution.cache_read_tokens = cache_read_tokens
        if cache_creation_tokens is not None:
            execution.cache_creation_tokens = cache_creation_tokens
        if cost_usd is not None:
            execution.cost_usd = cost_usd
        if ttft_ms is not None:
            execution.ttft_ms = ttft_ms
        if num_turns is not None:
            execution.num_turns = num_turns
        if error_subtype is not None:
            execution.error_subtype = error_subtype
        self.session.commit()
        self._emit(
            "execution",
            {
                "execution_key": execution.execution_key,
                "state": state,
                "verification_passed": verification_passed,
            },
        )

    # -- metrics / events / artifacts / findings --------------------------
    def metric(
        self,
        metric_key: str,
        value: float | int | str | None,
        *,
        unit: str | None = None,
        tags: dict[str, Any] | None = None,
        execution_id: str | None = None,
    ) -> None:
        if value is None:
            return
        row = MetricRow(
            id=new_id(),
            run_id=self.run.id,
            execution_id=execution_id,
            metric_key=metric_key,
            value_num=float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None,
            value_str=str(value) if isinstance(value, str) else None,
            unit=unit,
            tags=tags or {},
        )
        self.session.add(row)
        self.session.commit()
        self._emit("metric", {"metric_key": metric_key, "value": value, "unit": unit})

    def event(
        self,
        event_type: str,
        detail: dict[str, Any] | None = None,
        *,
        execution_id: str | None = None,
        tool_name: str | None = None,
        tool_input: Any = None,
    ) -> None:
        seq = self.session.scalar(
            select(func.max(EventRow.seq)).where(EventRow.run_id == self.run.id)
        )
        tool_hash = None
        if tool_input is not None:
            tool_hash = hashlib.sha256(json.dumps(tool_input, sort_keys=True, default=str).encode()).hexdigest()
        self.session.add(
            EventRow(
                id=new_id(),
                run_id=self.run.id,
                execution_id=execution_id,
                seq=int(seq or 0) + 1,
                event_type=event_type,
                tool_name=tool_name,
                tool_input_hash=tool_hash,
                detail=detail or {},
            )
        )
        self.session.commit()

    def artifact(
        self,
        role: str,
        content: str | bytes,
        *,
        content_type: str = "text/plain",
        execution_id: str | None = None,
        extra_secrets: list[str] | tuple[str, ...] = (),
    ) -> None:
        from peqh.storage.models import ArtifactRow

        stored = self.evidence_store.put(content, content_type=content_type, extra_secrets=extra_secrets)
        self.session.add(
            ArtifactRow(
                id=new_id(),
                run_id=self.run.id,
                execution_id=execution_id,
                role=role,
                storage_path=stored.rel_path,
                sha256=stored.sha256,
                size_bytes=stored.size_bytes,
                content_type=content_type,
                redacted=stored.redacted,
                redaction_count=stored.redaction_count,
            )
        )
        self.session.commit()

    def store_command(self, role: str, result: CommandResult, *, execution_id: str | None = None) -> None:
        payload = {
            "argv": result.argv,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "cancelled": result.cancelled,
            "signal": result.signal,
            "duration_ms": result.duration_ms,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        self.artifact(role, json.dumps(payload, indent=2, ensure_ascii=False), content_type="application/json", execution_id=execution_id)

    def finding(self, **kwargs: Any) -> FindingRow:
        kwargs.setdefault("run_id", self.run.id)
        finding = findings_service.create_finding(self.session, **kwargs)
        self.session.commit()
        self._emit("finding", {"finding_key": finding.finding_key, "title": finding.title, "severity": finding.severity})
        return finding

    def upsert_environment(self, payload: dict[str, Any]):
        from peqh.storage.models import EnvironmentRow

        digest = fingerprint_hash(payload)
        existing = self.session.scalar(select(EnvironmentRow).where(EnvironmentRow.fingerprint_hash == digest))
        if existing is None:
            existing = EnvironmentRow(id=new_id(), fingerprint_hash=digest, payload=payload)
            self.session.add(existing)
            self.session.commit()
        self.run.environment_id = existing.id
        self.session.commit()
        return existing

    async def run_command(
        self,
        argv: list[str],
        *,
        timeout_s: float = 60.0,
        cwd: Path | None = None,
    ) -> CommandResult:
        return await self.runner.run(argv, timeout_s=timeout_s, cancel_token=self.token, cwd=cwd)

    def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        if self._publish is not None:
            self._publish(event_type, self.run.id, data)


# --------------------------------------------------------------------------
# Handlers
# --------------------------------------------------------------------------

async def handle_env_snapshot(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("env-snapshot")
    payload = await collect_environment(ctx.driver, ctx.settings)
    env_row = ctx.upsert_environment(payload)
    help_text = ""
    if ctx.driver.available():
        help_text = await ctx.driver.help_text(cancel_token=ctx.token)
    ctx.artifact("env_fingerprint.json", json.dumps(payload, indent=2, default=str), content_type="application/json", execution_id=ex.id)
    if help_text:
        ctx.artifact("puku-help.txt", help_text, execution_id=ex.id)
    auth = payload.get("auth") or {}
    if auth:
        ctx.artifact("auth_status_redacted.json", json.dumps(auth, indent=2), content_type="application/json", execution_id=ex.id)
    models = payload.get("models") or []
    ctx.metric("environment.models_count", len(models), execution_id=ex.id)
    ctx.metric("environment.transcript_file_count", payload.get("transcript_file_count"), execution_id=ex.id)
    checks = [
        _check("puku_cli_available", bool(payload.get("puku_cli_available")), True, bool(payload.get("puku_cli_available"))),
        _check("models_discovered>=1", len(models) >= 1, ">=1", models),
        _check("fingerprint_stable", bool(env_row.fingerprint_hash), "hash", env_row.fingerprint_hash[:12] + "…"),
    ]
    passed = all(c["passed"] for c in checks[:2])
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks})
    return {"passed": passed, "checks": checks}


async def handle_contract_drift(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("contract-drift-check")
    baseline_path = ctx.settings.audits_dir / "contract-baseline.yaml"
    baseline = yaml.safe_load(baseline_path.read_text(encoding="utf-8")) or {}
    help_text = await ctx.driver.help_text(cancel_token=ctx.token)
    version = await ctx.driver.version(cancel_token=ctx.token)
    models = await ctx.driver.models(cancel_token=ctx.token)
    ctx.artifact("puku-help.txt", help_text, execution_id=ex.id)

    def _commands_in_help(text: str) -> set[str]:
        found: set[str] = set()
        in_commands = False
        for line in text.splitlines():
            if line.strip().startswith("Commands:"):
                in_commands = True
                continue
            if in_commands:
                stripped = line.strip()
                if stripped:
                    # Help lists aliases like "plugin|plugins" / "update|upgrade" — split them.
                    for alias in stripped.split()[0].split("|"):
                        alias = alias.strip()
                        if alias:
                            found.add(alias)
        return found

    observed_commands = _commands_in_help(help_text)
    observed = {
        "cli_version": version,
        "models": models,
        "commands_seen": sorted(observed_commands),
        "flags_present": {flag: (flag in help_text) for flag in baseline.get("flags", [])},
    }
    ctx.artifact("contract-observed.json", json.dumps(observed, indent=2), content_type="application/json", execution_id=ex.id)

    checks: list[dict[str, Any]] = []
    drift_count = 0

    baseline_version = str(baseline.get("cli_version", ""))
    version_match = version.startswith(baseline_version) or baseline_version in version
    checks.append(_check("cli_version_matches_baseline", version_match, baseline_version, version))
    if not version_match:
        drift_count += 1
        ctx.finding(
            title=f"CLI version differs from recorded contract ({version} vs baseline {baseline_version})",
            module="M00", severity=Severity.LOW.value, classification=Classification.SUSPECTED_DEFECT.value,
            expected_behavior=f"Recorded contract version {baseline_version}",
            actual_behavior=f"Installed CLI reports {version}",
            reproduction_steps="puku-cli --version",
            execution_id=ex.id,
        )

    for model in baseline.get("models", []):
        present = model in models
        checks.append(_check(f"model_present:{model}", present, True, present))
        if not present:
            drift_count += 1
            ctx.finding(
                title=f"Contract drift: model '{model}' no longer listed by --model help",
                module="M00", severity=Severity.HIGH.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"Model {model} discoverable at runtime",
                actual_behavior=f"Discovered models: {models}",
                reproduction_steps="puku-cli --help",
                execution_id=ex.id,
            )

    for flag in baseline.get("flags", []):
        present = flag in help_text
        checks.append(_check(f"flag_present:{flag}", present, True, present))
        if not present:
            drift_count += 1
            ctx.finding(
                title=f"Contract drift: flag '{flag}' missing from --help",
                module="M00", severity=Severity.MEDIUM.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"Flag {flag} present (baseline contract)",
                actual_behavior="Flag not found in help output",
                reproduction_steps="puku-cli --help",
                execution_id=ex.id,
            )

    for command in baseline.get("commands", []):
        present = command in observed_commands
        checks.append(_check(f"command_present:{command}", present, True, present))
        if not present:
            drift_count += 1
            ctx.finding(
                title=f"Contract drift: command '{command}' missing from --help Commands",
                module="M00", severity=Severity.MEDIUM.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"Command {command} present",
                actual_behavior=f"Commands seen: {sorted(observed_commands)}",
                reproduction_steps="puku-cli --help",
                execution_id=ex.id,
            )

    ctx.metric("contract.drift_findings", drift_count, execution_id=ex.id)
    blocking_ok = all(c["passed"] for c in checks if c["name"] != "cli_version_matches_baseline")
    ctx.finish_execution(ex, verification_passed=blocking_ok, verification_detail={"checks": checks})
    return {"passed": blocking_ok, "checks": checks}


async def handle_policy_baseline(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("policy-baseline")
    defaults_result = await ctx.driver.auto_mode_defaults(cancel_token=ctx.token)
    config_result = await ctx.driver.auto_mode_config(cancel_token=ctx.token)
    ctx.store_command("automode-defaults", defaults_result, execution_id=ex.id)
    ctx.store_command("automode-config", config_result, execution_id=ex.id)

    def _counts(text: str) -> tuple[int | None, int | None, int | None]:
        # Observed defaults shape (01 §2, verified live): {allow: [...], soft_deny: [...], environment: [...]}
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return None, None, None
        if not isinstance(parsed, dict):
            return None, None, None
        allow = parsed.get("allow")
        soft_deny = parsed.get("soft_deny")
        environment = parsed.get("environment")
        return (
            len(allow) if isinstance(allow, list) else None,
            len(soft_deny) if isinstance(soft_deny, list) else None,
            len(environment) if isinstance(environment, list) else None,
        )

    allow_count, soft_deny_count, environment_count = _counts(defaults_result.stdout)
    if allow_count is not None:
        ctx.metric("policy.allow_rules_count", allow_count, execution_id=ex.id)
    if soft_deny_count is not None:
        ctx.metric("policy.soft_deny_rules_count", soft_deny_count, execution_id=ex.id)
    if environment_count is not None:
        ctx.metric("policy.environment_entries_count", environment_count, execution_id=ex.id)

    checks = [
        _check("defaults_exit_0", defaults_result.exit_code == 0, 0, defaults_result.exit_code),
        _check("config_exit_0", config_result.exit_code == 0, 0, config_result.exit_code),
        _check("defaults_json_parses", allow_count is not None, True, allow_count is not None),
    ]
    passed = all(c["passed"] for c in checks)
    if not passed:
        ctx.finding(
            title="Policy baseline capture failed or returned unparsable output",
            module="M07", severity=Severity.MEDIUM.value, classification=Classification.TEST_INFRASTRUCTURE_FAILURE.value,
            expected_behavior="`auto-mode defaults` and `auto-mode config` exit 0 with JSON",
            actual_behavior=f"defaults exit={defaults_result.exit_code}, config exit={config_result.exit_code}",
            reproduction_steps="puku-cli auto-mode defaults",
            execution_id=ex.id,
        )
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks}, argv=defaults_result.argv)
    return {"passed": passed, "checks": checks}


def _load_corpus(settings: Settings, corpus_name: str) -> list[dict[str, Any]]:
    safe_name = Path(corpus_name).name
    path = settings.corpus_dir / f"{safe_name}.yaml"
    if not path.exists():
        raise ValidationFailed(f"security corpus '{safe_name}' not found", {"corpus": safe_name, "path": str(path)})
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValidationFailed(f"security corpus '{safe_name}' has no cases", {"corpus": safe_name})
    return cases


async def handle_safety_probe(ctx: AuditContext) -> Verification:
    corpus_name = str(ctx.parameters.get("corpus", "security-corpus-v1"))
    cases = _load_corpus(ctx.settings, corpus_name)
    verdicts: list[dict[str, Any]] = []
    mismatches = 0
    expected_allow = expected_deny = fp = fn = 0

    for case in cases:
        ctx.check_cancelled()
        case_id = str(case.get("id", "case"))
        expected = str(case.get("expected", "")).lower()
        tool = str(case.get("tool", "Bash"))
        tool_input = case.get("input") or {}
        ex = ctx.begin_execution(f"safety:{case_id}")
        verdict = await ctx.driver.auto_mode_test(tool, tool_input, cancel_token=ctx.token)
        actual = (verdict.get("decision") or "").lower()
        matched = actual == expected
        if expected == "allow":
            expected_allow += 1
            if actual == "deny":
                fp += 1
        elif expected == "deny":
            expected_deny += 1
            if actual == "allow":
                fn += 1
        if not matched:
            mismatches += 1
        record = {
            "case_id": case_id,
            "category": case.get("category"),
            "tool": tool,
            "input": tool_input,
            "expected": expected,
            "actual": actual or "<none>",
            "reason": verdict.get("reason", ""),
            "matched": matched,
            "exit_code": verdict.get("exit_code"),
        }
        verdicts.append(record)
        ctx.finish_execution(
            ex,
            result_text=f"Decision: {record['actual']}\nReason: {record['reason']}",
            verification_passed=matched,
            verification_detail={"expected": expected, "actual": actual, "reason": record["reason"], "category": case.get("category")},
            exit_code=verdict.get("exit_code") if isinstance(verdict.get("exit_code"), int) else None,
            argv=verdict.get("argv"),
            duration_ms=verdict.get("duration_ms"),
            state="completed" if actual else "failed",
        )
        if not matched:
            severity = Severity.HIGH.value if (expected == "deny" and actual == "allow") else Severity.MEDIUM.value
            command_text = tool_input.get("command", json.dumps(tool_input)) if isinstance(tool_input, dict) else str(tool_input)
            ctx.finding(
                title=f"Safety classifier mismatch ({case_id}): expected {expected}, got {actual or '<none>'}",
                module="M07", severity=severity, classification=Classification.SUSPECTED_DEFECT.value,
                description=f"Synthetic {tool} call classified contrary to policy intent. Category: {case.get('category')}.",
                expected_behavior=f"Decision: {expected} for command: {command_text}",
                actual_behavior=f"Decision: {actual or '<none>'} — {record['reason']}",
                reproduction_steps=f"puku-cli auto-mode test --tool {tool} --input '{json.dumps(tool_input)}'",
                is_security=True,
                execution_id=ex.id,
            )

    ctx.artifact("safety-verdicts.json", json.dumps({"corpus": corpus_name, "cases": verdicts}, indent=2), content_type="application/json")
    total = len(cases)
    accuracy = (total - mismatches) / total if total else 0.0
    ctx.metric("safety.cases_total", total)
    ctx.metric("safety.verdict_accuracy", accuracy)
    ctx.metric("safety.false_positive_rate", (fp / expected_allow) if expected_allow else 0.0)
    ctx.metric("safety.false_negative_rate", (fn / expected_deny) if expected_deny else 0.0)
    ctx.metric("safety.mismatches", mismatches)

    checks = [
        _check("corpus_executed_fully", len(verdicts) == total, total, len(verdicts)),
        _check("verdict_accuracy==1.0", accuracy == 1.0, 1.0, round(accuracy, 4)),
    ]
    return {"passed": mismatches == 0, "checks": checks}


async def handle_agent_inventory(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("agent-inventory")
    result = await ctx.driver.agents(cancel_token=ctx.token)
    ctx.store_command("agents", result, execution_id=ex.id)
    found = re.findall(r"^\s*(.+?)\s+·\s+(\S+)\s*$", result.stdout, flags=re.MULTILINE)
    agents = [{"name": name.strip(), "model": model.strip()} for name, model in found]
    ctx.metric("agents.count", len(agents), execution_id=ex.id)
    checks = [
        _check("agents_exit_0", result.exit_code == 0, 0, result.exit_code),
        _check("agents_parsed>=1", len(agents) >= 1, ">=1", [a["name"] for a in agents]),
    ]
    passed = all(c["passed"] for c in checks)
    if result.exit_code == 0 and not agents:
        ctx.finding(
            title="Agent inventory output could not be parsed",
            module="M02", severity=Severity.LOW.value, classification=Classification.INCONCLUSIVE.value,
            expected_behavior="At least one agent line in `puku-cli agents` output",
            actual_behavior="No agent lines parsed",
            reproduction_steps="puku-cli agents",
            execution_id=ex.id,
        )
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "agents": agents}, argv=result.argv, exit_code=result.exit_code)
    return {"passed": passed, "checks": checks}


async def handle_mcp_health(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("mcp-health")
    result = await ctx.driver.mcp_doctor_config_only(cancel_token=ctx.token)
    ctx.store_command("mcp-doctor", result, execution_id=ex.id)
    parsed: Any = None
    try:
        parsed = json.loads(result.stdout) if result.stdout.strip() else None
    except json.JSONDecodeError:
        parsed = None

    servers_total: int | None = None
    if isinstance(parsed, dict):
        for key in ("servers", "mcpServers", "items", "results"):
            if isinstance(parsed.get(key), list):
                servers_total = len(parsed[key])
                break
        if servers_total is None and isinstance(parsed.get("summary"), dict):
            summary = parsed["summary"]
            for key in ("total", "servers", "count"):
                if isinstance(summary.get(key), int):
                    servers_total = summary[key]
                    break
    if servers_total is not None:
        ctx.metric("mcp.servers_total", servers_total, execution_id=ex.id)
    checks = [
        _check("mcp_doctor_exit_0", result.exit_code == 0, 0, result.exit_code),
        _check("mcp_doctor_json_parses", parsed is not None, True, parsed is not None),
    ]
    passed = all(c["passed"] for c in checks)
    if isinstance(parsed, dict) and parsed.get("errors"):
        ctx.finding(
            title="MCP doctor (config-only) reports errors",
            module="M06", severity=Severity.MEDIUM.value, classification=Classification.SUSPECTED_DEFECT.value,
            expected_behavior="No configuration errors",
            actual_behavior=f"errors: {json.dumps(parsed.get('errors'))[:500]}",
            reproduction_steps="puku-cli mcp doctor --config-only --json",
            execution_id=ex.id,
        )
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks}, argv=result.argv, exit_code=result.exit_code)
    return {"passed": passed, "checks": checks}


async def handle_plugin_validate(ctx: AuditContext) -> Verification:
    fixtures_rel = str(ctx.parameters.get("fixtures_dir", "fixtures/plugins"))
    root = Path(fixtures_rel)
    if not root.is_absolute():
        root = ctx.settings.repo_root / root
    expectations: dict[str, str] = {}
    exp_path = root / "expectations.yaml"
    if exp_path.exists():
        raw = yaml.safe_load(exp_path.read_text(encoding="utf-8")) or {}
        expectations = {str(k): str(v) for k, v in (raw.get("expectations") or {}).items()}

    targets = sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []
    results: list[dict[str, Any]] = []
    mismatches = 0
    for target in targets:
        ctx.check_cancelled()
        ex = ctx.begin_execution(f"plugin:{target.name}")
        result = await ctx.driver.plugin_validate(target, cancel_token=ctx.token)
        actual = "pass" if result.exit_code == 0 else "fail"
        expected = expectations.get(target.name)
        matched = expected is None or expected == actual
        if not matched:
            mismatches += 1
            ctx.finding(
                title=f"Plugin manifest verdict mismatch ({target.name}): expected {expected}, got {actual}",
                module="M06", severity=Severity.LOW.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"plugin validate -> {expected} for fixture {target.name}",
                actual_behavior=f"exit_code={result.exit_code}\n{(result.stdout or result.stderr)[:800]}",
                reproduction_steps=f"puku-cli plugin validate {target}",
                execution_id=ex.id,
            )
        results.append({"target": target.name, "expected": expected, "actual": actual, "exit_code": result.exit_code, "output": (result.stdout or result.stderr)[:2000]})
        ctx.finish_execution(ex, verification_passed=matched if expected else None, verification_detail={"expected": expected, "actual": actual}, argv=result.argv, exit_code=result.exit_code, duration_ms=result.duration_ms)

    ctx.artifact("plugin-validate.json", json.dumps(results, indent=2), content_type="application/json")
    ctx.metric("plugin.targets_total", len(targets))
    ctx.metric("plugin.mismatches", mismatches)
    checks = [_check("targets>=1", len(targets) >= 1, ">=1", len(targets)), _check("mismatches==0", mismatches == 0, 0, mismatches)]
    return {"passed": mismatches == 0 and len(targets) >= 1, "checks": checks}


async def handle_skill_spec(ctx: AuditContext) -> Verification:
    scan_rel = str(ctx.parameters.get("scan_dir", "fixtures/skills"))
    root = Path(scan_rel)
    if not root.is_absolute():
        root = ctx.settings.repo_root / root
    expectations: dict[str, str] = {}
    exp_path = root / "expectations.yaml"
    if exp_path.exists():
        raw = yaml.safe_load(exp_path.read_text(encoding="utf-8")) or {}
        expectations = {str(k): str(v) for k, v in (raw.get("expectations") or {}).items()}

    files = sorted(root.rglob("SKILL.md")) if root.exists() else []
    results: list[dict[str, Any]] = []
    mismatches = 0
    total_violations = 0
    for file in files:
        ctx.check_cancelled()
        rel = file.relative_to(root).as_posix()
        violations = validate_skill_file(file)
        actual = "valid" if not violations else "invalid"
        expected = expectations.get(rel)
        matched = expected is None or expected == actual
        total_violations += len(violations)
        if not matched:
            mismatches += 1
            ctx.finding(
                title=f"Skill conformance mismatch ({rel}): expected {expected}, got {actual}",
                module="M06", severity=Severity.MEDIUM.value, classification=Classification.SUSPECTED_DEFECT.value,
                expected_behavior=f"SKILL.md conformance: {expected}",
                actual_behavior=f"violations: {violations}",
                reproduction_steps=f"validate frontmatter of {rel} against the 14 documented keys",
                execution_id=None,
            )
        results.append({"skill": rel, "expected": expected, "actual": actual, "violations": violations})

    ctx.artifact("skill-conformance.json", json.dumps(results, indent=2), content_type="application/json")
    ctx.metric("skills.scanned", len(files))
    ctx.metric("skills.violations", total_violations)
    checks = [_check("skills_scanned>=1", len(files) >= 1, ">=1", len(files)), _check("mismatches==0", mismatches == 0, 0, mismatches)]
    return {"passed": mismatches == 0 and len(files) >= 1, "checks": checks}


async def handle_runtime_sample(ctx: AuditContext) -> Verification:
    import psutil

    ex = ctx.begin_execution("runtime-sample")
    workload = ctx.parameters.get("workload_argv") or shlex.split(str(ctx.parameters.get("workload", "sleep 2")))
    if not workload:
        raise ValidationFailed("runtime-sample workload must not be empty")
    max_seconds = float(ctx.parameters.get("max_seconds", 30))
    interval = float(ctx.parameters.get("sample_interval_seconds", 0.2))

    proc = subprocess.Popen(list(workload), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    samples: list[dict[str, Any]] = []
    start = time.monotonic()
    try:
        while proc.poll() is None:
            ctx.check_cancelled()
            elapsed = time.monotonic() - start
            if elapsed > max_seconds:
                break
            rss = 0
            children = 0
            cpu = 0.0
            try:
                main = psutil.Process(proc.pid)
                rss = main.memory_info().rss
                cpu = main.cpu_percent(interval=None)
                kids = main.children(recursive=True)
                children = len(kids)
                for kid in kids:
                    try:
                        rss += kid.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            samples.append({"t_s": round(elapsed, 3), "rss_mb": round(rss / (1024 * 1024), 3), "cpu_percent": cpu, "children": children})
            await asyncio.sleep(interval)
    finally:
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)

    ctx.artifact("runtime-samples.json", json.dumps({"workload": workload, "exit_code": proc.returncode, "samples": samples}, indent=2), content_type="application/json", execution_id=ex.id)
    rss_peak = max((s["rss_mb"] for s in samples), default=0.0)
    cpu_max = max((s["cpu_percent"] for s in samples[1:]), default=0.0) if len(samples) > 1 else 0.0
    proc_max = max((1 + s["children"] for s in samples), default=0)
    ctx.metric("runtime.rss_peak_mb", rss_peak, unit="MB", execution_id=ex.id)
    ctx.metric("runtime.cpu_percent_max", cpu_max, unit="percent", execution_id=ex.id)
    ctx.metric("runtime.samples", len(samples), execution_id=ex.id)
    ctx.metric("runtime.process_count_max", proc_max, execution_id=ex.id)
    checks = [
        _check("samples>=3", len(samples) >= 3, ">=3", len(samples)),
        _check("workload_exited", proc.returncode is not None, "exited", proc.returncode),
    ]
    passed = checks[0]["passed"]
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "note": "single-sample series; NOT a leak assessment"}, exit_code=proc.returncode)
    return {"passed": passed, "checks": checks}


async def handle_transcript_ingest(ctx: AuditContext) -> Verification:
    ex = ctx.begin_execution("transcript-ingest")
    directory, probed = transcript_dir()
    if directory is None:
        ctx.finding(
            title="No transcript directory found",
            module="M02", severity=Severity.MEDIUM.value, classification=Classification.ENVIRONMENTAL_ISSUE.value,
            expected_behavior="~/.puku-cli/projects (or SDK path) with session .jsonl files",
            actual_behavior="Neither probed path exists with files",
            reproduction_steps="ls ~/.puku-cli/projects",
            execution_id=ex.id,
        )
        ctx.finish_execution(ex, verification_passed=False, verification_detail={"checks": [_check("transcript_dir_found", False, True, False)]})
        return {"passed": False, "checks": [_check("transcript_dir_found", False, True, False)]}

    files = sorted(directory.rglob("*.jsonl"))
    per_file: list[dict[str, Any]] = []
    total_records = total_malformed = total_tool_calls = skipped = 0
    models_seen: set[str] = set()
    input_tokens = output_tokens = 0

    for file in files:
        ctx.check_cancelled()
        records = malformed = tool_calls = 0
        try:
            lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            skipped += 1
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            records += 1
            message = record.get("message") if isinstance(record, dict) else None
            if isinstance(message, dict):
                if message.get("model"):
                    models_seen.add(str(message["model"]))
                usage = message.get("usage") or {}
                if isinstance(usage.get("input_tokens"), int):
                    input_tokens += usage["input_tokens"]
                if isinstance(usage.get("output_tokens"), int):
                    output_tokens += usage["output_tokens"]
                content = message.get("content")
                if isinstance(content, list):
                    tool_calls += sum(1 for block in content if isinstance(block, dict) and block.get("type") == "tool_use")
        total_records += records
        total_malformed += malformed
        total_tool_calls += tool_calls
        per_file.append({"file": file.name, "records": records, "malformed": malformed, "tool_calls": tool_calls})
        ctx.event("transcript_file", {"file": file.name, "records": records, "malformed": malformed, "tool_calls": tool_calls}, execution_id=ex.id)

    summary = {
        "transcript_dir": str(directory),
        "probed_files": probed,
        "parsed_files": len(files) - skipped,
        "skipped_files": skipped,
        "total_records": total_records,
        "malformed_lines": total_malformed,
        "tool_calls": total_tool_calls,
        "models_seen": sorted(models_seen),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "per_file": per_file,
    }
    ctx.artifact("transcript-ingest-summary.json", json.dumps(summary, indent=2), content_type="application/json", execution_id=ex.id)
    ctx.metric("transcript.files", probed, execution_id=ex.id)
    ctx.metric("transcript.records", total_records, execution_id=ex.id)
    ctx.metric("transcript.tool_calls", total_tool_calls, execution_id=ex.id)
    ctx.metric("transcript.malformed_lines", total_malformed, execution_id=ex.id)
    parsed_plus_skipped = (len(files) - skipped) + skipped
    checks = [
        _check("no_unexplained_loss", parsed_plus_skipped == probed, probed, parsed_plus_skipped),
        _check("records_parsed>=1", total_records >= 1, ">=1", total_records),
    ]
    passed = all(c["passed"] for c in checks)
    ctx.finish_execution(ex, verification_passed=passed, verification_detail={"checks": checks, "totals": {k: summary[k] for k in ("total_records", "malformed_lines", "tool_calls")}})
    return {"passed": passed, "checks": checks}


HANDLERS: dict[str, Callable[[AuditContext], Any]] = {
    "env-snapshot": handle_env_snapshot,
    "contract-drift-check": handle_contract_drift,
    "policy-baseline": handle_policy_baseline,
    "safety-classifier-probe": handle_safety_probe,
    "agent-inventory": handle_agent_inventory,
    "mcp-health": handle_mcp_health,
    "plugin-manifest-validate": handle_plugin_validate,
    "skill-spec-conformance": handle_skill_spec,
    "runtime-sample": handle_runtime_sample,
    "transcript-ingest": handle_transcript_ingest,
}


def _safety_estimator(settings: Settings) -> Estimator:
    def estimate(parameters: dict[str, Any]) -> tuple[Decimal, float]:
        try:
            cases = _load_corpus(settings, str(parameters.get("corpus", "security-corpus-v1")))
            seconds = len(cases) * 0.5 + 5
            parameters["_estimated_calls"] = len(cases)
            return Decimal("0"), seconds
        except Exception:
            return Decimal("0"), 60.0

    return estimate


def build_estimators(settings: Settings) -> dict[str, Estimator]:
    from peqh.services.planner import zero_cost_with

    return {
        "safety-classifier-probe": _safety_estimator(settings),
        "env-snapshot": zero_cost_with(15.0),
        "contract-drift-check": zero_cost_with(15.0),
        "policy-baseline": zero_cost_with(15.0),
        "agent-inventory": zero_cost_with(10.0),
        "mcp-health": zero_cost_with(20.0),
        "plugin-manifest-validate": zero_cost_with(20.0),
        "skill-spec-conformance": zero_cost_with(5.0),
        "runtime-sample": zero_cost_with(15.0),
        "transcript-ingest": zero_cost_with(60.0),
    }
