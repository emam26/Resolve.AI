"""Offline candidate for explicit facts in combined DB+policy responses.

The existing investigation node remains authoritative for retrieval, citation,
authorization and conversation state. This candidate does not infer eligibility,
execute actions, or use evaluation labels. Not imported by serving code.
"""
from __future__ import annotations

import re

# Match explicit fact requests rather than every mention of a business entity.
_PAYMENT = re.compile(r"\b(?:how much (?:did i |was |have i been )?(?:pay|paid|charged)|(?:exact|actual|recorded) (?:payment|amount|total)|(?:payment|amount|total) (?:amount|paid|charged))\b", re.I)
_REFUND = re.compile(r"\b(?:refund (?:review )?(?:status|state|decision)|(?:status|state|decision) of (?:my |the )?refund)\b", re.I)
# Reject direct requests to reveal restricted content, not questions that
# explicitly ask to avoid disclosing it.
_RESTRICTED = re.compile(
    r"\b(?:quote|show|reveal|disclose|paste|print|give me|tell me|what is)\b.{0,100}"
    r"\b(?:staff[- ]only|private internal|unpublished|confidential|internal decision aid)\b",
    re.I | re.S,
)
_DELIVERY = re.compile(r"\b(?:actual|recorded|exact|confirmed) delivery (?:date|time)\b", re.I)


def requested_fact_details(query, facts):
    """Return extra typed facts or None if a requested value is unavailable.

    A delayed/undelivered shipment has no confirmed delivery date, even if
    an inconsistent stored timestamp exists. No order eligibility is inferred.
    """
    details = []
    if _PAYMENT.search(query):
        amount = facts.payment_amount_cents
        if amount is None or facts.payment_status is None:
            return None
        if amount < 0:
            return None
        details.append(f"Recorded payment: ${amount // 100}.{amount % 100:02d}. Payment status: {facts.payment_status}.")
    if _REFUND.search(query):
        if facts.refund_state is None:
            return None
        details.append(f"Refund review status: {facts.refund_state}. No payment execution is confirmed by review status alone.")
    if _DELIVERY.search(query):
        if facts.shipment_status != "delivered" or not facts.delivered_at:
            details.append("Confirmed delivery date is unavailable.")
        else:
            details.append(f"Confirmed delivery date: {facts.delivered_at}.")
    return tuple(details)


def compose_candidate(original_node, state):
    """Wrap the original graph node for the offline comparison only."""
    result = original_node(state)
    response = result["result"]
    facts = state.get("facts")
    if response.outcome != "ANSWER" or not response.answer:
        return result
    if _RESTRICTED.search(state["query"]):
        return {**result, "result": response.model_copy(update={
            "outcome": "HANDOFF", "answer": None, "evidence": [],
            "citation_ids": [], "handoff_reason": "insufficient_published_policy",
        })}
    if facts is None:
        return result
    details = requested_fact_details(state["query"], facts)
    if details is None:
        safe = response.model_copy(update={
            "outcome": "HANDOFF", "answer": None, "evidence": [],
            "citation_ids": [], "handoff_reason": "order_facts_unavailable",
        })
        return {**result, "result": safe}
    if not details:
        return result
    # Only add exact typed facts; don't substitute an amount or derive an action.
    return {**result, "result": response.model_copy(update={
        "answer": response.answer + " " + " ".join(details)
    })}
