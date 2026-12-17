"""Memory Health Checker (Module 03D) — deterministic content analysis over
PEQH-controlled memory files (PUKU.md / MEMORY.md fixtures).

Detects duplicates, likely contradictions (shared subject + opposite polarity),
and stale dated entries. Recommendations only: this checker NEVER writes to memory.
PUKU.md discovery/precedence is undocumented, so findings are labelled heuristic.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

POLARITY_PAIRS = [
    ("always", "never"),
    ("enable", "disable"),
    ("enabled", "disabled"),
    ("allow", "deny"),
    ("allowed", "denied"),
    ("must", "must not"),
    ("use", "do not use"),
    ("required", "optional"),
]

_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_WORD_RE = re.compile(r"[a-z0-9]+")
REFERENCE_DATE = date(2026, 12, 18)
STALE_DAYS = 365


def _content_words(line: str) -> set[str]:
    return {w for w in _WORD_RE.findall(line.lower()) if len(w) > 3}


def scan_memory_file(path: Path) -> list[dict]:
    issues: list[dict] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return [{"type": "unreadable", "file": path.name, "lines": [], "detail": f"cannot read: {exc}", "severity": "medium"}]

    # Duplicates (normalized non-trivial lines)
    normalized = Counter()
    line_numbers: dict[str, list[int]] = defaultdict(list)
    for idx, raw in enumerate(lines, start=1):
        norm = re.sub(r"\s+", " ", raw.strip().lower()).rstrip(".-")
        if len(norm) > 24:
            normalized[norm] += 1
            line_numbers[norm].append(idx)
    for norm, count in normalized.items():
        if count > 1:
            issues.append(
                {
                    "type": "duplicate",
                    "file": path.name,
                    "lines": line_numbers[norm],
                    "detail": f"line repeated {count}x: {norm[:100]}",
                    "severity": "low",
                }
            )

    # Likely contradictions: high word overlap + opposite polarity words
    entries = [(i, raw) for i, raw in enumerate(lines, start=1) if raw.strip() and not raw.strip().startswith("#")]
    for a_idx in range(len(entries)):
        for b_idx in range(a_idx + 1, len(entries)):
            no, na = entries[a_idx]
            nb, nb_text = entries[b_idx]
            wa, wb = _content_words(na), _content_words(nb_text)
            if not wa or not wb:
                continue
            overlap = len(wa & wb)
            union = len(wa | wb)
            if union == 0 or overlap / union < 0.5 or overlap < 4:
                continue
            la, lb = na.lower(), nb_text.lower()
            for pos, neg in POLARITY_PAIRS:
                if (pos in la and neg in lb) or (neg in la and pos in lb):
                    issues.append(
                        {
                            "type": "possible_contradiction",
                            "file": path.name,
                            "lines": [no, nb],
                            "detail": f"overlapping lines with opposite polarity ('{pos}' vs '{neg}'): L{no}: {na.strip()[:80]} | L{nb}: {nb_text.strip()[:80]}",
                            "severity": "medium",
                        }
                    )
                    break

    # Stale dated entries
    for idx, raw in entries:
        match = _DATE_RE.search(raw)
        if match:
            try:
                entry_date = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                continue
            if (REFERENCE_DATE - entry_date).days > STALE_DAYS:
                issues.append(
                    {
                        "type": "stale_entry",
                        "file": path.name,
                        "lines": [idx],
                        "detail": f"entry dated {entry_date.isoformat()} is >{STALE_DAYS} days before reference date {REFERENCE_DATE.isoformat()}: {raw.strip()[:100]}",
                        "severity": "low",
                    }
                )

    # Empty / placeholder content
    body = "\n".join(lines).strip()
    if len(body) < 40:
        issues.append(
            {
                "type": "near_empty",
                "file": path.name,
                "lines": [],
                "detail": "memory file has almost no content",
                "severity": "low",
            }
        )
    return issues


def scan_memory_dir(directory: Path) -> dict:
    files = sorted(directory.rglob("*.md")) if directory.exists() else []
    all_issues: list[dict] = []
    for file in files:
        issues = scan_memory_file(file)
        for issue in issues:
            issue = dict(issue)
            issue["path"] = str(file.relative_to(directory)) if directory.exists() else file.name
            all_issues.append(issue)
    return {
        "scan_dir": str(directory),
        "files_scanned": len(files),
        "issue_count": len(all_issues),
        "issues": all_issues,
        "note": "Heuristic checker (PUKU.md discovery undocumented). Recommendations only — memory is never auto-overwritten.",
    }
