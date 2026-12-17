---
name: puku-qa-report-generator
description: Generate structured HTML, PDF, JSON or CSV quality reports from stored PEQH runs. Use when asked for a release, benchmark or audit report.
when-to-use: Use when asked to produce, export or share a QA/benchmark report from PEQH runs.
effort: low
context: inline
version: 1.0.0
---

# Puku QA Report Generator

## Purpose

Create reports (`POST /api/v1/reports`) from stored runs: executive summary,
environment, methodology (plan), results, metrics, failures, evidence hashes,
recommendations, verification status — and a mandatory Limitations section.

## Required inputs

- `run_ids`: one or more run IDs/keys
- `format`: `html` | `pdf` | `json` | `csv`

## Procedure

1. Pick runs from Test History; prefer completed runs with matching fingerprints.
2. Generate the report; open the HTML preview and check the Limitations section is populated.
3. Share the format the audience needs (PDF for humans, JSON/CSV for tooling).

## Expected outputs

A stored report with key, SHA-256, and downloadable artifacts in the chosen formats.
Every number traces to a run metric or finding — nothing is invented at render time.

## Verification criteria

Report renders without error; limitations are present; security findings are included
but kept separate from quality scores.

## Error handling

Empty run list: refuse and say which runs are needed. PDF generation uses ReportLab
server-side; if it fails, fall back to HTML and record the failure.

Implementation: `backend/peqh/services/report.py` (repo-relative path).
