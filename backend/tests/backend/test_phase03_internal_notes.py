from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api import create_app


def _login(client: TestClient, actor_id: str) -> str:
    response = client.post(
        "/api/v1/auth/demo-login", json={"demo_actor_id": actor_id}
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def _create_and_handoff(client: TestClient, customer_session: str) -> str:
    headers = {"Authorization": f"Bearer {customer_session}"}
    created = client.post(
        "/api/v1/conversations",
        headers=headers,
        json={"channel": "widget", "order_id": "order_1001"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["conversation_id"]
    handoff = client.post(
        f"/api/v1/conversations/{conversation_id}/handoff", headers=headers
    )
    assert handoff.status_code == 200
    assert handoff.json()["state"] == "HANDOFF_QUEUED"
    return conversation_id


def test_internal_notes_are_staff_only_ordered_and_excluded_from_customer_transcript() -> None:
    client = TestClient(create_app())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    customer_headers = {"Authorization": f"Bearer {customer}"}
    support_headers = {"Authorization": f"Bearer {support}"}
    conversation_id = _create_and_handoff(client, customer)
    endpoint = f"/api/v1/support/conversations/{conversation_id}/internal-notes"

    assert client.get(endpoint).status_code == 401
    assert client.post(endpoint, json={"content": "unauthenticated"}).status_code == 401

    queued_notes = client.get(endpoint, headers=support_headers)
    assert queued_notes.status_code == 200
    assert queued_notes.json() == {"notes": []}

    queued_post = client.post(endpoint, headers=support_headers, json={"content": "Too early"})
    assert queued_post.status_code == 409

    claimed = client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim",
        headers=support_headers,
    )
    assert claimed.status_code == 200

    note_texts = [
        "INTERNAL ONLY marker: customer reports two prior contacts.",
        "INTERNAL ONLY marker: verify carrier scan before response.",
    ]
    posted = [
        client.post(endpoint, headers=support_headers, json={"content": content})
        for content in note_texts
    ]
    assert [response.status_code for response in posted] == [201, 201]
    assert all(response.json()["author_staff_id"] == "support_001" for response in posted)

    listed = client.get(endpoint, headers=support_headers)
    assert listed.status_code == 200
    notes = listed.json()["notes"]
    assert [note["content"] for note in notes] == note_texts
    assert [note["note_id"] for note in notes] == [
        response.json()["note_id"] for response in posted
    ]
    assert all(
        set(note) == {"note_id", "author_staff_id", "content", "created_at"}
        for note in notes
    )

    for actor_id in ("customer_001", "refund_approver_001", "merchant_admin_001"):
        token = _login(client, actor_id)
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get(endpoint, headers=headers).status_code == 403
        assert (
            client.post(endpoint, headers=headers, json={"content": "private"}).status_code
            == 403
        )

    transcript = client.get(
        f"/api/v1/conversations/{conversation_id}", headers=customer_headers
    )
    assert transcript.status_code == 200
    for content in note_texts:
        assert content not in transcript.text
    stored_conversation = client.app.state.service._repository.get(conversation_id)
    assert stored_conversation is not None
    assert all(message.content not in note_texts for message in stored_conversation.messages)

    resolved = client.post(
        f"/api/v1/support/conversations/{conversation_id}/resolve",
        headers=support_headers,
    )
    assert resolved.status_code == 200
    assert client.get(endpoint, headers=support_headers).json()["notes"] == notes
    assert client.post(endpoint, headers=support_headers, json={"content": "closed"}).status_code == 409


def test_internal_note_post_requires_assigned_staff_and_valid_content() -> None:
    client = TestClient(create_app())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    support_headers = {"Authorization": f"Bearer {support}"}
    conversation_id = _create_and_handoff(client, customer)
    endpoint = f"/api/v1/support/conversations/{conversation_id}/internal-notes"

    assert client.get(
        f"/api/v1/support/conversations/{conversation_id}/internal-notes",
        headers=support_headers,
    ).status_code == 200
    assert client.post(endpoint, headers=support_headers, json={"content": "early"}).status_code == 409

    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim",
        headers=support_headers,
    ).status_code == 200

    for content in (" \t\n ", "x" * 2001):
        response = client.post(endpoint, headers=support_headers, json={"content": content})
        assert response.status_code == 422
    assert client.get(endpoint, headers=support_headers).json() == {"notes": []}

    repository = client.app.state.service._repository
    displaced = repository.transition(
        conversation_id,
        expected_state="HUMAN_ACTIVE",
        new_state="HUMAN_ACTIVE",
        assigned_staff_id="support_002",
    )
    assert displaced is not None
    unassigned_agent = client.post(
        endpoint, headers=support_headers, json={"content": "not assigned"}
    )
    assert unassigned_agent.status_code == 403

    restored_assignment = repository.transition(
        conversation_id,
        expected_state="HUMAN_ACTIVE",
        new_state="HUMAN_ACTIVE",
        assigned_staff_id="support_001",
    )
    assert restored_assignment is not None
    maximum_length = client.post(
        endpoint, headers=support_headers, json={"content": "x" * 2000}
    )
    assert maximum_length.status_code == 201


def test_internal_notes_missing_and_ai_only_conversations_are_not_visible() -> None:
    client = TestClient(create_app())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    support_headers = {"Authorization": f"Bearer {support}"}
    created = client.post(
        "/api/v1/conversations",
        headers={"Authorization": f"Bearer {customer}"},
        json={"channel": "widget", "order_id": "order_1001"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["conversation_id"]

    for target in (conversation_id, "conv_missing"):
        endpoint = f"/api/v1/support/conversations/{target}/internal-notes"
        assert client.get(endpoint, headers=support_headers).status_code == 404
        assert client.post(endpoint, headers=support_headers, json={"content": "hidden"}).status_code == 404


def test_internal_notes_persist_across_app_restart(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'internal-notes.db'}"
    first = TestClient(create_app(database_url=database_url))
    customer = _login(first, "customer_001")
    support = _login(first, "support_001")
    conversation_id = _create_and_handoff(first, customer)
    support_headers = {"Authorization": f"Bearer {support}"}
    assert first.post(
        f"/api/v1/support/conversations/{conversation_id}/claim",
        headers=support_headers,
    ).status_code == 200
    endpoint = f"/api/v1/support/conversations/{conversation_id}/internal-notes"
    saved = first.post(
        endpoint,
        headers=support_headers,
        json={"content": "Persist this private operational note."},
    )
    assert saved.status_code == 201

    second = TestClient(create_app(database_url=database_url))
    restored_support = _login(second, "support_001")
    restored = second.get(
        endpoint, headers={"Authorization": f"Bearer {restored_support}"}
    )
    assert restored.status_code == 200
    assert restored.json() == {"notes": [saved.json()]}


def test_internal_note_append_is_rejected_if_resolution_wins(monkeypatch) -> None:
    client = TestClient(create_app())
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    conversation_id = _create_and_handoff(client, customer)
    support_headers = {"Authorization": f"Bearer {support}"}
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim",
        headers=support_headers,
    ).status_code == 200

    repository = client.app.state.service._repository
    append_if_active = repository.append_internal_note_if_assigned_active

    def resolve_before_append(*args, **kwargs):
        transitioned = repository.transition(
            conversation_id,
            expected_state="HUMAN_ACTIVE",
            new_state="RESOLVED",
        )
        assert transitioned is not None
        return append_if_active(*args, **kwargs)

    monkeypatch.setattr(
        repository, "append_internal_note_if_assigned_active", resolve_before_append
    )
    endpoint = f"/api/v1/support/conversations/{conversation_id}/internal-notes"
    response = client.post(
        endpoint, headers=support_headers, json={"content": "Must not persist"}
    )
    assert response.status_code == 409
    assert client.get(endpoint, headers=support_headers).json() == {"notes": []}


def test_customer_followup_after_handoff_does_not_invoke_model_or_expose_notes() -> None:
    class RecordingModel:
        calls = 0

        def classify(self, query):
            self.calls += 1
            raise AssertionError("AI classification must remain disabled after handoff")

    model = RecordingModel()
    client = TestClient(create_app(investigation_model=model))
    customer = _login(client, "customer_001")
    support = _login(client, "support_001")
    conversation_id = _create_and_handoff(client, customer)
    support_headers = {"Authorization": f"Bearer {support}"}
    assert client.post(
        f"/api/v1/support/conversations/{conversation_id}/claim",
        headers=support_headers,
    ).status_code == 200
    note_text = "INTERNAL ONLY prompt-isolation marker"
    note = client.post(
        f"/api/v1/support/conversations/{conversation_id}/internal-notes",
        headers=support_headers,
        json={"content": note_text},
    )
    assert note.status_code == 201

    customer_headers = {"Authorization": f"Bearer {customer}"}
    followup = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=customer_headers,
        json={"content": "I am adding a detail for the human agent."},
    )
    assert followup.status_code == 201
    assert followup.json()["assistant_reply"] is None
    assert model.calls == 0
    transcript = client.get(
        f"/api/v1/conversations/{conversation_id}", headers=customer_headers
    )
    assert note_text not in transcript.text
