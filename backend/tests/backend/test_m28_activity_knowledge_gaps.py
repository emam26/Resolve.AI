from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.app.api import create_app
from backend.app.db.conversations import ConversationRow, MessageRow
from backend.app.db.operations import KnowledgeGapRow
from backend.app.rag.models import PolicyEvidence


class EmptyRetriever:
    def retrieve_published_policy(self, query: str, audience: str = "customer", top_k: int = 3):
        return []


class UnavailableRetriever:
    def retrieve_published_policy(self, query: str, audience: str = "customer", top_k: int = 3):
        raise RuntimeError("synthetic retrieval outage")


class SupportedRetriever:
    def retrieve_published_policy(self, query: str, audience: str = "customer", top_k: int = 3):
        return [
            PolicyEvidence(
                document_id="returns-policy",
                document_version="v3",
                section="Return window",
                release_id="release-test",
                visibility="public",
                score=0.91,
                text="Eligible unused items may be returned within 30 days of delivery.",
            )
        ]


def _client(retriever=None):
    return TestClient(
        create_app(database_url="sqlite+pysqlite:///:memory:", policy_retriever=retriever)
    )


def _login(client: TestClient, actor: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/demo-login", json={"demo_actor_id": actor})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['session_id']}"}


def _create_message(client: TestClient, customer_headers: dict[str, str], content: str) -> tuple[str, dict]:
    created = client.post(
        "/api/v1/conversations",
        headers=customer_headers,
        json={"channel": "widget", "order_id": "order_1001"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["conversation_id"]
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=customer_headers,
        json={"content": content},
    )
    assert response.status_code == 201
    return conversation_id, response.json()


def test_insufficient_policy_handoff_creates_staff_triage_gap_and_admin_activity():
    client = _client(EmptyRetriever())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    approver = _login(client, "refund_approver_001")
    admin = _login(client, "merchant_admin_001")
    conversation_id, response = _create_message(
        client, customer, "Can you explain how to return this unusual item?"
    )
    assert response["handoff_reason"] == "insufficient_published_policy"

    path = "/api/v1/knowledge/gaps"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=customer).status_code == 403
    assert client.get(path, headers=approver).status_code == 403
    listed = client.get(path, headers=support)
    assert listed.status_code == 200
    body = listed.json()["gaps"]
    assert len(body) == 1
    gap = body[0]
    assert gap["conversation_id"] == conversation_id
    assert gap["customer_question"] == "Can you explain how to return this unusual item?"
    assert gap["reason_code"] == "insufficient_published_policy"
    assert gap["status"] == "OPEN"
    assert gap["revision"] == 1

    activity_path = "/api/v1/workspace/activity?limit=100"
    assert client.get(activity_path).status_code == 401
    assert client.get(activity_path, headers=support).status_code == 403
    activity = client.get(activity_path, headers=admin)
    assert activity.status_code == 200
    events = activity.json()["events"]
    assert {event["action"] for event in events} >= {
        "conversation_created",
        "customer_message_received",
    }
    assert all("content" not in event and "customer_question" not in event for event in events)

    update_path = f"{path}/{gap['gap_id']}"
    reviewed = client.patch(
        update_path,
        headers=support,
        json={"expected_revision": 1, "status": "REVIEWING"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["revision"] == 2
    assert reviewed.json()["reviewed_by"] == "support_001"
    updated_events = client.get(activity_path, headers=admin).json()["events"]
    assert any(
        event["action"] == "knowledge_gap_reviewing"
        and event["subject_id"] == gap["gap_id"]
        for event in updated_events
    )
    stale = client.patch(
        update_path,
        headers=support,
        json={"expected_revision": 1, "status": "RESOLVED"},
    )
    assert stale.status_code == 409
    invalid_transition = client.patch(
        update_path,
        headers=support,
        json={"expected_revision": 2, "status": "OPEN"},
    )
    assert invalid_transition.status_code == 422
    assert client.get(path + "?status=NOT_A_STATUS", headers=support).status_code == 422


def test_gap_pagination_is_bounded_stable_and_authorized():
    client = _client(EmptyRetriever())
    support = _login(client, "support_001")
    customer = _login(client, "customer_001")
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    engine = client.app.state.service._operations_repository._engine
    with sessionmaker(engine).begin() as session:
        session.add(ConversationRow(conversation_id="conv_pages", owner_customer_id="customer_001", channel="widget", state="HANDOFF_QUEUED", order_id=None, assigned_staff_id=None, created_at=now))
        session.flush()
        for i in range(101):
            session.add(MessageRow(message_id=f"msg_page_{i:03}", conversation_id="conv_pages", sequence_number=i + 1, author_type="customer", content=f"Question {i}", created_at=now))
        session.flush()
        for i in range(101):
            session.add(KnowledgeGapRow(gap_id=f"gap_page_{i:03}", conversation_id="conv_pages", message_id=f"msg_page_{i:03}", reason_code="insufficient_published_policy", status="OPEN", revision=1, created_at=now, updated_at=now))
    path = "/api/v1/knowledge/gaps"
    first = client.get(path, headers=support).json()
    assert len(first["gaps"]) == 50 and first["next_cursor"] == "gap_page_051"
    # The cursor continues working even when its gap leaves the selected status.
    changed = client.patch(f"{path}/{first['next_cursor']}", headers=support, json={"expected_revision": 1, "status": "REVIEWING"})
    assert changed.status_code == 200
    second = client.get(path, headers=support, params={"before": first["next_cursor"]}).json()
    third = client.get(path, headers=support, params={"before": second["next_cursor"]}).json()
    ids = [item["gap_id"] for page in (first, second, third) for item in page["gaps"]]
    assert len(ids) == len(set(ids)) == 101
    assert third["next_cursor"] is None
    assert len(client.get(path, headers=support, params={"limit": 100}).json()["gaps"]) == 100
    assert client.get(path, headers=support, params={"limit": 101}).status_code == 422
    assert client.get(path, headers=support, params={"before": "missing"}).status_code == 422
    assert client.get(path, headers=customer, params={"before": first["next_cursor"]}).status_code == 403


def test_supported_policy_answer_does_not_create_a_knowledge_gap():
    client = _client(SupportedRetriever())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    _, response = _create_message(client, customer, "What is the return window?")
    assert response["assistant_reply"] is not None
    assert client.get("/api/v1/knowledge/gaps", headers=support).json()["gaps"] == []


def test_retrieval_outage_does_not_create_a_knowledge_gap():
    client = _client(UnavailableRetriever())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    _, response = _create_message(client, customer, "What is the return window?")
    assert response["handoff_reason"] == "insufficient_published_policy"
    assert response["retrieval_mode"] == "semantic_unavailable"
    assert client.get("/api/v1/knowledge/gaps", headers=support).json()["gaps"] == []


def test_gap_and_response_reference_inserted_message_after_interleaving(monkeypatch):
    client = _client(EmptyRetriever())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    repository = client.app.state.service._repository
    original_append = repository.append_message_unless_state
    original_get = repository.get
    interleaving = False

    def append_with_interleaving(*args, **kwargs):
        nonlocal interleaving
        interleaving = True
        try:
            return original_append(*args, **kwargs)
        finally:
            interleaving = False

    def get_with_interleaving(conversation_id):
        nonlocal interleaving
        if interleaving:
            interleaving = False
            original_append(
                conversation_id,
                excluded_state="RESOLVED",
                author_type="customer",
                content="A later concurrent message",
                created_at=datetime.now(timezone.utc),
            )
        return original_get(conversation_id)

    monkeypatch.setattr(repository, "append_message_unless_state", append_with_interleaving)
    monkeypatch.setattr(repository, "get", get_with_interleaving)
    before = datetime.now(timezone.utc)
    conversation_id, response = _create_message(client, customer, "What is the return window?")
    after = datetime.now(timezone.utc)
    assert response["message"]["content"] == "What is the return window?"
    gaps = client.get("/api/v1/knowledge/gaps", headers=support).json()["gaps"]
    assert len(gaps) == 1
    assert gaps[0]["message_id"] == response["message"]["message_id"]
    assert gaps[0]["customer_question"] == "What is the return window?"
    captured = datetime.fromisoformat(gaps[0]["created_at"].replace("Z", "+00:00"))
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    assert before <= captured <= after
    assert len(original_get(conversation_id).messages) == 2


def test_support_and_refund_actions_write_a_content_free_unified_activity_stream():
    client = _client()
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    approver = _login(client, "refund_approver_001")
    admin = _login(client, "merchant_admin_001")
    conversation = client.post(
        "/api/v1/conversations",
        headers=customer,
        json={"channel": "widget", "order_id": "order_1001"},
    ).json()
    conversation_id = conversation["conversation_id"]
    assert client.post(
        f"/api/v1/conversations/{conversation_id}/handoff", headers=customer
    ).status_code == 200
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim", headers=support
    ).status_code == 200
    internal_note = "PRIVATE_NOTE_SENTINEL"
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/internal-notes",
        headers=support,
        json={"content": internal_note},
    ).status_code == 201
    staff_reply = "STAFF_REPLY_SENTINEL"
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/messages",
        headers=support,
        json={"content": staff_reply},
    ).status_code == 201
    request = client.post(
        f"/api/v1/support/conversations/{conversation_id}/refunds",
        headers=support,
        json={
            "amount_cents": 1000,
            "reason": "REFUND_REASON_SENTINEL",
            "idempotency_key": "m28-activity",
        },
    )
    assert request.status_code == 201
    refund_id = request.json()["refund_id"]
    decision = client.post(
        f"/api/v1/refunds/{refund_id}/approve",
        headers=approver,
        json={"note": "DECISION_NOTE_SENTINEL"},
    )
    assert decision.status_code == 200
    assert decision.json()["state"] == "APPROVED_EXTERNAL_ACTION_REQUIRED"
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/resolve", headers=support
    ).status_code == 200

    response = client.get("/api/v1/workspace/activity?limit=100", headers=admin)
    assert response.status_code == 200
    events = response.json()["events"]
    actions = {event["action"] for event in events}
    assert actions >= {
        "conversation_created",
        "human_handoff_requested",
        "conversation_claimed",
        "internal_note_added",
        "staff_reply_sent",
        "refund_review_requested",
        "refund_approved",
        "conversation_resolved",
    }
    json_events = str(events)
    for sentinel in (
        internal_note,
        staff_reply,
        "REFUND_REASON_SENTINEL",
        "DECISION_NOTE_SENTINEL",
    ):
        assert sentinel not in json_events
    assert all(event["conversation_id"] for event in events)
    assert all(event["order_id"] == "order_1001" for event in events)


