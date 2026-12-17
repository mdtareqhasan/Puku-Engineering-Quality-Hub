"""Loads and validates audit definitions + presets from audits/. Hashes every definition
so a result can always be attributed to the exact definition that produced it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from peqh.domain.audit import AuditDefinition, parse_definitions
from peqh.errors import NotFound, ValidationFailed


class Catalog:
    def __init__(self, definitions: list[AuditDefinition], presets: dict[str, dict[str, Any]]):
        self._by_key_version: dict[tuple[str, str], AuditDefinition] = {}
        for definition in definitions:
            key = (definition.audit_key, definition.version)
            existing = self._by_key_version.get(key)
            if existing is not None and existing.definition_hash != definition.definition_hash:
                raise ValidationFailed(
                    f"Audit '{definition.audit_key}' v{definition.version} defined twice with different bodies",
                    {"audit_key": definition.audit_key, "version": definition.version},
                )
            self._by_key_version[key] = definition
        self._presets = presets

    @classmethod
    def load(cls, audits_dir: Path) -> "Catalog":
        definitions: list[AuditDefinition] = []
        for path in sorted(audits_dir.glob("*.yaml")):
            if path.name in {"presets.yaml", "contract-baseline.yaml"}:
                continue
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
            definitions.extend(parse_definitions(data, source=str(path)))
        presets: dict[str, dict[str, Any]] = {}
        presets_path = audits_dir / "presets.yaml"
        if presets_path.exists():
            raw = yaml.safe_load(presets_path.read_text(encoding="utf-8")) or {}
            for preset in raw.get("presets", []):
                if not preset.get("key"):
                    raise ValidationFailed(f"Preset in {presets_path} is missing 'key'")
                presets[str(preset["key"])] = preset
        if not definitions:
            raise ValidationFailed(f"No audit definitions found under {audits_dir}")
        return cls(definitions, presets)

    def get(self, audit_key: str, version: str | None = None) -> AuditDefinition:
        if version:
            found = self._by_key_version.get((audit_key, version))
            if found is None:
                raise NotFound(f"Audit '{audit_key}' v{version} not found", {"audit_key": audit_key, "version": version})
            return found
        return self.latest(audit_key)

    def latest(self, audit_key: str) -> AuditDefinition:
        candidates = [d for (key, _), d in self._by_key_version.items() if key == audit_key]
        if not candidates:
            raise NotFound(f"Audit '{audit_key}' not found", {"audit_key": audit_key})
        # Versions are semver-ish strings; latest by tuple of numeric parts where possible.
        def sort_key(d: AuditDefinition):
            parts = []
            for chunk in d.version.replace("-", ".").split("."):
                parts.append((0, int(chunk)) if chunk.isdigit() else (1, chunk))
            return parts

        return sorted(candidates, key=sort_key)[-1]

    def versions(self, audit_key: str) -> list[AuditDefinition]:
        if not any(key == audit_key for key, _ in self._by_key_version):
            raise NotFound(f"Audit '{audit_key}' not found", {"audit_key": audit_key})
        return sorted(
            (d for (key, _), d in self._by_key_version.items() if key == audit_key),
            key=lambda d: d.version,
        )

    def list_definitions(
        self, *, module: str | None = None, status: str | None = None, audit_key: str | None = None
    ) -> list[AuditDefinition]:
        out = list(self._by_key_version.values())
        if module:
            out = [d for d in out if d.module == module]
        if status:
            out = [d for d in out if d.status == status]
        if audit_key:
            out = [d for d in out if d.audit_key == audit_key]
        return sorted(out, key=lambda d: (d.module, d.audit_key, d.version))

    def presets(self) -> list[dict[str, Any]]:
        return [self._presets[key] for key in sorted(self._presets)]

    def preset(self, key: str) -> dict[str, Any]:
        if key not in self._presets:
            raise NotFound(f"Preset '{key}' not found", {"preset_key": key})
        return self._presets[key]
