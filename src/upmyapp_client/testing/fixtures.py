"""Opt-in pytest fixtures for applications using UMA."""

from collections.abc import Iterator

import pytest

from .fake_uma import FakeUma

@pytest.fixture
def fake_uma() -> Iterator[FakeUma]:
    """Route all clients to a fresh in-memory UMA and suppress systemd notifications."""

    with FakeUma() as service:
        yield service
