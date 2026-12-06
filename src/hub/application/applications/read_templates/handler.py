"""Read the approved application template catalog."""

from hub.application.applications.read_templates.query import ReadTemplates
from hub.application.interfaces.software_delivery import TemplateCatalog
from hub.application.software_delivery.shared.models import TemplateVersion
from shared.mediator import QueryHandler


class ReadTemplatesHandler(QueryHandler[ReadTemplates]):
    def __init__(self, templates: TemplateCatalog) -> None:
        self.templates = templates

    async def execute(self, query: ReadTemplates) -> tuple[TemplateVersion, ...]:
        del query
        return self.templates.list_templates()
