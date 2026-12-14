import asyncio
from uuid import uuid4

from hub.application.interfaces.projects import ProjectMembershipAdminFact
from hub.application.projects.account_deactivation import ProjectAccountDeactivation
from hub.domain.projects.membership import ProjectMembership, ProjectRole


def test_project_deactivation_policy_requires_another_active_admin() -> None:
    user_id, project_id = uuid4(), uuid4()

    class Memberships:
        async def account_deactivation_facts(self, actual_user_id):
            assert actual_user_id == user_id
            return (
                ProjectMembershipAdminFact(project_id, ProjectRole.ADMIN, active_admin_count=1),
            )

        async def admin_memberships_for_user(self, _user_id):
            raise AssertionError("a denied deactivation must not demote membership")

        async def save_membership(self, _membership):
            raise AssertionError("a denied deactivation must not persist membership changes")

    class Organizations:
        async def owner_membership_facts(self, _user_id):
            return ()

        async def demote_owner_memberships(self, _user_id):
            raise AssertionError("no organization owner is being demoted")

    deactivation = ProjectAccountDeactivation(Memberships(), Organizations())
    assert not asyncio.run(deactivation.allow_user_deactivation(user_id))


def test_project_deactivation_policy_allows_and_demotes_with_multiple_admins() -> None:
    user_id = uuid4()

    class Memberships:
        def __init__(self) -> None:
            self.saved_memberships = []

        async def account_deactivation_facts(self, _user_id):
            return (ProjectMembershipAdminFact(uuid4(), ProjectRole.ADMIN, active_admin_count=2),)

        async def admin_memberships_for_user(self, actual_user_id):
            assert actual_user_id == user_id
            return (ProjectMembership(actual_user_id, uuid4(), ProjectRole.ADMIN),)

        async def save_membership(self, membership):
            self.saved_memberships.append(membership)

    memberships = Memberships()

    class Organizations:
        async def owner_membership_facts(self, _user_id):
            return ()

        async def demote_owner_memberships(self, _user_id):
            return None

    deactivation = ProjectAccountDeactivation(memberships, Organizations())

    assert asyncio.run(deactivation.allow_user_deactivation(user_id))
    asyncio.run(deactivation.demote_user_admin_memberships(user_id))
    assert len(memberships.saved_memberships) == 1
    assert memberships.saved_memberships[0].user_id == user_id
    assert memberships.saved_memberships[0].role is ProjectRole.DEVELOPER
