"""ProcessRunner — the generic subprocess harness (03 §3.4).

Invariants:
- argv is always an array, never a shell string (no injection surface).
- The child runs in its own process group; timeout/cancel kills the whole tree.
- Exit code, signal, timeout and cancellation are classified separately.
- Output is captured in full (for evidence) and optionally streamed line-by-line.
"""

from __future__ import annotations

import asyncio
import os
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path

from peqh.execution.cancellation import CancellationToken


@dataclass
class CommandResult:
    argv: list[str]
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: float
    timed_out: bool = False
    cancelled: bool = False
    signal: int | None = None
    stdout_lines: list[str] = field(default_factory=list)
    stderr_lines: list[str] = field(default_factory=list)
    timed_lines: list[tuple[float, str]] = field(default_factory=list)  # (monotonic_ts, stdout line)


def _kill_group(proc: asyncio.subprocess.Process, sig: int) -> None:
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.send_signal(sig)
        except ProcessLookupError:
            pass


class ProcessRunner:
    async def run(
        self,
        argv: list[str],
        *,
        timeout_s: float = 60.0,
        cancel_token: CancellationToken | None = None,
        cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
        on_stdout_line=None,
        on_stderr_line=None,
    ) -> CommandResult:
        if not argv:
            raise ValueError("argv must not be empty")
        start = time.monotonic()
        timed_lines: list[tuple[float, str]] = []
        stdout_lines: list[str] = []
        stderr_lines: list[str] = []

        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
            env=env,
            start_new_session=True,
        )

        async def pump(stream, sink: list[str], cb, timed: bool) -> None:
            assert stream is not None
            async for raw in stream:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                sink.append(line)
                if timed:
                    timed_lines.append((time.monotonic(), line))
                if cb is not None:
                    cb(line)

        pumps = [
            asyncio.ensure_future(pump(proc.stdout, stdout_lines, on_stdout_line, True)),
            asyncio.ensure_future(pump(proc.stderr, stderr_lines, on_stderr_line, False)),
        ]

        timed_out = False
        cancelled = False
        deadline = start + timeout_s
        while proc.returncode is None:
            now = time.monotonic()
            if cancel_token is not None and cancel_token.is_set():
                cancelled = True
                _kill_group(proc, signal.SIGTERM)
                break
            if now >= deadline:
                timed_out = True
                _kill_group(proc, signal.SIGKILL)
                break
            await asyncio.sleep(0.05)

        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                _kill_group(proc, signal.SIGKILL)
                try:
                    await asyncio.wait_for(proc.wait(), timeout=3.0)
                except asyncio.TimeoutError:
                    pass

        for task in pumps:
            try:
                await asyncio.wait_for(task, timeout=2.0)
            except (asyncio.TimeoutError, Exception):
                task.cancel()

        duration_ms = (time.monotonic() - start) * 1000.0
        exit_code = proc.returncode
        sig = -exit_code if (exit_code is not None and exit_code < 0) else None
        return CommandResult(
            argv=list(argv),
            exit_code=exit_code,
            stdout="\n".join(stdout_lines),
            stderr="\n".join(stderr_lines),
            duration_ms=duration_ms,
            timed_out=timed_out,
            cancelled=cancelled,
            signal=sig,
            stdout_lines=stdout_lines,
            stderr_lines=stderr_lines,
            timed_lines=timed_lines,
        )
