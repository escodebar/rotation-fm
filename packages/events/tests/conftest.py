import pytest

from rotation_fm.events.testing import nats, nats_broker  # noqa: F401


@pytest.fixture
def broker(nats_broker):
    """This package talks to NATS: its tests always use a real one."""
    return nats_broker
