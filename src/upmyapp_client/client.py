"""Python client for UMA."""

import json
import socket
from os import environ
from pathlib import Path
from typing import cast
from uuid import UUID

from .exceptions import UmaConnectionError, UmaProtocolError, UmaRequestError
from .types import Diagnostics, Operation, OperationResult

class RequestState:
    """Read an operation without contacting UMA again. The original dictionary is available as `raw`."""

    def __init__(self, raw: Operation) -> None:
        self.raw = raw

    @property
    def is_running(self) -> bool:
        """Whether the operation is in progress."""
        return self.raw["status"] == "running"

    @property
    def is_successful(self) -> bool:
        """Whether the operation succeeded."""
        return self.raw["status"] == "success"

    @property
    def is_failed(self) -> bool:
        """Whether the operation failed."""
        return self.raw["status"] == "failed"

    @property
    def is_cancelled(self) -> bool:
        """Whether the administrator cancelled the operation."""
        return self.raw["status"] == "cancelled"

    @property
    def is_finished(self) -> bool:
        """Whether the operation succeeded, failed or was cancelled."""
        return self.is_successful or self.is_failed or self.is_cancelled

    @property
    def result(self) -> OperationResult:
        """The operation result, including any failure details."""
        return self.raw["result"]

    @property
    def version_new(self) -> str | None:
        """The version found or selected, if any. This does not imply success."""
        return self.result["version_new"]

    @property
    def error(self) -> str | None:
        """The failure code, if any."""
        return self.result["error"]

    @property
    def msg(self) -> str | None:
        """The diagnostic message for a failed operation, if any."""
        return self.result["msg"]

    @property
    def stage(self) -> str:
        """The last stage reached by the operation."""
        return self.raw["stage"]

class Client:
    """Read application diagnostics and manage updates through UMA."""

    max_reply_size = 1024 * 1024

    def __init__(self, *, socket_path: Path | None = None, timeout: float = 5) -> None:

        if socket_path is None and (path := environ.get("UMA_SOCKET")):
            socket_path = Path(path)

        self.socket_path = socket_path
        self.timeout = timeout

    @property
    def is_available(self) -> bool:
        """Check for the configured UMA socket without activating the service."""
        try:
            return self.socket_path is not None and self.socket_path.is_socket()

        except OSError:
            return False

    def _exchange(self, message: bytes) -> bytes:

        if self.socket_path is None:
            raise UmaConnectionError("UMA_SOCKET is not set")

        try:

            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(self.timeout)
                connection.connect(f"{self.socket_path}")
                connection.sendall(message)

                with connection.makefile("rb") as stream:
                    return stream.readline(self.max_reply_size + 1)

        except OSError as exc:
            raise UmaConnectionError("Could not communicate with UMA") from exc

    def request(self, action: str, **params: object) -> dict:
        """Send a single command and read its acknowledgement or diagnostics."""
        message = json.dumps({"action": action, "params": params}).encode() + b"\n"
        line = self._exchange(message)

        if len(line) > self.max_reply_size or not line.endswith(b"\n"):
            raise UmaProtocolError("Incomplete or oversized UMA response")

        try:
            response = json.loads(line.decode())

        except (ValueError, RecursionError) as exc:
            raise UmaProtocolError("Invalid UMA response") from exc

        if not isinstance(response, dict):
            raise UmaProtocolError("Expected a JSON object")

        match response:
            case {"id": None, "error": str(error), "msg": str(msg)}:
                raise UmaRequestError(error, msg)
            case _ if response.get("error") is not None or response.get("msg") is not None:
                raise UmaProtocolError("Invalid UMA response")

        return response

    def get_diagnostics(self) -> Diagnostics:
        """Read the current application state and recent operations."""
        return cast("Diagnostics", self.request("diag"))

    def allows_update(self) -> bool:
        """Check whether UMA currently allows updates."""
        return not self.get_diagnostics()["restrictions"]["update"]

    def _submit(self, *, check_only: bool, version: str | None) -> UUID:
        params: dict[str, object] = {"check_only": check_only}

        if version is not None:
            params["version"] = version

        response = self.request("update", **params)

        if not isinstance(response.get("id"), str) or "error" not in response or "msg" not in response:
            raise UmaProtocolError("Missing operation acknowledgement")

        try:
            return UUID(response["id"])

        except ValueError as exc:
            raise UmaProtocolError("Invalid operation ID") from exc

    def request_update_check(self, *, version: str | None = None) -> UUID:
        """Request a check for an exact version or the latest release and return the request ID."""
        return self._submit(check_only=True, version=version)

    def request_update(self, *, version: str | None = None) -> UUID:
        """Request installation of an exact version or the latest release and return the request ID."""
        return self._submit(check_only=False, version=version)

    def get_request_state(self, request_id: UUID) -> RequestState | None:
        """Read the current request state, or return None if it is no longer in the history."""
        key = f"{request_id}"
        operations = self.get_diagnostics()["operations"]
        return next((RequestState(item) for item in operations if item.get("id") == key), None)

    @classmethod
    def systemd_notify_ready(cls) -> None:
        """Notify systemd that the service is ready, if NOTIFY_SOCKET is set."""
        address = environ.get("NOTIFY_SOCKET")

        if not address:
            return

        if address.startswith("@"):
            address = "\0" + address[1:]

        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
            notifier.sendto(b"READY=1", address)
