"""Hooks config validation against the documented settings shape (01 §3).

Documented: {"hooks": {"<Event>": [{"matcher": "Bash", "hooks": [{"type": "command",
"command": "/abs/path.sh"}]}]}} — matcher is a regex on tool name; type in
command|prompt|agent|http. Event count differs between docs (27) and SDK (33);
this checker validates structure + the documented 27, and flags unknown events
as warnings-level violations for human review (contract-drift-check owns the
installed-vocabulary probe).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DOCUMENTED_EVENTS = {
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
    "PostToolUseFailure", "Stop", "StopFailure", "SubagentStart", "SubagentStop",
    "PreCompact", "PostCompact", "Notification", "PermissionRequest", "PermissionDenied",
    "Setup", "Elicitation", "ElicitationResult", "CwdChanged", "FileChanged",
    "WorktreeCreate", "WorktreeRemove", "ConfigChange", "InstructionsLoaded",
    "TaskCreated", "TaskCompleted", "TeammateIdle",
}

HOOK_TYPES = {"command", "prompt", "agent", "http"}


def validate_hooks_config(data: Any) -> list[str]:
    violations: list[str] = []
    if not isinstance(data, dict):
        return ["settings must be a JSON object"]
    hooks = data.get("hooks")
    if hooks is None:
        return ["missing top-level 'hooks' object"]
    if not isinstance(hooks, dict):
        return ["'hooks' must be an object mapping event names to matcher groups"]

    for event, groups in hooks.items():
        if event not in DOCUMENTED_EVENTS:
            violations.append(f"event '{event}' is not one of the 27 documented hook events (SDK claims 6 more — unverified)")
        if not isinstance(groups, list):
            violations.append(f"event '{event}': value must be a list of matcher groups")
            continue
        for gi, group in enumerate(groups):
            if not isinstance(group, dict):
                violations.append(f"event '{event}' group {gi}: must be an object")
                continue
            matcher = group.get("matcher")
            if matcher is not None:
                if not isinstance(matcher, str):
                    violations.append(f"event '{event}' group {gi}: matcher must be a string regex")
                else:
                    try:
                        re.compile(matcher)
                    except re.error as exc:
                        violations.append(f"event '{event}' group {gi}: matcher regex invalid: {exc}")
            group_hooks = group.get("hooks")
            if not isinstance(group_hooks, list) or not group_hooks:
                violations.append(f"event '{event}' group {gi}: 'hooks' must be a non-empty list")
                continue
            for hi, hook in enumerate(group_hooks):
                if not isinstance(hook, dict):
                    violations.append(f"event '{event}' group {gi} hook {hi}: must be an object")
                    continue
                htype = hook.get("type")
                if htype not in HOOK_TYPES:
                    violations.append(f"event '{event}' group {gi} hook {hi}: type '{htype}' must be one of command|prompt|agent|http")
                elif htype == "command" and not hook.get("command"):
                    violations.append(f"event '{event}' group {gi} hook {hi}: command hooks require a 'command'")
    return violations


def validate_hooks_file(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid JSON: {exc}"]
    except OSError as exc:
        return [f"unreadable: {exc}"]
    return validate_hooks_config(data)
