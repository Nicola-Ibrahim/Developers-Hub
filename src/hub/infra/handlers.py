"""Platform's mediator registry, discovered from typed application handlers."""

from hub import application
from hub.application.projects.bootstrap_project_admin.command import (
    BootstrapProjectAdminCommand,
)
from shared.mediator import HandlerInspector

PLATFORM_HANDLER_REGISTRY = HandlerInspector.inspect(
    application,
    internal_commands_and_queries=(BootstrapProjectAdminCommand,),
)
