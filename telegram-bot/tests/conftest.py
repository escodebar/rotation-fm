import pytest

from oldaq.music.events.testing import broker, nats  # noqa: F401


@pytest.fixture(autouse=True)
def events_go_to_the_tests_nats(broker):
    """The bot publishes what people do: to a NATS of the tests' own."""
