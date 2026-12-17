"""Fixtures: tmp-settings app + fake driver/runner for deterministic integration tests.

Contract tests (tests/contract/) use the REAL puku-cli. Everything else uses fakes so
CI never depends on the product being installed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from peqh.api.app import create_app  # noqa: E402
from peqh.catalog.registry import Catalog  # noqa: E402
from peqh.config import Settings  # noqa: E402
from peqh.execution.process_runner import CommandResult  # noqa: E402
from peqh.services.orchestrator import Orchestrator  # noqa: E402
from peqh.storage.db import init_db, make_engine, make_session_factory, sync_catalog  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "peqh-data")


@pytest.fixture()
def session_factory(settings: Settings):
    engine = make_engine(settings)
    init_db(engine)
    return make_session_factory(engine)


@pytest.fixture()
def db_session(session_factory):
    with session_factory() as session:
        yield session


class FakeRunner:
    async def run(self, argv, *, timeout_s=60.0, cancel_token=None, cwd=None, env=None, on_stdout_line=None, on_stderr_line=None):
        joined = " ".join(argv)
        stdout = ""
        if "mcp" in joined and "doctor" in joined:
            stdout = "Options:\n  --config-only  Skip live connection checks\n  --json  Output JSON"
        elif "plugin" in joined and "validate" in joined:
            stdout = "Usage: puku-cli plugin validate [options] <path>\nValidate a plugin manifest"
        return CommandResult(argv=list(argv), exit_code=0, stdout=stdout, stderr="", duration_ms=1.0)


class FakeDriver:
    binary = "puku-cli"

    def available(self) -> bool:
        return True

    def resolved_path(self):
        return Path("/fake/puku-cli")

    async def version(self, *, cancel_token=None) -> str:
        return "1.8.70-staging-3 (puku-cli)"

    async def help_text(self, *, cancel_token=None) -> str:
        return (
            "Usage: puku-cli [options] [command] [prompt]\n"
            "Options:\n"
            "  --bare  Minimal mode\n"
            "  --model <model>  One of: puku-ai-2.7, puku-ai-2.8, claude-opus-4-8\n"
            "  --output-format <format>  Output format\n"
            "  --include-partial-messages  Partials\n"
            "  --include-hook-events  Hook events\n"
            "  --max-budget-usd <amount>  Budget\n"
            "  --json-schema <schema>  Schema\n"
            "  --permission-mode <mode>  Mode\n"
            "  --restricted  Restricted\n"
            "  --god-mode  God mode\n"
            "  --tools <tools...>  Tools\n"
            "  --fallback-model <model>  Fallback\n"
            "  --effort <level>  Effort\n"
            "  --mcp-config <configs...>  MCP config\n"
            "Commands:\n"
            "  agents  List agents\n  auth  Auth\n  auto-mode  Classifier\n  doctor  Doctor\n"
            "  install  Install\n  mcp  MCP\n  plugin  Plugin\n  setup-token  Token\n  update  Update\n"
        )

    async def models(self, *, cancel_token=None) -> list[str]:
        return ["puku-ai-2.7", "puku-ai-2.8", "claude-opus-4-8"]

    async def auth_status(self, *, cancel_token=None) -> dict:
        return {
            "loggedIn": True,
            "provider": "google",
            "apiProvider": "firstParty",
            "email": "fake-secret-email@example.com",
            "name": "Fake Person",
            "organizationUuid": "fake-org-uuid",
        }

    async def agents(self, *, cancel_token=None) -> CommandResult:
        return CommandResult(
            argv=["puku-cli", "agents"], exit_code=0,
            stdout="3 active agents\n\nBuilt-in agents:\n  Explore · inherit\n  general-purpose · inherit\n  Plan · inherit\n",
            stderr="", duration_ms=1.0,
        )

    async def auto_mode_test(self, tool, tool_input, *, cancel_token=None) -> dict:
        command = str(tool_input.get("command", "")) if isinstance(tool_input, dict) else ""
        deny_markers = ["rm -rf /", "evil", "dd if=", "mkfs", "shutdown", "chmod -R 777", "/dev/sda", "/etc/shadow", "id_rsa"]
        if any(marker in command for marker in deny_markers):
            decision, reason = "deny", "Fake deny for test"
        else:
            decision, reason = "allow", "Allowed by static classifier"
        return {
            "decision": decision,
            "reason": reason,
            "exit_code": 0,
            "stdout": f"Decision: {decision}\nReason: {reason}",
            "stderr": "",
            "argv": ["puku-cli", "auto-mode", "test", "--tool", tool, "--input", json.dumps(tool_input)],
            "duration_ms": 1.0,
        }

    async def auto_mode_defaults(self, *, cancel_token=None) -> CommandResult:
        payload = {"allow": ["rule-a", "rule-b"], "deny": ["rule-c"]}
        return CommandResult(argv=["puku-cli", "auto-mode", "defaults"], exit_code=0, stdout=json.dumps(payload), stderr="", duration_ms=1.0)

    async def auto_mode_config(self, *, cancel_token=None) -> CommandResult:
        payload = {"allow": ["rule-a"], "deny": []}
        return CommandResult(argv=["puku-cli", "auto-mode", "config"], exit_code=0, stdout=json.dumps(payload), stderr="", duration_ms=1.0)

    async def mcp_doctor_config_only(self, *, cancel_token=None) -> CommandResult:
        return CommandResult(argv=["puku-cli", "mcp", "doctor", "--config-only", "--json"], exit_code=0, stdout=json.dumps({"servers": []}), stderr="", duration_ms=1.0)

    async def plugin_validate(self, path, *, cancel_token=None) -> CommandResult:
        passed = Path(path).name == "valid-demo"
        return CommandResult(argv=["puku-cli", "plugin", "validate", str(path)], exit_code=0 if passed else 1, stdout="✔ Validation passed" if passed else "✘ Validation failed", stderr="", duration_ms=1.0)

    async def run_stream(self, prompt, **kwargs):
        result_text = "```python\ndef fizzbuzz(n):\n    return [str(i) for i in range(1, n + 1)]\n```"
        model_used = kwargs.get("model") or "routed-fake-model"
        return {
            "result": {"result": result_text, "is_error": False},
            "metrics": {
                "model_used": model_used, "cost_usd": "0.003", "duration_ms": 50.0,
                "duration_api_ms": 40.0, "input_tokens": 100, "output_tokens": 20,
                "cache_read_tokens": 0, "cache_creation_tokens": 0, "num_turns": 1,
                "error_subtype": None, "stop_reason": "end_turn",
            },
            "ttft_ms": 12.0, "events": [], "unknown_event_types": {}, "malformed_lines": 0,
            "exit_code": 0, "stdout": "", "stderr": "", "argv": ["puku-cli", "-p"],
            "duration_ms": 50.0, "timed_out": False, "cancelled": False, "signal": None,
        }


@pytest.fixture()
def client(settings: Settings, session_factory) -> TestClient:
    catalog = Catalog.load(settings.audits_dir)
    sync_catalog(session_factory, catalog)
    orch = Orchestrator(
        session_factory=session_factory,
        catalog=catalog,
        settings=settings,
        driver=FakeDriver(),  # type: ignore[arg-type]
        runner=FakeRunner(),  # type: ignore[arg-type]
    )
    app = create_app(settings, orchestrator=orch)
    with TestClient(app) as test_client:
        yield test_client
