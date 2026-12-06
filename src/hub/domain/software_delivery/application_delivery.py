"""Aggregate root for application delivery state and retry decisions."""

from dataclasses import dataclass, replace
from datetime import datetime

from hub.domain.errors import DomainError
from hub.domain.software_delivery.application import Application
from hub.domain.software_delivery.delivery_step import DeliveryStep
from hub.domain.software_delivery.workflow_run import WorkflowRun


@dataclass(frozen=True, slots=True)
class ApplicationDelivery:
    application: Application
    workflow_run: WorkflowRun

    @property
    def steps(self) -> tuple[DeliveryStep, ...]:
        return self.workflow_run.steps

    def retry(self, step_id: object, now: datetime) -> "ApplicationDelivery":
        selected = next((step for step in self.steps if step.id == step_id), None)
        if selected is None:
            raise DomainError("Delivery step was not found.")
        if selected.status == "succeeded":
            return self
        if (
            self.application.status in {"deleting", "deleted"}
            and selected.kind != "preview_cleanup"
        ):
            raise DomainError("Application cleanup is in progress or complete.")
        updated = replace(selected, status="pending", error_code=None, updated_at=now)
        run = WorkflowRun(
            id=self.workflow_run.id,
            application_id=self.workflow_run.application_id,
            steps=tuple(updated if step.id == selected.id else step for step in self.steps),
        )
        return ApplicationDelivery(
            replace(
                self.application,
                status="deleting" if selected.kind == "preview_cleanup" else "pending",
                updated_at=now,
            ),
            run,
        )
