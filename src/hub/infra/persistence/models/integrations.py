"""Persistence records for project provider connections and repository roles."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from shared.infra.persistence.base import Base, utc_now


class ProviderIntegrationRow(Base):
    __tablename__ = "platform_connectors"
    __table_args__ = (
        CheckConstraint("provider = 'github'", name="provider"),
        CheckConstraint(
            "(connected AND octet_length(credential_ciphertext) > 0 AND credential_key_id <> '') "
            "OR (NOT connected AND octet_length(credential_ciphertext) = 0 "
            "AND credential_key_id = '')",
            name="credential_state",
        ),
        UniqueConstraint(
            "project_id", "provider", "external_account_id", name="uq_project_connector_account"
        ),
        UniqueConstraint("project_id", "id", name="uq_connector_project_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    external_account_id: Mapped[str] = mapped_column(String(255))
    credential_ciphertext: Mapped[bytes] = mapped_column(LargeBinary())
    credential_key_id: Mapped[str] = mapped_column(String(100))
    connected_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    connected: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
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
        UniqueConstraint("project_id", "id", name="uq_repository_project_id"),
        ForeignKeyConstraint(
            ["project_id", "connector_id"],
            ["platform_connectors.project_id", "platform_connectors.id"],
            ondelete="CASCADE",
            name="fk_repository_connector_project",
        ),
        CheckConstraint("provider = 'github'", name="provider"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    connector_id: Mapped[UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(20))
    provider_repository_id: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(200))
    web_url: Mapped[str] = mapped_column(String(500))
    default_branch: Mapped[str] = mapped_column(String(255))
    connected: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RepositoryAccessRow(Base):
    __tablename__ = "repository_accesses"
    __table_args__ = (
        CheckConstraint("role IN ('editor', 'viewer')", name="role"),
        ForeignKeyConstraint(
            ["project_id", "repository_id"],
            ["connected_repositories.project_id", "connected_repositories.id"],
            ondelete="CASCADE",
            name="fk_repository_access_repository_project",
        ),
        ForeignKeyConstraint(
            ["project_id", "user_id"],
            ["memberships.project_id", "memberships.user_id"],
            ondelete="CASCADE",
            name="fk_repository_access_membership_project",
        ),
    )

    project_id: Mapped[UUID] = mapped_column()

    repository_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
