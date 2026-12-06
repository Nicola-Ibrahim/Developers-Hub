import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from hub.application.delivery.provider import connector_for, deployment, workflow, workflow_run
from hub.application.interfaces.integrations import ConnectorCredential, RepositoryDetails
from hub.application.shared.dto import AccessContext
from hub.application.shared.errors import PlatformRequestError
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.provider import Provider
from hub.infra.security.provider_credentials import FernetProviderCredentialCipher


def test_provider_credential_cipher_binds_ciphertext_to_connector_and_key():
    connector_id = uuid4()
    cipher = FernetProviderCredentialCipher(Fernet.generate_key().decode(), "key-a")
    ciphertext = cipher.encrypt(connector_id, "github-secret")

    assert cipher.decrypt(connector_id, ciphertext, "key-a") == "github-secret"
    with pytest.raises(PlatformRequestError):
        cipher.decrypt(uuid4(), ciphertext, "key-a")
    with pytest.raises(PlatformRequestError):
        cipher.decrypt(connector_id, ciphertext, "key-b")


def test_delivery_resolves_repository_through_actor_project_and_write_role():
    project_id, user_id, repository_id = uuid4(), uuid4(), uuid4()
    connector = Connector(uuid4(), project_id, Provider.GITHUB, "octo", user_id)
    credential = ConnectorCredential(connector, "token")
    repository = RepositoryDetails(
        repository_id,
        project_id,
        connector.id,
        "github",
        "99",
        "octo/repo",
        "https://github.com/octo/repo",
        "main",
    )

    class Integrations:
        async def repository_for_user(self, **kwargs):
            assert kwargs == {
                "project_id": project_id,
                "repository_id": repository_id,
                "user_id": user_id,
                "write": True,
            }
            return repository, credential

    slug, resolved = asyncio.run(
        connector_for(
            Integrations(),
            AccessContext(user_id, project_id, "developer", frozenset()),
            repository_id,
            write=True,
        )
    )
    assert slug == "octo/repo"
    assert resolved.access_token == "token"


def test_external_provider_records_map_to_distinct_delivery_contracts():
    now = datetime.now(UTC).isoformat()
    workflow_view = workflow(
        {
            "id": 4,
            "name": "CI",
            "path": ".github/workflows/ci.yml",
            "state": "active",
            "html_url": "https://github.com/o/r/actions",
        }
    )
    repository_id = uuid4()
    run = workflow_run(
        {
            "id": 5,
            "workflow_id": 4,
            "name": "CI",
            "status": "completed",
            "conclusion": "success",
            "event": "push",
            "head_branch": "main",
            "head_sha": "abc123",
            "html_url": "https://github.com/o/r/actions/runs/5",
            "created_at": now,
            "updated_at": now,
        },
        repository_id,
    )
    deployed = deployment(
        {
            "id": 6,
            "environment": "production",
            "ref": "main",
            "sha": "abc123",
            "created_at": now,
            "latest_status": {
                "state": "success",
                "created_at": now,
                "target_url": "https://example.test",
            },
        },
        repository_id,
    )

    assert workflow_view.id == "4" and workflow_view.name == "CI"
    assert run.id == "5" and run.status == "completed" and run.conclusion == "success"
    assert deployed.id == "6" and deployed.environment == "production"
    assert run.web_url != deployed.web_url


def test_provider_run_identifiers_must_be_numeric():
    with pytest.raises(PlatformRequestError):
        workflow_run({"id": "5/../../admin"}, uuid4())
