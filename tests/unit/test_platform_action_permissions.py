"""OPA requests contain stable business actions and facts from the Module."""

import asyncio
from uuid import uuid4

import pytest

from hub.application.projects.get_project.query import GetProjectQuery
from hub.application.projects.list_projects.query import ListProjectsQuery
from hub.application.resource_management.read_connection.query import GetDatabaseConnectionQuery
from hub.application.shared.errors import CatalogForbidden
from hub.authorization import ALL_SCOPES, authorization_facts
from shared.authorization.dispatch import authorization_action_for, require_authorized
from shared.authorization.models import AuthorizationDecision


class Authorizer:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed
        self.requests = []

    async def evaluate(self, request):
        self.requests.append(request)
        return AuthorizationDecision(self.allowed, "unit-test")


def test_scope_vocabulary_remains_explicit() -> None:
    assert ALL_SCOPES == ("catalog:read", "resources:read", "resources:write", "connections:read")


def test_authorization_facts_use_stable_action_and_trusted_primitives() -> None:
    actor_id, project_id = uuid4(), uuid4()
    query = GetProjectQuery(actor_id=actor_id, project_id=project_id)
    facts = authorization_facts(
        query,
        actor_id=actor_id,
        project_id=project_id,
        role="developer",
        scopes=("resources:read",),
    )
    authorizer = Authorizer(True)
    asyncio.run(require_authorized(authorizer, query, facts, CatalogForbidden()))
    request = authorizer.requests[0]
    assert request.action == authorization_action_for(query) == "projects.get"
    assert request.subject_id == actor_id
    assert request.subject_project_id == project_id
    assert request.project_id == project_id


def test_shared_denial_raises_existing_application_error() -> None:
    actor_id, project_id = uuid4(), uuid4()
    query = GetDatabaseConnectionQuery(
        actor_id=actor_id, project_id=project_id, resource_id=uuid4()
    )
    facts = authorization_facts(
        query, actor_id=actor_id, project_id=project_id, role="developer", scopes=()
    )
    with pytest.raises(CatalogForbidden):
        asyncio.run(require_authorized(Authorizer(False), query, facts, CatalogForbidden()))


def test_list_projects_is_actor_scoped_without_synthetic_access_collections() -> None:
    actor_id = uuid4()
    query = ListProjectsQuery(actor_id=actor_id)
    facts = authorization_facts(query, actor_id=actor_id, project_id=None, role=None, scopes=())
    assert facts.resource_kind == "projects"
    assert facts.project_id is None
    assert facts.subject_id == actor_id
