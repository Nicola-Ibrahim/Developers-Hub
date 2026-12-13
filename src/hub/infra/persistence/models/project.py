"""Persistence records for projects, teams, memberships, and environments."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from shared.infra.persistence.base import Base, utc_now


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    owning_team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"))
    owning_team_name: Mapped[str | None] = mapped_column(String(100))
    configured: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TeamRow(Base):
    __tablename__ = "teams"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class ProjectMembershipRow(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('developer', 'admin')", name="role"),
        UniqueConstraint("project_id", "user_id", name="uq_memberships_project_user"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="developer")


class ProjectEnvironmentRow(Base):
    __tablename__ = "project_environments"
    __table_args__ = (
        CheckConstraint(
            "maximum_lifetime_seconds BETWEEN 1 AND 2592000", name="maximum_lifetime_seconds"
        ),
        UniqueConstraint("project_id", "name", name="uq_project_environment"),
        UniqueConstraint("project_id", "id", name="uq_project_environment_project_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(64))
    maximum_lifetime_seconds: Mapped[int] = mapped_column(Integer, default=86400)
