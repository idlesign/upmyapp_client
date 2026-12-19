from unittest.mock import MagicMock

import pytest

from upmyapp_client import Client, UmaConnectionError, UmaRequestError
from upmyapp_client.testing import FakeUma
from upmyapp_client.toolbox import uma

def test_diagnostics_follow_application_name(fake_uma: FakeUma) -> None:
    assert uma.get_diagnostics()["name"] == "myapp"

    fake_uma.name = "deneg"
    diagnostics = uma.get_diagnostics()

    assert diagnostics["name"] == diagnostics["distribution"] == "deneg"
    assert diagnostics["units"] == {"deneg.service": {"state": "active", "enabled": True}}

def test_custom_distribution_and_units() -> None:
    units = {
        "deneg-web.service": {"state": "active", "enabled": True},
        "deneg-worker.service": {"state": "failed", "enabled": True},
    }

    with FakeUma(name="deneg", distribution="deneg-server", units=units) as service:
        diagnostics = uma.get_diagnostics()

        assert diagnostics["name"] == "deneg"
        assert diagnostics["distribution"] == "deneg-server"
        assert diagnostics["units"] == units

        service.units = {}
        assert uma.get_diagnostics()["units"] == {}

def test_context_restores_client_after_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UMA_SOCKET", raising=False)
    client = Client()

    with FakeUma(version="1.0") as service:
        assert client.is_available

        with pytest.raises(UmaConnectionError, match="communicate"), FakeUma(is_available=False):
            uma.get_diagnostics()

        assert client.get_diagnostics()["version_installed"] == service.version

    assert not client.is_available

    with pytest.raises(UmaConnectionError, match="UMA_SOCKET"):
        client.get_diagnostics()

def test_application_update(fake_uma: FakeUma) -> None:
    fake_uma.version = "1.0"
    fake_uma.available_version = "2.0"
    client = Client()

    check_id = uma.request_update_check()
    running = client.get_request_state(check_id)

    assert running.is_running
    assert not running.is_finished
    assert running.stage == "src_check"
    assert running.result == {"version_new": None, "error": None, "msg": None}
    assert uma.get_diagnostics()["restrictions"]["update"] == ["operation_in_progress"]
    assert not uma.allows_update()

    with pytest.raises(UmaRequestError, match="already running") as failure:
        client.request_update()

    assert failure.value.error == "operation_in_progress"
    fake_uma.complete()

    assert uma.allows_update()
    assert running.is_running
    assert uma.get_request_state(check_id).result == {"version_new": "2.0", "error": None, "msg": None}
    assert uma.get_diagnostics()["version_installed"] == "1.0"
    assert uma.get_diagnostics()["updated_at"] is None

    update_id = client.request_update()
    fake_uma.complete()
    diagnostics = uma.get_diagnostics()

    assert diagnostics["version_installed"] == "2.0"
    assert diagnostics["updated_at"] is not None
    assert diagnostics["restrictions"]["update"] == []
    assert [item["id"] for item in diagnostics["operations"]] == [f"{update_id}", f"{check_id}"]
    assert diagnostics["operations"][0]["status"] == "success"
    assert fake_uma.requests[0] == {"action": "update", "params": {"check_only": True}}

def test_auto_complete_and_history(fake_uma: FakeUma) -> None:
    fake_uma.auto_complete = True
    fake_uma.available_version = "2.0"

    update_id = uma.request_update()
    first = uma.request_update_check()

    for _idx in range(10):
        latest = uma.request_update_check()

    assert uma.get_request_state(first) is None
    assert uma.get_request_state(latest).version_new is None
    assert uma.get_request_state(update_id).version_new == "2.0"
    assert len(fake_uma.operations) == 11

def test_cancelled_update(fake_uma: FakeUma) -> None:
    request_id = uma.request_update()
    fake_uma.cancel()
    state = uma.get_request_state(request_id)

    assert state.is_finished
    assert state.is_cancelled
    assert not state.is_failed
    assert not state.is_successful
    assert state.error is state.msg is None
    assert uma.allows_update()

@pytest.mark.parametrize(("candidate", "expected", "error"), [
    ("1.10", "1.10", None),
    ("1.9.0", None, None),
    ("1.9rc1", None, "update_downgrade_refused"),
])
def test_version_selection(fake_uma: FakeUma, candidate: str, expected: str | None, error: str | None) -> None:
    fake_uma.auto_complete = True
    fake_uma.version = "1.9"
    fake_uma.available_version = candidate

    check = uma.get_request_state(uma.request_update_check())
    update = uma.get_request_state(uma.request_update())

    assert check.is_successful
    assert check.version_new == update.version_new == expected
    assert update.error == error
    assert update.is_failed == (error is not None)
    assert update.stage == ("svc_start" if expected else "pkg_validate")
    assert fake_uma.version == (expected or "1.9")
    assert (fake_uma.updated_at is not None) == (expected is not None)

def test_install_checked_version_after_new_release(fake_uma: FakeUma) -> None:
    fake_uma.available_version = "1.5"
    check_id = uma.request_update_check(version="1.5.0")
    fake_uma.available_version = "2.0"
    fake_uma.other_versions = ("1.5",)
    fake_uma.complete()
    checked = uma.get_request_state(check_id)

    assert checked.is_successful
    assert checked.version_new == "1.5"
    assert fake_uma.version == "1.0"

    update_id = uma.request_update(version=checked.version_new)

    with pytest.raises(UmaRequestError, match="already running"):
        uma.request_update(version="2.0")

    fake_uma.complete()
    assert uma.get_request_state(update_id).is_successful
    assert fake_uma.version == "1.5"

    fake_uma.auto_complete = True
    assert uma.get_request_state(uma.request_update_check()).version_new == "2.0"

@pytest.mark.parametrize(("version", "error"), [
    ("1.4", "source_unavailable"),
    ("0.9", "update_downgrade_refused"),
])
def test_exact_version_never_falls_back_to_latest(fake_uma: FakeUma, version: str, error: str) -> None:
    fake_uma.auto_complete = True
    fake_uma.available_version = "2.0"
    fake_uma.other_versions = ("0.9",)

    state = uma.get_request_state(uma.request_update(version=version))

    assert state.is_failed
    assert state.error == error
    assert state.version_new is None
    assert fake_uma.version == "1.0"
    assert fake_uma.updated_at is None

@pytest.mark.parametrize("version", [None, 1, "", ">=1.0", "gh:org/repo"])
def test_invalid_version_rejected_before_start(fake_uma: FakeUma, version: object) -> None:

    with pytest.raises(UmaRequestError, match="Invalid request") as failure:
        uma.request("update", version=version)

    assert failure.value.error == "request_invalid"
    assert not fake_uma.operations

def test_disabled_updates(fake_uma: FakeUma) -> None:
    fake_uma.update_enabled = False

    assert uma.get_diagnostics()["restrictions"]["update"] == ["update_disabled"]
    assert not uma.allows_update()

    with pytest.raises(UmaRequestError, match="Updates disabled") as failure:
        uma.request_update()

    assert failure.value.error == "update_disabled"
    assert not fake_uma.operations

def test_unavailable_service(fake_uma: FakeUma) -> None:
    assert uma.is_available
    fake_uma.is_available = False

    assert not uma.is_available

    with pytest.raises(UmaConnectionError, match="communicate"):
        uma.allows_update()

    assert not fake_uma.requests

def test_no_systemd_notification(fake_uma: FakeUma, connection: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFY_SOCKET", "/run/systemd/notify")

    uma.systemd_notify_ready()

    connection.sendto.assert_not_called()
