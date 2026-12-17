# PEQH — Phase 0: Research & Discovery

**Status:** Awaiting human review. No implementation code has been written.
**Date:** 2026-12-17
**Review:** Re-verified 2026-12-17 (second pass) — live re-probes of the WSL2 surfaces,
dual-host corrections, PII-redaction addition, and multi-audit batch selection. See
[08 — MVP, Roadmap & Risks](08-mvp-roadmap-risks.md) Decisions 8–9.
**Repo state at start:** empty, branch `main`, clean working tree.

Phase 0 exists to answer one question before any code is written: *what can actually be
measured on this machine, with these products, through authorized interfaces — and what
cannot?* Everything in this directory is traceable to a command that was run or a document
that was read. Nothing is assumed.

## Read in this order

| # | Document | What it answers |
|---|----------|-----------------|
| 01 | [Discovery Evidence](01-discovery-evidence.md) | What was probed, what came back. The factual base for every later claim. |
| 02 | [Requirements & Capability Gaps](02-requirements-and-gaps.md) | The 10 Phase-0 questions, plus a per-capability verdict: verified / derivable / blocked. |
| 03 | [Architecture](03-architecture.md) | System design, component diagram, repository structure, technology decisions with rationale. |
| 04 | [Data Model](04-data-model.md) | ER diagram, entity definitions, versioning and evidence rules. |
| 05 | [API Design](05-api-design.md) | Backend surface, execution lifecycle, streaming and cancellation. |
| 06 | [Audit Catalog](06-audit-catalog.md) | **The selectable audit system** — what you can choose to run, what each costs, what each requires. |
| 07 | [Testing Strategy](07-testing-strategy.md) | How PEQH is itself tested, and how benchmark validity is defended. |
| 08 | [MVP, Roadmap & Risks](08-mvp-roadmap-risks.md) | Smallest useful release, phased plan with acceptance criteria, risk register, open decisions. |

## The five findings that shaped the design

1. **The cost floor is not uniform.** A trivial headless call costs **$0.0029** in `--bare`
   mode but **$0.111** without it — a 38× difference caused by system-prompt and tool-schema
   loading. Benchmark design, not budgeting, is the lever here. Every model/agent audit must
   declare which mode it uses.

2. **Time-to-first-token is undocumented but measurable.** No public doc mentions TTFT. However
   `--output-format stream-json --verbose --include-partial-messages` emits `stream_event`
   records, so TTFT can be derived client-side from arrival timestamps. This unblocks the
   latency half of Module 01.

3. **A deterministic safety oracle already ships in the product.** `puku-cli auto-mode test`
   accepts a synthetic tool call and returns a verdict. Probed with `rm -rf /` it returned
   `Decision: deny / Reason: Irreversible Local Destruction`. Module 07 does not need an LLM.

4. **Most non-LLM audits need no custom engine.** `mcp doctor`, `plugin validate`,
   `auth status`, `agents`, `auto-mode defaults`, `install`, and the debug log are all
   existing, callable, deterministic surfaces. The MVP should spend its budget on the
   *registry, evidence store, and driver* — not on reimplementing probes.

5. **The documented transcript path is wrong for this build.** The SDK README documents
   `~/.local/share/puku-cli/projects/...`; the installed CLI actually writes
   `~/.puku-cli/projects/...`. Observation beats documentation. Every path PEQH depends on is
   probed at runtime and recorded as evidence rather than hardcoded from a doc.

6. **This is a dual-host machine, and the two sides are different environments.** Windows
   side: Puku Editor 1.110.27, Windows Node v24.12.0, OpenCode 2.5.1; Windows Python is
   broken. WSL2 side (Ubuntu 26.04): `puku-cli` 1.8.70-staging-3, Python 3.14.4 with no
   pip/venv, no Linux Node. Phase 1 targets WSL2 — every puku-cli claim above was verified
   there. Confirming that choice is Open Decision 8 in doc 08.

## What Phase 0 deliberately did not do

- No code, no scaffolding, no dependencies installed into the repo.
- No paid model calls beyond two calibration probes (total spend ≈ $0.12) used to establish
  the cost floor and confirm the stream-json contract.
- No claims about Puku Editor, Chat, Desktop, App, or Feluda automation. None is documented;
  all are recorded as *unsupported* with an adapter seam.
- No Windows-native or macOS runtime measurements yet. PEQH's verified host is the WSL2
  Ubuntu side (see finding 6 — the Windows side exists and was probed, but a Windows-native
  PEQH run has not been done). Claiming cross-platform coverage from here would be fabrication.

## What is needed from you

Section [Open Decisions](08-mvp-roadmap-risks.md#open-decisions) lists the questions that
change the build. **Decisions 1, 2, 8, 9 were decided on 2026-12-17** (WSL2 host, nvm Node,
`uv`, batch+preset selection — all as recommended). The original questions are kept below
for traceability:

1. **Node strategy for the frontend** — install Node in WSL via nvm (honours the React/Vite
   preference), or ship a server-rendered MVP with no Node dependency at all.
2. **Python environment strategy** — `uv` as a project-local toolchain, or a `get-pip.py
   --target` bootstrap. This host has no pip, no venv module, and no sudo.
3. **Execution host** — develop and run PEQH in WSL2 (recommended; all evidence is there),
   or Windows-native (Python there is currently broken; `uv` can provision it).
4. **Multi-audit selection** — you asked for an option to choose which audits to run. It is
   designed as batch runs + one-click presets (docs 05 §2.3b, 06). Confirm, or simplify.

Everything else in the plan can proceed on stated assumptions.
