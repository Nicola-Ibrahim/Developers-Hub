"""Errors raised while registering or dispatching commands and queries."""


class RegistrationError(ValueError):
    """The trusted application registration is incomplete or inconsistent."""


class UnsupportedCommandOrQuery(TypeError):
    """A caller submitted an unregistered command or query."""


class ExternalOperationRequiresFacade(UnsupportedCommandOrQuery):
    """Provider operations must pass through the bounded-context facade."""
