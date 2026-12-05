# Detection coverage

Detection is convention-based. Package manifests, filenames, local source
patterns, and configuration provide evidence; detection does not prove a
framework is active in a deployed environment.

| Signal | Language or framework |
|---|---|
| `pyproject.toml`, `requirements.txt` | Python |
| `package.json` | Node.js / JavaScript |
| `tsconfig.json` | TypeScript |
| `composer.json`, `artisan` | PHP / Laravel |
| `pom.xml`, `build.gradle` | Java; Spring Boot when its marker is present |
| `*.csproj`, `*.sln` | .NET / C# |
| `go.mod` | Go |
| `Cargo.toml` | Rust |
| `Gemfile` | Ruby |
| `manage.py` or Django manifest evidence | Django |
| React, Next.js, Vue, Angular, or Express package names | JavaScript frameworks |

Package managers, build tools, test frameworks, and CI/CD files are detected
from supported manifests and conventions, including GitHub/GitLab workflows,
Jenkinsfiles, and Dockerfiles. Analysis depth varies by language and
framework; Python has deeper static symbol/call analysis, while other
ecosystems emphasize inventory and supported framework patterns.

The assistant reports setup commands found in relevant documentation and CI
configuration but never runs them. See [safety.md](safety.md) for read and
execution boundaries.
