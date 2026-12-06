from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class WorkflowRunCancelled:
    repository_id: UUID
    run_id: str
