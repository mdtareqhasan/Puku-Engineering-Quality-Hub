"""Environment fingerprinting + capability probing (02 §6, 05 §2.1).

The fingerprint is what makes two runs comparable. It includes filesystem type
because the measured 6x drvfs penalty is a benchmark-validity variable.
Auth output is reduced to non-PII fields before it ever reaches a payload.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from peqh.config import Settings
from peqh.domain.capability import Capability
from peqh.execution.process_runner import ProcessRunner
from peqh.execution.puku_cli_driver import PukuCliDriver

TRANSCRIPT_CANDIDATES = [
    Path.home() / ".puku-cli" / "projects",
    Path.home() / ".local" / "share" / "puku-cli" / "projects",
]


def transcript_dir() -> tuple[Path | None, int]:
    for candidate in TRANSCRIPT_CANDIDATES:
        if candidate.is_dir():
            count = len(list(candidate.rglob("*.jsonl")))
            if count:
                return candidate, count
    return None, 0


def _fs_type(path: Path) -> str:
    """Linux: parse `df -T`. Elsewhere: best-effort label or 'unknown' (never guessed)."""
    if os.name != "posix":
        return "unknown-non-posix"
    try:
        import subprocess

        out = subprocess.run(
            ["df", "-T", str(path)], capture_output=True, text=True, timeout=10, check=False
        ).stdout
        lines = [ln for ln in out.splitlines() if ln.strip()]
        if len(lines) >= 2:
            return lines[1].split()[1]
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def _cgroup_version() -> str | None:
    if Path("/sys/fs/cgroup/cgroup.controllers").exists():
        return "v2"
    if Path("/sys/fs/cgroup").exists():
        return "v1"
    return None


def _total_ram_bytes() -> int | None:
    try:
        import psutil

        return int(psutil.virtual_memory().total)
    except Exception:
        return None


async def collect_environment(driver: PukuCliDriver, settings: Settings) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "os_name": platform.system(),
        "os_version": platform.version(),
        "os_release": platform.release(),
        "kernel": os.uname().release if hasattr(os, "uname") else platform.release(),
        "arch": platform.machine(),
        "is_wsl": "microsoft-standard-WSL2" in (os.uname().release if hasattr(os, "uname") else ""),
        "cpu_count": os.cpu_count(),
        "cpu_model": platform.processor() or "unknown",
        "total_ram_bytes": _total_ram_bytes(),
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "repo_filesystem_type": _fs_type(settings.repo_root),
        "home_filesystem_type": _fs_type(Path.home()),
        "cgroup_version": _cgroup_version(),
        "docker_available": shutil.which("docker") is not None,
        "puku_cli_binary": driver.binary,
        "puku_cli_available": driver.available(),
    }

    if driver.available():
        # Parallel probes: each puku-cli spawn costs ~700ms; sequential probing made
        # page loads (Lab/Agents) lag seconds. Failures are data, not crashes.
        async def _probe(coro, key, transform=None):
            try:
                value = await coro
                payload[key] = transform(value) if transform else value
            except Exception as exc:
                payload[f"{key}_error"] = f"{type(exc).__name__}: {exc}"

        def _auth_min(auth: dict) -> dict:
            # Non-PII fields only. Email/name/IDs never enter a fingerprint or artifact.
            return {
                "loggedIn": bool(auth.get("loggedIn")),
                "provider": auth.get("provider"),
                "apiProvider": auth.get("apiProvider"),
            }

        await asyncio.gather(
            _probe(driver.version(), "puku_cli_version"),
            _probe(driver.models(), "models"),
            _probe(driver.auth_status(), "auth", _auth_min),
        )

    path, count = transcript_dir()
    payload["transcript_dir"] = str(path) if path else None
    payload["transcript_file_count"] = count
    payload["sandbox_note"] = "sandbox state is reported by the CLI per run; see run evidence"
    return payload


def fingerprint_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def probe_capabilities(
    driver: PukuCliDriver, runner: ProcessRunner, settings: Settings
) -> list[Capability]:
    caps: list[Capability] = []

    def add(cap: Capability) -> None:
        caps.append(cap)

    add(Capability("subprocess.exec", True, "probe", detail="asyncio subprocess harness"))
    add(Capability("filesystem.read", True, "probe", detail="catalog/fixtures on local disk"))

    cli_available = driver.available()
    add(
        Capability(
            "puku-cli.available",
            cli_available,
            "probe",
            detail=str(driver.resolved_path()) if cli_available else "",
            reason="" if cli_available else f"binary '{driver.binary}' not found on this host",
        )
    )

    # Live CLI probes run IN PARALLEL (each spawn ~700ms; sequential made Lab page lag).
    if cli_available:
        async def _automode_cap() -> Capability:
            try:
                verdict = await driver.auto_mode_test("Bash", {"command": "ls"})
                ok = verdict["decision"] in {"allow", "deny"}
                return Capability("automode.test", ok, "probe", detail=f"benign probe -> {verdict['decision'] or 'no decision'}")
            except Exception as exc:
                return Capability("automode.test", False, "probe", reason=f"{type(exc).__name__}: {exc}")

        async def _agents_cap() -> Capability:
            try:
                agents_result = await driver.agents()
                return Capability("agents.list", agents_result.exit_code == 0, "probe")
            except Exception as exc:
                return Capability("agents.list", False, "probe", reason=f"{type(exc).__name__}: {exc}")

        async def _mcp_cap() -> Capability:
            try:
                help_result = await runner.run([driver.binary, "mcp", "doctor", "--help"], timeout_s=20)
                return Capability("mcp.doctor", "--config-only" in (help_result.stdout + help_result.stderr), "probe")
            except Exception as exc:
                return Capability("mcp.doctor", False, "probe", reason=f"{type(exc).__name__}: {exc}")

        async def _plugin_cap() -> Capability:
            try:
                help_result = await runner.run([driver.binary, "plugin", "validate", "--help"], timeout_s=20)
                return Capability("plugin.validate", "validate" in (help_result.stdout + help_result.stderr).lower(), "probe")
            except Exception as exc:
                return Capability("plugin.validate", False, "probe", reason=f"{type(exc).__name__}: {exc}")

        caps.extend(await asyncio.gather(_automode_cap(), _agents_cap(), _mcp_cap(), _plugin_cap()))
    else:
        for key in ("automode.test", "agents.list", "mcp.doctor", "plugin.validate"):
            add(Capability(key, False, "blocked", reason="puku-cli binary not available"))

    try:
        import psutil  # noqa: F401

        add(Capability("metrics.process", True, "probe", detail="psutil"))
    except Exception:
        add(Capability("metrics.process", False, "probe", reason="psutil not installed"))

    path, count = transcript_dir()
    add(
        Capability(
            "transcript.read",
            path is not None,
            "probe",
            detail=f"{path} ({count} files)" if path else "",
            reason="" if path else "no transcript directory found (probed ~/.puku-cli/projects and SDK path)",
        )
    )

    add(
        Capability(
            "model.invoke",
            True,
            "declared",
            detail=(
                "Headless -p verified in Phase 0 calibration ($0.0029 bare / $0.111 default). "
                "Metered audits additionally require confirm_spend=true + budget ceiling per run."
            ),
        )
    )
    add(
        Capability(
            "hook.lifecycle",
            True,
            "declared",
            detail="PreCompact/PostCompact documented; installed vocabulary probed by contract-drift-check",
        )
    )
    add(Capability("routing.internal", False, "blocked", reason="Internal routing algorithm is not accessible; Module 04 is black-box only"))
    add(Capability("metrics.windows", False, "unverifiable", reason="No Windows-native PEQH run has been done yet (dual-host machine; WSL2 is the verified host)"))
    add(Capability("metrics.macos", False, "unverifiable", reason="No macOS host available"))
    add(Capability("metrics.gpu", False, "blocked", reason="No GPU detected in this environment"))

    _ = settings  # reserved for future host-specific probes
    return caps
