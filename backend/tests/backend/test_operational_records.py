from datetime import datetime, timezone

import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy import delete

from backend.app.db.conversations import (
    Base,
    ConversationRepository,
    ConversationRow,
    MessageRow,
    IdSequenceRow,
    create_database_engine,
)
from backend.app.db.operations import OperationalRepository
from backend.app.db.refunds import RefundRepository
from sqlalchemy.exc import IntegrityError


def test_notes_sequence_is_recovered_after_schema_becomes_ready():
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    repo = ConversationRepository(engine=engine)
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    with sessionmaker(engine).begin() as session:
        session.add(ConversationRow(conversation_id="conv_notes", owner_customer_id="customer_1",
                                    channel="widget", state="HUMAN_ACTIVE", order_id=None,
                                    assigned_staff_id="support_001", created_at=now))
        session.execute(delete(IdSequenceRow).where(IdSequenceRow.sequence_key == "internal_note"))
    note = repo.append_internal_note_if_assigned_active(
        "conv_notes", author_staff_id="support_001", content="Synthetic note", created_at=now)
    assert note is not None
    assert note.note_id == "note_1001"


@pytest.fixture
def operational_repository():
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    with sessionmaker(engine).begin() as session:
        session.add(
            ConversationRow(
                conversation_id="conv_1",
                owner_customer_id="customer_1",
                channel="widget",
                state="HANDOFF_QUEUED",
                order_id="order_1",
                assigned_staff_id=None,
                created_at=now,
            )
        )
        session.add_all(
            [
                MessageRow(
                    message_id="msg_customer",
                    conversation_id="conv_1",
                    sequence_number=1,
                    author_type="customer",
                    content="Does the published policy cover my case?",
                    created_at=now,
                ),
                MessageRow(
                    message_id="msg_staff",
                    conversation_id="conv_1",
                    sequence_number=2,
                    author_type="staff",
                    content="I will review this.",
                    created_at=now,
                ),
            ]
        )
    yield OperationalRepository(
        "sqlite+pysqlite:///:memory:", engine=engine, initialize_schema=True
    )
    engine.dispose()


def test_knowledge_gap_links_customer_message_and_deduplicates(operational_repository):
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    created, is_new = operational_repository.create_knowledge_gap(
        conversation_id="conv_1",
        message_id="msg_customer",
        reason_code="insufficient_published_policy",
        created_at=now,
    )
    duplicate, duplicate_is_new = operational_repository.create_knowledge_gap(
        conversation_id="conv_1",
        message_id="msg_customer",
        reason_code="insufficient_published_policy",
        created_at=now,
    )

    assert created is not None
    assert is_new is True
    assert duplicate_is_new is False
    assert duplicate.gap_id == created.gap_id
    assert created.customer_question == "Does the published policy cover my case?"
    listed = operational_repository.list_knowledge_gaps()
    assert len(listed) == 1
    assert listed[0].gap_id == created.gap_id
    assert listed[0].customer_question == created.customer_question


def test_knowledge_gap_rejects_non_customer_or_mismatched_message(operational_repository):
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    assert operational_repository.create_knowledge_gap(
        conversation_id="conv_1",
        message_id="msg_staff",
        reason_code="insufficient_published_policy",
        created_at=now,
    ) is None
    assert operational_repository.create_knowledge_gap(
        conversation_id="conv_other",
        message_id="msg_customer",
        reason_code="insufficient_published_policy",
        created_at=now,
    ) is None


def test_knowledge_gap_state_requires_current_revision_and_is_terminal(operational_repository):
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    gap, _ = operational_repository.create_knowledge_gap(
        conversation_id="conv_1",
        message_id="msg_customer",
        reason_code="insufficient_published_policy",
        created_at=now,
    )
    reviewing = operational_repository.update_knowledge_gap(
        gap.gap_id,
        expected_revision=1,
        status="REVIEWING",
        reviewed_by="merchant_admin_001",
        updated_at=now,
    )
    assert reviewing is not None and reviewing.revision == 2
    assert reviewing.status == "REVIEWING"
    assert operational_repository.update_knowledge_gap(
        gap.gap_id,
        expected_revision=1,
        status="RESOLVED",
        reviewed_by="merchant_admin_001",
        updated_at=now,
    ) is None
    resolved = operational_repository.update_knowledge_gap(
        gap.gap_id,
        expected_revision=2,
        status="RESOLVED",
        reviewed_by="merchant_admin_001",
        updated_at=now,
    )
    assert resolved is not None and resolved.status == "RESOLVED"
    assert operational_repository.update_knowledge_gap(
        gap.gap_id,
        expected_revision=3,
        status="REVIEWING",
        reviewed_by="merchant_admin_001",
        updated_at=now,
    ) is None
    with pytest.raises(ValueError, match="unsupported"):
        operational_repository.update_knowledge_gap(
            gap.gap_id,
            expected_revision=3,
            status="OPEN",
            reviewed_by="merchant_admin_001",
            updated_at=now,
        )


def test_activity_feed_is_bounded_and_never_stores_message_content(operational_repository):
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    for index in range(3):
        operational_repository.record_activity(
            actor_id="support_001",
            actor_role="support_agent",
            action="case.claimed",
            subject_type="conversation",
            subject_id=f"conv_{index}",
            conversation_id=None,
            order_id=None,
            created_at=now,
        )

    events = operational_repository.list_activity(limit=999)
    assert len(events) == 3
    assert all(not hasattr(event, "content") for event in events)
    assert all(not hasattr(event, "customer_question") for event in events)


def test_conversation_transition_and_activity_commit_or_rollback_together(operational_repository):
    repository = ConversationRepository(
        "sqlite+pysqlite:///:memory:",
        engine=operational_repository._engine,
        initialize_schema=False,
    )
    with pytest.raises(IntegrityError):
        repository.transition(
            "conv_1",
            expected_state="HANDOFF_QUEUED",
            new_state="HUMAN_ACTIVE",
            audit_actor_id="support_001",
            audit_actor_role="invalid_role",
            audit_action="conversation_claimed",
        )
    assert repository.get("conv_1").state == "HANDOFF_QUEUED"
    assert operational_repository.list_activity() == []

def test_refund_creation_and_activity_commit_or_rollback_together(operational_repository):
    engine = operational_repository._engine
    with sessionmaker(engine).begin() as session:
        session.query(ConversationRow).filter_by(conversation_id="conv_1").update(
            {"state": "HUMAN_ACTIVE"}
        )
    refunds = RefundRepository(
        "sqlite+pysqlite:///:memory:", engine=engine, initialize_schema=False
    )
    with pytest.raises(IntegrityError):
        refunds.create(
            conversation_id="conv_1",
            order_id="order_1",
            amount_cents=100,
            reason="synthetic request",
            idempotency_key="atomic-test",
            requested_by="support_001",
            requested_by_role="invalid_role",
        )
    assert refunds.get_by_idempotency("conv_1", "atomic-test") is None
    assert operational_repository.list_activity() == []
