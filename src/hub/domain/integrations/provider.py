"""Source-control providers supported by the Platform integration boundary."""

from enum import StrEnum


class Provider(StrEnum):
    GITHUB = "github"
    GITLAB = "gitlab"
