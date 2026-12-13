"""Project membership removal relies on scoped database cascades for repository grants."""

import asyncio
from uuid import uuid4

from hub.application.projects.manage_project_membership import (
    ManageProjectMembershipCommand,
    ManageProjectMembershipHandler,
)
from hub.domain.projects.membership import ProjectMembership, ProjectMembershipState, ProjectRole
from identity.contracts import AuthenticatedPrincipal


def test_removing_project_member_persists_membership_removal() -> None:
    project_id, user_id, actor_id = uuid4(), uuid4(), uuid4()
    events: list[tuple[str, object]] = []

    class Memberships:
        async def membership_state(self, *, user_id, project_id):
            assert (user_id, project_id) == (member_id, project_id_expected)
            return ProjectMembershipState(
                active_user=True,
                membership=ProjectMembership(member_id, project_id_expected, ProjectRole.DEVELOPER),
                active_admin_count=1,
            )

        async def remove_membership(self, *, project_id, user_id):
            events.append(("remove", (project_id, user_id)))

    member_id, project_id_expected = user_id, project_id
    handler = ManageProjectMembershipHandler(
        Memberships(), AuthenticatedPrincipal(actor_id, uuid4())
    )
    result = asyncio.run(
        handler.execute(
            ManageProjectMembershipCommand(project_id=project_id, user_id=user_id, role=None)
        )
    )

    assert result.role is None
    assert events == [("remove", (project_id, user_id))]
