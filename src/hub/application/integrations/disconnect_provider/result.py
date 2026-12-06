from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ProviderDisconnected:
    project_id: UUID
    connector_id: UUID
