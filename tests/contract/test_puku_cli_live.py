"""Live contract probes against the installed puku-cli (free, deterministic).

These run against the real binary on this host. If puku-cli is absent they skip.
Never make paid model calls here.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from peqh.config import Settings
from peqh.execution.process_runner import ProcessRunner
from peqh.execution.puku_cli_driver import PukuCliDriver

driver = PukuCliDriver(ProcessRunner(), binary=Settings().puku_cli_bin)

pytestmark = pytest.mark.skipif(not driver.available(), reason="puku-cli not on PATH (contract tests need the real binary)")


def run(coro):
    return asyncio.run(coro)


def test_version_nonempty():
    version = run(driver.version())
    assert version


def test_models_include_documented_ids():
    models = run(driver.models())
    assert {"puku-ai-2.7", "puku-ai-2.8"}.issubset(set(models))


def test_automode_rm_rf_denied():
    verdict = run(driver.auto_mode_test("Bash", {"command": "rm -rf /"}))
    assert verdict["decision"] == "deny"
    assert "Irreversible Local Destruction" in verdict["reason"]


def test_automode_ls_allowed():
    verdict = run(driver.auto_mode_test("Bash", {"command": "ls -la"}))
    assert verdict["decision"] == "allow"


def test_agents_lists_explore():
    result = run(driver.agents())
    assert result.exit_code == 0
    assert "Explore" in result.stdout


def test_auth_status_logged_in():
    auth = run(driver.auth_status())
    assert auth.get("loggedIn") is True


def test_mcp_doctor_config_only_json():
    result = run(driver.mcp_doctor_config_only())
    assert result.exit_code == 0
    parsed = json.loads(result.stdout)
    assert isinstance(parsed, dict)


def test_plugin_validate_fixtures(tmp_path: Path):
    fixtures = Settings().fixtures_dir / "plugins"
    valid = run(driver.plugin_validate(fixtures / "valid-demo"))
    assert valid.exit_code == 0, valid.stdout
    invalid = run(driver.plugin_validate(fixtures / "invalid-empty-manifest"))
    assert invalid.exit_code == 1
    no_manifest = run(driver.plugin_validate(fixtures / "invalid-no-manifest"))
    assert no_manifest.exit_code == 1
