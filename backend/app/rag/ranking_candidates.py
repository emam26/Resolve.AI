"""Offline public-synthetic ranking candidates; NOT an answer provider.

BM25 and RRF scores are not cosine similarities, confidence probabilities,
or permission to answer. Keep this module out of the live serving path.
"""
from __future__ import annotations

from collections import Counter
from math import isfinite, log
from typing import Sequence

from .corpus import POLICY_CORPUS
from .models import PolicyAudience, PolicyEvidence, PolicyRecord
from .retrieval import _VALID_AUDIENCES, _audience_allows, _evidence, _token_sequence


def _key(item: PolicyRecord | PolicyEvidence) -> tuple[str, str, str, str]:
    return item.document_id, item.document_version, item.section, item.release_id


def rank_bm25(
    query: str,
    audience: PolicyAudience = "customer",
    top_k: int = 3,
    *,
    corpus: Sequence[PolicyRecord] = POLICY_CORPUS,
    k1: float = 1.2,
    b: float = 0.75,
) -> list[PolicyEvidence]:
    """BM25 Okapi over the eligible corpus, with baseline normalization."""
    if audience not in _VALID_AUDIENCES or type(top_k) is not int or top_k < 1:
        raise ValueError("invalid audience or top_k")
    if not isfinite(k1) or not isfinite(b) or k1 <= 0 or not 0 <= b <= 1:
        raise ValueError("invalid BM25 parameters")
    query_terms = set(_token_sequence(query))
    if not query_terms:
        return []
    records = [record for record in corpus if _audience_allows(record, audience)]
    if not records:
        return []
    if len({_key(record) for record in records}) != len(records):
        raise ValueError("duplicate eligible policy section identity")
    counts = [Counter(_token_sequence(f"{r.section} {r.text}")) for r in records]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / len(lengths)
    if not average:
        return []
    df = Counter(term for count in counts for term in count)
    idf = {
        term: log(1 + (len(records) - df[term] + 0.5) / (df[term] + 0.5))
        for term in query_terms if df[term]
    }
    ranked: list[tuple[float, PolicyRecord]] = []
    for record, count, length in zip(records, counts, lengths):
        normalizer = k1 * (1 - b + b * length / average)
        score = sum(
            idf[term] * count[term] * (k1 + 1) / (count[term] + normalizer)
            for term in sorted(idf) if count[term]
        )
        if score > 0:
            ranked.append((score, record))
    ranked.sort(key=lambda pair: (-pair[0], *_key(pair[1])))
    return [_evidence(record, score) for score, record in ranked[:top_k]]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[PolicyEvidence]],
    *,
    audience: PolicyAudience = "customer",
    top_k: int = 3,
    rank_constant: int = 60,
) -> list[PolicyEvidence]:
    """Fuse already eligible ranked lists; reject conflicting source text.

    Only for the public offline experiment. Source retrievers must filter
    before their own limits; this additional check is defense in depth.
    """
    if audience not in _VALID_AUDIENCES or type(top_k) is not int or top_k < 1 or type(rank_constant) is not int or rank_constant < 1:
        raise ValueError("invalid RRF parameters")
    evidence_by_key: dict[tuple[str, str, str, str], PolicyEvidence] = {}
    totals: Counter = Counter()
    for ranking in rankings:
        seen: set[tuple[str, str, str, str]] = set()
        rank = 0
        for item in ranking:
            if (item.status != "published" or not item.is_active
                    or (audience == "customer" and item.visibility != "public")):
                continue
            key = _key(item)
            previous = evidence_by_key.get(key)
            if previous is not None and (
                previous.text != item.text or previous.visibility != item.visibility
            ):
                raise ValueError("inconsistent evidence for the same policy identity")
            if key in seen:
                continue
            seen.add(key)
            rank += 1
            evidence_by_key[key] = item
            totals[key] += 1 / (rank_constant + rank)
    keys = sorted(totals, key=lambda key: (-totals[key], *key))
    return [
        evidence_by_key[key].model_copy(update={"score": totals[key]})
        for key in keys[:top_k]
    ]
