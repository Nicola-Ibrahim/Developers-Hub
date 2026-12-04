"""Database readiness without transport or business dependencies."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from shared.application.interfaces.readiness import ReadinessProbe, ReadinessStatus


class SqlAlchemyReadinessProbe(ReadinessProbe):
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        alembic_config = Config(str(Path(__file__).resolve().parents[3] / "alembic.ini"))
        self.revision = ScriptDirectory.from_config(alembic_config).get_current_head()

    async def inspect(self) -> ReadinessStatus:
        try:
            async with self.engine.connect() as connection:
                revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
        except SQLAlchemyError:
            return "database_unavailable"
        return "ready" if revision == self.revision else "schema_not_ready"
