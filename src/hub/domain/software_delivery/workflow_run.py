"""Durable workflow state reconstructed from an application and its delivery steps."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from hub.domain.software_delivery.delivery_step import DeliveryStep

WorkflowRunStatus = Literal["pending", "running", "succeeded", "failed"]


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    id: UUID
    application_id: UUID
    steps: tuple[DeliveryStep, ...] = ()

    @property
    def status(self) -> WorkflowRunStatus:
        if any(step.status == "failed" for step in self.steps):
            return "failed"
        if any(step.status == "running" for step in self.steps):
            return "running"
        if self.steps and all(step.status == "succeeded" for step in self.steps):
            return "succeeded"
        return "pending"
