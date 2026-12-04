"""Errors raised by message registration and dispatch."""


class RegistrationError(ValueError):
    """The trusted application registration is incomplete or inconsistent."""


class UnsupportedMessage(TypeError):
    """A caller submitted a message not registered by its bounded context."""
