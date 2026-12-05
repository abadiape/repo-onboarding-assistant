import pytest

from analyzers import openapi_inventory, repository_scan
from analyzers.repository_scan import scan_repository
from analyzers.safe_io import safe_join, safe_read_bytes, safe_read_text
from analyzers.scan_io import read_text_cached
from analyzers.scan_files import iter_project_files


@pytest.mark.parametrize("relative", ["../outside.txt", "nested/../../outside.txt"])
def test_safe_join_rejects_parent_traversal(tmp_path, relative):
    assert safe_join(tmp_path, relative) is None


def test_safe_join_rejects_absolute_path(tmp_path):
    assert safe_join(tmp_path, str(tmp_path / "outside.txt")) is None


def test_safe_join_rejects_windows_absolute_path(tmp_path):
    assert safe_join(tmp_path, r"C:\outside.txt") is None


def test_safe_read_helpers_cap_file_size(tmp_path):
    path = tmp_path / "large.txt"
    path.write_text("abcdefghij", encoding="utf-8")

    assert safe_read_bytes(path, 4) == b"abcd"
    assert safe_read_text(path, 4) == "abcd"


def test_safe_read_text_rejects_invalid_utf8(tmp_path):
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"\xff")

    assert safe_read_text(path, 10) is None


def test_read_text_cached_reads_only_the_requested_bytes(tmp_path, monkeypatch):
    path = tmp_path / "large.txt"
    path.write_text("abcdefghij", encoding="utf-8")
    requested_limits = []
    read_bytes = safe_read_bytes

    def tracking_read(path, limit):
        requested_limits.append(limit)
        return read_bytes(path, limit)

    monkeypatch.setattr("analyzers.scan_io.safe_read_bytes", tracking_read)

    assert read_text_cached(path, limit=4) == "abcd"
    assert requested_limits == [4]


def test_project_file_iteration_skips_symlink_files(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("secret = True\n", encoding="utf-8")
    link = repo / "linked.py"
    link.symlink_to(outside)

    assert link not in list(iter_project_files(repo))
    assert all(item.path != "linked.py" for item in scan_repository(repo).files)


def test_oversized_openapi_spec_warns(tmp_path, monkeypatch):
    path = tmp_path / "openapi.json"
    path.write_text(
        '{"openapi": "3.0.0", "paths": {"/items": {"get": {}}}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(openapi_inventory, "_MAX_SPEC_BYTES", 20)

    result = openapi_inventory.collect_openapi_inventory(tmp_path, [path])

    assert result["endpoints"] == []
    assert result["warnings"] == [
        "API specification exceeds the size limit: openapi.json."
    ]


@pytest.mark.parametrize(
    ("max_files", "max_total_bytes"),
    [(1, 100), (100, 3)],
)
def test_repository_scan_budget_adds_warning(tmp_path, monkeypatch, max_files, max_total_bytes):
    (tmp_path / "a.txt").write_text("aa", encoding="utf-8")
    (tmp_path / "b.txt").write_text("bb", encoding="utf-8")
    monkeypatch.setattr(repository_scan, "MAX_FILES", max_files)
    monkeypatch.setattr(repository_scan, "MAX_TOTAL_BYTES", max_total_bytes)

    model = scan_repository(tmp_path)

    assert len(model.files) == 1
    assert any("scan stopped" in item.lower() and "budget" in item.lower()
               for item in model.api_inventory["warnings"])


def test_safe_join_rejects_symlinked_directory_but_allows_real_directory(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x", encoding="utf-8")
    root = tmp_path / "repo"
    (root / "real").mkdir(parents=True)
    (root / "real" / "ok.txt").write_text("ok", encoding="utf-8")
    (root / "linked").symlink_to(outside, target_is_directory=True)
    (root / "link.txt").symlink_to(outside / "secret.txt")

    assert safe_join(root, "real/ok.txt") == (root / "real" / "ok.txt").resolve()
    assert safe_join(root, "linked/secret.txt") is None
    assert safe_join(root, "link.txt") is None
