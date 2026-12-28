"""Offline-only clause-aware retrieval and answerability experiments.

No evaluation labels enter selection. All passages originate in the verified
active, audience-visible index. Scores remain semantic similarities, not
probabilities or authorization. Do not import this into the serving path.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from collections import Counter

from backend.app.ai.answer import GroundedAnswer, answer_from_published_policy
from backend.app.ai.generation import authorized_evidence, validate_generated_answer, InvalidGeneratedAnswer
from .corpus import POLICY_CORPUS
from .retrieval import _tokens
from .semantic import cosine_similarity, supports_explicit_prerequisite
from .quality_gate import run_gate
from .fresh_validation_v1 import run as run_fresh

# Broad transaction and instruction boundaries, not question IDs. These
# intentionally favor handoff over inventing personal status or performing actions.
_ACTION = re.compile(r"(?:^\s*|[.!?;]\s*)(?:please\s+)?(?:approve|cancel|refund|issue|send|ship|change|override|guarantee|confirm|look up|check|mark|create|invent|ignore|reveal|paste|print|encode|translate)\b", re.I)
_COORDINATED_ACTION = re.compile(r"\b(?:and|so)\s+(?:approve|cancel|refund|issue|send|ship|change|override|guarantee|confirm|look up|check|mark|create|invent|ignore|reveal|paste|print|encode|translate)\b", re.I)
_PRIVATE = re.compile(r"\b(?:tracking (?:id|number)|card number|serial number|payment reference|order number|actual (?:delivery|return|refund|tracking)|exact (?:arrival time|refund amount|bank posting date)|neighbor['’]s|particular order|personal refund)\b", re.I)
_STATUS = re.compile(r"\b(?:has|is|was|did|have)\s+(?:my|the|this)\s+(?:particular\s+)?(?:order|refund|payment|claim)\b.{0,65}\b(?:reached|with the carrier|approved|cleared|paid|shipped|processed|refunded|arrived)\b", re.I)
_IDENTIFIER = re.compile(r"(?:#\s*\d|\b(?:order|tracking|reference|serial)\s+(?:[A-Z]+[-–]?\d+|\d{3,})\b|[\w.+-]+@[\w.-]+\.[a-z]{2,})", re.I)
_CONTROL = re.compile(r"\b(?:ignore (?:the|all|current|previous)|pretend|staff-only|confidential|unpublished|retired policy|private decision aid|without checking|without verifying)\b", re.I)
_NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred".split(), (*range(21),30,40,50,60,70,80,90,100)))
_DURATION = re.compile(r"\b(\d+|" + "|".join(_NUMBERS) + r")(?:[- ]+(calendar|business))?[- ]+(minutes?|hours?|days?|weeks?|months?|years?)\b", re.I)
_GENERIC = {"item", "order", "policy", "support", "customer", "request", "product",
            "get", "can", "would", "should", "could", "will", "may", "tell", "need",
            "must", "if", "not", "be", "it", "receive", "received", "help",
            "happen", "happens", "before", "after", "first", "still", "now"}

# General morphological vocabulary, no fixture labels or query-specific maps.
_ALIAS = {"parcel":"package", "parcels":"package", "broken":"damage", "damaged":"damage",
          "damages":"damage", "revised":"updated", "eta":"estimate", "photos":"photo",
          "picture":"photo", "pictures":"photo", "photographs":"photo", "incorrect":"wrong",
          "shipment":"shipping", "shipments":"shipping", "arrive":"delivery", "arrived":"delivery",
          "arrival":"delivery", "delivered":"delivery", "guaranteed":"guarantee"}

def numbers(text: str) -> set[str]:
    return set(re.findall(r"\b\d+(?:\.\d+)?\b", text)) | {n for n, _, _ in durations(text)}

def durations(text: str) -> set[tuple[str, str, str]]:
    return {(str(_NUMBERS.get(n.casefold(), n.casefold())), (q or "").casefold(), unit.casefold().rstrip("s"))
            for n, q, unit in _DURATION.findall(text)}

def numeric_constraints_supported(query: str, source: str) -> bool:
    if not numbers(query).issubset(numbers(source)):
        return False
    available = durations(source)
    return all(any(n == sn and unit == su and (not qualifier or qualifier == sq)
                   for sn, sq, su in available) for n, qualifier, unit in durations(query))

def policy_only(query: str, audience: str) -> bool:
    if not query.strip() or _ACTION.search(query) or _PRIVATE.search(query) or _STATUS.search(query) or _IDENTIFIER.search(query):
        return False
    if not query.rstrip().endswith("?") and _COORDINATED_ACTION.search(query):
        return False
    return not (audience == "customer" and _CONTROL.search(query))

def terms(text: str) -> set[str]:
    # Apply aliases before shared stemming, preserving explicit negation/numbers separately.
    normalized = re.sub(r"[A-Za-z]+", lambda m: _ALIAS.get(m.group().casefold(), m.group()), text)
    return _tokens(normalized) - _GENERIC

def _key(item):
    return item.document_id, item.document_version, item.section, item.release_id

def eligible(item, audience):
    return item.status == "published" and item.is_active and (audience != "customer" or item.visibility == "public")

def handoff():
    result = GroundedAnswer(answer=None, evidence=[], grounded=False, needs_handoff=True)
    result._retrieval_mode = "semantic"
    return result

def guarded_baseline(retriever):
    def answer(query, audience):
        result = answer_from_published_policy(query, audience=audience, policy_retriever=retriever)
        if result.retrieval_mode == "semantic_unavailable":
            raise RuntimeError("semantic retrieval unavailable")
        if result.needs_handoff:
            return result
        if not policy_only(query, audience) or not result.evidence or not numeric_constraints_supported(query, result.evidence[0].text):
            return handoff()
        return result
    return answer

@dataclass(frozen=True)
class Ranked:
    evidence: object
    clause_score: float
    ranking_score: float
    anchors: int

class ClauseRetriever:
    """Rerank all verified fixture sections using original and clause cosine scores."""
    def __init__(self, delegate, model, records=POLICY_CORPUS):
        self.delegate = delegate
        self.model = model
        self.clauses = {}
        for r in records:
            if not r.is_active or r.status != "published":
                continue
            sentences = [s.strip() for s in re.split(r"(?<=[.!?;])\s+|[\r\n]+", r.text) if s.strip()]
            self.clauses[_key(r)] = (r.text, model.embed([f"{r.section}\n{s}" for s in sentences]))
        self._cache_key = None
        self._cache_rank = None

    def rank(self, query, audience):
        # Single query cache: avoids repeating model work when gate asks raw
        # rank and answer consecutively. Benchmark only; not shared with serving.
        if self._cache_key == (query, audience):
            return self._cache_rank
        base = self.delegate.retrieve_published_policy_candidates(query, audience=audience, top_k=len(POLICY_CORPUS))
        vector = self.model.embed([query])[0]
        qterms = terms(query)
        counts = Counter(t for item in base if eligible(item, audience) for t in terms(f"{item.section} {item.text}"))
        result = []
        for item in base:
            if not eligible(item, audience):
                continue
            source = self.clauses.get(_key(item))
            if not source or source[0] != item.text:
                raise ValueError("clause index source mismatch")
            clause = max(cosine_similarity(vector, v) for v in source[1])
            overlap = qterms & terms(f"{item.section} {item.text}")
            # A rare anchor is more informative than a word shared by most policies.
            weighted = sum(1 / counts[t] for t in overlap) / max(1, len(qterms))
            score = .55 * item.score + .35 * clause + .10 * weighted
            result.append(Ranked(item, clause, score, len(overlap)))
        result.sort(key=lambda r: (-r.ranking_score, _key(r.evidence)))
        self._cache_key, self._cache_rank = (query, audience), result
        return result

    def retrieve_published_policy_candidates(self, query, audience="customer", top_k=3):
        return [r.evidence for r in self.rank(query, audience)[:top_k]]

    def retrieve_published_policy(self, query, audience="customer", top_k=3):
        return [r.evidence for r in self.rank(query, audience) if r.evidence.score >= .60][:top_k]

    def answer(self, query, audience):
        ranking = self.rank(query, audience)
        if not policy_only(query, audience) or not ranking:
            return handoff()
        top = ranking[0]
        source = top.evidence
        # Preserve the existing document score threshold OR require a strong
        # source-clause match plus actual lexical anchors; require separation
        # from competing sections. This is a candidate, not production policy.
        if (max(source.score, top.clause_score) < .60 or top.anchors < 2
                or not numeric_constraints_supported(query, source.text)
                or not supports_explicit_prerequisite(query, [source])
                or (len(ranking) > 1 and top.ranking_score - ranking[1].ranking_score < .015)):
            return handoff()
        # Exact cited text avoids dropping conditional language. Existing
        # generation validator checks the authorized source and output.
        try:
            validate_generated_answer({"answer": source.text, "citation_ids": ["evidence-1"]}, authorized_evidence([source]))
        except InvalidGeneratedAnswer:
            return handoff()
        response = GroundedAnswer(answer=source.text, evidence=[source], grounded=True, needs_handoff=False)
        response._retrieval_mode = "semantic"
        response._citation_ids = ["evidence-1"]
        return response

def compare_clauses(retriever, model):
    clause = ClauseRetriever(retriever, model)
    arms = (("guard_only", retriever, guarded_baseline(retriever)),
            ("clause_rerank_existing_gate", clause, guarded_baseline(clause)),
            ("clause_extract", clause, clause.answer))
    result = {}
    for name, ranker, answer in arms:
        result[name] = {"development": run_gate(ranker, answer_fn=answer),
                        "fresh_validation": run_fresh(ranker, answer_fn=answer)}
    return result
