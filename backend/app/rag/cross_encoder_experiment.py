"""Offline ranking experiment using a pinned local cross-encoder.

Reranks only the same already verified, authorized clause candidates.
No benchmark labels are used to construct query/passage pairs. No serving
code or policy text is changed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math

from .clause_calibration import GRID, Settings, evaluate, prepare_suites, select
from .clause_quality_experiment import ClauseRetriever, _key
from .fresh_validation_v1 import QUESTIONS, validate
from .quality_gate import _suites


def _sigmoid(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("nonfinite cross-encoder logit")
    if value >= 0:
        return 1 / (1 + math.exp(-value))
    exp = math.exp(value)
    return exp / (1 + exp)


class LocalCrossEncoder:
    def __init__(self, model_dir):
        from sentence_transformers import CrossEncoder
        from torch.nn import Identity
        self.model = CrossEncoder(str(model_dir), device="cpu", local_files_only=True,
                                  trust_remote_code=False, token=False,
                                  model_kwargs={"use_safetensors": True})
        self.activation = Identity()

    def score(self, query, passages):
        if not passages:
            return []
        return self.model.predict([(query, p) for p in passages], batch_size=16,
                                  show_progress_bar=False, convert_to_numpy=True, activation_fn=self.activation)


class CrossEncoderCandidates:
    """Store scores only within one immutable synthetic benchmark run."""
    def __init__(self, clause_ranker, scorer):
        self.clause_ranker = clause_ranker
        self.scorer = scorer
        self.cache = {}

    def score(self, query, audience):
        key = (query, audience)
        if key not in self.cache:
            rows = self.clause_ranker.rank(query, audience)
            passages = [f"{r.evidence.section}\n{r.evidence.text}" for r in rows]
            scores = list(self.scorer.score(query, passages))
            if len(scores) != len(rows):
                raise ValueError("cross-encoder scores do not match candidate count")
            self.cache[key] = [(row, _sigmoid(score)) for row, score in zip(rows, scores)]
        return self.cache[key]


@dataclass(frozen=True)
class CrossRanked:
    evidence: object
    clause_score: float
    ranking_score: float
    anchors: int
    reranker_relevance: float


# Additional predeclared arms may accept a high relevance score with >=2
# literal anchors despite lower cosine. Safety checks and exact source
# validation still apply; this is benchmark-only calibration.
CROSS_GRID = GRID + tuple(Settings(.55, 2, margin, threshold)
                          for margin in (.015, .035, .07)
                          for threshold in (.90, .97, .995))
# Follow-up grid motivated by development rank-one confidence rejections.
# The alternate relevance route still needs two anchors even at a general
# minimum of one. No fresh-validation row enters selection.
CROSS_GRID += tuple(Settings(.50, anchors, margin, threshold)
                    for anchors, margin in ((1, .015), (2, .005))
                    for threshold in (.90, .95, .97, .995))


class CrossEncoderRanker:
    allow_policy_correction = True
    def __init__(self, candidates, weight):
        if weight not in (0.7, 1.0):
            raise ValueError("unsupported predeclared cross-encoder weight")
        self.candidates = candidates
        self.weight = weight

    def rank(self, query, audience):
        # The bounded sigmoid is a ranking transform, NOT an answer
        # probability. Original cosine values and lexical anchors survive.
        ranked = [CrossRanked(row.evidence, row.clause_score, self.weight * score + (1-self.weight) * row.ranking_score, row.anchors, score)
                  for row, score in self.candidates.score(query, audience)]
        return sorted(ranked, key=lambda row: (-row.ranking_score, _key(row.evidence)))


def compare_cross_encoder(retriever, model, scorer):
    """Select across both rankers using development only, evaluate once."""
    candidates = CrossEncoderCandidates(ClauseRetriever(retriever, model), scorer)
    trials = {}
    winners = []
    for weight in (0.7, 1.0):
        ranker = CrossEncoderRanker(candidates, weight)
        prepared = prepare_suites(ranker, _suites())
        settings, grid = select(prepared, CROSS_GRID)
        report = {"selected": asdict(settings) if settings else None, "trials": grid}
        if settings is not None:
            report["development"] = evaluate(prepared, settings)
            metrics = report["development"].values()
            correct = sum(s["metrics"]["supported_correct_primary"]["numerator"] for s in metrics)
            wrong = sum(s["wrong_primary_accepted"] for s in metrics)
            winners.append((correct, -wrong, weight, settings, ranker))
        trials[str(weight)] = report
    result = {"scope": "offline public development selection; no independent release holdout",
              "arms": trials, "winner": None}
    if not winners:
        return result
    _, _, weight, settings, ranker = max(winners, key=lambda x: x[:3])
    # Validation questions have been viewed in earlier experiments, so this
    # is a public validation measurement, never a blind test.
    errors = validate()
    if errors:
        raise ValueError(errors)
    fresh = prepare_suites(ranker, (("fresh_validation", tuple(q.case for q in QUESTIONS),
                                     {q.case.label: q.required_phrases for q in QUESTIONS}),))
    result["winner"] = {"weight": weight, "settings": asdict(settings),
                        "fresh_validation": evaluate(fresh, settings)["fresh_validation"]}
    return result
