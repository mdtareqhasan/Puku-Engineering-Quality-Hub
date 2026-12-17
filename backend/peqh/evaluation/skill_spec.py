"""Skill spec conformance — validates SKILL.md frontmatter against the 14 documented keys
(01 §3). Deterministic, no product call needed. Unknown keys are violations: the spec
documents no other keys, and PEQH must not invent lifecycle capabilities."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ALLOWED_KEYS = frozenset(
    {
        "name",
        "description",
        "when-to-use",
        "allowed-tools",
        "argument-hint",
        "arguments",
        "model",
        "effort",
        "context",
        "agent",
        "disable-model-invocation",
        "user-invocable",
        "paths",
        "version",
    }
)

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*[A-Za-z0-9]$")
EFFORT_VALUES = {"low", "medium", "high"}
CONTEXT_VALUES = {"inline", "fork"}


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, ["missing YAML frontmatter (file must start with '---')"]
    end: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return None, ["unterminated frontmatter (no closing '---')"]
    block = "\n".join(lines[1:end])
    try:
        parsed = yaml.safe_load(block)
    except yaml.YAMLError as exc:
        return None, [f"frontmatter YAML parse error: {exc}"]
    if not isinstance(parsed, dict):
        return None, ["frontmatter must be a YAML mapping"]
    return parsed, []


def validate_skill_text(text: str) -> list[str]:
    frontmatter, errors = parse_frontmatter(text)
    if frontmatter is None:
        return errors
    violations: list[str] = list(errors)

    for key in sorted(set(frontmatter) - ALLOWED_KEYS):
        violations.append(f"undocumented frontmatter key '{key}' (spec documents 14 keys)")

    name = frontmatter.get("name")
    if not isinstance(name, str) or not name:
        violations.append("missing required key 'name'")
    else:
        if not (3 <= len(name) <= 50):
            violations.append(f"name '{name}' must be 3-50 chars (got {len(name)})")
        if not NAME_RE.match(name):
            violations.append(f"name '{name}' must be alphanumeric/hyphen, starting and ending alphanumeric")

    description = frontmatter.get("description")
    if not isinstance(description, str) or not description.strip():
        violations.append("missing required key 'description'")

    effort = frontmatter.get("effort")
    if effort is not None and effort not in EFFORT_VALUES:
        violations.append(f"effort '{effort}' must be one of low|medium|high")

    context = frontmatter.get("context")
    if context is not None and context not in CONTEXT_VALUES:
        violations.append(f"context '{context}' must be one of inline|fork")

    return violations


def validate_skill_file(path: Path) -> list[str]:
    return validate_skill_text(path.read_text(encoding="utf-8", errors="replace"))
