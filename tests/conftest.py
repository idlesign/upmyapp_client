from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

pytest_plugins = ["upmyapp_client.testing.fixtures"]

@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    monkeypatch.setenv("UMA_SOCKET", "/run/uma/myapp.sock")

    with patch("socket.socket") as factory:
        yield factory.return_value.__enter__.return_value
