"""Public composition of the GitHub REST transport and cohesive provider operations."""

from hub.application.interfaces.integrations import GitHubProvider
from hub.infra.github_delivery_operations import GitHubDeliveryOperations
from hub.infra.github_repository_operations import GitHubRepositoryOperations
from hub.infra.github_source_operations import GitHubSourceOperations


class GitHubProviderAdapter(
    GitHubRepositoryOperations, GitHubSourceOperations, GitHubDeliveryOperations, GitHubProvider
):
    """One GitHub provider, divided by repository, source, and delivery responsibility."""