def _interleave_after_guarded_append(repository, monkeypatch):
    """Deterministically simulate another commit before transcript refresh."""
    original_append = repository.append_message_if_state
    append_customer = repository.append_message_unless_state
    original_get = repository.get
    pending = False

    def append_with_interleaving(*args, **kwargs):
        nonlocal pending
        pending = True
        try:
            return original_append(*args, **kwargs)
        finally:
            pending = False

    def get_with_interleaving(conversation_id):
        nonlocal pending
        if pending:
            pending = False
            append_customer(
                conversation_id,
                excluded_state="RESOLVED",
                author_type="customer",
                content="Later concurrent customer message",
                created_at=datetime.now(timezone.utc),
            )
        return original_get(conversation_id)

    monkeypatch.setattr(repository, "append_message_if_state", append_with_interleaving)
    monkeypatch.setattr(repository, "get", get_with_interleaving)
    return original_get


def test_assistant_response_identifies_its_own_committed_message(monkeypatch):
    client = _client(SupportedRetriever())
    customer = _login(client, "customer_001")
    repository = client.app.state.service._repository
    original_get = _interleave_after_guarded_append(repository, monkeypatch)

    conversation_id, body = _create_message(client, customer, "What is the return window?")
    messages = original_get(conversation_id).messages
    assert messages[-1].author_type == "customer"
    assistant = body["assistant_reply"]
    assert assistant is not None
    assert assistant["author_type"] == "assistant"
    assert assistant["message_id"] == messages[-2].message_id
    assert assistant["content"] == messages[-2].content
    assert body["citation_ids"] == ["evidence-1"]


def test_staff_response_identifies_its_own_committed_message(monkeypatch):
    client = _client()
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    conversation_id = client.post(
        "/api/v1/conversations", headers=customer,
        json={"channel": "widget", "order_id": "order_1001"},
    ).json()["conversation_id"]
    assert client.post(
        f"/api/v1/conversations/{conversation_id}/handoff", headers=customer
    ).status_code == 200
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim", headers=support
    ).status_code == 200
    repository = client.app.state.service._repository
    original_get = _interleave_after_guarded_append(repository, monkeypatch)

    response = client.post(
        f"/api/v1/support/conversations/{conversation_id}/messages",
        headers=support, json={"content": "Staff's own committed response"},
    )
    assert response.status_code == 201
    messages = original_get(conversation_id).messages
    assert messages[-1].author_type == "customer"
    message = response.json()["message"]
    assert message["author_type"] == "staff"
    assert message["content"] == "Staff's own committed response"
    assert message["message_id"] == messages[-2].message_id
