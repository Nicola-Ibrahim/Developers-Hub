"""Persist provider execution references observed by delivery queries."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.delivery import DeploymentDetails, WorkflowRunDetails
from hub.infra.persistence.models.delivery import DeploymentRow, WorkflowRunRow


class SQLAlchemyDeliveryRecordStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_workflow_run(self, repository_id: UUID, run: WorkflowRunDetails) -> None:
        row = await self._session.scalar(
            select(WorkflowRunRow).where(
                WorkflowRunRow.repository_id == repository_id,
                WorkflowRunRow.provider_run_id == run.id,
            )
        )
        values = {
            "workflow_id": run.workflow_id,
            "workflow_name": run.workflow_name,
            "status": run.status,
            "conclusion": run.conclusion,
            "event": run.event,
            "branch": run.branch,
            "commit_sha": run.commit_sha,
            "web_url": run.web_url,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }
        if row is None:
            self._session.add(
                WorkflowRunRow(repository_id=repository_id, provider_run_id=run.id, **values)
            )
        else:
            for name, value in values.items():
                setattr(row, name, value)
        await self._session.flush()

    async def get_workflow_run(self, repository_id: UUID, run_id: str) -> WorkflowRunDetails | None:
        row = await self._session.scalar(
            select(WorkflowRunRow).where(
                WorkflowRunRow.repository_id == repository_id,
                WorkflowRunRow.provider_run_id == run_id,
            )
        )
        if row is None:
            return None
        return WorkflowRunDetails(
            id=row.provider_run_id,
            workflow_id=row.workflow_id,
            workflow_name=row.workflow_name,
            status=row.status,
            conclusion=row.conclusion,
            event=row.event,
            branch=row.branch,
            commit_sha=row.commit_sha,
            web_url=row.web_url,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def record_deployment(self, repository_id: UUID, deployment: DeploymentDetails) -> None:
        row = await self._session.scalar(
            select(DeploymentRow).where(
                DeploymentRow.repository_id == repository_id,
                DeploymentRow.provider_deployment_id == deployment.id,
            )
        )
        values = {
            "environment": deployment.environment,
            "state": deployment.state,
            "ref": deployment.ref,
            "commit_sha": deployment.commit_sha,
            "web_url": deployment.web_url,
            "created_at": deployment.created_at,
            "updated_at": deployment.updated_at,
        }
        if row is None:
            self._session.add(
                DeploymentRow(
                    repository_id=repository_id,
                    provider_deployment_id=deployment.id,
                    **values,
                )
            )
        else:
            for name, value in values.items():
                setattr(row, name, value)
        await self._session.flush()

    async def get_deployment(
        self, repository_id: UUID, deployment_id: str
    ) -> DeploymentDetails | None:
        row = await self._session.scalar(
            select(DeploymentRow).where(
                DeploymentRow.repository_id == repository_id,
                DeploymentRow.provider_deployment_id == deployment_id,
            )
        )
        if row is None:
            return None
        return DeploymentDetails(
            id=row.provider_deployment_id,
            environment=row.environment,
            state=row.state,
            ref=row.ref,
            commit_sha=row.commit_sha,
            web_url=row.web_url,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
