"""Persistence for staff-visible operational activity and knowledge gaps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    and_,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker

from .conversations import Base, ConversationRow, MessageRow, create_database_engine


_EVENT_ROLES: Final = "'customer', 'support_agent', 'refund_approver', 'merchant_admin', 'system'"
_GAP_REASONS: Final = "'insufficient_published_policy'"
_GAP_STATES: Final = "'OPEN', 'REVIEWING', 'RESOLVED', 'DISMISSED'"


class OperationalActivityRow(Base):
    """Append-only metadata about an operational event; never stores user text."""

    __tablename__ = "operational_activity_log"
    __table_args__ = (
        CheckConstraint(f"actor_role IN ({_EVENT_ROLES})", name="ck_activity_actor_role"),
        CheckConstraint("length(action) BETWEEN 1 AND 64", name="ck_activity_action_length"),
        CheckConstraint("length(subject_type) BETWEEN 1 AND 48", name="ck_activity_subject_type_length"),
        Index("ix_operational_activity_created", "created_at", "event_id"),
        Index("ix_operational_activity_conversation", "conversation_id", "created_at"),
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(48), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(128), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class KnowledgeGapRow(Base):
    """Staff review state tied to the original customer message, not a copy."""

    __tablename__ = "knowledge_gaps"
    __table_args__ = (
        CheckConstraint(f"reason_code IN ({_GAP_REASONS})", name="ck_knowledge_gap_reason"),
        CheckConstraint(f"status IN ({_GAP_STATES})", name="ck_knowledge_gap_status"),
        CheckConstraint("revision >= 1", name="ck_knowledge_gap_revision"),
        UniqueConstraint("message_id", name="uq_knowledge_gap_message"),
        Index("ix_knowledge_gaps_status_created", "status", "created_at", "gap_id"),
    )

    gap_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("conversations.conversation_id", ondelete="CASCADE"),
        nullable=False,
    )
    message_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("conversation_messages.message_id", ondelete="CASCADE"),
        nullable=False,
    )
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@dataclass(frozen=True)
class StoredActivityEvent:
    event_id: str
    actor_id: str
    actor_role: str
    action: str
    subject_type: str
    subject_id: str
    conversation_id: str | None
    order_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class ActivityEventDraft:
    actor_id: str
    actor_role: str
    action: str
    subject_type: str
    subject_id: str
    created_at: datetime
    conversation_id: str | None = None
    order_id: str | None = None


def add_activity_event(session, event: ActivityEventDraft) -> OperationalActivityRow:
    """Add an audit row to a caller's transaction for atomic business logging."""

    row = OperationalActivityRow(
        event_id=f"evt_{uuid4().hex}",
        actor_id=event.actor_id,
        actor_role=event.actor_role,
        action=event.action,
        subject_type=event.subject_type,
        subject_id=event.subject_id,
        conversation_id=event.conversation_id,
        order_id=event.order_id,
        created_at=event.created_at,
    )
    session.add(row)
    return row


@dataclass(frozen=True)
class StoredKnowledgeGap:
    gap_id: str
    conversation_id: str
    message_id: str
    customer_question: str
    reason_code: str
    status: str
    revision: int
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime


