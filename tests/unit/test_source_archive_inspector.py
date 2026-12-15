from io import BytesIO
from stat import S_IFLNK
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from hub.application.shared.errors import HubApplicationError
from hub.infra.source_control.archive import ZipSourceArchiveInspector


def archive_with(*entries: tuple[str, bytes, int | None]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path, content, mode in entries:
            info = ZipInfo(path)
            if mode is not None:
                info.external_attr = mode << 16
            archive.writestr(info, content)
    return output.getvalue()


def test_source_archive_review_reports_content_digests_and_sensitive_path_warnings():
    content = archive_with(
        ("sample/.env", b"PASSWORD=do-not-log", None),
        ("sample/.env.example", b"PASSWORD=change-me", None),
        ("sample/id_rsa", b"private material", None),
        ("sample/db.sql", b"dump", None),
        ("sample/app/main.py", b"print('not executed')", None),
    )

    review = ZipSourceArchiveInspector().inspect(content)
    files = {item.path: item for item in review.files}

    assert review.sha256
    assert review.expanded_size_bytes == sum(item.size_bytes for item in review.files)
    assert set(files) == {".env", ".env.example", "id_rsa", "db.sql", "app/main.py"}
    assert files[".env"].warnings == ("environment_file",)
    assert files[".env.example"].warnings == ()
    assert files["id_rsa"].warnings == ("private_key_or_certificate",)
    assert files["db.sql"].warnings == ("database_or_dump_file",)


def test_source_archive_review_flags_workflows_and_reads_only_selected_files():
    content = archive_with(
        ("sample/.github/workflows/deploy.yml", b"name: deploy", None),
        ("sample/app/main.py", b"print('app')", None),
    )
    inspector = ZipSourceArchiveInspector()

    review = inspector.inspect(content)
    files = {item.path: item for item in review.files}
    selected = inspector.read_files(content, frozenset({"app/main.py"}))

    assert files[".github/workflows/deploy.yml"].warnings == ("ci_workflow",)
    assert [(item.path, item.content) for item in selected] == [("app/main.py", b"print('app')")]


@pytest.mark.parametrize(
    "path",
    [
        "sample/../outside.txt",
        "sample//app.py",
        "sample/C:\\temp.txt",
        "/sample/app.py",
    ],
)
def test_source_archive_rejects_unsafe_paths(path: str):
    content = archive_with((path, b"not safe", None))

    with pytest.raises(HubApplicationError) as failure:
        ZipSourceArchiveInspector().inspect(content)

    assert failure.value.code == "source_archive_invalid"


def test_source_archive_rejects_symlink_entries():
    content = archive_with(("sample/link", b"target", S_IFLNK | 0o777))

    with pytest.raises(HubApplicationError, match="safe ZIP archive"):
        ZipSourceArchiveInspector().inspect(content)


def test_source_archive_rejects_duplicate_paths():
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("sample/app.py", b"first")
        archive.writestr("sample/app.py", b"second")

    with pytest.raises(HubApplicationError) as failure:
        ZipSourceArchiveInspector().inspect(output.getvalue())

    assert failure.value.code == "source_archive_invalid"
