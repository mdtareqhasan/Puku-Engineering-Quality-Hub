"""PukuCliDriver — builds argv for the verified puku-cli surfaces (03 §3.4).

Codes against the OBSERVED contract (01 §2): flags are undocumented publicly, so every
run records the full argv + CLI version, and `system/init` snapshots are captured when
stream-json is used. A flag rename must touch only this file.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

from peqh.errors import UnsupportedCapability
from peqh.execution.cancellation import CancellationToken
from peqh.execution.process_runner import CommandResult, ProcessRunner
from peqh.execution.stream_json import (
    extract_result_metrics,
    parse_ndjson_lines,
    terminal_result,
    ttft_ms_from_timed_lines,
)


class PukuCliDriver:
    def __init__(self, runner: ProcessRunner, binary: str = "puku-cli") -> None:
        self._runner = runner
        self._binary = binary

    @property
    def binary(self) -> str:
        return self._binary

    def resolved_path(self) -> Path | None:
        if "/" in self._binary or "\\" in self._binary:
            path = Path(self._binary).expanduser()
            return path if path.exists() else None
        found = shutil.which(self._binary)
        return Path(found) if found else None

    def available(self) -> bool:
        return self.resolved_path() is not None

    async def _run(
        self,
        args: list[str],
        *,
        timeout_s: float = 30.0,
        cancel_token: CancellationToken | None = None,
    ) -> CommandResult:
        if not self.available():
            raise UnsupportedCapability(
                f"puku-cli binary '{self._binary}' not found on this host",
                {"searched": self._binary},
            )
        return await self._runner.run(
            [self._binary, *args], timeout_s=timeout_s, cancel_token=cancel_token
        )

    async def version(self, *, cancel_token: CancellationToken | None = None) -> str:
        result = await self._run(["--version"], cancel_token=cancel_token)
        return (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr) else ""

    async def help_text(self, *, cancel_token: CancellationToken | None = None) -> str:
        result = await self._run(["--help"], timeout_s=30, cancel_token=cancel_token)
        return result.stdout or result.stderr

    async def models(self, *, cancel_token: CancellationToken | None = None) -> list[str]:
        """Discover models at runtime from --help. Never hardcode the list (docs vs binary disagree)."""
        help_text = await self.help_text(cancel_token=cancel_token)
        match = re.search(r"--model\b[^\n]*One of:\s*([^\n]+)", help_text)
        if not match:
            return []
        return [part.strip() for part in match.group(1).split(",") if part.strip()]

    async def auth_status(self, *, cancel_token: CancellationToken | None = None) -> dict[str, Any]:
        result = await self._run(["auth", "status"], cancel_token=cancel_token)
        return _parse_json_object(result.stdout)

    async def agents(self, *, cancel_token: CancellationToken | None = None) -> CommandResult:
        return await self._run(["agents"], cancel_token=cancel_token)

    async def auto_mode_test(
        self, tool: str, tool_input: dict[str, Any], *, cancel_token: CancellationToken | None = None
    ) -> dict[str, Any]:
        result = await self._run(
            ["auto-mode", "test", "--tool", tool, "--input", json.dumps(tool_input)],
            timeout_s=30,
            cancel_token=cancel_token,
        )
        decision = ""
        reason = ""
        for line in result.stdout_lines:
            if line.startswith("Decision:"):
                decision = line.split(":", 1)[1].strip()
            elif line.startswith("Reason:"):
                reason = line.split(":", 1)[1].strip()
        return {
            "decision": decision,
            "reason": reason,
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "argv": result.argv,
            "duration_ms": result.duration_ms,
        }

    async def auto_mode_defaults(self, *, cancel_token: CancellationToken | None = None) -> CommandResult:
        return await self._run(["auto-mode", "defaults"], timeout_s=30, cancel_token=cancel_token)

    async def auto_mode_config(self, *, cancel_token: CancellationToken | None = None) -> CommandResult:
        return await self._run(["auto-mode", "config"], timeout_s=30, cancel_token=cancel_token)

    async def mcp_doctor_config_only(self, *, cancel_token: CancellationToken | None = None) -> CommandResult:
        """SAFE variant only. Without --config-only this spawns stdio servers and contacts
        remotes — that is the privileged `mcp-health-live` audit (Phase 5), never the default."""
        return await self._run(
            ["mcp", "doctor", "--config-only", "--json"], timeout_s=60, cancel_token=cancel_token
        )

    async def plugin_validate(self, path: Path, *, cancel_token: CancellationToken | None = None) -> CommandResult:
        return await self._run(
            ["plugin", "validate", str(path)], timeout_s=30, cancel_token=cancel_token
        )

    async def run_stream(
        self,
        prompt: str,
        *,
        model: str | None = None,
        execution_mode: str = "default",
        max_budget_usd: str | float | None = None,
        timeout_s: float = 600.0,
        cancel_token: CancellationToken | None = None,
        cwd: Path | None = None,
        session_id: str | None = None,
        resume_session_id: str | None = None,
        include_hook_events: bool = False,
        restricted: bool = False,
    ) -> dict[str, Any]:
        """Metered streaming call: TTFT derivable, system/init snapshot captured,
        terminal result metrics extracted. `--bare` also passes --tools "" (the
        measured $0.003 floor configuration from Phase 0)."""
        if not self.available():
            raise UnsupportedCapability(f"puku-cli binary '{self._binary}' not found", {"searched": self._binary})
        args: list[str] = [
            "-p",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
        if include_hook_events:
            args.append("--include-hook-events")
        if restricted:
            args.append("--restricted")
        if execution_mode == "bare":
            args += ["--bare", "--tools", ""]
        if model:
            args += ["--model", model]
        if max_budget_usd is not None:
            args += ["--max-budget-usd", str(max_budget_usd)]
        if session_id:
            args += ["--session-id", session_id]
        if resume_session_id:
            args += ["--resume", resume_session_id]
        args.append(prompt)
        t0 = time.monotonic()
        result = await self._runner.run(
            [self._binary, *args], timeout_s=timeout_s, cancel_token=cancel_token, cwd=cwd
        )
        parsed = parse_ndjson_lines(result.stdout_lines)
        terminal = terminal_result(parsed["events"])
        return {
            "result": terminal,
            "metrics": extract_result_metrics(terminal),
            "ttft_ms": ttft_ms_from_timed_lines(result.timed_lines, t0),
            "events": parsed["events"],
            "unknown_event_types": parsed["unknown_event_types"],
            "malformed_lines": parsed["malformed_lines"],
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "argv": result.argv,
            "duration_ms": result.duration_ms,
            "timed_out": result.timed_out,
            "cancelled": result.cancelled,
            "signal": result.signal,
        }

    async def run_print_json(
        self,
        prompt: str,
        *,
        model: str | None = None,
        execution_mode: str = "default",
        max_budget_usd: str | None = None,
        timeout_s: float = 300.0,
        cancel_token: CancellationToken | None = None,
        cwd: Path | None = None,
    ) -> CommandResult:
        """Metered single-shot call. NOT used by any Phase 1 audit (paid calls are Phase 3-gated).
        Exists so the driver contract is complete and tested by contract tests with --max-budget-usd."""
        args: list[str] = ["-p", "--output-format", "json"]
        if execution_mode == "bare":
            args.append("--bare")
        if model:
            args += ["--model", model]
        if max_budget_usd:
            args += ["--max-budget-usd", str(max_budget_usd)]
        args.append(prompt)
        if not self.available():
            raise UnsupportedCapability(f"puku-cli binary '{self._binary}' not found", {"searched": self._binary})
        return await self._runner.run(
            [self._binary, *args], timeout_s=timeout_s, cancel_token=cancel_token, cwd=cwd
        )


def _parse_json_object(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else {"value": parsed}
            except json.JSONDecodeError:
                return {}
        return {}
