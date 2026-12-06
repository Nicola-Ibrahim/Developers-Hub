from pydantic import BaseModel, ConfigDict


class CreateProject(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    owning_team: str
    environments: tuple[str, ...]
