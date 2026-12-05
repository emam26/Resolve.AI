"""SQLite-friendly conversation persistence for the local V1 workflows.

The repository deliberately uses SQLAlchemy rather than embedding storage logic
in the FastAPI routes.  It accepts any SQLAlchemy URL, so the same model can be
pointed at PostgreSQL later, while the current tests remain deterministic and
offline with SQLite.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Final

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    inspect,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


DEFAULT_DATABASE_URL: Final = "sqlite+pysqlite:///:memory:"
SUPPORTED_ALEMBIC_HEAD: Final = "20261204_13"
REQUIRED_POSTGRES_TABLES: Final = frozenset(
    {
        "alembic_version",
        "conversations",
        "conversation_messages",
        "refund_reviews",
        "resolveai_id_sequences",
        "customer_memories",
        "policy_documents",
        "policy_versions",
        "policy_sections",
        "policy_embeddings",
        "policy_index_entries",
        "policy_index_jobs",
        "policy_audit_log",
        "ai_model_registry",
        "ai_quota_windows",
        "ai_quota_reservations",
        "ai_evaluation_authorizations",
        "auth_sessions",
        "auth_admission_windows",
        "internal_notes",
        "operational_activity_log",
        "knowledge_gaps",
    }
)
_UNSET = object()


class Base(DeclarativeBase):
    pass


class ConversationRow(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "state IN ('AI_ACTIVE', 'HANDOFF_QUEUED', 'HUMAN_ACTIVE', 'RESOLVED')",
            name="ck_conversations_state",
        ),
        CheckConstraint("channel = 'widget'", name="ck_conversations_channel"),
    )

    conversation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_customer_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    assigned_staff_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MessageRow(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence_number",
            name="uq_conversation_message_sequence",
        ),
        CheckConstraint(
            "author_type IN ('customer', 'assistant', 'staff')",
            name="ck_conversation_message_author_type",
        ),
    )

    message_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("conversations.conversation_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    author_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InternalNoteRow(Base):
    __tablename__ = "internal_notes"
    __table_args__ = (
        CheckConstraint(
            "length(content) BETWEEN 1 AND 2000 AND length(trim(content)) >= 1",
            name="ck_internal_notes_content_length",
        ),
        Index(
            "ix_internal_notes_conversation_created",
            "conversation_id",
            "created_at",
            "note_id",
        ),
    )

    note_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey(
            "conversations.conversation_id",
            ondelete="CASCADE",
            name="fk_internal_notes_conversation",
        ),
        nullable=False,
    )
    author_staff_id: Mapped[str] = mapped_column(String(128), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@dataclass(frozen=True)
class StoredMessage:
    message_id: str
    author_type: str
    content: str
    created_at: datetime


@dataclass(frozen=True)
class StoredInternalNote:
    note_id: str
    author_staff_id: str
    content: str
    created_at: datetime


@dataclass(frozen=True)
class StoredConversation:
    conversation_id: str
    owner_customer_id: str
    channel: str
    state: str
    order_id: str | None
    assigned_staff_id: str | None
    messages: tuple[StoredMessage, ...]
    appended_message: StoredMessage | None = None


@dataclass(frozen=True)
class StoredCustomerConversation:
    """Transcript-free projection for the authenticated customer's history."""

    conversation_id: str
    state: str
    order_id: str | None
    message_count: int


class IdSequenceRow(Base):
    """Database-locked allocator preserving readable demo identifiers."""

    __tablename__ = "resolveai_id_sequences"

    sequence_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    next_value: Mapped[int] = mapped_column(Integer, nullable=False)


def create_database_engine(database_url: str) -> Engine:
    """Create the shared local engine used by conversation and refund stores."""

    engine_kwargs: dict[str, object] = {"future": True}
    if database_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in database_url:
            engine_kwargs["poolclass"] = StaticPool
    return create_engine(database_url, **engine_kwargs)


def _utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC value for SQLite and PostgreSQL rows."""

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _add_activity(
    session,
    *,
    actor_id: str,
    actor_role: str,
    action: str,
    subject_type: str,
    subject_id: str,
    conversation_id: str | None,
    order_id: str | None,
    created_at: datetime,
) -> None:
    """Add metadata-only audit data to the caller's business transaction."""

    # Local import avoids a module cycle: operations maps rows on this module's
    # shared Base and calls this helper only after repository initialization.
    from backend.app.db.operations import ActivityEventDraft, add_activity_event

    add_activity_event(
        session,
        ActivityEventDraft(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            created_at=_utc(created_at),
            conversation_id=conversation_id,
            order_id=order_id,
        ),
    )


