"""Immutable application handler registries used by direct facade tests."""

from hub import application as hub_application
from identity import application as identity_application
from shared.mediator import HandlerDiscovery

IDENTITY_HANDLERS = HandlerDiscovery.discover(identity_application)
HUB_HANDLERS = HandlerDiscovery.discover(hub_application)
