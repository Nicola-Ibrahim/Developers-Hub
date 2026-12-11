import pytest
from cryptography.fernet import Fernet

from hub.application.interfaces.integrations import RepositoryProviderAccess
from hub.application.shared.errors import HubApplicationError
from hub.infra.github import GitHubProviderAdapter
from hub.infra.security.provider_credentials import FernetProviderCredentialCipher


def test_provider_credential_cipher_binds_ciphertext_to_connector_and_key():
    from uuid import uuid4

    connector_id = uuid4()
    cipher = FernetProviderCredentialCipher(Fernet.generate_key().decode(), "key-a")
    ciphertext = cipher.encrypt(connector_id, "github-secret")

    assert cipher.decrypt(connector_id, ciphertext, "key-a") == "github-secret"
    with pytest.raises(HubApplicationError):
        cipher.decrypt(uuid4(), ciphertext, "key-a")
    with pytest.raises(HubApplicationError):
        cipher.decrypt(connector_id, ciphertext, "key-b")


def test_github_provider_models_are_parsed_inside_infrastructure_adapter():
    now = "2026-01-02T03:04:00Z"
    run = GitHubProviderAdapter._workflow_run(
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
        }
    )
    deployment = GitHubProviderAdapter._deployment(
        {
            "id": 6,
            "environment": "production",
            "ref": "main",
            "sha": "abc123",
            "created_at": now,
        },
        {
            "state": "success",
            "created_at": now,
            "target_url": "https://example.test",
        },
    )

    assert run.id == "5" and run.status == "completed" and run.conclusion == "success"
    assert deployment.id == "6" and deployment.environment == "production"
    assert run.web_url != deployment.web_url


def test_github_provider_rejects_malformed_workflow_run_identifiers():
    with pytest.raises(HubApplicationError):
        GitHubProviderAdapter._workflow_run({"id": "5/../../admin"})


def test_repository_provider_access_keeps_slug_and_secret_in_one_scoped_contract():
    access = RepositoryProviderAccess("octo/repo", "token")
    assert access.slug == "octo/repo"
    assert access.access_token == "token"
    assert "token" not in repr(access)
