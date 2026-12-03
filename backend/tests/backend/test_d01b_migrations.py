"""Offline and isolated checks for the reconciled migration chain."""

import importlib
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from backend.app.db.conversations import REQUIRED_POSTGRES_TABLES, SUPPORTED_ALEMBIC_HEAD


def test_revision_chain_and_readiness_contract():
    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == [SUPPORTED_ALEMBIC_HEAD] == ["20261202_12"]
    assert script.get_revision("20261202_12").down_revision == "20261202_11"
    assert script.get_revision("20261202_11").down_revision == "20261124_10"
    assert {"internal_notes", "operational_activity_log", "knowledge_gaps"} <= REQUIRED_POSTGRES_TABLES


def test_revisions_upgrade_downgrade_and_constraints_in_isolated_sqlite():
    note = importlib.import_module("backend.migrations.versions.20261202_11_internal_notes")
    operations = importlib.import_module("backend.migrations.versions.20261202_12_operational_activity_knowledge_gaps")
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        connection.execute(text("CREATE TABLE conversations (conversation_id VARCHAR(128) PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE conversation_messages (message_id VARCHAR(128) PRIMARY KEY)"))
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            note.upgrade()
            operations.upgrade()
            assert {"internal_notes", "operational_activity_log", "knowledge_gaps"} <= set(inspect(connection).get_table_names())
            connection.execute(text("INSERT INTO conversations VALUES ('c')"))
            with pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO internal_notes VALUES ('n', 'c', 's', ' ', '2026-01-01')"))
            operations.downgrade()
            note.downgrade()
            assert "internal_notes" not in inspect(connection).get_table_names()
            note.upgrade()
            operations.upgrade()
            assert "knowledge_gaps" in inspect(connection).get_table_names()
    engine.dispose()
