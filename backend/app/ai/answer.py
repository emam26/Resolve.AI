"""Controlled grounded-answer behavior with no model or external service call."""

import re
from typing import Protocol, Sequence

from pydantic import BaseModel, ConfigDict, PrivateAttr

from backend.app.diagnostics import log_event
from backend.app.ai.generation import (
    InvalidGeneratedAnswer,
    PolicyAnswerPrompt,
    PolicyAnswerProvider,
    PromptExecutionScope,
    UntrustedCustomerMemory,
    authorized_evidence,
    build_policy_answer_prompt,
    validate_generated_answer,
)
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.models import PolicyAudience, PolicyEvidence, PolicyRecord
from backend.app.rag.retrieval import (
    is_sufficient_policy_match,
    retrieve_published_policy,
)
from backend.app.rag.semantic import (
    DEFAULT_SEMANTIC_MINIMUM_SCORE,
    is_applicable_policy_evidence,
    is_sufficient_semantic_match,
    supports_explicit_prerequisite,
)


class GroundedAnswer(BaseModel):
    """The exact M2 answer shape, including explicit uncertainty state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    answer: str | None
    evidence: list[PolicyEvidence]
    grounded: bool
    needs_handoff: bool
    _retrieval_mode: str = PrivateAttr(default="lexical")
    _generation_mode: str = PrivateAttr(default="deterministic")
    _citation_ids: list[str] = PrivateAttr(default_factory=list)

    @property
    def retrieval_mode(self) -> str:
        """Internal execution mode; excluded from the frozen M2 JSON shape."""

        return self._retrieval_mode

    @property
    def generation_mode(self) -> str:
        """Internal response formulation mode, excluded from M2 JSON."""

        return self._generation_mode

    @property
    def citation_ids(self) -> list[str]:
        """Server-mapped IDs for the evidence supporting the answer."""

        return list(self._citation_ids)


class PolicyRetriever(Protocol):
    """Injected retrieval boundary for published, audience-visible evidence.

    Implementations must apply publication status and audience visibility
    filtering before returning evidence.  A semantic implementation may use
    pgvector or an offline deterministic equivalent; the answer layer does not
    know which storage backend produced the evidence.
    """

    def retrieve_published_policy(
        self,
        query: str,
        audience: PolicyAudience = "customer",
        top_k: int = 3,
    ) -> Sequence[PolicyEvidence]:
        """Return only published evidence visible to the requested audience."""


_TEMPORAL_QUALIFIER = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|"
    r"twelve|thirteen|fourteen)\s+(?:calendar|business)\s+days?\b",
    re.IGNORECASE,
)
_FOCUS_STOPWORDS = frozenset(
    {
        "a", "after", "an", "and", "are", "before", "both", "can", "do",
        "does", "first", "for", "how", "i", "in", "is", "it", "me", "my",
        "of", "on", "or", "should", "the", "this", "to", "what", "when",
        "where", "which", "who", "with", "you",
    }
)
_FOCUS_ALIASES = {
    "contact": "report",
    "contacts": "report",
    "checking": "check",
    "checks": "check",
    "checked": "check",
    "locations": "location",
    "places": "location",
    "place": "location",
    "people": "household",
    "person": "household",
    "persons": "household",
    "members": "household",
    "reporting": "report",
    "reports": "report",
    "reported": "report",
}


def _focus_terms(value: str) -> set[str]:
    return {
        _FOCUS_ALIASES.get(token, token)
        for token in re.findall(r"[a-z0-9]+", value.casefold())
        if token not in _FOCUS_STOPWORDS
    }


def _question_focus_terms(query: str) -> set[str]:
    match = re.search(r"\b(?:what|which|where|who|how)\b([^?]*)", query, re.I)
    if not match or not re.search(r"\b(?:and|both|before|first)\b", match.group(1), re.I):
        return set()
    return _focus_terms(match.group(1))


def _covers_question_focus(
    query: str,
    evidence: Sequence[PolicyEvidence],
) -> bool:
    focus = _question_focus_terms(query)
    if not {"check", "report"}.issubset(focus):
        return True
    return bool(evidence) and focus.issubset(
        _focus_terms(f"{evidence[0].section} {evidence[0].text}")
    )


def _prefer_same_version_focused_evidence(
    query: str,
    evidence: Sequence[PolicyEvidence],
) -> list[PolicyEvidence]:
    """Prefer a better-supported facet only within the same active policy version.

    This affects answer/citation selection, not retrieval authorization. It only
    considers evidence already above the unchanged semantic gate and requires
    an explicitly multi-part question plus a strict increase in query-focus
    coverage. Ties retain similarity ranking.
    """

    focus = _question_focus_terms(query)
    if len(focus) < 2 or not evidence:
        return list(evidence)

    primary = evidence[0]
    if (
        primary.score < DEFAULT_SEMANTIC_MINIMUM_SCORE
        or primary.status != "published"
        or not primary.is_active
    ):
        return list(evidence)
    primary_identity = (
        primary.document_id,
        primary.document_version,
        primary.release_id,
        primary.visibility,
    )

    def coverage(item: PolicyEvidence) -> int:
        terms = _focus_terms(f"{item.section} {item.text}")
        return len(focus & terms)

    best_index = 0
    best_coverage = coverage(primary)
    for index, candidate in enumerate(evidence[1:], start=1):
        identity = (
            candidate.document_id,
            candidate.document_version,
            candidate.release_id,
            candidate.visibility,
        )
        if (
            identity != primary_identity
            or candidate.status != "published"
            or not candidate.is_active
            or candidate.score < DEFAULT_SEMANTIC_MINIMUM_SCORE
            or not supports_explicit_prerequisite(query, (candidate,))
        ):
            continue
        candidate_coverage = coverage(candidate)
        if candidate_coverage > best_coverage:
            best_index = index
            best_coverage = candidate_coverage

    if best_index == 0:
        return list(evidence)
    return [evidence[best_index], *evidence[:best_index], *evidence[best_index + 1 :]]


def _answer_text(evidence: PolicyEvidence, corpus: Sequence[PolicyRecord]) -> str:
    """Use only a deterministic template attached to the cited policy record."""

    for record in corpus:
        if (
            record.document_id == evidence.document_id
            and record.document_version == evidence.document_version
            and record.section == evidence.section
            and record.release_id == evidence.release_id
            and record.status == "published"
            and record.visibility == evidence.visibility
            and record.is_active
            and record.text == evidence.text
        ):
            answer_text = record.answer_text or record.text
            missing = {
                match.group(0).casefold()
                for match in _TEMPORAL_QUALIFIER.finditer(record.text)
                if match.group(0).casefold() not in answer_text.casefold()
            }
            if missing:
                # Preserve the policy's own subject and relation (for example,
                # a waiting period versus a deadline) rather than paraphrasing
                # the time condition into a new business rule.
                exact_details = [
                    sentence.strip()
                    for sentence in re.split(
                        r"(?<=[.!?])\s+|[\r\n]+", record.text
                    )
                    if any(term in sentence.casefold() for term in missing)
                    and sentence.strip().casefold() not in answer_text.casefold()
                ]
                if exact_details:
                    answer_text += " Policy detail: " + " ".join(exact_details)
            return answer_text
    # This path is defensive: evidence from the retriever should always come
    # from the same corpus. Returning citation text remains grounded if a
    # caller supplies an unusual but valid custom corpus.
    return evidence.text


# These are material wording gaps identified in the bundled public policy
# templates during development. They apply to source text, never to query
# labels, and do not change retrieval acceptance or authorization.
_MATERIAL_SOURCE_CLAUSES = (
    "with tags and original packaging when applicable",
    "personalized, perishable, or visibly used items",
    "eligibility is not a guarantee of payment",
    "bank posting times may vary",
    "order and product details for a warranty review",
)


def _preserve_material_policy_details(answer: str, evidence: PolicyEvidence) -> str:
    """Append exact source sentences for known material omissions.

    Do not alter any decision, remove any original wording, or use other
    retrieved sections. Only augment the already cited active public source,
    and only if the complete source passes the existing generation validator.
    """
    if (
        evidence.status != "published" or not evidence.is_active
        or evidence.visibility != "public" or not evidence.release_id
        or not evidence.text.strip() or len(evidence.text) > 2000
    ):
        return answer
    source = evidence.text
    missing = tuple(
        clause for clause in _MATERIAL_SOURCE_CLAUSES
        if clause in source.casefold() and clause not in answer.casefold()
    )
    if not missing:
        return answer
    try:
        validate_generated_answer(
            {"answer": source, "citation_ids": ["evidence-1"]},
            authorized_evidence([evidence]),
        )
    except InvalidGeneratedAnswer:
        return answer
    details = [
        sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+", source)
        if any(clause in sentence.casefold() for clause in missing)
        and sentence.strip().casefold() not in answer.casefold()
    ]
    if not details:
        return answer
    complete = f"{answer} {' '.join(details)}"
    return complete if len(complete) <= 2000 else answer


def _audience_allows_evidence(
    evidence: PolicyEvidence,
    audience: PolicyAudience,
) -> bool:
    """Keep the customer boundary closed if an injected retriever misbehaves.

    Publication status is authoritative in the retriever/index contract: both
    the in-memory and PostgreSQL implementations filter it before producing
    ``PolicyEvidence``.  Evidence deliberately retains the frozen M2 shape,
    so the answer layer can defensively enforce visibility without discarding
    published PostgreSQL versions that are not in the small local corpus.
    """

    if evidence.status != "published":
        return False
    return audience != "customer" or evidence.visibility == "public"


def answer_from_published_policy(
    query: str,
    audience: PolicyAudience = "customer",
    *,
    corpus: Sequence[PolicyRecord] = POLICY_CORPUS,
    top_k: int = 3,
    policy_retriever: PolicyRetriever | None = None,
    response_provider: PolicyAnswerProvider | None = None,
    memory: Sequence[UntrustedCustomerMemory] = (),
    execution_scope: PromptExecutionScope = "customer",
) -> GroundedAnswer:
    """Retrieve policy evidence and answer only when evidence is sufficient."""

    if policy_retriever is None:
        evidence = retrieve_published_policy(
            query, audience=audience, top_k=top_k, corpus=corpus
        )
        sufficient = is_sufficient_policy_match(query, evidence)
        retrieval_mode = "lexical"
    else:
        try:
            evidence = [
                item
                for item in policy_retriever.retrieve_published_policy(
                    query, audience=audience, top_k=top_k
                )
                if _audience_allows_evidence(item, audience)
            ]
            requires_check_report_focus = {
                "check", "report"
            }.issubset(_question_focus_terms(query))
            sufficient = is_sufficient_semantic_match(evidence)
            if sufficient:
                # The retriever normally returns only threshold-qualified rows;
                # enforce that contract again before either answer path sees
                # secondary evidence.
                evidence = [
                    item
                    for item in evidence
                    if item.score >= DEFAULT_SEMANTIC_MINIMUM_SCORE
                ]
                ranked_evidence = _prefer_same_version_focused_evidence(
                    query, evidence
                )
                focus_complete = _covers_question_focus(query, ranked_evidence)
                if (
                    requires_check_report_focus
                    and focus_complete
                    or ranked_evidence
                    and ranked_evidence[0] is not evidence[0]
                ):
                    # The better-focused section becomes the sole answer basis;
                    # a generator cannot cite a different accepted section.
                    evidence = ranked_evidence[:1]
                else:
                    evidence = ranked_evidence
                sufficient = (
                    supports_explicit_prerequisite(query, evidence)
                    and focus_complete
                )
            if not sufficient:
                candidate_retriever = getattr(
                    policy_retriever, "retrieve_published_policy_candidates", None
                )
                if callable(candidate_retriever):
                    candidates = [
                        item
                        for item in candidate_retriever(
                            query, audience=audience, top_k=top_k
                        )
                        if _audience_allows_evidence(item, audience)
                        and item.is_active
                    ]
                    if (
                        is_applicable_policy_evidence(query, candidates)
                        and supports_explicit_prerequisite(query, candidates)
                        and _covers_question_focus(query, candidates[:1])
                        and (
                            not requires_check_report_focus
                            or bool(candidates)
                            and candidates[0].score
                            >= DEFAULT_SEMANTIC_MINIMUM_SCORE
                        )
                    ):
                        evidence = candidates[:1]
                        sufficient = True
            retrieval_mode = "semantic"
        except Exception as error:
            # A configured retriever is authoritative for the active managed
            # policy set. Falling back to the bundled corpus here could expose
            # stale policy content, so an outage must fail closed.
            log_event(
                "policy_retrieval_unavailable",
                retrieval_mode="semantic_unavailable",
                error_category="semantic_backend_unavailable",
                error_type=type(error).__name__,
            )
            evidence = []
            sufficient = False
            retrieval_mode = "semantic_unavailable"

    if not sufficient:
        response = GroundedAnswer(
            answer=None,
            evidence=[],
            grounded=False,
            needs_handoff=True,
        )
        response._retrieval_mode = retrieval_mode
        return response

    answer = _answer_text(evidence[0], corpus)
    generation_mode = "deterministic"
    citation_ids = ["evidence-1"]
    if response_provider is not None:
        authorized = authorized_evidence(
            evidence,
            answer_texts=[_answer_text(item, corpus) for item in evidence],
        )
        try:
            prompt = build_policy_answer_prompt(
                query,
                authorized,
                memory=memory,
                execution_scope=execution_scope,
            )
            # Routed providers may reuse an already validated public FAQ answer.
            # Preserve final validation over the full current authorized evidence.
            generate_grounded = getattr(response_provider, "generate_grounded", None)
            if callable(generate_grounded):
                generated = generate_grounded(
                    prompt, authorized, original_query=query,
                    cache_allowed=audience == "customer" and not memory and execution_scope == "customer",
                )
            else:
                generated = response_provider.generate(prompt)
            validated = validate_generated_answer(generated, authorized)
            answer = validated.answer
            generation_mode = "model"
            citation_ids = validated.citation_ids
        except Exception as error:
            log_event(
                "policy_generation_fallback",
                error_category=(
                    "invalid_model_output"
                    if isinstance(error, InvalidGeneratedAnswer)
                    else "model_provider_unavailable"
                ),
                error_type=type(error).__name__,
            )
            try:
                validate_generated_answer(
                    {"answer": answer, "citation_ids": ["evidence-1"]},
                    authorized,
                )
            except InvalidGeneratedAnswer:
                response = GroundedAnswer(
                    answer=None,
                    evidence=[],
                    grounded=False,
                    needs_handoff=True,
                )
                response._retrieval_mode = retrieval_mode
                return response

    if generation_mode == "deterministic" and citation_ids == ["evidence-1"]:
        answer = _preserve_material_policy_details(answer, evidence[0])

    response = GroundedAnswer(
        answer=answer,
        evidence=evidence,
        grounded=True,
        needs_handoff=False,
    )
    response._retrieval_mode = retrieval_mode
    response._generation_mode = generation_mode
    response._citation_ids = citation_ids
    return response


__all__ = [
    "GroundedAnswer",
    "PolicyAnswerPrompt",
    "PolicyAnswerProvider",
    "PolicyRetriever",
    "answer_from_published_policy",
]
