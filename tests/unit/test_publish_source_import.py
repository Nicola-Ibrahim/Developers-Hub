import asyncio
import hashlib
from io import BytesIO
from unittest.mock import AsyncMock
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from hub.application.integrations.publish_source_import import (
    PublishSourceImportCommand,
    PublishSourceImportHandler,
)
from hub.application.interfaces.integrations import GitHubRepository, ProviderCredential
from hub.application.shared.errors import HubApplicationError
from hub.domain.integrations.integration import Provider, ProviderIntegration
from hub.infra.source_archive import ZipSourceArchiveInspector


def archive_bytes(files: dict[str, bytes]) -> bytes:
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as source:
        for path, content in files.items():
            source.writestr(f"customer-project/{path}", content)
    return archive.getvalue()


def test_publish_import_requires_exact_review_and_persists_connected_repository():
    project_id, connector_id, owner_id = uuid4(), uuid4(), uuid4()
    import_id = uuid4()
    archive = archive_bytes({"src/main.py": b"app = 'safe'\n", ".env": b"SECRET=hidden"})
    integrations = AsyncMock()
    integrations.get_provider_integration.return_value = ProviderIntegration(
        connector_id, project_id, Provider.GITHUB, "customer", owner_id
    )
    integrations.get_provider_credential.return_value = ProviderCredential(
        access_token="provider-secret"
    )
    integrations.get_repository_by_provider_id.return_value = None
    integrations.connect_repository.return_value = True

    github = AsyncMock()
    github.import_private_repository.return_value = GitHubRepository(
        provider_repository_id="123",
        slug="customer/sample",
        web_url="https://github.com/customer/sample",
        default_branch="main",
        private=True,
    )
    command = PublishSourceImportCommand(
        project_id=project_id,
        connector_id=connector_id,
        import_id=import_id,
        archive_sha256=hashlib.sha256(archive).hexdigest(),
        repository_name="sample",
        exclude_paths=(".env",),
        archive=archive,
    )
    handler = PublishSourceImportHandler(integrations, github, ZipSourceArchiveInspector())

    external_call = asyncio.run(handler.prepare_external(command))
    repository = asyncio.run(external_call.execute())
    result = asyncio.run(handler.persist_external(command, repository))

    github.import_private_repository.assert_awaited_once()
    provider_call = github.import_private_repository.await_args
    assert provider_call.kwargs["import_id"] == import_id
    assert [(item.path, item.content) for item in provider_call.kwargs["files"]] == [
        ("src/main.py", b"app = 'safe'\n")
    ]
    assert result.slug == "customer/sample"
    assert result.import_id == import_id
    integrations.connect_repository.assert_awaited_once()


def test_publish_import_requires_review_decision_for_sensitive_files():
    project_id, connector_id = uuid4(), uuid4()
    archive = archive_bytes({"main.py": b"ok", ".env": b"SECRET=hidden"})
    integrations = AsyncMock()
    integrations.get_provider_integration.return_value = ProviderIntegration(
        connector_id, project_id, Provider.GITHUB, "customer", uuid4()
    )
    integrations.get_provider_credential.return_value = ProviderCredential(
        access_token="provider-secret"
    )
    github = AsyncMock()
    command = PublishSourceImportCommand(
        project_id=project_id,
        connector_id=connector_id,
        import_id=uuid4(),
        archive_sha256=hashlib.sha256(archive).hexdigest(),
        repository_name="sample",
        archive=archive,
    )
    handler = PublishSourceImportHandler(integrations, github, ZipSourceArchiveInspector())

    external_call = asyncio.run(handler.prepare_external(command))
    with pytest.raises(HubApplicationError) as failure:
        asyncio.run(external_call.execute())

    assert failure.value.code == "source_import_review_required"
    github.import_private_repository.assert_not_awaited()


def test_publish_import_requires_explicit_acknowledgement_for_provider_workflows():
    project_id, connector_id = uuid4(), uuid4()
    archive = archive_bytes(
        {".github/workflows/deploy.yml": b"name: deploy", "main.py": b"app = True"}
    )
    integrations = AsyncMock()
    integrations.get_provider_integration.return_value = ProviderIntegration(
        connector_id, project_id, Provider.GITHUB, "customer", uuid4()
    )
    integrations.get_provider_credential.return_value = ProviderCredential(
        access_token="provider-secret"
    )
    github = AsyncMock()
    github.import_private_repository.return_value = GitHubRepository(
        provider_repository_id="123",
        slug="customer/sample",
        web_url="https://github.com/customer/sample",
        default_branch="main",
        private=True,
    )
    command = PublishSourceImportCommand(
        project_id=project_id,
        connector_id=connector_id,
        import_id=uuid4(),
        archive_sha256=hashlib.sha256(archive).hexdigest(),
        repository_name="sample",
        archive=archive,
    )
    handler = PublishSourceImportHandler(integrations, github, ZipSourceArchiveInspector())

    unreviewed = asyncio.run(handler.prepare_external(command))
    with pytest.raises(HubApplicationError) as failure:
        asyncio.run(unreviewed.execute())
    assert failure.value.code == "source_import_review_required"
    github.import_private_repository.assert_not_awaited()

    acknowledged_command = command.model_copy(
        update={"approved_warning_paths": (".github/workflows/deploy.yml",)}
    )
    acknowledged = asyncio.run(handler.prepare_external(acknowledged_command))
    asyncio.run(acknowledged.execute())
    github.import_private_repository.assert_awaited_once()


def test_publish_import_rejects_archive_different_from_review_before_provider_write():
    project_id, connector_id = uuid4(), uuid4()
    archive = archive_bytes({"main.py": b"changed"})
    integrations = AsyncMock()
    integrations.get_provider_integration.return_value = ProviderIntegration(
        connector_id, project_id, Provider.GITHUB, "customer", uuid4()
    )
    integrations.get_provider_credential.return_value = ProviderCredential(
        access_token="provider-secret"
    )
    github = AsyncMock()
    command = PublishSourceImportCommand(
        project_id=project_id,
        connector_id=connector_id,
        import_id=uuid4(),
        archive_sha256="0" * 64,
        repository_name="sample",
        archive=archive,
    )
    handler = PublishSourceImportHandler(integrations, github, ZipSourceArchiveInspector())

    external_call = asyncio.run(handler.prepare_external(command))
    with pytest.raises(HubApplicationError) as failure:
        asyncio.run(external_call.execute())

    assert failure.value.code == "source_archive_changed"
    github.import_private_repository.assert_not_awaited()
