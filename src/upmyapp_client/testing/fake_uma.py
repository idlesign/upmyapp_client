"""In-memory UMA service for application tests."""

import json
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import TracebackType
from typing import Self
from unittest.mock import patch
from uuid import uuid4

from packaging.version import Version

from ..client import Client
from ..exceptions import UmaConnectionError
from ..types import Diagnostics, Operation, UnitState

def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

@dataclass(kw_only=True)
class FakeUma:
    """Control the replies and operation history of one application."""

    name: str = "myapp"
    distribution: str | None = None
    units: dict[str, UnitState] | None = None
    version: str = "1.0"
    available_version: str | None = None
    is_available: bool = True
    update_enabled: bool = True
    auto_complete: bool = False
    updated_at: str | None = None
    operations: list[Operation] = field(default_factory=list, init=False)
    requests: list[dict] = field(default_factory=list, init=False)
    _rejection: dict[str, str | None] | None = field(default=None, init=False)
    _patches: list[AbstractContextManager] = field(default_factory=list, init=False, repr=False, compare=False)

    def __enter__(self) -> Self:
        patches = patch.multiple(
            Client,
            _exchange=self.exchange,
            is_available=property(lambda client: self.is_available),
            systemd_notify_ready=classmethod(lambda cls: None),
        )
        patches.__enter__()
        self._patches.append(patches)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._patches.pop().__exit__(exc_type, exc, traceback)

    @property
    def _running(self) -> bool:
        return bool(self.operations) and self.operations[0]["status"] == "running"

    def _current(self) -> Operation:

        if not self._running:
            raise RuntimeError("No operation in progress")

        return self.operations[0]

    def complete(self) -> None:
        """Finish the running check or install the offered version."""
        operation = self._current()
        latest = self.available_version or self.version
        installed, candidate = Version(self.version), Version(latest)

        if candidate > installed:
            operation["result"]["version_new"] = latest

        if operation["action"] == "update":
            operation["stage"] = "pkg_validate"

            if candidate < installed:
                self.fail("update_downgrade_refused", "Downgrade refused")
                return

            if candidate > installed:
                operation["stage"] = "svc_start"
                self.version = latest
                self.updated_at = _timestamp()

        operation["status"] = "success"

    def cancel(self) -> None:
        """Cancel the running operation without reporting a failure."""
        self._current()["status"] = "cancelled"

    def fail(self, error: str, msg: str) -> None:
        """Fail the running operation without changing the installed version."""
        operation = self._current()
        operation["status"] = "failed"
        operation["result"].update(error=error, msg=msg)

    def reject(self, error: str, msg: str) -> None:
        """Reject the next request before starting an operation."""
        self._rejection = {"id": None, "error": error, "msg": msg}

    def _describe(self) -> Diagnostics:
        units = self.units

        if units is None:
            units = {f"{self.name}.service": {"state": "active", "enabled": True}}

        restrictions = []

        if not self.update_enabled:
            restrictions.append("update_disabled")

        if self._running:
            restrictions.append("operation_in_progress")

        return {
            "name": self.name,
            "distribution": self.name if self.distribution is None else self.distribution,
            "version_installed": self.version,
            "updated_at": self.updated_at,
            "source_type": "pypi",
            "source_url": "https://pypi.org/simple/",
            "units": units,
            "restrictions": {"update": restrictions},
            "operations": self.operations,
        }

    def _start(self, *, check_only: bool) -> dict:

        if not self.update_enabled:
            return {"id": None, "error": "update_disabled", "msg": "Updates disabled by administrator"}

        if self._running:
            return {"id": None, "error": "operation_in_progress", "msg": "Operation already running"}

        action = "update_check" if check_only else "update"
        operation: Operation = {
            "id": f"{uuid4()}",
            "started_at": _timestamp(),
            "origin": "api",
            "action": action,
            "status": "running",
            "stage": "src_check" if check_only else "pkg_download",
            "result": {"version_new": None, "error": None, "msg": None},
        }
        self.operations.insert(0, operation)
        matches = [idx for idx, item in enumerate(self.operations) if item["action"] == action]

        if len(matches) > 10:
            self.operations.pop(matches[-1])

        if self.auto_complete:
            self.complete()

        return {"id": operation["id"], "error": None, "msg": None}

    def exchange(self, message: bytes) -> bytes:
        """Handle a single UMA command without opening a socket."""

        if not self.is_available:
            raise UmaConnectionError("Could not communicate with UMA")

        request = json.loads(message)
        self.requests.append(request)
        action = request["action"]
        params = request.get("params", {})
        check_only = params.get("check_only", False)
        response: dict | Diagnostics

        if self._rejection is not None:
            response, self._rejection = self._rejection, None

        elif action == "diag" and not params:
            response = self._describe()

        elif action == "update" and params.keys() <= {"check_only"} and isinstance(check_only, bool):
            response = self._start(check_only=check_only)

        else:
            response = {"id": None, "error": "request_invalid", "msg": "Invalid request"}

        return json.dumps(response).encode() + b"\n"
