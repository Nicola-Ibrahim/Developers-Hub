"""Read current Hub permissions and resource facts inside the ACTION session."""

from abc import ABC, abstractmethod
from dataclasses import replace
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hub.authorization import authorization_facts
from hub.infra.persistence.authorization import (
    repository_role_for_operation,
    target_project_id,
    trusted_ownership_facts,
)
from hub.infra.persistence.models.integrations import ProviderIntegrationRow
from hub.infra.persistence.resource_request_authority import project_roles_for_operation
from shared.authorization.models import AuthorizationRequest


class AuthorizationFactsReader(ABC):
    @abstractmethod
    async def read(self, *, subject_id: UUID, operation: object) -> AuthorizationRequest: ...


class SQLAlchemyAuthorizationFactsReader(AuthorizationFactsReader):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def read(self, *, subject_id: UUID, operation: object) -> AuthorizationRequest:
        requested_project = getattr(operation, "project_id", None)
        resource_project = await target_project_id(self._session, operation)
        actual_project = resource_project or requested_project
        role = None
        if actual_project is not None:
            role = (
                await project_roles_for_operation(
                    self._session,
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
