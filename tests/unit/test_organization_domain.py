from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import DomainError
from hub.domain.organizations.organization import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationRole,
    may_remove_membership,
)

NOW = datetime(2026, 12, 13, tzinfo=UTC)


def test_invitation_acceptance_creates_only_invited_users_membership() -> None:
    org_id, invited_user, inviter = uuid4(), uuid4(), uuid4()
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=org_id,
        user_id=invited_user,
        role=OrganizationRole.ADMIN,
        invited_by=inviter,
        created_at=NOW,
        expires_at=NOW + timedelta(days=7),
    )

    with pytest.raises(DomainError, match="Only the invited account"):
        invitation.accept(actor_id=inviter, now=NOW)

    accepted, membership = invitation.accept(actor_id=invited_user, now=NOW)
    assert accepted.accepted_at == NOW
    assert membership == OrganizationMembership(org_id, invited_user, OrganizationRole.ADMIN, NOW)


def test_expired_or_accepted_invitation_cannot_be_reused() -> None:
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=uuid4(),
        role=OrganizationRole.MEMBER,
        invited_by=uuid4(),
        created_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )
    with pytest.raises(DomainError, match="no longer active"):
        invitation.accept(actor_id=invitation.user_id, now=invitation.expires_at)
    accepted, _membership = invitation.accept(actor_id=invitation.user_id, now=NOW)
    with pytest.raises(DomainError, match="no longer active"):
        accepted.accept(actor_id=invitation.user_id, now=NOW)


def test_invitation_cannot_downgrade_an_existing_owner() -> None:
    organization_id, user_id = uuid4(), uuid4()
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=organization_id,
        user_id=user_id,
        role=OrganizationRole.MEMBER,
        invited_by=uuid4(),
        created_at=NOW,
        expires_at=NOW + timedelta(days=1),
    )
    current_owner = OrganizationMembership(organization_id, user_id, OrganizationRole.OWNER, NOW)
    with pytest.raises(DomainError, match="already an organization member"):
        invitation.accept(
            actor_id=user_id,
            now=NOW,
            current_membership=current_owner,
        )


def test_organization_requires_another_active_owner_before_owner_removal() -> None:
    assert not may_remove_membership(role=OrganizationRole.OWNER, active_owner_count=1)
    assert may_remove_membership(role=OrganizationRole.OWNER, active_owner_count=2)
    assert may_remove_membership(role=OrganizationRole.ADMIN, active_owner_count=1)
    with pytest.raises(DomainError, match="active owner"):
        may_remove_membership(role=OrganizationRole.OWNER, active_owner_count=0)


def test_organization_admission_limits_apply_to_projects_and_reserved_members():
    organization = Organization(
        id=uuid4(),
        name="team",
        created_at=NOW,
        max_projects=2,
        max_members=3,
    )
    organization.require_project_slot(current_projects=1)
    organization.require_member_slot(reserved_members=2)
    with pytest.raises(DomainError, match="project limit"):
        organization.require_project_slot(current_projects=2)
    with pytest.raises(DomainError, match="member limit"):
        organization.require_member_slot(reserved_members=3)


def test_organization_ownership_transfer_promotes_member_and_keeps_previous_owner_admin():
    organization_id, owner_id, member_id = uuid4(), uuid4(), uuid4()
    organization = Organization(organization_id, "team", NOW)
    owner = OrganizationMembership(organization_id, owner_id, OrganizationRole.OWNER, NOW)
    member = OrganizationMembership(organization_id, member_id, OrganizationRole.MEMBER, NOW)

    previous_owner, new_owner = organization.transfer_ownership(
        current_owner=owner,
        successor=member,
    )

    assert previous_owner.role is OrganizationRole.ADMIN
    assert new_owner.role is OrganizationRole.OWNER
    assert previous_owner.user_id == owner_id
    assert new_owner.user_id == member_id


def test_organization_ownership_transfer_rejects_non_owner_and_cross_organization_member():
    organization_id = uuid4()
    organization = Organization(organization_id, "team", NOW)
    member = OrganizationMembership(organization_id, uuid4(), OrganizationRole.MEMBER, NOW)
    other_member = OrganizationMembership(uuid4(), uuid4(), OrganizationRole.ADMIN, NOW)

    with pytest.raises(DomainError, match="transfer is invalid"):
        organization.transfer_ownership(current_owner=member, successor=other_member)


@pytest.mark.parametrize("field", ["max_projects", "max_members"])
def test_organization_admission_limits_must_be_positive_integers(field):
    with pytest.raises(DomainError, match="positive integers"):
        Organization(id=uuid4(), name="team", created_at=NOW, **{field: 0})
