# Agent usage: minimal onboarding context

Run the skill on a local repository, then read only the outputs needed for the
current question:

```bash
python -m skills.onboarding_skill ./repo -o ./outputs --minimal
```

For a repository with the current self-analysis size, the six minimal files
are about 625,400 estimated tokens total (UTF-8 bytes divided by four). That
is still too large to paste wholesale into most agent contexts. Start with
the compact files and selectively query the Knowledge Hub:

| File | Approx. tokens | Agent use |
|---|---:|---|
| `summary.md` | 663 | First-pass orientation |
| `architecture_map.json` | 10,043 | Components, relationships, and entry points |
| `domain_map.json` | 1,231 | Domains, capabilities, and priorities |
| `knowledge_hub.json` | 508,220 | Query selected sections; do not load in full |
| `knowledge_hub.html` | 104,812 | Human-facing, offline browsing |
| `manifest.json` | 394 | Artifact list, generator/version, timestamp, redactions |

To pass a focused excerpt to an agent, select fields rather than dumping the
entire aggregate:

```bash
python - <<'PY'
import json
from pathlib import Path

hub = json.loads(Path("outputs/knowledge_hub.json").read_text(encoding="utf-8"))
print(json.dumps({
    "overview": hub["overview"],
    "learning_path": hub["learning_path"][:3],
    "critical_modules": hub["critical_modules"][:5],
}, ensure_ascii=False, indent=2))
PY
```

Use the summary and maps first. Read a particular full-mode report only when
the question needs that detail; never send the entire `knowledge_hub.html` to
an agent.
