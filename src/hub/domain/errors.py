"""Safe, transport-independent domain errors."""


class DomainError(Exception):
    """Base for expected domain rule violations."""

    code = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class LeaseViolation(DomainError):
    """A requested lease violates time or lifecycle policy."""

    code = "lease_violation"


class TransitionViolation(DomainError):
    """A requested status change violates the lifecycle state machine."""

    code = "invalid_resource_transition"


class ResourceScopeMismatch(DomainError):
    """An admission snapshot belongs to another project, environment, or target."""

    code = "resource_scope_mismatch"


class InvalidProjectRole(DomainError):
    """A membership was assigned a role outside the supported project roles."""

    code = "invalid_project_role"

    def __init__(self) -> None:
        super().__init__("Unknown project role")
