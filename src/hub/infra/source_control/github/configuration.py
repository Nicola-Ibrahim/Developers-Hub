"""Shared immutable GitHub API validation constants."""

import re

_REPOSITORY_PATH = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")

_DEVELOPERS_HUB_BUILD_TITLE = re.compile(
    r"Developers-Hub build ([0-9a-fA-F-]{36}) ([0-9a-fA-F-]{36})\Z"
)

_MAX_ARCHIVE_FILES = 20_000

_DEVELOPERS_HUB_DEPLOYMENT_TITLE = re.compile(
    r"Developers-Hub deploy ([0-9a-fA-F-]{36}) ([0-9a-fA-F-]{36})\Z"
)

_MAX_ARCHIVE_FILE_BYTES = 100_000_000

_MAX_ARCHIVE_EXPANDED_BYTES = 500_000_000

_MAX_GITHUB_LIST_PAGES = 100
