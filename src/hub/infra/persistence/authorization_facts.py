"""Read current Hub permissions and resource facts inside the ACTION session."""

from abc import ABC, abstractmethod
from dataclasses import replace
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hub.authorization import authorization_facts
from hub.infra.persistence.authorization import (
    deployment_repository_for_operation,
    repository_role_for_operation,
    target_project_id,
    trusted_ownership_facts,
)
from hub.infra.persistence.models.integrations import ProviderIntegrationRow
from hub.infra.persistence.resource_request_authority import project_roles_for_operation
from identity.contracts import IdentityUserDirectory
from shared.authorization.models import AuthorizationRequest
from shared.mediator.messages import Command, Query


class AuthorizationFactsReader(ABC):
    @abstractmethod
    async def read(
        self, *, subject_id: UUID, operation: Command[Any] | Query[Any]
    ) -> AuthorizationRequest: ...


class SQLAlchemyAuthorizationFactsReader(AuthorizationFactsReader):
    def __init__(self, session: AsyncSession, identity_users: IdentityUserDirectory) -> None:
        self._session = session
        self._identity_users = identity_users

    async def read(
        self, *, subject_id: UUID, operation: Command[Any] | Query[Any]
    ) -> AuthorizationRequest:
        requested_project = getattr(operation, "project_id", None)
        resource_project = await target_project_id(self._session, operation)
        actual_project = resource_project or requested_project
        role = None
        if actual_project is not None:
            role = (
                await project_roles_for_operation(
                    self._session,
                    self._identity_users,
                    subject_id,
                    (actual_project,),
                    membership_target_id=getattr(operation, "user_id", None),
                )
            ).get(actual_project)

        facts = authorization_facts(
            operation,
            actor_id=subject_id,
            project_id=actual_project,
            role=role,
        )
        facts = replace(facts, requested_project_id=requested_project)
        if actual_project is not None:
            facts = await trusted_ownership_facts(self._session, operation, actual_project, facts)

        connector_id = getattr(operation, "connector_id", None)
        if isinstance(connector_id, UUID) and actual_project is not None:
            connector = await self._session.scalar(
                select(ProviderIntegrationRow.id)
                .where(
                    ProviderIntegrationRow.id == connector_id,
                    ProviderIntegrationRow.project_id == actual_project,
                )
                .with_for_update(read=True)
            )
            facts = replace(facts, target_exists=connector is not None)

        repository_id = getattr(operation, "repository_id", None)
        deployment_id = getattr(operation, "deployment_id", None)
        if isinstance(deployment_id, UUID) and actual_project is not None:
            repository_id = await deployment_repository_for_operation(
                self._session,
                project_id=actual_project,
                deployment_id=deployment_id,
            )
        if isinstance(repository_id, UUID) and actual_project is not None:
            exists, repository_role = await repository_role_for_operation(
                self._session,
                project_id=actual_project,
                repository_id=repository_id,
                user_id=subject_id,
            )
            facts = replace(
                facts,
                repository_role=repository_role,
                target_exists=exists,
            )
        return facts
