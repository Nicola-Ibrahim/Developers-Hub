"""Persistence records for project provider connections and repository roles."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from shared.infra.persistence.base import Base, utc_now


class ProviderIntegrationRow(Base):
    __tablename__ = "platform_connectors"
    __table_args__ = (
        CheckConstraint("provider = 'github'", name="provider"),
        UniqueConstraint(
            "project_id", "provider", "external_account_id", name="uq_project_connector_account"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    external_account_id: Mapped[str] = mapped_column(String(255))
    access_token_ciphertext: Mapped[bytes] = mapped_column(LargeBinary())
    credential_key_id: Mapped[str] = mapped_column(String(100))
    connected_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RepositoryRow(Base):
    __tablename__ = "connected_repositories"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "provider",
            "provider_repository_id",
            name="uq_project_provider_repository",
        ),
        CheckConstraint("provider = 'github'", name="provider"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    connector_id: Mapped[UUID] = mapped_column(
        ForeignKey("platform_connectors.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(20))
    provider_repository_id: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(200))
    web_url: Mapped[str] = mapped_column(String(500))
    default_branch: Mapped[str] = mapped_column(String(255))
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RepositoryAccessRow(Base):
    __tablename__ = "repository_accesses"
    __table_args__ = (CheckConstraint("role IN ('editor', 'viewer')", name="role"),)

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("connected_repositories.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20))
