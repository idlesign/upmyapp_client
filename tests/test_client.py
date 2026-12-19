import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from upmyapp_client import Client, RequestState, UmaConnectionError, UmaProtocolError, UmaRequestError
from upmyapp_client.testing import FakeUma

def reply(data: dict) -> bytes:
    return json.dumps(data).encode() + b"\n"

@pytest.mark.parametrize(("version", "params"), [
    (None, {}),
    ("1.5rc1", {"version": "1.5rc1"}),
])
def test_check_and_update_only_wait_for_acknowledgement(
    connection: MagicMock, version: str | None, params: dict,
) -> None:
    uma = Client()
    check_id, update_id = uuid4(), uuid4()
    reader = connection.makefile.return_value.__enter__.return_value
    reader.readline.side_effect = [
        reply({"id": f"{check_id}", "error": None, "msg": None}),
        reply({"id": f"{update_id}", "error": None, "msg": None}),
    ]

    assert uma.request_update_check(version=version) == check_id
    assert uma.request_update(version=version) == update_id
    connection.connect.assert_called_with("/run/uma/myapp.sock")
    assert connection.connect.call_count == 2
    messages = [call.args[0] for call in connection.sendall.call_args_list]
    assert all(message.endswith(b"\n") for message in messages)
    assert [json.loads(message) for message in messages] == [
        {"action": "update", "params": {"check_only": True, **params}},
        {"action": "update", "params": {"check_only": False, **params}},
    ]

def test_request_state_reads_history_once_per_lookup(fake_uma: FakeUma) -> None:
    uma = Client()
    fake_uma.available_version = "2.0"
    check_id = uma.request_update_check()
    fake_uma.complete()
    update_id = uma.request_update()
    fake_uma.fail("new_code", "Download refused")

    state = uma.get_request_state(check_id)
    failure = uma.get_request_state(update_id)

    assert isinstance(state, RequestState)
    assert state.raw == fake_uma.operations[1]
    assert state.result is state.raw["result"]
    assert state.version_new == "2.0"
    assert state.is_successful
    assert state.is_finished
    assert not state.is_running
    assert not state.is_failed

    assert failure.raw == fake_uma.operations[0]
    assert failure.is_failed
    assert failure.is_finished
    assert not failure.is_successful
    assert failure.stage == "pkg_download"
    assert failure.error == "new_code"
    assert failure.msg == "Download refused"
    assert failure.version_new is None
    assert uma.get_request_state(uuid4()) is None
    assert [request["action"] for request in fake_uma.requests] == ["update", "update", "diag", "diag", "diag"]
    assert fake_uma.version == "1.0"

    with pytest.raises(RuntimeError, match="No operation in progress"):
        fake_uma.complete()

def test_rejected_check_preserves_code_and_message(fake_uma: FakeUma) -> None:
    fake_uma.reject("request_denied", "Access denied")
    client = Client()

    with pytest.raises(UmaRequestError, match="Access denied") as failure:
        client.request_update_check()

    assert failure.value.error == "request_denied"
    assert failure.value.msg == "Access denied"
    assert len(fake_uma.requests) == 1
    assert client.get_diagnostics()["operations"] == []

@pytest.mark.parametrize(("response", "message"), [
    pytest.param(b"", "Incomplete", id="lost-reply"),
    pytest.param(b" " * (1024 * 1024) + b"\n", "oversized", id="oversized"),
    pytest.param(b"bad json\n", "Invalid UMA response", id="invalid-json"),
    pytest.param(b"[]\n", "Expected a JSON object", id="array"),
    pytest.param(reply({"id": None, "error": "denied", "msg": False}), "Invalid UMA response", id="invalid-error"),
    pytest.param(reply({"id": "123", "error": "denied", "msg": "Denied"}), "Invalid UMA response", id="conflicting-id"),
    pytest.param(reply({"id": f"{uuid4()}"}), "Missing operation", id="missing-fields"),
    pytest.param(reply({"id": "bad", "error": None, "msg": None}), "Invalid operation ID", id="invalid-id"),
])
def test_bad_reply_never_repeats_an_update(connection: MagicMock, response: bytes, message: str) -> None:
    connection.makefile.return_value.__enter__.return_value.readline.return_value = response

    with pytest.raises(UmaProtocolError, match=message):
        Client().request_update()

    connection.sendall.assert_called_once()

def test_custom_client_uses_overridden_request() -> None:
    check_id = uuid4()
    operation = {
        "id": f"{check_id}",
        "status": "success",
        "result": {"version_new": "2.0", "error": None, "msg": None, "extra": 1},
    }

    class CustomClient(Client):

        def request(self, action: str, **params: object) -> dict:

            if action == "diag":
                return {"operations": [operation]}

            assert (action, params) == ("update", {"check_only": True})
            return {"id": f"{check_id}", "error": None, "msg": None}

    client = CustomClient()

    assert client.request_update_check() == check_id
    state = client.get_request_state(check_id)
    assert state.raw is operation
    assert state.result == operation["result"]

def test_availability_does_not_activate_uma(connection: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:

    uma = Client()

    with patch.object(Path, "is_socket", return_value=True):
        assert uma.is_available

    with patch.object(Path, "is_socket", side_effect=PermissionError):
        assert not uma.is_available

    monkeypatch.delenv("UMA_SOCKET")
    uma = Client()
    assert not uma.is_available

    with pytest.raises(UmaConnectionError, match="UMA_SOCKET"):
        uma.get_diagnostics()

    connection.connect.assert_not_called()

def test_explicit_socket_and_timeout(connection: MagicMock) -> None:
    client = Client(socket_path=Path("/run/custom.sock"), timeout=2)
    diagnostics = {"version_installed": "1.0", "extra": "preserved"}
    connection.makefile.return_value.__enter__.return_value.readline.return_value = reply(diagnostics)

    assert client.get_diagnostics() == diagnostics
    connection.connect.assert_called_once_with("/run/custom.sock")
    connection.settimeout.assert_called_once_with(2)

def test_timeout_after_send_does_not_retry(connection: MagicMock) -> None:
    connection.makefile.return_value.__enter__.return_value.readline.side_effect = TimeoutError

    with pytest.raises(UmaConnectionError, match="communicate"):
        Client().request_update()

    connection.sendall.assert_called_once()

@pytest.mark.parametrize(("address", "expected"), [
    pytest.param("/run/systemd/notify", "/run/systemd/notify", id="filesystem"),
    pytest.param("@notify", "\0notify", id="abstract"),
])
def test_service_readiness(
    connection: MagicMock, monkeypatch: pytest.MonkeyPatch, address: str, expected: str,
) -> None:
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    Client.systemd_notify_ready()
    connection.sendto.assert_not_called()

    monkeypatch.setenv("NOTIFY_SOCKET", address)
    Client.systemd_notify_ready()
    connection.sendto.assert_called_once_with(b"READY=1", expected)
