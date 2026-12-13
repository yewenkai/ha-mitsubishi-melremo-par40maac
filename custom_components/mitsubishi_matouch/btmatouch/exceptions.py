"""Exceptions for the btmatouch library."""

__all__ = [
    "MAAlreadyAwaitingResponseException",
    "MAAuthException",
    "MAConnectionException",
    "MAControlRequestFailedException",
    "MAException",
    "MAInternalException",
    "MAPanelError",
    "MARequestException",
    "MAResponseException",
    "MAStateException",
    "MATimeoutException",
]


class MAException(Exception):
    """Base exception for the btmatouch library."""


class MAConnectionException(MAException):
    """Exception for connection errors."""


class MARequestException(MAException):
    """Exception for request errors."""


class MAAlreadyAwaitingResponseException(MAException):
    """Exception for requests that are already awaiting a response."""


class MATimeoutException(MAException):
    """Exception for timeouts."""


class MAStateException(MAException):
    """Exception for invalid states."""


class MAInternalException(MAException):
    """Exception for internal errors."""


class MAResponseException(MAException):
    """Exception for response errors."""


class MAControlRequestFailedException(MAException):
    """Exception for control request failures."""


class MAPanelError(MAResponseException):
    """A panel error response, distinct from a transport failure or bad PIN."""

    def __init__(self, result: int, detail: int | None = None):
        self.result = result
        self.detail = detail
        self.code = f"0x{result:02X}"
        if detail is not None:
            self.code += f"/0x{detail:02X}"
        super().__init__(f"Panel response {self.code}. Check the controller display.")


class MAAuthException(MAException):
    """Exception for auth errors."""
