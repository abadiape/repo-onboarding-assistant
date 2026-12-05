from __future__ import annotations

import json

import pytest

from artifacts.escaping import json_for_script
from skills.onboarding_skill import (
    analyze_phase,
    render_phase,
    run_onboarding,
    scan_phase,
    write_phase,
)


def test_output_directory_rejects_traversal_and_absolute_outside(tmp_path, monkeypatch):
    working = tmp_path / "working"
    working.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Example\n", encoding="utf-8")
    monkeypatch.chdir(working)

    with pytest.raises(ValueError, match="outside the current working directory"):
        run_onboarding(repo, "../escaped")
    with pytest.raises(ValueError, match="outside the current working directory"):
        run_onboarding(repo, tmp_path / "absolute-outside")

    allowed = tmp_path / "allowed-outside"
    run_onboarding(repo, allowed, allow_outside=True)
    assert (allowed / "manifest.json").is_file()
    assert not (tmp_path / "escaped").exists()
    assert not (tmp_path / "absolute-outside").exists()


def test_secret_redaction_covers_written_markdown_html_and_json(tmp_path):
    secrets = (
        "AKIA0123456789ABCDEF\n"
        "ghp_abcdefghijklmnopqrstuvwxyz\n"
        "gho_abcdefghijklmnopqrstuvwxyz\n"
        "-----BEGIN PRIVATE KEY-----\nfake private key\n-----END PRIVATE KEY-----\n"
        "aws_secret_access_key=example-secret\n"
        "password:=example-password\n"
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Example\n", encoding="utf-8")
    model = scan_phase(repo)
    rendered = render_phase(model, analyze_phase(model))
    rendered["summary.md"] = secrets
    rendered["architecture_map.json"] = {"evidence": secrets}
    rendered["domain_map.json"] = {"aws_secret_access_key": "example-secret"}
    rendered["dashboard.html"] = (
        "<script>const payload="
        + json_for_script({"value": secrets})
        + ";</script>"
    )
    rendered["knowledge_hub.json"]["repository_name"] = secrets
    rendered["knowledge_hub.json"]["secret_fields"] = {
        "password": "example-password"
    }

    write_phase(tmp_path / "out", rendered)
    output = tmp_path / "out"
    artifact_text = [
        path.read_text(encoding="utf-8")
        for path in output.iterdir()
        if path.suffix in {".md", ".html", ".json"}
    ]
    for path in output.glob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))
    for secret in (
        "AKIA0123456789ABCDEF",
        "ghp_abcdefghijklmnopqrstuvwxyz",
        "gho_abcdefghijklmnopqrstuvwxyz",
        "fake private key",
        "example-secret",
        "example-password",
    ):
        assert all(secret not in text for text in artifact_text)

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["redactions"] == 26
    assert "[REDACTED]" in (output / "dashboard.html").read_text(encoding="utf-8")


def test_json_for_script_escapes_closing_script_tags():
    payload = {"value": "</script><script>alert(1)</script>"}
    encoded = json_for_script(payload)

    assert r"<\/script>" in encoded
    assert "</script>" not in encoded
    assert json.loads(encoded) == payload