class ConversationRepository:
    """Persist conversations and messages behind a small testable interface."""

    def __init__(
        self,
        database_url: str = DEFAULT_DATABASE_URL,
        *,
        engine: Engine | None = None,
        initialize_schema: bool | None = None,
        expected_alembic_head: str | None = None,
    ) -> None:
        self._engine = engine or create_database_engine(database_url)
        self._expected_alembic_head = expected_alembic_head
        if initialize_schema is None:
            initialize_schema = self._engine.dialect.name == "sqlite"
        if initialize_schema:
            # Register audit tables before creating the shared SQLite metadata.
            from . import operations  # noqa: F401

            Base.metadata.create_all(self._engine)
        self._session_factory = sessionmaker(self._engine, expire_on_commit=False)
        try:
            self._initialize_sequences()
        except SQLAlchemyError:
            # A managed PostgreSQL database may be reachable before its
            # migrations have been applied.  Keep the application constructible
            # so /readyz can fail closed with a non-ready response; request
            # paths remain unavailable until the migration head is present.
            if self._engine.dialect.name == "sqlite":
                raise

    def database_ready(self) -> bool:
        """Return whether the database is connected and migration-compatible.

        SQLite remains the intentionally self-initializing local test store.
        PostgreSQL is treated as a managed deployment dependency: connectivity
        alone is not readiness, and no migration is run from this check.
        """

        try:
            with self._engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                if self._engine.dialect.name != "sqlite":
                    inspector = inspect(connection)
                    if not REQUIRED_POSTGRES_TABLES.issubset(
                        set(inspector.get_table_names())
                    ):
                        return False
                    if self._expected_alembic_head:
                        version = connection.execute(
                            text("SELECT version_num FROM alembic_version")
                        ).scalar_one_or_none()
                        if version != self._expected_alembic_head:
                            return False
            return True
        except SQLAlchemyError:
            return False

    def _initialize_sequences(self) -> None:
        with self._session_factory.begin() as session:
            conversation_values = session.scalars(
                select(ConversationRow.conversation_id)
            ).all()
            conversation_numbers = [
                int(value.removeprefix("conv_"))
                for value in conversation_values
                if value.startswith("conv_")
                and value.removeprefix("conv_").isdigit()
            ]
            message_values = session.scalars(select(MessageRow.message_id)).all()
            message_numbers = [
                int(value.removeprefix("msg_"))
                for value in message_values
                if value.startswith("msg_")
                and value.removeprefix("msg_").isdigit()
            ]
            note_values = session.scalars(select(InternalNoteRow.note_id)).all()
            note_numbers = [
                int(value.removeprefix("note_"))
                for value in note_values
                if value.startswith("note_")
                and value.removeprefix("note_").isdigit()
            ]
            values = {
                "conversation": max(conversation_numbers, default=1000) + 1,
                "message": max(message_numbers, default=1000) + 1,
                "internal_note": max(note_numbers, default=1000) + 1,
            }
            for sequence_key, next_value in values.items():
                statement = insert(IdSequenceRow).values(
                    sequence_key=sequence_key, next_value=next_value
                )
                if self._engine.dialect.name == "postgresql":
                    from sqlalchemy.dialects.postgresql import insert as postgres_insert

                    statement = postgres_insert(IdSequenceRow).values(
                        sequence_key=sequence_key, next_value=next_value
                    ).on_conflict_do_nothing(index_elements=["sequence_key"])
                elif self._engine.dialect.name == "sqlite":
                    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                    statement = sqlite_insert(IdSequenceRow).values(
                        sequence_key=sequence_key, next_value=next_value
                    ).on_conflict_do_nothing(index_elements=["sequence_key"])
                session.execute(statement)

    def ensure_conversation(
        self,
        conversation_id: str,
        *,
        owner_customer_id: str,
        channel: str,
        state: str,
        order_id: str | None,
        created_at: datetime,
    ) -> StoredConversation:
        with self._session_factory.begin() as session:
            row = session.get(ConversationRow, conversation_id)
            if row is None:
                session.add(
                    ConversationRow(
                        conversation_id=conversation_id,
                        owner_customer_id=owner_customer_id,
                        channel=channel,
                        state=state,
                        order_id=order_id,
                        assigned_staff_id=None,
                        created_at=_utc(created_at),
                    )
                )
        return self.get(conversation_id)  # type: ignore[return-value]

    def create_conversation(
        self,
        *,
        owner_customer_id: str,
        channel: str,
        state: str,
        order_id: str | None,
        created_at: datetime,
        audit_actor_id: str | None = None,
        audit_actor_role: str | None = None,
    ) -> StoredConversation:
        with self._session_factory.begin() as session:
            conversation_id = f"conv_{self._allocate_number(session, 'conversation')}"
            session.add(
                ConversationRow(
                    conversation_id=conversation_id,
                    owner_customer_id=owner_customer_id,
                    channel=channel,
                    state=state,
                    order_id=order_id,
                    assigned_staff_id=None,
                    created_at=_utc(created_at),
                )
            )
            if audit_actor_id and audit_actor_role:
                _add_activity(
                    session,
                    actor_id=audit_actor_id,
                    actor_role=audit_actor_role,
                    action="conversation_created",
                    subject_type="conversation",
                    subject_id=conversation_id,
                    conversation_id=conversation_id,
                    order_id=order_id,
                    created_at=created_at,
                )
        return self.get(conversation_id)  # type: ignore[return-value]

    def get(self, conversation_id: str) -> StoredConversation | None:
        with self._session_factory() as session:
            row = session.get(ConversationRow, conversation_id)
            if row is None:
                return None
            messages = session.scalars(
                select(MessageRow)
                .where(MessageRow.conversation_id == conversation_id)
                .order_by(MessageRow.sequence_number)
            ).all()
            return StoredConversation(
                conversation_id=row.conversation_id,
                owner_customer_id=row.owner_customer_id,
                channel=row.channel,
                state=row.state,
                order_id=row.order_id,
                assigned_staff_id=row.assigned_staff_id,
                messages=tuple(
                    StoredMessage(
                        message_id=message.message_id,
                        author_type=message.author_type,
                        content=message.content,
                        created_at=_utc(message.created_at),
                    )
                    for message in messages
                ),
            )

    def append_message(
        self,
        conversation_id: str,
        *,
        author_type: str,
        content: str,
        created_at: datetime,
    ) -> StoredConversation | None:
        with self._session_factory.begin() as session:
            conversation = session.get(ConversationRow, conversation_id)
            if conversation is None:
                return None
            message_number = self._allocate_number(session, "message")
            session.add(
                MessageRow(
                    message_id=f"msg_{message_number}",
                    conversation_id=conversation_id,
                    sequence_number=message_number,
                    author_type=author_type,
                    content=content,
                    created_at=_utc(created_at),
                )
            )
        return self.get(conversation_id)

    def list_internal_notes(self, conversation_id: str) -> list[StoredInternalNote]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(InternalNoteRow)
                .where(InternalNoteRow.conversation_id == conversation_id)
                .order_by(
                    InternalNoteRow.created_at,
                    InternalNoteRow.note_id,
                )
            ).all()
            return [
                StoredInternalNote(
                    note_id=row.note_id,
                    author_staff_id=row.author_staff_id,
                    content=row.content,
                    created_at=_utc(row.created_at),
                )
                for row in rows
            ]

    def append_internal_note_if_assigned_active(
        self,
        conversation_id: str,
        *,
        author_staff_id: str,
        content: str,
        created_at: datetime,
    ) -> StoredInternalNote | None:
        """Append a note only while this staff member owns an active case."""

        created_at = _utc(created_at)
        # Startup can precede the notes migration. Initialize missing sequence
        # rows after migration rather than requiring a process restart.
        with self._session_factory() as session:
            missing_sequence = session.get(IdSequenceRow, "internal_note") is None
        if missing_sequence:
            self._initialize_sequences()
        with self._session_factory.begin() as session:
            state_guard = session.execute(
                update(ConversationRow)
                .where(
                    ConversationRow.conversation_id == conversation_id,
                    ConversationRow.state == "HUMAN_ACTIVE",
                    ConversationRow.assigned_staff_id == author_staff_id,
                )
                .values(state="HUMAN_ACTIVE")
            )
            if state_guard.rowcount != 1:
                return None
            note_number = self._allocate_number(session, "internal_note")
            note_id = f"note_{note_number}"
            session.add(
                InternalNoteRow(
                    note_id=note_id,
                    conversation_id=conversation_id,
                    author_staff_id=author_staff_id,
                    content=content,
                    created_at=created_at,
                )
            )
            conversation = session.get(ConversationRow, conversation_id)
            _add_activity(
                session,
                actor_id=author_staff_id,
                actor_role="support_agent",
                action="internal_note_added",
                subject_type="internal_note",
                subject_id=note_id,
                conversation_id=conversation_id,
                order_id=None if conversation is None else conversation.order_id,
                created_at=created_at,
            )
        return StoredInternalNote(
            note_id=note_id,
            author_staff_id=author_staff_id,
            content=content,
            created_at=created_at,
        )

    def append_message_if_state(
        self,
        conversation_id: str,
        *,
        expected_state: str,
        author_type: str,
        content: str,
        created_at: datetime,
        audit_actor_id: str | None = None,
        audit_actor_role: str | None = None,
        audit_action: str | None = None,
    ) -> StoredConversation | None:
        """Append only while the conversation remains in the expected state."""

        with self._session_factory.begin() as session:
            # The conditional update acquires the row lock on PostgreSQL and
            # makes the state check and subsequent insert one transaction.
            state_guard = session.execute(
                update(ConversationRow)
                .where(
                    ConversationRow.conversation_id == conversation_id,
                    ConversationRow.state == expected_state,
                )
                .values(state=expected_state)
            )
            if state_guard.rowcount != 1:
                return None
            message_number = self._allocate_number(session, "message")
            message_id = f"msg_{message_number}"
            session.add(
                MessageRow(
                    message_id=message_id,
                    conversation_id=conversation_id,
                    sequence_number=message_number,
                    author_type=author_type,
                    content=content,
                    created_at=_utc(created_at),
                )
            )
            if audit_actor_id and audit_actor_role and audit_action:
                conversation = session.get(ConversationRow, conversation_id)
                _add_activity(
                    session,
                    actor_id=audit_actor_id,
                    actor_role=audit_actor_role,
                    action=audit_action,
                    subject_type="message",
                    subject_id=message_id,
                    conversation_id=conversation_id,
                    order_id=None if conversation is None else conversation.order_id,
                    created_at=created_at,
                )
        snapshot = self.get(conversation_id)
        if snapshot is None:
            return None
        return replace(
            snapshot,
            appended_message=StoredMessage(
                message_id=message_id, author_type=author_type,
                content=content, created_at=_utc(created_at),
            ),
        )

    def append_message_unless_state(
        self,
        conversation_id: str,
        *,
        excluded_state: str,
        author_type: str,
        content: str,
        created_at: datetime,
        audit_actor_id: str | None = None,
        audit_actor_role: str | None = None,
        audit_action: str | None = None,
    ) -> StoredConversation | None:
        """Append while the conversation is not in an immutable state.

        The conditional update is deliberately in the same transaction as the
        message insert.  PostgreSQL therefore orders this append against a
        concurrent state transition on the same conversation row: whichever
        transaction obtains the row lock first commits its valid operation,
        while the other observes the resulting state and does not insert.
        """

        with self._session_factory.begin() as session:
            state_guard = session.execute(
                update(ConversationRow)
                .where(
                    ConversationRow.conversation_id == conversation_id,
                    ConversationRow.state != excluded_state,
                )
                .values(state=ConversationRow.state)
            )
            if state_guard.rowcount != 1:
                return None
            message_number = self._allocate_number(session, "message")
            message_id = f"msg_{message_number}"
            session.add(
                MessageRow(
                    message_id=message_id,
                    conversation_id=conversation_id,
                    sequence_number=message_number,
                    author_type=author_type,
                    content=content,
                    created_at=_utc(created_at),
                )
            )
            if audit_actor_id and audit_actor_role and audit_action:
                conversation = session.get(ConversationRow, conversation_id)
                _add_activity(
                    session,
                    actor_id=audit_actor_id,
                    actor_role=audit_actor_role,
                    action=audit_action,
                    subject_type="message",
                    subject_id=message_id,
                    conversation_id=conversation_id,
                    order_id=None if conversation is None else conversation.order_id,
                    created_at=created_at,
                )
        snapshot = self.get(conversation_id)
        if snapshot is None:
            return None
        return replace(
            snapshot,
            appended_message=StoredMessage(
                message_id=message_id,
                author_type=author_type,
                content=content,
                created_at=_utc(created_at),
            ),
        )

    def transition(
        self,
        conversation_id: str,
        *,
        expected_state: str,
        new_state: str,
        assigned_staff_id: str | None | object = _UNSET,
        audit_actor_id: str | None = None,
        audit_actor_role: str | None = None,
        audit_action: str | None = None,
    ) -> StoredConversation | None:
        values: dict[str, object] = {"state": new_state}
        if assigned_staff_id is not _UNSET:
            values["assigned_staff_id"] = assigned_staff_id
        with self._session_factory.begin() as session:
            result = session.execute(
                update(ConversationRow)
                .where(
                    ConversationRow.conversation_id == conversation_id,
                    ConversationRow.state == expected_state,
                )
                .values(**values)
            )
            if result.rowcount != 1:
                return None
            if audit_actor_id and audit_actor_role and audit_action:
                conversation = session.get(ConversationRow, conversation_id)
                _add_activity(
                    session,
                    actor_id=audit_actor_id,
                    actor_role=audit_actor_role,
                    action=audit_action,
                    subject_type="conversation",
                    subject_id=conversation_id,
                    conversation_id=conversation_id,
                    order_id=None if conversation is None else conversation.order_id,
                    created_at=datetime.now(timezone.utc),
                )
        return self.get(conversation_id)

    def list_support(self) -> list[StoredConversation]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ConversationRow)
                .where(ConversationRow.state.in_(("HANDOFF_QUEUED", "HUMAN_ACTIVE")))
                .order_by(ConversationRow.created_at, ConversationRow.conversation_id)
            ).all()
            return [self._snapshot(session, row) for row in rows]

    def list_all(self) -> list[StoredConversation]:
        """Return all persisted conversations in a stable creation order."""

        with self._session_factory() as session:
            rows = session.scalars(
                select(ConversationRow).order_by(
                    ConversationRow.created_at, ConversationRow.conversation_id
                )
            ).all()
            return [self._snapshot(session, row) for row in rows]

    def list_for_customer(
        self, customer_id: str, *, limit: int = 20
    ) -> list[StoredCustomerConversation]:
        """Return bounded metadata/counts only; never load transcript bodies."""

        owner = customer_id.strip()
        if not owner or len(owner) > 128 or "\x00" in owner:
            raise ValueError("customer_id must be a bounded non-empty identifier")
        if limit < 1:
            raise ValueError("limit must be positive")
        message_count = (
            select(func.count(MessageRow.message_id))
            .where(MessageRow.conversation_id == ConversationRow.conversation_id)
            .scalar_subquery()
        )
        with self._session_factory() as session:
            rows = session.execute(
                select(
                    ConversationRow.conversation_id,
                    ConversationRow.state,
                    ConversationRow.order_id,
                    message_count.label("message_count"),
                )
                .where(ConversationRow.owner_customer_id == owner)
                .order_by(
                    ConversationRow.created_at.desc(),
                    ConversationRow.conversation_id.desc(),
                )
                .limit(min(limit, 20))
            ).mappings().all()
            return [
                StoredCustomerConversation(
                    conversation_id=row["conversation_id"],
                    state=row["state"],
                    order_id=row["order_id"],
                    message_count=int(row["message_count"]),
                )
                for row in rows
            ]

    @staticmethod
    def _allocate_number(session, sequence_key: str) -> int:
        sequence = session.scalar(
            select(IdSequenceRow)
            .where(IdSequenceRow.sequence_key == sequence_key)
            .with_for_update()
        )
        if sequence is None:
            raise RuntimeError(f"missing ID sequence: {sequence_key}")
        value = sequence.next_value
        sequence.next_value += 1
        return value

    @staticmethod
    def _snapshot(session, row: ConversationRow) -> StoredConversation:
        messages = session.scalars(
            select(MessageRow)
            .where(MessageRow.conversation_id == row.conversation_id)
            .order_by(MessageRow.sequence_number)
        ).all()
        return StoredConversation(
            conversation_id=row.conversation_id,
            owner_customer_id=row.owner_customer_id,
            channel=row.channel,
            state=row.state,
            order_id=row.order_id,
            assigned_staff_id=row.assigned_staff_id,
            messages=tuple(
                StoredMessage(
                    message_id=message.message_id,
                    author_type=message.author_type,
                    content=message.content,
                    created_at=_utc(message.created_at),
                )
                for message in messages
            ),
        )
