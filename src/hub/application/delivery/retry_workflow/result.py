from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class WorkflowRunRetried:
    repository_id: UUID
    run_id: str
