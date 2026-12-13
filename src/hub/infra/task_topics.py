"""Stable outbox topic for durable resource operations."""

RESOURCE_OPERATION = "devops_platform.resources.process_operation"
BUILD_EXECUTION = "developers_hub.delivery.process_build"
DEPLOYMENT_EXECUTION = "developers_hub.delivery.process_deployment"
PREVIEW_DEPLOYMENT = "developers_hub.environments.deploy_preview"
PULL_REQUEST_PREVIEW_CLEANUP = "developers_hub.environments.cleanup_pull_request_preview"
