"""Domain exceptions raised by repositories and services."""


class NotFoundError(Exception):
    """Raised when a requested record does not exist."""


class DuplicateError(Exception):
    """Raised when creating a record would violate a uniqueness constraint."""


class ConflictError(Exception):
    """Raised when a concurrent update would overwrite a newer record version."""


class DomainValidationError(Exception):
    """Raised when a request is structurally valid but breaks a workflow rule."""


class AuthenticationError(Exception):
    """Raised when credentials or a session are invalid."""