class OperationalRepository:
    """Store staff activity and customer-message-linked knowledge gaps."""

    def __init__(
        self,
        database_url: str,
        *,
        engine: Engine | None = None,
        initialize_schema: bool | None = None,
    ) -> None:
        self._engine = engine or create_database_engine(database_url)
        if initialize_schema is None:
            initialize_schema = self._engine.dialect.name == "sqlite"
        if initialize_schema:
            Base.metadata.create_all(self._engine)
        self._session_factory = sessionmaker(self._engine, expire_on_commit=False)

    def record_activity(
        self,
        *,
        actor_id: str,
        actor_role: str,
        action: str,
        subject_type: str,
        subject_id: str,
        created_at: datetime,
        conversation_id: str | None = None,
        order_id: str | None = None,
    ) -> StoredActivityEvent:
        event = ActivityEventDraft(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            created_at=created_at,
            conversation_id=conversation_id,
            order_id=order_id,
        )
        with self._session_factory.begin() as session:
            row = add_activity_event(session, event)
        return self._activity(row)

    def list_activity(self, *, limit: int = 100) -> list[StoredActivityEvent]:
        bounded = max(1, min(limit, 100))
        with self._session_factory() as session:
            rows = session.scalars(
                select(OperationalActivityRow)
                .order_by(OperationalActivityRow.created_at.desc(), OperationalActivityRow.event_id.desc())
                .limit(bounded)
            ).all()
            return [self._activity(row) for row in rows]

    def create_knowledge_gap(
        self,
        *,
        conversation_id: str,
        message_id: str,
        reason_code: str,
        created_at: datetime,
    ) -> tuple[StoredKnowledgeGap, bool] | None:
        if reason_code != "insufficient_published_policy":
            raise ValueError("unsupported knowledge-gap reason")
        row = KnowledgeGapRow(
            gap_id=f"gap_{uuid4().hex}",
            conversation_id=conversation_id,
            message_id=message_id,
            reason_code=reason_code,
            status="OPEN",
            revision=1,
            reviewed_by=None,
            created_at=created_at,
            updated_at=created_at,
        )
        try:
            with self._session_factory.begin() as session:
                message = session.get(MessageRow, message_id)
                if (
                    message is None
                    or message.conversation_id != conversation_id
                    or message.author_type != "customer"
                ):
                    return None
                session.add(row)
                session.flush()
                stored = self._gap(session, row, message.content)
        except IntegrityError:
            existing = self.get_gap_by_message(message_id)
            if existing is None:
                raise
            return existing, False
        return stored, True

    def get_gap_by_message(self, message_id: str) -> StoredKnowledgeGap | None:
        with self._session_factory() as session:
            result = session.execute(
                select(KnowledgeGapRow, MessageRow.content)
                .join(MessageRow, MessageRow.message_id == KnowledgeGapRow.message_id)
                .where(KnowledgeGapRow.message_id == message_id)
            ).first()
            return None if result is None else self._gap(session, result[0], result[1])

    def get_gap(self, gap_id: str) -> StoredKnowledgeGap | None:
        with self._session_factory() as session:
            result = session.execute(
                select(KnowledgeGapRow, MessageRow.content)
                .join(MessageRow, MessageRow.message_id == KnowledgeGapRow.message_id)
                .where(KnowledgeGapRow.gap_id == gap_id)
            ).first()
            return None if result is None else self._gap(session, result[0], result[1])

    def list_knowledge_gaps(
        self, *, status: str | None = "OPEN", limit: int = 100, before: str | None = None
    ) -> list[StoredKnowledgeGap]:
        # One extra row is needed by the API to signal a next page.
        bounded = max(1, min(limit, 101))
        statement = (
            select(KnowledgeGapRow, MessageRow.content)
            .join(MessageRow, MessageRow.message_id == KnowledgeGapRow.message_id)
            .order_by(KnowledgeGapRow.created_at.desc(), KnowledgeGapRow.gap_id.desc())
            .limit(bounded)
        )
        if status is not None:
            statement = statement.where(KnowledgeGapRow.status == status)
        with self._session_factory() as session:
            if before is not None:
                cursor = session.get(KnowledgeGapRow, before)
                if cursor is None:
                    raise ValueError("Unknown knowledge-gap cursor")
                statement = statement.where(or_(
                    KnowledgeGapRow.created_at < cursor.created_at,
                    and_(KnowledgeGapRow.created_at == cursor.created_at, KnowledgeGapRow.gap_id < cursor.gap_id),
                ))
            return [
                self._gap(session, row, content)
                for row, content in session.execute(statement).all()
            ]

    def update_knowledge_gap(
        self,
        gap_id: str,
        *,
        expected_revision: int,
        status: str,
        reviewed_by: str,
        updated_at: datetime,
        reviewer_role: str | None = None,
    ) -> StoredKnowledgeGap | None:
        allowed_sources = {
            "REVIEWING": ("OPEN",),
            "RESOLVED": ("OPEN", "REVIEWING"),
            "DISMISSED": ("OPEN", "REVIEWING"),
        }.get(status)
        if allowed_sources is None:
            raise ValueError("unsupported knowledge-gap transition")
        with self._session_factory.begin() as session:
            result = session.execute(
                update(KnowledgeGapRow)
                .where(
                    KnowledgeGapRow.gap_id == gap_id,
                    KnowledgeGapRow.revision == expected_revision,
                    KnowledgeGapRow.status.in_(allowed_sources),
                )
                .values(
                    status=status,
                    reviewed_by=reviewed_by,
                    updated_at=updated_at,
                    revision=KnowledgeGapRow.revision + 1,
                )
            )
            if result.rowcount != 1:
                return None
            row = session.get(KnowledgeGapRow, gap_id)
            if row is None:
                return None
            message = session.get(MessageRow, row.message_id)
            if message is None:
                return None
            if reviewer_role is not None:
                conversation = session.get(ConversationRow, row.conversation_id)
                add_activity_event(
                    session,
                    ActivityEventDraft(
                        actor_id=reviewed_by,
                        actor_role=reviewer_role,
                        action=f"knowledge_gap_{status.casefold()}",
                        subject_type="knowledge_gap",
                        subject_id=row.gap_id,
                        created_at=updated_at,
                        conversation_id=row.conversation_id,
                        order_id=None if conversation is None else conversation.order_id,
                    ),
                )
            return self._gap(session, row, message.content)

    @staticmethod
    def _activity(row: OperationalActivityRow) -> StoredActivityEvent:
        return StoredActivityEvent(
            event_id=row.event_id,
            actor_id=row.actor_id,
            actor_role=row.actor_role,
            action=row.action,
            subject_type=row.subject_type,
            subject_id=row.subject_id,
            conversation_id=row.conversation_id,
            order_id=row.order_id,
            created_at=row.created_at,
        )

    @staticmethod
    def _gap(session, row: KnowledgeGapRow, customer_question: str) -> StoredKnowledgeGap:
        return StoredKnowledgeGap(
            gap_id=row.gap_id,
            conversation_id=row.conversation_id,
            message_id=row.message_id,
            customer_question=customer_question,
            reason_code=row.reason_code,
            status=row.status,
            revision=row.revision,
            reviewed_by=row.reviewed_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
