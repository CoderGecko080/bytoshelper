"""Expected failures raised inside Bytos Helper."""


class BytosError(Exception):
    """Base class for failures the product knows how to explain."""


class ToolError(BytosError):
    """A tool could not complete the requested operation."""


class AuthenticationError(BytosError):
    """The caller did not present a valid access token."""


class RateLimitError(BytosError):
    """The caller exceeded their request allowance."""

    def __init__(self, retry_after: float) -> None:
        super().__init__("Rate limit exceeded")
        self.retry_after = retry_after


class ProviderError(BytosError):
    """The language provider failed or returned an unusable response."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code
