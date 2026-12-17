"""Runtime settings. Secrets are never read from files here — only from the environment,
and never stored. All paths are derived, never accepted from API input."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_data_dir() -> Path:
    env = os.environ.get("PEQH_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if os.name == "posix":
        # WSL2/Linux: keep runtime data on ext4 ($HOME), NOT on the repo's 9p/drvfs mount.
        return Path.home() / ".local" / "share" / "peqh"
    return Path.cwd() / "data"


@dataclass
class Settings:
    data_dir: Path = field(default_factory=_default_data_dir)
    puku_cli_bin: str = field(default_factory=lambda: os.environ.get("PUKU_CLI_BIN", "puku-cli"))
    repo_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[2])
    host: str = field(default_factory=lambda: os.environ.get("PEQH_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("PEQH_PORT", "8000")))
    triggered_by_default: str = "operator"

    @property
    def database_url(self) -> str:
        env = os.environ.get("PEQH_DATABASE_URL")
        if env:
            return env
        return f"sqlite:///{self.data_dir / 'peqh.db'}"

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def workspaces_dir(self) -> Path:
        """Isolated agent workspaces. Under data_dir (ext4 $HOME in WSL), never the repo."""
        return self.data_dir / "workspaces"

    @property
    def audits_dir(self) -> Path:
        return self.repo_root / "audits"

    @property
    def fixtures_dir(self) -> Path:
        return self.repo_root / "fixtures"

    @property
    def corpus_dir(self) -> Path:
        return self.audits_dir / "corpus"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.evidence_dir, self.reports_dir):
            path.mkdir(parents=True, exist_ok=True)
