from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class WorkflowTriggered:
    repository_id: UUID
    workflow_id: str
