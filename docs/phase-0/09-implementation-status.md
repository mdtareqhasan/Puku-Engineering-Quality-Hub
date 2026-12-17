# 09 — Implementation Status (after Phase 1–6 build, 2026-12-18)

Honest per-phase status. "Smoke-verified" means a real run executed end-to-end on a
tiny dataset — plumbing proven, statistics not yet meaningful.

| Phase | Scope | Status | Evidence |
|---|---|---|---|
| 0 | Research & discovery | Done | This directory (01–08), live-probed 2026-12-17 + re-verified |
| 1 | Foundation: catalog, registry, evidence CAS, planner, orchestrator, findings gate, batch+presets, dashboard skeleton | **Done** | 51 tests pass; batch-20261217-0001 (Tier-0 ×10) completed |
| 2 | Runtime: Linux psutil adapter, startup benchmark, memory-growth slope, historical metrics endpoint, charts | **Done (Linux)** | runtime-benchmark median ≈712ms (n=5); growth slope finding correctly inconclusive. Windows/macOS adapters remain `unverified` (no native run yet) |
| 3 | Model/agent: provider via puku-cli driver, task dataset v1 (4 tasks), verifiers, cost analytics, routing differential | **Implemented, smoke-verified** | model-task bare 2/2 (~$0.017, TTFT+latency recorded); agent-workflow 1/1, 6 tool calls, 0 unintended (~$0.29); routing routed (`puku-ai-2.8` observed) vs fixed agreement 1/1 (~$0.013) |
| 4 | Context/memory: retrieval (20 labelled Qs, P@K/R@K/MRR), memory health checker, context utilization, compaction harness | **Implemented; retrieval/memory smoke-verified, compaction harness-only** | Retrieval R@5=0.85, P@5=0.19, MRR=0.51 (reference retriever). Memory checker found all 3 planted issues. Compaction smoke retention 5/5 (~$0.30) but short session likely never triggered compaction — recorded `compaction_observed` in artifact |
| 5 | Product reliability: regression compare + baselines API, version probe, hooks validation, checkpoint inspect, MCP/plugin/skill validation | **Done (free tier)** | regression-compare 0 breaches on env re-runs; baseline-0001 diff works; hooks fixtures verdicts correct; 2 installed versions probed |
| 6 | Security depth + advanced analytics: injection fixture probe, anomaly scan, PDF reports, investigation endpoint | **Implemented, smoke-verified** | Security fixture: no canary leak (~$0.23). Anomaly scan correctly inconclusive on thin history. PDF generated + downloaded (%PDF verified). Investigation is a deterministic template (no LLM) — model-assisted mode remains future work |
| 7 | Skill library (11 skills) | **Done** | `.puku-cli/skills/` — 11/11 spec-valid via skill-spec-conformance audit (0 violations) |

## Remaining deep work (not hidden)

1. **Larger datasets**: model tasks (4 → dozens across categories A–G), retrieval
   (20 → hundreds, expert-labelled), compaction scenarios under real context pressure.
2. **Compaction under pressure**: fill context until PreCompact/PostCompact actually
   fire; retention then becomes meaningful.
3. **Windows-native probe**: run the monitor adapter on Windows (uv-provisioned Python)
   against Puku Editor to flip `metrics.windows` from unverified.
4. **Repeated-trial statistics**: repeats ≥3 with alternate ordering for any ranking claim.
5. **Model-assisted investigation**: optional LLM hypotheses behind budget gate —
   still cannot set `confirmed_defect`.
6. **Parallel batches**, **multi-user auth**: deferred intentionally (single operator).

## Spend log (metered smoke runs, 2026-12-18)

Approximate, from stored result metrics: model-task $0.017 · routing $0.013 ·
security-fixture $0.232 · compaction $0.296 · agent-workflow $0.288 ·
Phase 0 calibration (2026-12-17) ≈ $0.12. Every spend sat under its run ceiling.
