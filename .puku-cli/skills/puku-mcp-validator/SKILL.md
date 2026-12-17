---
name: puku-mcp-validator
description: Validate MCP server configuration safely (config-only by default). Use when checking MCP scope, duplicates, missing env vars or policy violations.
when-to-use: Use when asked to check MCP health or run mcp-health. Live probing needs separate privileged approval.
effort: low
context: inline
version: 1.0.0
---

# Puku MCP Validator

## Purpose

Run `mcp-health`: `puku-cli mcp doctor --config-only --json` — configuration source,
scope, duplicates, missing env vars, policy violations, OAuth state. Spawns nothing.

## Required inputs

None. Optional product version pin via the run's environment fingerprint.

## Procedure

1. Run the config-only audit (default, safe).
2. Report servers_total and any error findings with the raw JSON artifact linked.
3. Live connection checks are a separate privileged audit — require explicit per-run approval and trusted directories only.

## Expected outputs

Findings per configuration error; a zero-server result is a valid clean baseline, not a failure.

## Verification criteria

Doctor exit code 0 and parseable JSON. Without `--config-only` the CLI spawns stdio
servers and contacts remotes — never do that as a default.

## Error handling

Unparseable doctor output: record as test-infrastructure failure with the raw artifact.

Capability probe for `mcp.doctor` lives in `backend/peqh/adapters/environment.py`.
