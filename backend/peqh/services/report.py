"""Report generation (05 §2.8, 12): executive summary, environment, methodology,
results, metrics, failures, evidence, LIMITATIONS (mandatory), recommendations.

All content derives from stored run data. No fabricated numbers.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Template
from sqlalchemy import select

from peqh.catalog.registry import Catalog
from peqh.storage.models import ArtifactRow, EnvironmentRow, FindingRow, MetricRow, ReportRow, RunRow, new_id

TEMPLATE_VERSION = "1.0.0"

_HTML_TEMPLATE = """{% extends "base" %}{% block body %}
<h1>{{ payload.title }}</h1>
<p>Generated {{ payload.generated_at }} · Template v{{ payload.template_version }}</p>
<h2>Executive summary</h2>
<p>{{ payload.executive_summary }}</p>
<h2>Test environment</h2>
{% for env in payload.environments %}<pre>{{ env | tojson(indent=2) }}</pre>{% endfor %}
<h2>Results</h2>
<table border="1" cellspacing="0" cellpadding="4">
<tr><th>Run</th><th>Audit</th><th>State</th><th>Duration ms</th><th>Cost USD</th><th>Verification</th></tr>
{% for r in payload.runs %}
<tr><td>{{ r.run_key }}</td><td>{{ r.audit_key }} v{{ r.audit_version }}</td><td>{{ r.state }}</td><td>{{ r.duration_ms or '' }}</td><td>{{ r.actual_cost_usd or '' }}</td><td>{{ r.verification.passed if r.verification else '' }}</td></tr>
{% endfor %}
</table>
<h2>Metrics</h2>
<table border="1" cellspacing="0" cellpadding="4">
<tr><th>Run</th><th>Metric</th><th>Value</th><th>Unit</th></tr>
{% for m in payload.metrics %}
<tr><td>{{ m.run_key }}</td><td>{{ m.metric_key }}</td><td>{{ m.value_num if m.value_num is not none else m.value_str }}</td><td>{{ m.unit or '' }}</td></tr>
{% endfor %}
</table>
<h2>Failures &amp; findings</h2>
{% if payload.findings %}
<table border="1" cellspacing="0" cellpadding="4">
<tr><th>Finding</th><th>Severity</th><th>Classification</th><th>Title</th></tr>
{% for f in payload.findings %}
<tr><td>{{ f.finding_key }}</td><td>{{ f.severity }}</td><td>{{ f.classification }}</td><td>{{ f.title }}</td></tr>
{% endfor %}
</table>
{% else %}<p>No findings recorded for these runs.</p>{% endif %}
<h2>Evidence</h2>
<ul>{% for a in payload.artifacts %}<li>{{ a.run_key }} — {{ a.role }} (sha256 {{ a.sha256[:12] }}…, {{ a.size_bytes }} bytes)</li>{% endfor %}</ul>
<h2>Limitations</h2>
<ul>{% for item in payload.limitations %}<li>{{ item }}</li>{% endfor %}</ul>
<h2>Recommendations</h2>
<ul>{% for item in payload.recommendations %}<li>{{ item }}</li>{% endfor %}</ul>
<h2>Verification status</h2>
<p>Runs completed: {{ payload.verification_status.completed }} · Failed: {{ payload.verification_status.failed }} · Cancelled: {{ payload.verification_status.cancelled }} · Unsupported: {{ payload.verification_status.unsupported }} · Findings by classification: {{ payload.verification_status.findings_by_classification | tojson }}</p>
{% endblock %}
"""

_BASE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>PEQH Report</title>
<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#111}table{border-collapse:collapse}th,td{border:1px solid #999;padding:4px 8px}pre{background:#f4f4f4;padding:1rem;overflow:auto}</style>
</head><body>{% block body %}{% endblock %}</body></html>"""

DEFAULT_LIMITATIONS = [
    "Windows and macOS monitor adapters are unverified on this host (WSL2 Linux is the verified platform).",
    "Paid model audits are Phase 3-gated; Phase 1 audits are deterministic and free.",
    "Internal reasoning traces and the internal routing algorithm are not accessible; agents are evaluated on observable actions only.",
    "TTFT, when reported by later metered audits, is client-side observed (upper bound).",
    "Cost figures are as reported by the CLI (total_cost_usd); no per-token rate table is published.",
]


