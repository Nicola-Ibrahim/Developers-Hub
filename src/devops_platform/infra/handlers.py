"""Platform's mediator registry, discovered from typed application handlers."""

from devops_platform import application
from devops_platform.application.project_access.bootstrap_first_admin.command import (
    BootstrapFirstAdmin,
)
from shared.mediator import HandlerInspector

PLATFORM_HANDLER_REGISTRY = HandlerInspector.inspect(
    application,
    internal_messages=(BootstrapFirstAdmin,),
)
