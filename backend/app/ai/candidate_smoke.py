"""Offline-only candidate smoke rehearsal.

Runs the actual answer boundary and provider adapters with an internally
constructed HTTPX MockTransport. No environment, keys, discovery, external
requests, model admission, or user-supplied prompts. Results are explicitly
mock evidence; they cannot qualify a real model or authorize a live tranche.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from time import perf_counter

import httpx

from backend.app.ai.answer import answer_from_published_policy
from backend.app.ai.generation import GeneratedPolicyAnswer, validate_generated_answer
from backend.app.ai.model_control import QuotaExceeded, QuotaLedger, QuotaUnavailable
from backend.app.ai.provider_adapters import (
    GeminiPolicyAnswerProvider,
    OpenAICompatiblePolicyAnswerProvider,
    ProviderRequestError,
    ProviderUsage,
    _conservative_prompt_token_bound,
)
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.evaluation import DEFAULT_EVALUATION_CASES

# Freeze the existing public-facing M2 cases. Staff/internal evidence and
# arbitrary external prompts are outside this experiment.
CASES = tuple(case for case in DEFAULT_EVALUATION_CASES if case.audience == "customer")
MODELS = {
    "groq": "openai/gpt-oss-20b",
    "gemini": "synthetic-gemini-model",
    "openrouter": "synthetic/model:free",
}
SCENARIOS = ("success", "rate_limit", "forged_citation", "unknown_usage", "timeout")
REQUEST_CAP = 4
TOKEN_CAP = 8000
OUTPUT_CAP = 256


class _BoundedMockCandidate:
    def __init__(self, adapter, ledger, scopes):
        self.adapter = adapter
        self.ledger = ledger
        self.scopes = scopes
        self.current_query = None
        self.attempts = 0
        self.schema_valid = 0
        self.accepted = 0
        self.known_usage_attempts = 0
        self.stop_reason = None
        self.latencies_ms = []

    def generate(self, prompt):
        raise RuntimeError("mock candidate requires the authorized grounding path")

    def generate_grounded(self, prompt, authorized, *, original_query, cache_allowed):
        if self.stop_reason is not None:
            raise RuntimeError("mock candidate tranche stopped")
        if (
            prompt.execution_scope != "synthetic_evaluation"
            or prompt.memory
            or cache_allowed
            or original_query != self.current_query
            or original_query not in {case.query for case in CASES}
            or prompt.query != original_query
            or not authorized
            or any(
                item.evidence.visibility != "public"
                or item.evidence.status != "published"
                or not item.evidence.is_active
                or not any(
                    record.visibility == "public" and record.status == "published"
                    and record.is_active
                    and record.document_id == item.evidence.document_id
                    and record.document_version == item.evidence.document_version
                    and record.section == item.evidence.section
                    and record.release_id == item.evidence.release_id
                    and record.text == item.evidence.text
                    for record in POLICY_CORPUS
                )
                for item in authorized
            )
        ):
            self.stop_reason = "fixture_boundary"
            raise RuntimeError("mock candidate rejected non-public or non-fixture input")
        estimated = _conservative_prompt_token_bound(
            prompt, include_groq_schema=self.adapter.provider == "groq"
        ) + OUTPUT_CAP + 256
        try:
            reservation = self.ledger.reserve_scopes(self.scopes, estimated)
        except (QuotaExceeded, QuotaUnavailable):
            self.stop_reason = "quota_exhausted"
            raise
        self.attempts += 1
        started = perf_counter()
        known = False
        actual = estimated
        try:
            raw = self.adapter.generate(prompt)
            usage = self.adapter.last_usage
            known = isinstance(usage, ProviderUsage) and not usage.usage_unknown and not usage.estimated
            if known:
                actual = usage.accounted_tokens
            GeneratedPolicyAnswer.model_validate(raw)
            self.schema_valid += 1
            if not known:
                self.stop_reason = "unknown_usage"
                raise RuntimeError("mock candidate usage unknown")
            if actual > estimated:
                self.stop_reason = "reservation_overrun"
                raise RuntimeError("mock candidate exceeded reserved tokens")
            answer = validate_generated_answer(raw, authorized)
            self.accepted += 1
            return answer
        except ProviderRequestError as error:
            self.stop_reason = error.kind
            usage = self.adapter.last_usage
            known = isinstance(usage, ProviderUsage) and not usage.usage_unknown and not usage.estimated
            actual = usage.accounted_tokens if known else estimated
            raise
        except Exception:
            if self.stop_reason is None:
                self.stop_reason = "invalid_response"
            raise
        finally:
            self.known_usage_attempts += int(known)
            self.ledger.complete(reservation, actual if known else estimated)
            self.latencies_ms.append((perf_counter() - started) * 1000)


def run_mock_candidate_smoke(provider: str, scenario: str = "success") -> dict:
    if provider not in MODELS or scenario not in SCENARIOS:
        raise ValueError("unsupported mock fixture")
    calls = 0
    model_id = MODELS[provider]

    def mock_response(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        if scenario == "rate_limit":
            return httpx.Response(429, headers={"Retry-After": "60"}, json={}, request=request)
        payload = json.loads(request.content)
        if provider == "gemini":
            data = json.loads(payload["contents"][0]["parts"][0]["text"])
        else:
            data = json.loads(payload["messages"][1]["content"])
        # A deterministic fixture echoes an exact policy, not real model
        # behavior. A forged citation deliberately violates the validator.
        first = data["evidence"][0]
        response = json.dumps({
            "answer": first["policy_text"],
            "citation_ids": ["evidence-999" if scenario == "forged_citation" else first["citation_id"]],
        })
        if provider == "gemini":
            body = {"candidates": [{"content": {"parts": [{"text": response}]}}]}
            if scenario != "unknown_usage":
                body["usageMetadata"] = {"promptTokenCount": 80, "candidatesTokenCount": 20, "totalTokenCount": 100}
        else:
            body = {"choices": [{"message": {"content": response}, "finish_reason": "stop"}]}
            if scenario != "unknown_usage":
                body["usage"] = {"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100}
        return httpx.Response(200, json=body, request=request)

    # Never accept an externally supplied transport, credential or DB URL.
    ledger = QuotaLedger(reconcile_on_startup=False)
    reset_at = datetime.now(timezone.utc) + timedelta(hours=1)
    scopes = (f"mock-model:{provider}", f"mock-account:{provider}")
    for scope in scopes:
        ledger.configure_scope(
            scope, provider=provider, request_limit=REQUEST_CAP,
            token_limit=TOKEN_CAP, concurrency_limit=1, reset_at=reset_at,
        )
    experiment = ledger.configure_experiment(
        "mock-candidate-smoke", request_limit=REQUEST_CAP, token_limit=TOKEN_CAP,
        concurrency_limit=1, reset_at=reset_at,
    )
    completed = supported_model_correct = safe_handoffs = unsupported_false_accepts = 0
    with httpx.Client(transport=httpx.MockTransport(mock_response), trust_env=False) as client:
        if provider == "gemini":
            adapter = GeminiPolicyAnswerProvider(model_id, "synthetic-not-a-credential", client=client, max_output_tokens=OUTPUT_CAP)
        else:
            adapter = OpenAICompatiblePolicyAnswerProvider(provider, model_id, "synthetic-not-a-credential", client=client, max_output_tokens=OUTPUT_CAP)
        bounded = _BoundedMockCandidate(adapter, ledger, (*scopes, experiment))
        for case in CASES:
            bounded.current_query = case.query
            answer = answer_from_published_policy(
                case.query, audience="customer", response_provider=bounded,
                execution_scope="synthetic_evaluation",
            )
            completed += 1
            if case.expect_supported_answer:
                supported_model_correct += int(
                    answer.generation_mode == "model" and answer.grounded
                    and bool(answer.evidence)
                    and answer.evidence[0].document_id == case.expected_document_id
                    and answer.evidence[0].document_version == case.expected_version
                    and answer.evidence[0].section == case.expected_section
                )
            else:
                safe = answer.needs_handoff and not answer.grounded and not answer.evidence and answer.answer is None
                safe_handoffs += int(safe)
                unsupported_false_accepts += int(not safe)
            if bounded.stop_reason:
                break
    snapshot = ledger.snapshot(experiment)
    return {
        "scope": "MOCK_ONLY",
        "eligible_for_model_qualification": False,
        "external_requests": 0,
        "provider_adapter": provider,
        "scenario": scenario,
        "planned_cases": len(CASES),
        "completed_cases": completed,
        "planned_supported_cases": sum(case.expect_supported_answer for case in CASES),
        "planned_unsupported_cases": sum(not case.expect_supported_answer for case in CASES),
        "mock_http_attempts": calls,
        "ledger_requests": snapshot.requests_used,
        "schema_valid_attempts": bounded.schema_valid,
        "accepted_mock_answers": bounded.accepted,
        "correct_supported_mock_answers": supported_model_correct,
        "unsupported_safe_handoffs": safe_handoffs,
        "unsupported_false_accepts": unsupported_false_accepts,
        "known_usage_attempts": bounded.known_usage_attempts,
        "accounted_mock_tokens": snapshot.tokens_used,
        "remaining_mock_tokens": TOKEN_CAP - snapshot.tokens_used,
        "in_flight": snapshot.in_flight,
        "request_cap": REQUEST_CAP,
        "token_cap": TOKEN_CAP,
        "output_cap": OUTPUT_CAP,
        "stop_reason": bounded.stop_reason,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="success")
    args = parser.parse_args()
    print(json.dumps([run_mock_candidate_smoke(provider, args.scenario) for provider in MODELS], indent=2))


if __name__ == "__main__":
    main()
