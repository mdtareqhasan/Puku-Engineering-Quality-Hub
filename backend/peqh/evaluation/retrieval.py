"""Reference retrieval + Precision@K / Recall@K / MRR (Module 03A).

This is a transparent keyword reference retriever over the repo corpus, used as a
baseline. It is NOT Puku's internal retrieval (undocumented). Metrics are only
reported when the labelled dataset meets the minimum size (enforced by the handler).
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "in", "on", "of", "to", "for", "and", "or",
    "how", "what", "where", "when", "which", "who", "does", "do", "can", "this", "that", "it",
    "with", "from", "by", "at", "as", "be", "used", "use", "using",
}

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize(text: str) -> list[str]:
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) > 2 and tok not in STOPWORDS]


def build_index(corpus_files: list[Path]) -> dict[str, Counter]:
    index: dict[str, Counter] = {}
    for path in corpus_files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # Filename tokens weigh double: file names carry strong relevance signal.
        counter = Counter(tokenize(path.name.replace("_", " ").replace("-", " ")))
        counter.update(tokenize(text))
        index[str(path)] = counter
    return index


def rank(index: dict[str, Counter], question: str, k: int) -> list[str]:
    query_terms = set(tokenize(question))
    scored: list[tuple[int, str]] = []
    for path, counts in index.items():
        score = sum(counts.get(term, 0) for term in query_terms)
        if score > 0:
            scored.append((score, path))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [path for _score, path in scored[:k]]


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        return 0.0
    hits = sum(1 for path in ranked[:k] if path in relevant)
    return hits / k


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    hits = sum(1 for path in ranked[:k] if path in relevant)
    return hits / len(relevant)


def reciprocal_rank(ranked: list[str], relevant: set[str]) -> float:
    for idx, path in enumerate(ranked, start=1):
        if path in relevant:
            return 1.0 / idx
    return 0.0


def score_questions(
    index: dict[str, Counter],
    questions: list[dict],
    *,
    k: int = 5,
    to_corpus_path=lambda p: p,
) -> list[dict]:
    """questions: [{id, question, relevant_files: [corpus-relative paths]}]
    to_corpus_path maps a dataset-relative path to the index key form."""
    results = []
    for question in questions:
        relevant = {to_corpus_path(rel) for rel in question.get("relevant_files", [])}
        # rank full list for RR, slice for P@K/R@K
        full = rank(index, str(question.get("question", "")), k=len(index))
        results.append(
            {
                "id": question.get("id"),
                "question": question.get("question"),
                "relevant_files": sorted(relevant),
                "top_k": full[:k],
                "precision_at_k": round(precision_at_k(full, relevant, k), 4),
                "recall_at_k": round(recall_at_k(full, relevant, k), 4),
                "reciprocal_rank": round(reciprocal_rank(full, relevant), 4),
            }
        )
    return results


def ranked_all(index: dict[str, Counter], question: str) -> list[str]:
    return rank(index, question, k=len(index))
