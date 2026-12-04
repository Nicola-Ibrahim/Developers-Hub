from pydantic import BaseModel, ConfigDict


class RegisterProjectCommand(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    owning_team: str
    repository: str
    environments: tuple[str, ...]
