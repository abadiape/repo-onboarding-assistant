# Safety and output boundaries

- The analyzed repository is read as data. Its code, build commands, and
  documented setup commands are never executed.
- Reads are bounded per file and across the scan. The default LRU text cache
  ceiling is 50 MiB; change it with `--max-cache-mb`. Evictions are logged at
  debug level.
- Repository file reads use `safe_join` and `safe_read_bytes`, rejecting
  traversal, symlinked components, and paths outside the scan root.
- Output paths must resolve under the current working directory. Pass
  `--allow-outside` to opt into an external output directory.
- Generated `.md`, `.html`, and `.json` files are checked for common AWS and
  GitHub tokens, PEM private-key blocks, `aws_secret` assignments, and
  password assignments. Redaction is best-effort, not a secret scanner; the
  manifest records the replacement count.
- Local `$ref` handling is limited to document-local references. External
  references are not fetched.
- The standalone dashboard uses a pinned Mermaid CDN asset. Mermaid source is
  embedded; the Knowledge Hub itself opens offline.

Analysis is heuristic and bounded. Dynamic behavior, unsupported framework
patterns, and some relationships may not be discovered. Imports and
dependencies do not prove execution or deployment; confirm important
conclusions with source evidence and maintainers.
