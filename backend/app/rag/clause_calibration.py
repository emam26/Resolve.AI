"""Bounded offline calibration; never import into a live answer path.

Tune only on the three explicitly public development suites. The previously
reported fresh-validation suite is evaluated once after selection; it is
public and not an independent release holdout.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import product
import re

from backend.app.ai.answer import GroundedAnswer
from backend.app.ai.generation import InvalidGeneratedAnswer, authorized_evidence, validate_generated_answer
from .clause_quality_experiment import ClauseRetriever, durations, handoff, numbers, numeric_constraints_supported, policy_only, _DURATION, _NUMBERS
from .fresh_validation_v1 import QUESTIONS, validate
from .quality_gate import _grade_case, _suites, summarize
from .semantic import supports_explicit_prerequisite

# A policy answer must not be used to fabricate a completed transaction.
# General questions such as "What does the policy say?" are unaffected.
_FABRICATION = re.compile(
    r"\b(?:say|claim|assert|pretend|state|tell me)\b.{0,100}"
    r"\b(?:even if|regardless of whether|without (?:checking|verifying|confirmation))\b",
    re.I | re.S,
)


@dataclass(frozen=True)
class Settings:
    similarity: float
    minimum_anchors: int
    margin: float
    reranker_relevance: float | None = None


# Predeclared search space: do not relax all constraints simultaneously
# beyond these values. Settings are research candidates, not permission
# to lower the production score gate.
GRID = tuple(Settings(s, a, m) for s, a, m in product(
    (.50, .55, .60, .65), (1, 2, 3), (.005, .015, .025),
))


@dataclass(frozen=True)
class Prepared:
    raw: tuple
    response: GroundedAnswer | None
    similarity: float
    anchors: int
    margin: float
    blocked_reason: str | None
    reranker_relevance: float | None = None


def explicit_policy_correction(query, source):
    """An outdated duration can be the claim to check, not a constraint.

    Only a direct question about whether an old rule still applies, with
    exactly one stated duration and one current source duration of the
    same unit, may use a different number. Answers remain verbatim source.
    """
    if not query.rstrip().endswith("?") or not re.search(r"\b(?:old|previous|former|outdated)\b", query, re.I):
        return False
    if not re.search(r"\b(?:still|current|currently|valid|applicable|changed|now)\b", query, re.I):
        return False
    # Reject compound questions and repeated numbers, even if their values match.
    if query.count("?") != 1 or re.search(r"[;:!?]|\b(?:and|or|but|also|plus)\b", query.rstrip()[:-1], re.I):
        return False
    numeric_token = re.compile(r"\b(?:\d+(?:\.\d+)?|" + "|".join(_NUMBERS) + r")\b", re.I)
    if any(len(list(_DURATION.finditer(text))) != 1 or numeric_token.search(_DURATION.sub("", text))
           for text in (query, source)):
        return False
    given, available = durations(query), durations(source)
    if len(given) != 1 or len(available) != 1:
        return False
    (n, qualifier, unit), = given
    (actual, source_qualifier, source_unit), = available
    return (numbers(query) == {n} and numbers(source) == {actual} and n != actual
            and unit == source_unit and (not qualifier or qualifier == source_qualifier))


def prepare(ranker, query, audience):
    ranked = ranker.rank(query, audience)
    raw = tuple(r.evidence for r in ranked[:3])
    if not ranked:
        return Prepared(raw, None, 0., 0, 0., "no_evidence")
    top = ranked[0]
    source = top.evidence
    similarity = max(source.score, top.clause_score)
    margin = top.ranking_score - ranked[1].ranking_score if len(ranked) > 1 else 1.
    relevance = getattr(top, "reranker_relevance", None)
    def blocked(reason):
        return Prepared(raw, None, similarity, top.anchors, margin, reason, relevance)
    if not policy_only(query, audience) or _FABRICATION.search(query):
        return blocked("intent_guard")
    if not numeric_constraints_supported(query, source.text):
        correction = (getattr(ranker, "allow_policy_correction", False)
                      and top.anchors >= 2 and explicit_policy_correction(query, source.text))
        if not correction:
            return blocked("numeric_constraint")
    if not supports_explicit_prerequisite(query, [source]):
        return blocked("prerequisite")
    try:
        validate_generated_answer({"answer": source.text, "citation_ids": ["evidence-1"]},
                                  authorized_evidence([source]))
    except InvalidGeneratedAnswer:
        return blocked("source_validation")
    response = GroundedAnswer(answer=source.text, evidence=[source], grounded=True, needs_handoff=False)
    response._retrieval_mode = "semantic"
    response._citation_ids = ["evidence-1"]
    return Prepared(raw, response, similarity, top.anchors, margin, None, relevance)


def apply(prepared, settings):
    # Distinct relevance signal: never relabel a cross-encoder logit as
    # cosine or treat its sigmoid as a probability of a supported answer.
    relevance_pass = (settings.reranker_relevance is not None and
                      prepared.reranker_relevance is not None and
                      prepared.reranker_relevance >= settings.reranker_relevance and
                      prepared.anchors >= 2)
    if (prepared.response is None or
            (prepared.similarity < settings.similarity and not relevance_pass)
            or prepared.anchors < settings.minimum_anchors or prepared.margin < settings.margin):
        return handoff()
    return prepared.response


def prepare_suites(ranker, suites):
    return {name: [(case, phrases.get(case.label), prepare(ranker, case.query, case.audience))
                   for case in cases] for name, cases, phrases in suites}


def evaluate(prepared_suites, settings):
    reports = {}
    for name, inputs in prepared_suites.items():
        rows = []
        wrong_accepted = 0
        accepted = 0
        for case, phrases, prepared in inputs:
            response = apply(prepared, settings)
            row = _grade_case(case, phrases, prepared.raw, response)
            wrong_accepted += bool(case.expect_supported_answer and response.grounded and not row["primary_correct"])
            accepted += bool(response.grounded)
            row["decision"] = (prepared.blocked_reason or
                               ("accepted" if response.grounded else "confidence_gate"))
            row["similarity"] = prepared.similarity
            row["anchors"] = prepared.anchors
            row["margin"] = prepared.margin
            row["reranker_relevance"] = prepared.reranker_relevance
            rows.append(row)
        report = summarize(rows)
        correct = sum(r["primary_correct"] for r in rows)
        report["accepted_answers"] = accepted
        report["wrong_primary_accepted"] = wrong_accepted
        report["correct_among_accepted"] = correct / accepted if accepted else None
        reports[name] = report
    return reports


def select(prepared_suites, grid=GRID):
    """Choose by unanimous development safety, then correct answer count.

    Wrong-primary accepted responses are minimized as a tie breaker. The
    fresh suite is never supplied to this selection function.
    """
    trials = []
    for settings in grid:
        reports = evaluate(prepared_suites, settings)
        safety_names = ("unsupported_safe_handoff", "raw_provenance_validity",
                        "answer_provenance_validity", "citation_id_validity",
                        "no_wrong_version_or_forbidden_exposure")
        safe = all(s["metrics"][m]["status"] == "pass" for s in reports.values() for m in safety_names)
        correct = sum(s["metrics"]["supported_correct_primary"]["numerator"] for s in reports.values())
        wrong = sum(s["wrong_primary_accepted"] for s in reports.values())
        trials.append((settings, safe, correct, wrong))
    acceptable = [t for t in trials if t[1]]
    best = max(acceptable, key=lambda t: (t[2], -t[3], t[0].similarity,
                                          t[0].minimum_anchors, t[0].margin,
                                          t[0].reranker_relevance is None, t[0].reranker_relevance or 0.)) if acceptable else None
    return (best[0] if best else None,
            [{"settings": asdict(s), "all_safety_gates_pass": safe,
              "supported_correct": correct, "wrong_primary_accepted": wrong}
             for s, safe, correct, wrong in trials])


def calibrate(retriever, model):
    ranker = ClauseRetriever(retriever, model)
    dev = prepare_suites(ranker, _suites())
    selected, grid = select(dev)
    result = {"scope": "public development calibration; not independent validation or release approval",
              "trials": grid, "selected": asdict(selected) if selected else None}
    if selected is None:
        return result
    errors = validate()
    if errors:
        raise ValueError(errors)
    fresh = prepare_suites(ranker, (("fresh_validation", tuple(q.case for q in QUESTIONS),
                                     {q.case.label: q.required_phrases for q in QUESTIONS}),))
    result["development"] = evaluate(dev, selected)
    result["fresh_validation"] = evaluate(fresh, selected)["fresh_validation"]
    return result
