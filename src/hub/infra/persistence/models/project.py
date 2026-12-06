"""Project environments owned by the Platform project aggregate."""

from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from shared.infra.persistence.base import Base


class ProjectEnvironmentRow(Base):
    __tablename__ = "project_environments"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_project_environment"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(64))
