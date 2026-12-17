---
name: puku-context-auditor
description: Audit context retrieval quality and utilization with Precision@K, Recall@K and MRR against labelled ground truth. Use when measuring whether relevant files/code are found and used efficiently.
when-to-use: Use when asked about retrieval quality, relevant-context ratio, or to run retrieval-benchmark / context-utilization.
effort: medium
context: inline
version: 1.0.0
---

# Puku Context Auditor

## Purpose

Score retrieval with the reference retriever in `retrieval-benchmark` (free, deterministic)
and summarize token utilization from recorded executions (`context-utilization`).

## Required inputs

- Retrieval dataset under `datasets/retrieval/` with ≥20 labelled questions (gate enforced)
- Optional `k` (default 5)

## Procedure

1. Validate the dataset size first — below 20 questions the audit reports INSUFFICIENT_DATA.
2. Run `retrieval-benchmark`; inspect per-question top-k vs relevant files.
3. Run `context-utilization` after metered audits exist; report tokens per verified task with the caveat that token use is not quality.

## Expected outputs

Mean Precision@K, Recall@K, MRR with dataset size always displayed; per-question misses linked as evidence.

## Verification criteria

Metrics appear only at/above the minimum dataset size. The reference retriever is a
baseline — it is not Puku's internal retrieval (undocumented).

## Error handling

Missing dataset: stop and report the authoring gap; never fabricate labels.

Datasets live at `datasets/retrieval/` (repo-relative path convention).
