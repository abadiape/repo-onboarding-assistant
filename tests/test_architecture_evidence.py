from __future__ import annotations

from analyzers import architecture_evidence
from analyzers.architecture_evidence import (
    EvidenceStore,
    read_model_sources,
    read_relationship_sources,
)
from models.models import RepositoryFile, RepositoryModel


def test_model_and_relationship_sources_share_reads_and_global_byte_budget(
    tmp_path, monkeypatch
):
    readme = tmp_path / "README.md"
    readme.write_text("R" * 48, encoding="utf-8")
    source = tmp_path / "src" / "main.py"
    source.parent.mkdir()
    source.write_text("S" * 100, encoding="utf-8")
    model = RepositoryModel(
        "sample",
        root_path=str(tmp_path),
        files=[
            RepositoryFile("README.md", "readme"),
            RepositoryFile("src/main.py", "source"),
        ],
    )
    store = EvidenceStore(tmp_path, max_total_bytes=64)
    read_paths = []
    safe_read_bytes = architecture_evidence.safe_read_bytes

    def tracking_read(path, limit):
        read_paths.append(path.name)
        return safe_read_bytes(path, limit)

    monkeypatch.setattr(architecture_evidence, "safe_read_bytes", tracking_read)

    assert read_model_sources(model, evidence_store=store) == "R" * 48
    relationships = read_relationship_sources(model, evidence_store=store)

    assert relationships["README.md"] == "R" * 48
    assert relationships["src/main.py"] == "S" * 16
    assert read_paths == ["README.md", "main.py"]
    assert store.bytes_read == 64
    assert store.remaining_bytes == 0
