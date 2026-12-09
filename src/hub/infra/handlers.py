"""Platform's mediator registry, discovered from typed application handlers."""

from hub import application
from shared.mediator import HandlerInspector

PLATFORM_HANDLER_REGISTRY = HandlerInspector.inspect(application)