def build_payload(session, runs: list[RunRow], catalog: Catalog) -> dict[str, Any]:
    run_ids = [r.id for r in runs]
    key_by_id = {r.id: r.run_key for r in runs}
    metrics = session.scalars(select(MetricRow).where(MetricRow.run_id.in_(run_ids)).order_by(MetricRow.recorded_at)).all() if run_ids else []
    findings = session.scalars(select(FindingRow).where(FindingRow.run_id.in_(run_ids)).order_by(FindingRow.created_at)).all() if run_ids else []
    artifacts = session.scalars(select(ArtifactRow).where(ArtifactRow.run_id.in_(run_ids)).order_by(ArtifactRow.captured_at)).all() if run_ids else []

    env_payloads: list[dict[str, Any]] = []
    seen_env: set[str] = set()
    for run in runs:
        if run.environment_id and run.environment_id not in seen_env:
            seen_env.add(run.environment_id)
            env = session.get(EnvironmentRow, run.environment_id)
            if env is not None:
                env_payloads.append(env.payload or {})

    limitations = list(DEFAULT_LIMITATIONS)
    for run in runs:
        try:
            definition = catalog.get(run.audit_key, run.audit_version)
            if definition.limitations:
                limitations.append(f"{run.audit_key}: {definition.limitations}")
        except Exception:
            pass

    by_class: dict[str, int] = {}
    for finding in findings:
        by_class[finding.classification] = by_class.get(finding.classification, 0) + 1

    completed = sum(1 for r in runs if r.state == "COMPLETED")
    failed = sum(1 for r in runs if r.state == "FAILED")
    summary = (
        f"{len(runs)} run(s) reported: {completed} completed, {failed} failed, "
        f"{sum(1 for r in runs if r.state == 'CANCELLED')} cancelled, "
        f"{sum(1 for r in runs if r.state == 'UNSUPPORTED')} unsupported. "
        f"{len(findings)} finding(s) recorded."
    )
    recommendations = []
    if failed:
        recommendations.append("Investigate FAILED runs first — check failure_class/failure_detail and linked evidence.")
    if any(f.classification == "suspected_defect" for f in findings):
        recommendations.append("Suspected defects require human verification before being treated as confirmed (see Findings).")
    if any(r.state == "UNSUPPORTED" for r in runs):
        recommendations.append("UNSUPPORTED runs lacked a required capability — see the run plan for the missing keys.")
    if not recommendations:
        recommendations.append("No immediate action items. Re-run with `contract-drift-check` after any CLI upgrade.")

    return {
        "title": "PEQH Engineering Quality Report",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "template_version": TEMPLATE_VERSION,
        "executive_summary": summary,
        "environments": env_payloads,
        "runs": [
            {
                "run_key": r.run_key,
                "audit_key": r.audit_key,
                "audit_version": r.audit_version,
                "state": r.state,
                "duration_ms": r.duration_ms,
                "actual_cost_usd": r.actual_cost_usd,
                "estimated_cost_usd": r.estimated_cost_usd,
                "failure_class": r.failure_class,
                "failure_detail": r.failure_detail,
                "verification": r.verification,
                "plan": r.plan,
            }
            for r in runs
        ],
        "metrics": [
            {"run_key": key_by_id.get(m.run_id, ""), "metric_key": m.metric_key, "value_num": m.value_num, "value_str": m.value_str, "unit": m.unit}
            for m in metrics
        ],
        "findings": [
            {
                "finding_key": f.finding_key,
                "severity": f.severity,
                "classification": f.classification,
                "title": f.title,
                "module": f.module,
                "is_security": f.is_security,
                "verification_status": f.verification_status,
            }
            for f in findings
        ],
        "artifacts": [
            {"run_key": key_by_id.get(a.run_id, ""), "role": a.role, "sha256": a.sha256, "size_bytes": a.size_bytes, "redacted": a.redacted}
            for a in artifacts
        ],
        "limitations": limitations,
        "recommendations": recommendations,
        "verification_status": {
            "completed": completed,
            "failed": failed,
            "cancelled": sum(1 for r in runs if r.state == "CANCELLED"),
            "unsupported": sum(1 for r in runs if r.state == "UNSUPPORTED"),
            "findings_by_classification": by_class,
        },
    }


def render_html(payload: dict[str, Any]) -> str:
    from jinja2 import Environment

    env = Environment(autoescape=True)
    combined = _HTML_TEMPLATE.replace('{% extends "base" %}', "")
    combined = combined.replace("{% block body %}", "").replace("{% endblock %}", "")
    body = env.from_string(combined).render(payload=payload)
    layout = _BASE.replace("{% block body %}{% endblock %}", body)
    return layout


def metrics_csv(payload: dict[str, Any]) -> str:
    lines = ["run_key,metric_key,value_num,value_str,unit"]
    for metric in payload["metrics"]:
        lines.append(
            ",".join(
                str(metric.get(field) or "").replace(",", ";")
                for field in ("run_key", "metric_key", "value_num", "value_str", "unit")
            )
        )
    return "\n".join(lines) + "\n"


