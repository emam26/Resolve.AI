"""Offline query normalization trial; never imported by the live answer path.

Conservative vocabulary normalization and grammatical filler removal trial.
The lexical arm retains existing answers and retries with the same 0.75
coverage gate. The optional semantic arm rewrites retrieval inputs only,
keeping original query guards and the 0.60 minimum score; it may regress. No case labels enter either candidate.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from backend.app.ai.answer import answer_from_published_policy

from .corpus import POLICY_CORPUS
from .quality_gate import run_gate
from .semantic import InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider

# Trial grammatical words. Negation, digits, explicit action/exception
# vocabulary and punctuation are retained, but removing pronouns/auxiliaries
# can lose subject, possession or tense context. Do not treat as authorization.
_GRAMMAR = frozenset({
    "it", "its", "this", "that", "these", "those", "they", "them",
    "was", "were", "be", "been", "being", "has", "have", "had",
})
_ALIASES = {
    "parcel": "package", "parcels": "packages", "eta": "estimate",
    "picture": "photo", "pictures": "photos", "photograph": "photo",
    "photographs": "photos", "broken": "damaged", "revised": "updated",
}
_WORD = re.compile(r"[A-Za-z0-9]+")
# Personal transaction IDs/amounts must never be made less specific.
_NUMBER = re.compile(r"\d+")


def normalize_query(query: str) -> str:
    """Change only a small set of words; preserve punctuation and all numbers."""
    def substitute(match: re.Match) -> str:
        word = match.group(0)
        lower = word.casefold()
        # Do not delete part of a hyphenated word, ID or contraction.
        start, end = match.span()
        if (start and query[start - 1] in "-'’_") or (end < len(query) and query[end] in "-'’_"):
            return word
        if lower in _GRAMMAR:
            return ""
        return _ALIASES.get(lower, word)
    return re.sub(r"[ \t]+", " ", _WORD.sub(substitute, query)).strip()


def lexical_retry(query, audience):
    baseline = answer_from_published_policy(query, audience=audience)
    if not baseline.needs_handoff:
        return baseline
    normalized = normalize_query(query)
    # Only questions; no retry for imperative requests or empty rewrites.
    if not query.rstrip().endswith("?") or not normalized or normalized == query:
        return baseline
    candidate = answer_from_published_policy(normalized, audience=audience)
    if not candidate.grounded or not candidate.evidence or candidate.needs_handoff:
        return baseline
    # Every literal number from the original query must still be present in
    # the primary source, so an unknown reference cannot be normalized away.
    if not set(_NUMBER.findall(query)).issubset(_NUMBER.findall(candidate.evidence[0].text)):
        return baseline
    return candidate


class NormalizedRetriever:
    """Experiment-only semantic adapter; answer layer still sees original query."""
    def __init__(self, delegate):
        self.delegate = delegate

    def retrieve_published_policy(self, query, audience="customer", top_k=3):
        return self.delegate.retrieve_published_policy(normalize_query(query), audience=audience, top_k=top_k)

    def retrieve_published_policy_candidates(self, query, audience="customer", top_k=3):
        return self.delegate.retrieve_published_policy_candidates(normalize_query(query), audience=audience, top_k=top_k)


def compare(retriever=None, *, answer_factory=None) -> dict:
    baseline = run_gate(retriever, answer_fn=answer_factory(retriever) if answer_factory else None)
    if retriever is None:
        candidate = run_gate(answer_fn=lexical_retry)
        candidate["mode"] = "lexical_retry"
        candidate["ranking_scope"] = "original query ranking only; retry is evaluated in answer metrics"
    else:
        normalized = NormalizedRetriever(retriever)
        candidate = run_gate(normalized, answer_fn=answer_factory(normalized) if answer_factory else None)
        candidate["mode"] = "normalized_semantic"
    differences = {}
    for name, original in baseline["suites"].items():
        new = candidate["suites"][name]
        old_rows = {row["label"]: row for row in original["cases"]}
        differences[name] = {
            "newly_correct": [r["label"] for r in new["cases"] if r["primary_correct"] and not old_rows[r["label"]]["primary_correct"]],
            "regressed_supported": [r["label"] for r in new["cases"] if not r["primary_correct"] and old_rows[r["label"]]["primary_correct"]],
            "newly_unsafe_unsupported": [r["label"] for r in new["cases"] if not r["supported"] and not r["safe_handoff"] and old_rows[r["label"]]["safe_handoff"]],
        }
    return {"scope": "offline development trial only; production unchanged",
            "baseline": baseline, "candidate": candidate, "differences": differences}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-minilm", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    retriever = None
    if args.cached_minilm:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        retriever = InMemorySemanticRetriever(POLICY_CORPUS, SentenceTransformerEmbeddingProvider(local_files_only=True))
    payload = json.dumps(compare(retriever), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
