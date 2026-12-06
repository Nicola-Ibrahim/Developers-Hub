from dataclasses import dataclass
from uuid import UUID

from hub.domain.projects.project_role import ProjectRole


@dataclass(frozen=True, slots=True)
class ProjectMembershipChanged:
    project_id: UUID
    user_id: UUID
    role: ProjectRole | None