def render_pdf_bytes(payload: dict[str, Any]) -> bytes:
    """Render a real PDF (ReportLab, pure-python wheel — no system libs needed).
    Same payload/sections as HTML. Imported lazily so the module loads without it."""
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title="PEQH Engineering Quality Report", author="PEQH")
    styles = getSampleStyleSheet()
    story = []
    story.append(Paragraph(payload.get("title", "PEQH Report"), styles["Title"]))
    story.append(Paragraph(f"Generated {payload.get('generated_at', '')} · Template v{payload.get('template_version', '')}", styles["Normal"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Executive summary", styles["Heading2"]))
    story.append(Paragraph(str(payload.get("executive_summary", "")), styles["Normal"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph("Results", styles["Heading2"]))
    run_rows = [["Run", "Audit", "State", "Duration ms", "Cost USD", "Verified"]]
    for r in payload.get("runs", []):
        verified = ""
        if r.get("verification") is not None:
            verified = "passed" if r["verification"].get("passed") else "failed checks"
        run_rows.append([str(r.get("run_key", "")), f"{r.get('audit_key', '')} v{r.get('audit_version', '')}", str(r.get("state", "")), str(r.get("duration_ms") or ""), str(r.get("actual_cost_usd") or ""), verified])
    table = Table(run_rows, repeatRows=1, colWidths=[3.2 * cm, 4.2 * cm, 2.4 * cm, 2.4 * cm, 2.0 * cm, 2.6 * cm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94a3b8")), ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(table)
    story.append(Spacer(1, 10))
    story.append(Paragraph("Metrics", styles["Heading2"]))
    metric_rows = [["Run", "Metric", "Value", "Unit"]]
    for m in payload.get("metrics", [])[:80]:
        metric_rows.append([str(m.get("run_key", "")), str(m.get("metric_key", "")), str(m.get("value_num") if m.get("value_num") is not None else (m.get("value_str") or "")), str(m.get("unit") or "")])
    if len(payload.get("metrics", [])) > 80:
        metric_rows.append(["…", f"+{len(payload['metrics']) - 80} more metrics (see JSON export)", "", ""])
    mtable = Table(metric_rows, repeatRows=1, colWidths=[3.4 * cm, 6.4 * cm, 3.2 * cm, 2.2 * cm])
    mtable.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94a3b8")), ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(mtable)
    story.append(Spacer(1, 10))
    story.append(Paragraph("Findings", styles["Heading2"]))
    if payload.get("findings"):
        f_rows = [["Finding", "Severity", "Classification", "Title"]]
        for f in payload["findings"]:
            f_rows.append([str(f.get("finding_key", "")), str(f.get("severity", "")), str(f.get("classification", "")), str(f.get("title", ""))[:90]])
        ftable = Table(f_rows, repeatRows=1, colWidths=[2.2 * cm, 2.0 * cm, 3.4 * cm, 9.4 * cm])
        ftable.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94a3b8")), ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(ftable)
    else:
        story.append(Paragraph("No findings recorded for these runs.", styles["Normal"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Limitations", styles["Heading2"]))
    for item in payload.get("limitations", []):
        story.append(Paragraph(f"• {item}", styles["Normal"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph("Recommendations", styles["Heading2"]))
    for item in payload.get("recommendations", []):
        story.append(Paragraph(f"• {item}", styles["Normal"]))
    story.append(Spacer(1, 8))
    vs = payload.get("verification_status", {})
    story.append(Paragraph("Verification status", styles["Heading2"]))
    story.append(Paragraph(f"Completed: {vs.get('completed', 0)} · Failed: {vs.get('failed', 0)} · Cancelled: {vs.get('cancelled', 0)} · Unsupported: {vs.get('unsupported', 0)} · Findings by classification: {vs.get('findings_by_classification', {})}", styles["Normal"]))
    doc.build(story)
    return buffer.getvalue()


def generate_report(session_factory, settings, catalog: Catalog, *, run_ids: list[str], fmt: str = "html", generated_by: str = "operator"):
    with session_factory() as session:
        runs = []
        for run_id in run_ids:
            run = session.get(RunRow, run_id) or session.scalar(select(RunRow).where(RunRow.run_key == run_id).limit(1))
            if run is not None:
                runs.append(run)
        payload = build_payload(session, runs, catalog)
        payload_bytes = json.dumps(payload, indent=2, default=str).encode("utf-8")
        sha256 = hashlib.sha256(payload_bytes).hexdigest()
        from sqlalchemy import func as _func

        count = session.scalar(select(_func.count()).select_from(ReportRow)) or 0
        report_key = f"report-{datetime.now(timezone.utc):%Y%m%d}-{(count + 1):04d}"
        settings.reports_dir.mkdir(parents=True, exist_ok=True)
        path = Path(settings.reports_dir) / f"{report_key}.json"
        path.write_bytes(payload_bytes)
        if fmt == "pdf":
            Path(settings.reports_dir, f"{report_key}.pdf").write_bytes(render_pdf_bytes(payload))
        row = ReportRow(
            id=new_id(),
            report_key=report_key,
            run_ids=[r.id for r in runs],
            format=fmt,
            template_version=TEMPLATE_VERSION,
            storage_path=str(path),
            sha256=sha256,
            includes_security_findings=True,
            generated_by=generated_by,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return row, payload
