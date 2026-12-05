"""SQLAlchemy persistence for application creation, delivery and preview workflows."""

from .commands import DeliveryCommands
from .operations import DeliveryOperations


class SQLAlchemyApplicationDeliveryRepository(DeliveryCommands, DeliveryOperations):
    """Expose the operation-scoped delivery repository contracts together."""

    pass


__all__ = ["SQLAlchemyApplicationDeliveryRepository"]
