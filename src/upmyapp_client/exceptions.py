"""Errors raised by the UMA client."""

class UmaError(Exception):
    """Base error for requests to UMA."""

class UmaConnectionError(UmaError):
    """The socket is unavailable or communication failed."""

class UmaProtocolError(UmaError):
    """UMA did not send a valid reply."""

class UmaRequestError(UmaError):
    """UMA rejected a request before accepting the operation."""

    def __init__(self, error: str, msg: str) -> None:
        super().__init__(msg)
        self.error = error
        self.msg = msg
