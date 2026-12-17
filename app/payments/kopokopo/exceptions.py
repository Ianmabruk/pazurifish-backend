"""
Kopo Kopo specific exceptions.
"""


class KopokopoError(Exception):
    """Base exception for all Kopo Kopo related errors."""
    pass


class KopokopoConfigurationError(KopokopoError):
    """Raised when Kopo Kopo configuration is invalid or incomplete."""
    pass


class KopokopoAuthenticationError(KopokopoError):
    """Raised when authentication with Kopo Kopo fails."""

    def __init__(self, message: str, *, status_code: int = None, error_code: str = None, **details):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.details = details


class KopokopoAPIError(KopokopoError):
    """Raised when Kopo Kopo API returns an error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = None,
        error_code: str = None,
        error_type: str = None,
        request_id: str = None,
        retry_after: int = None,
        **details
    ):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.error_type = error_type
        self.request_id = request_id
        self.retry_after = retry_after
        self.details = details


class KopokopoWebhookError(KopokopoError):
    """Raised when webhook validation or processing fails."""
    pass


class KopokopoValidationError(KopokopoError):
    """Raised when request/response validation fails."""
    pass