"""
errors.py — Exception hierarchy for sweb-cli.

All exceptions are subclasses of SwebError.  Exit-code mapping is enforced
in cli.py:

    ApiError    -> exit 1
    AuthError   -> exit 2
    ConfigError -> exit 3
"""


class SwebError(Exception):
    """Base exception for all sweb-cli errors."""


class AuthError(SwebError):
    """Authentication failure: bad credentials, expired or missing token."""


class ApiError(SwebError):
    """SpaceWeb API returned a JSON-RPC error."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class ConfigError(SwebError):
    """Missing or invalid configuration."""
