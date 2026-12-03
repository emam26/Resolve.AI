"""Demo conversation seeding must be controlled by the fixture boundary."""

import pytest

from backend.app.services.in_memory import InMemoryResolveService


@pytest.mark.parametrize("allow_demo_fixtures", [True, False])
def test_foreign_demo_conversation_is_seeded_only_in_demo_mode(allow_demo_fixtures):
    service = InMemoryResolveService(
        "sqlite+pysqlite:///:memory:",
        allow_demo_fixtures=allow_demo_fixtures,
    )
    actor = service.actor_summary().model_copy(
        update={"actor_id": "customer_002", "customer_id": "customer_002"}
    )
    result = service.conversation_for_actor("conv_foreign_001", actor)
    assert (result is not None) is allow_demo_fixtures
