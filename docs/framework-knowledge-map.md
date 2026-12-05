# Framework Knowledge Map

**Audit date:** 2026-12-04
**Scope:** Tracked source, models, artifacts, tests, and project documentation.
**Method:** Searched tracked files for supported framework names and inspected framework-related model fields, detector/resolver code, architecture inference, onboarding and rendering consumers. This is a static map; it does not claim that detected frameworks are installed or active at runtime.

## 1. Executive Summary

Framework knowledge is **distributed**, not centralized. Detection and dependency categorization primarily originate in [`analyzers/analyzers.py`](../analyzers/analyzers.py), with language/test-tool recognition in [`analyzers/scan_tooling.py`](../analyzers/scan_tooling.py). Python framework structure is separately recognized by the explicit resolver registry in [`analyzers/ast/frameworks.py`](../analyzers/ast/frameworks.py). Framework-specific architecture conventions, route labels, entry-point selection, and display behavior are then implemented in other analyzers and renderers.

The largest maintenance burden is the Python web trio **Django, Flask, and FastAPI**: each is represented in manifest detection, AST rules, route classification, onboarding, and Knowledge Hub logic. Django additionally has model-field and regex-route handling. **Laravel and Magento** are also fragmented across architecture inference and product-specific behavior; Magento has its own API-inventory path separate from AST framework resolvers.

The largest duplication hotspots are:

1. Route kind names and route recognition repeated across [`analyzers/architectural_insights.py`](../analyzers/architectural_insights.py), [`analyzers/onboarding_experience.py`](../analyzers/onboarding_experience.py), and [`artifacts/knowledge_hub.py`](../artifacts/knowledge_hub.py).
2. Framework identity and architecture vocabulary repeated across [`analyzers/analyzers.py`](../analyzers/analyzers.py), [`analyzers/architecture_concepts.py`](../analyzers/architecture_concepts.py), [`analyzers/architecture_relationships.py`](../analyzers/architecture_relationships.py), and [`analyzers/architecture_analyzer.py`](../analyzers/architecture_analyzer.py).
3. Entrypoint detection repeated between filename heuristics, Python AST inspection, Magento conventions, and later route-entry consumers.

There is **no single authoritative framework declaration today**. The most authoritative facts are split by question: manifest/layout recognition, AST-observed framework declarations, architecture conventions, and presentation labels each have their own source.

## 2. Framework Inventory

“First detection” means the earliest authoritative code path that adds the technology to `RepositoryModel.frameworks`, or, for test frameworks, adds it to `test_frameworks`. The “additional consumers” column names important downstream locations; the exhaustive file inventory follows in Section 3.

| Framework | First Detection Location | Additional Consumers | Risk |
|---|---|---|---|
| Django | [`PythonAnalyzer`](../analyzers/analyzers.py): manifest/dependency names or `manage.py` | AST resolver, Django model references, architecture type/guidance, route/entrypoint processing, regex-route display, Knowledge Hub | **High** |
| Flask | [`PythonAnalyzer`](../analyzers/analyzers.py): manifest/dependency | AST resolver; route-entry and onboarding consumers; Knowledge Hub | **High** |
| FastAPI | [`PythonAnalyzer`](../analyzers/analyzers.py): manifest/dependency | AST resolver; provider relationship handling; route-entry and onboarding consumers; dashboard and Knowledge Hub | **High** |
| React | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `react` dependency | Architecture framework key, components and relationships, framework guidance, general outputs | **Medium** |
| Next.js | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `next` dependency | App/pages router patterns; architecture type/key and guidance; general outputs | **Medium** |
| Vue | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `vue` dependency | `.vue` extension language label; architecture type inference; generic outputs | **Medium** |
| Angular | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `@angular/core` dependency | Generic model/output consumers; no Angular-specific architecture resolver found | **Low** |
| Express | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `express` dependency; bounded JavaScript/TypeScript discovery in [`TypeScriptParser`](../analyzers/ast/typescript.py) | Backend system classification and guidance; route/bootstrap relationships from `.js` ESM and `.ts`/`.tsx` files | **Medium** |
| NestJS | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `nestjs` or `@nestjs/*` dependency; bounded TypeScript discovery in [`TypeScriptParser`](../analyzers/ast/typescript.py) | Backend classification, module/controller/provider and route relationships from `.ts`/`.tsx` files | **Medium** |
| Svelte | [`NodeJsAnalyzer`](../analyzers/analyzers.py): `svelte` dependency | `.svelte` extension language label; generic outputs | **Low** |
| Spring Boot | [`GenericAnalyzer`](../analyzers/analyzers.py): Spring dependency or manifest text | Backend classification and guidance; generic outputs | **Medium** |
| .NET | [`GenericAnalyzer`](../analyzers/analyzers.py): `.csproj` filename | Generic framework list/output consumers; no framework-specific resolver found | **Low** |
| Laravel | [`PhpAnalyzer`](../analyzers/analyzers.py): `artisan`, `laravel/framework` dependency | Laravel patterns; architecture key/concepts/relationships; CLI entrypoint labels and guidance | **High** |
| Symfony | [`PhpAnalyzer`](../analyzers/analyzers.py): `bin/console` or application-relevant `symfony/*` dependency | Framework list and generic output; test/example manifest dependencies are excluded; no Symfony-specific architecture resolver found | **Medium** |
| Magento | [`PhpAnalyzer`](../analyzers/analyzers.py): `magento/*` dependency | Archetype, architecture concepts/description/entrypoints, API XML inventory, flow diagram behavior, Knowledge Hub | **High** |
| pytest *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py) adds it to `test_frameworks` from manifests/test files; [`PythonAnalyzer`](../analyzers/analyzers.py) categorizes its dependency | Python AST resolver models fixtures, `usefixtures`, parameterization; labels and resolution-gap categorization | **Medium** |
| Jest *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): npm dependency name | Test-framework list and onboarding/test reporting | **Low** |
| Vitest *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): npm dependency name | Test-framework list and onboarding/test reporting | **Low** |
| Mocha *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): npm dependency name | Test-framework list and onboarding/test reporting | **Low** |
| Playwright *(test framework/tool)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): npm dependency name | Test-framework list and onboarding/test reporting | **Low** |
| Cypress *(test framework/tool)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): npm dependency name | Test-framework list and onboarding/test reporting | **Low** |
| PHPUnit *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): Composer text or PHPUnit config; dependency category in [`PhpAnalyzer`](../analyzers/analyzers.py) | Test-framework list and onboarding/test reporting | **Low** |
| JUnit *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): Maven/Gradle manifest text | Test-framework list and onboarding/test reporting | **Low** |
| RSpec *(test framework)* | [`_detect_test_frameworks`](../analyzers/scan_tooling.py): Gemfile text | Test-framework list and onboarding/test reporting | **Low** |

### Detection coverage distinctions

- **Python AST framework resolvers:** FastAPI, Flask, Django, pytest, plus the generic `static-registration` convention resolver. They are explicitly registered in `FRAMEWORK_RESOLVERS`; the latter is a convention, not a product framework.
- **Bounded JavaScript/TypeScript discovery:** Express uses `TypeScriptParser` for selected `.js` ESM and `.ts`/`.tsx` routes, local router imports, and static mount prefixes. NestJS uses it for selected decorators, modules, providers, and routes in `.ts`/`.tsx`. CommonJS, dynamic mounts, and general-purpose JavaScript/TypeScript analysis are out of scope.
- **Inventory/architecture only:** React, Next.js, Vue, Angular, Svelte, Spring Boot, .NET, Laravel, Symfony, Magento. There is no matching source-level resolver for these frameworks.
- **Magento API handling:** Magento service routes are collected from `webapi.xml` by [`analyzers/api_inventory.py`](../analyzers/api_inventory.py); this is a separate API declaration path, not a Magento AST resolver.
- **Other test frameworks:** [`scan_tooling.py`](../analyzers/scan_tooling.py) recognizes Jest, Vitest, Mocha, Playwright, Cypress, PHPUnit, JUnit, RSpec, and generic Go/Rust test commands. These are stored as test-framework/tool facts; they do not have AST framework resolvers here. The exact-name index in Section 3 records the explicit framework/test-framework references that occur in tracked files; Go and Rust are languages, not application frameworks.
- **Not supported as a named framework:** ASP.NET does not appear as a detector. `.NET` is added from `.csproj` in the generic analyzer. Graphene/GraphQL occur only as framework-like categories in unresolved-call classification, not as detected repository frameworks.

## 3. Framework Knowledge Locations

This is the complete tracked-file inventory for the supported application-framework names and the explicitly modeled test-framework names searched above. A row may list several frameworks when a file contains distinct rules or examples for each. The final rows also include generic framework-field consumers that contain no hard-coded framework name, so they are not missed merely because their logic is generic.

| File | Framework | Classification | Purpose |
|---|---|---|---|
| [`analyzers/analyzers.py`](../analyzers/analyzers.py) | Django, Flask, FastAPI, React, Next.js, Vue, Angular, Express, NestJS, Svelte, Spring Boot, .NET, Laravel, Symfony, Magento, pytest, PHPUnit | Detection; Evidence Collection | Adds recognized application-framework names to `RepositoryModel.frameworks`; uses manifest/dependency, filename, and layout evidence; excludes non-application PHP manifest dependencies from framework detection; carries detected frameworks into zero-relationship summaries when no source resolver applies. |
| [`analyzers/scan_tooling.py`](../analyzers/scan_tooling.py) | Laravel; pytest, JUnit, PHPUnit, Jest, Vitest, Mocha, Playwright, Cypress, RSpec; generic Go/Rust test commands | Detection; Evidence Collection | Detects language/tool signals, test frameworks, build tools, and suggested commands. Laravel contributes an `artisan` build-tool suggestion. |
| [`analyzers/scan_files.py`](../analyzers/scan_files.py) | Vue, Svelte | Evidence Collection | Maps `.vue` and `.svelte` file extensions to language labels; this is file-language evidence, not proof of framework activation. |
| [`analyzers/repository_scan.py`](../analyzers/repository_scan.py) | All detected names via scan/analyzer calls | Evidence Collection | Builds inventory, calls the analyzer chain, collects API declarations, then calls AST extraction with framework dependencies and resolution output. It is orchestration rather than a framework rule source. |
| [`analyzers/ast/frameworks.py`](../analyzers/ast/frameworks.py) | Django, Flask, FastAPI, pytest | Resolution; Evidence Collection | Detects supported imports/dependencies and resolves supported route declarations, routers/blueprints, providers, Django URL configuration, pytest fixtures, and parameterization into evidence-bearing relationships. |
| [`analyzers/ast/typescript.py`](../analyzers/ast/typescript.py) | Express, NestJS | Resolution; Evidence Collection | Bounded Express discovery in `.js` ESM and `.ts`/`.tsx`, including local imported-router mounts; bounded NestJS controller, route, module, and provider discovery in `.ts`/`.tsx`. |
| [`analyzers/ast/relationship_resolver.py`](../analyzers/ast/relationship_resolver.py) | Framework resolvers generally | Resolution | Builds shared Python `Context`, passes dependencies to the framework registry, and updates `framework_resolution` summaries. |
| [`analyzers/ast/resolver.py`](../analyzers/ast/resolver.py) | Framework resolvers generally; Express JavaScript modules | Evidence Collection; Resolution | Parses files, creates symbols/import relationships, resolves bounded local Express ESM router exports/mounts, and invokes framework/call resolution. |
| [`analyzers/ast/model_references.py`](../analyzers/ast/model_references.py) | Django | Resolution; Evidence Collection | Recognizes Django `ForeignKey`, `OneToOneField`, and `ManyToManyField` references and emits `MODEL_FIELD_REFERENCE` relationships. |
| [`analyzers/api_inventory.py`](../analyzers/api_inventory.py) | Magento *(path/layout-specific logic; the framework name is not embedded in this module)* | Evidence Collection | Reads `app/code/<Vendor>/<Module>/etc/webapi.xml`, resolves service-contract PHP signatures/docblocks, and merges OpenAPI inventory. Blank XML declarations are treated as having no routes; malformed non-empty XML is reported. This is a separate Magento API declaration path. |
| [`analyzers/architecture_concepts.py`](../analyzers/architecture_concepts.py) | Django, FastAPI, React, Vue, Express, Spring, Laravel, NestJS, Magento | Architecture Inference | Maps detected framework names to system type and framework key; provides framework-sensitive folder concepts for React, Laravel, NestJS, and Magento. |
| [`analyzers/architecture_components.py`](../analyzers/architecture_components.py) | Frameworks through `framework_key` | Architecture Inference | Uses the selected framework key to interpret directory, module, and class names as architecture components. |
| [`analyzers/architecture_relationships.py`](../analyzers/architecture_relationships.py) | React, Laravel, NestJS; FastAPI | Architecture Inference | Defines inferred component-to-component relation conventions for React/Laravel/NestJS; admits FastAPI provider edges from AST and combines AST, lexical, YAML, and documentation evidence. |
| [`analyzers/architecture_scoring.py`](../analyzers/architecture_scoring.py) | FastAPI; framework key generally | Architecture Inference | Uses framework-key conventions when scoring components and gives special treatment to FastAPI provider dependencies. |
| [`analyzers/architecture_structure.py`](../analyzers/architecture_structure.py) | Magento | Architecture Inference; Entrypoint Detection | Adds Magento-specific repository description facts and entrypoint candidates (`pub/index.php`, `bin/magento`, `index.php`). |
| [`analyzers/architecture_analyzer.py`](../analyzers/architecture_analyzer.py) | React, Next.js, Laravel, NestJS, Django, FastAPI, Express, Spring, Magento | Architecture Inference; Reporting | Provides framework guidance text; applies framework key and system classification; copies framework names into `ArchitectureModel`; also re-exports architecture renderers. |
| [`analyzers/architecture_integrations.py`](../analyzers/architecture_integrations.py) | Magento; relational databases generally | Architecture Inference | Infers a MySQL/MariaDB-compatible relational database requirement for detected Magento projects when no explicit MySQL/MariaDB store signal is present; labels the configured engine as unverified. |
| [`analyzers/repository_archetype.py`](../analyzers/repository_archetype.py) | Magento; detected frameworks generally | Architecture Inference | Treats Magento dependency/layout as business-application evidence; uses detected framework names to avoid misclassifying documentation and optionally score framework archetypes. |
| [`analyzers/architectural_insights.py`](../analyzers/architectural_insights.py) | FastAPI, Flask, Django, Laravel | Entrypoint Detection; Onboarding Experience | Maps AST `HANDLES_ROUTE` relations to display entry types; inspects Python decorators/main guards for CLI/script entrypoints; treats selected filename/framework combinations specially and constructs flow/onboarding data. |
| [`analyzers/technical_onboarding.py`](../analyzers/technical_onboarding.py) | Framework route relationships generally | Onboarding Experience | Selects directly observed `HANDLES_ROUTE` relationships and uses route/method metadata to create route-oriented technical learning steps. |
| [`analyzers/onboarding_experience.py`](../analyzers/onboarding_experience.py) | FastAPI, Flask, Django; generic route | Onboarding Experience | Repeats the route-type set, prioritizes route entry points/flows, and simplifies Django regex paths for human display. |
| [`analyzers/route_display.py`](../analyzers/route_display.py) | Django | Onboarding Experience; Reporting | Detects Django regex route entries and converts a supported subset of regex syntax into a readable route pattern. |
| [`analyzers/resolution_gaps.py`](../analyzers/resolution_gaps.py) | Django, Flask, FastAPI, pytest; Graphene/GraphQL | Evidence Collection; Reporting | Categorizes unresolved call names as framework/third-party/etc. using a hard-coded framework-name set; Graphene/GraphQL are categories only, not detected frameworks. |
| [`analyzers/repository_relevance.py`](../analyzers/repository_relevance.py) | Framework list generally | Evidence Collection | Passes framework names and dependency categories into dependency grouping; does not interpret framework structure. |
| [`analyzers/onboarding_analyzer.py`](../analyzers/onboarding_analyzer.py) | Framework list generally | Onboarding Experience | Includes framework names in technology summaries and recommends following framework conventions; passes names to dependency grouping. |
| [`analyzers/business_insights.py`](../analyzers/business_insights.py) | Framework list generally | Business Analysis | Copies `ArchitectureModel.frameworks` into business/technical insight models; it does not add brand-specific rules. |
| [`analyzers/narrative_generation.py`](../analyzers/narrative_generation.py) | Framework list generally | Narrative Generation | Uses the first architecture framework names as the “platform” in generated repository/business narrative text. |
| [`models/models.py`](../models/models.py) | Framework list; framework-resolution summary | Evidence Collection | `RepositoryModel` stores `frameworks`, `test_frameworks`, and untyped `framework_resolution` dictionaries alongside inventory and AST-derived state. |
| [`models/symbols.py`](../models/symbols.py) | Framework relationship metadata | Evidence Collection | `Relationship.framework_metadata` is a generic dictionary attached to normalized relationships. |
| [`models/architecture_model.py`](../models/architecture_model.py) | Framework list and framework guidance | Evidence Collection | `ArchitectureModel` stores plain framework names and framework-architecture narrative strings. |
| [`models/business_insights.py`](../models/business_insights.py) | Framework list | Evidence Collection | Business insight results retain a plain framework-name list for generic narrative/rendering. |
| [`artifacts/labels.py`](../artifacts/labels.py) | FastAPI, pytest | Knowledge Hub Rendering; Reporting | Maps only a couple of normalized names to display labels; other names are title-cased generically. |
| [`artifacts/dashboard.py`](../artifacts/dashboard.py) | Framework names/resolution summaries generally | Knowledge Hub Rendering | Groups framework relationships, interprets resolution status and metadata, renders source evidence, and displays detected frameworks/conventions. |
| [`artifacts/knowledge_hub_data.py`](../artifacts/knowledge_hub_data.py) | Framework names/resolution summaries generally | Evidence Collection; Knowledge Hub Rendering | Copies framework resolution summaries and relationships into grouped hub data; counts scopes and orders unresolved relationships. |
| [`artifacts/knowledge_hub.py`](../artifacts/knowledge_hub.py) | Django, Flask, FastAPI, Magento; generic framework names | Knowledge Hub Rendering | Renders route entries, framework relationship groups and evidence; formats Django regex paths; gives Magento API declarations an explanatory notice. |
| [`artifacts/architecture_diagrams.py`](../artifacts/architecture_diagrams.py) | Magento; framework list generally | Reporting | Displays framework groups and uses a Magento-specific association fallback when no execution flow is available. |
| [`artifacts/architecture_reports.py`](../artifacts/architecture_reports.py) | Framework guidance strings | Reporting | Renders `ArchitectureModel.framework_architecture` text without re-detecting frameworks. |
| [`artifacts/visualizations.py`](../artifacts/visualizations.py) | Framework list generally | Reporting | Includes plain framework names in repository overview diagrams. |
| [`artifacts/business_reports.py`](../artifacts/business_reports.py) | Framework list generally | Reporting | Uses framework names as platform text in business reports. |
| [`artifacts/business_plan.py`](../artifacts/business_plan.py) | Framework list generally | Reporting | Uses framework names as platform text in business plan output. |
| [`skills/onboarding_skill.py`](../skills/onboarding_skill.py) | Django; framework lists/resolution metadata generally | Knowledge Hub Rendering; Reporting | Copies serialized framework relationships into repository knowledge, emits model-relationship descriptions, logs framework names, and composes outputs. |
| [`skills/artifact_registry.py`](../skills/artifact_registry.py) | Django | Reporting | Describes the static Django model-relationship artifact. This is artifact metadata, not detection. |
| [`README.md`](../README.md) | Django, Flask, FastAPI, Magento, pytest; resolver support | Documentation | Documents supported AST resolvers, limits, routes, model relationships, API inventory, and generated framework artifacts. |
| [`skills/SKILL.md`](../skills/SKILL.md) | Django, React, Next.js, Vue, Angular, Express, Spring Boot, Laravel, Magento, .NET, pytest | Documentation | Documents convention-based detection and supported AST resolver behavior. Its convention table omits some implemented detector names, including NestJS, Svelte, and Symfony; Flask/FastAPI are described in the separate resolver section. |
| [`skills/skill.yaml`](../skills/skill.yaml) | Framework detection generally | Documentation | Describes scanner capability metadata in the skill manifest. |
| [`pyproject.toml`](../pyproject.toml), [`requirements.txt`](../requirements.txt), [`requirements-dev.txt`](../requirements-dev.txt), [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), [`.gitignore`](../.gitignore) | pytest | Testing; Documentation/configuration | Configure, depend on, ignore, or run the test framework. No application-framework rules. |
| [`tests/fixtures/framework_repo/fastapi_app.py`](../tests/fixtures/framework_repo/fastapi_app.py), [`tests/fixtures/framework_repo/fastapi_router_consumer.py`](../tests/fixtures/framework_repo/fastapi_router_consumer.py) | FastAPI | Testing | Synthetic application/router declarations and edge cases used by resolver and call-graph tests. |
| [`tests/fixtures/framework_repo/flask_app.py`](../tests/fixtures/framework_repo/flask_app.py) | Flask | Testing | Synthetic Flask application and route declarations. |
| [`tests/fixtures/framework_repo/api_urls.py`](../tests/fixtures/framework_repo/api_urls.py), [`tests/fixtures/framework_repo/urls.py`](../tests/fixtures/framework_repo/urls.py) | Django | Testing | Synthetic URL configuration, views, and inclusion evidence for the Django resolver. |
| [`tests/fixtures/framework_repo/tests/fixture_examples.py`](../tests/fixtures/framework_repo/tests/fixture_examples.py) | pytest | Testing | Fixture, fixture dependency, and parameterization examples for pytest resolution. |
| [`tests/test_typescript_discovery.py`](../tests/test_typescript_discovery.py), [`tests/fixtures/javascript-express/`](../tests/fixtures/javascript-express/), [`tests/fixtures/typescript-express/`](../tests/fixtures/typescript-express/), [`tests/fixtures/typescript-nestjs/`](../tests/fixtures/typescript-nestjs/) | Express, NestJS | Testing | Exercises bounded JavaScript ESM and TypeScript Express/NestJS discovery, including cross-file Express router mounts. |
| [`tests/integration/test_call_graph_traversal.py`](../tests/integration/test_call_graph_traversal.py) | Django, Flask, FastAPI, pytest | Testing | Exercises framework source fixtures through call-graph traversal and integration behavior. |
| [`tests/integration/test_call_graph_integrity.py`](../tests/integration/test_call_graph_integrity.py) | pytest | Testing | Validates graph invariants under pytest. |
| [`tests/test_analyzers.py`](../tests/test_analyzers.py) | Django, Flask, FastAPI, React, Next.js, Express, Spring, Laravel, Symfony, NestJS, PHPUnit, pytest | Testing | Verifies dependency/name/layout detector enrichment, categories, and custom analyzer support. |
| [`tests/test_architectural_insights.py`](../tests/test_architectural_insights.py) | Django, Flask, FastAPI | Testing | Verifies framework route types and entry-point/insight behavior. |
| [`tests/test_architecture_analyzer.py`](../tests/test_architecture_analyzer.py) | FastAPI, React, Spring, Laravel, Magento, NestJS | Testing | Verifies framework-conditioned architecture components, relationships, and system outputs. |
| [`tests/test_architectural_capabilities.py`](../tests/test_architectural_capabilities.py) | FastAPI | Testing | Uses a FastAPI fixture as evidence for architectural capability analysis. |
| [`tests/test_dashboard.py`](../tests/test_dashboard.py) | FastAPI, Magento | Testing | Verifies dashboard framework output and Magento/API-specific behavior. |
| [`tests/test_domain_discovery.py`](../tests/test_domain_discovery.py) | Magento | Testing | Exercises Magento/business-domain specialization. |
| [`tests/test_framework_resolution.py`](../tests/test_framework_resolution.py) | Django, Flask, FastAPI, pytest | Testing | Broad resolver behavior: evidence, routes, aliases, ambiguity, partial resolution, and outputs. |
| [`tests/test_framework_extensibility.py`](../tests/test_framework_extensibility.py) | Generic synthetic resolver | Testing | Verifies the framework resolver registry can accept a synthetic resolver and propagate its relationship/evidence through architecture and artifact output. |
| [`tests/test_graph_quality.py`](../tests/test_graph_quality.py) | Django, FastAPI | Testing | Verifies graph/evidence quality with framework-derived relations. |
| [`tests/test_isolation.py`](../tests/test_isolation.py) | Django, Flask | Testing | Verifies framework facts do not leak across sequential scans. |
| [`tests/test_knowledge_hub.py`](../tests/test_knowledge_hub.py) | Django, Flask, FastAPI, pytest | Testing | Verifies serialization, framework relationship grouping, route display, and HTML hub behavior. |
| [`tests/test_labels.py`](../tests/test_labels.py) | Django, FastAPI, pytest | Testing | Verifies framework and relationship label normalization. |
| [`tests/test_onboarding_analyzer.py`](../tests/test_onboarding_analyzer.py) | FastAPI, pytest | Testing | Verifies framework/test technology output and onboarding analysis. |
| [`tests/test_onboarding_experience.py`](../tests/test_onboarding_experience.py) | Django, Flask, pytest | Testing | Verifies route-oriented experience and Django path presentation. |
| [`tests/test_onboarding_skill.py`](../tests/test_onboarding_skill.py) | React, Symfony, Magento, pytest | Testing | Exercises end-to-end rendering and framework/archetype branches across representative repositories. |
| [`tests/test_pytest_resolver.py`](../tests/test_pytest_resolver.py) | pytest | Testing | Detailed fixture, `usefixtures`, parameterization, and ambiguity resolver tests. |
| [`tests/test_repository_archetype.py`](../tests/test_repository_archetype.py) | FastAPI, Magento, pytest | Testing | Verifies framework mention filtering and Magento/archetype signals. |
| [`tests/test_repository_scan.py`](../tests/test_repository_scan.py) | FastAPI, React, Next.js, Laravel, pytest | Testing | Verifies manifest/language scanning, framework detection, and scan outputs. |
| [`tests/test_scan_cache.py`](../tests/test_scan_cache.py) | Django, Flask, React, pytest | Testing | Ensures cache/isolation behavior does not contaminate framework detection across scans. |
| [`tests/test_ast_calls.py`](../tests/test_ast_calls.py), [`tests/test_evidence_fusion.py`](../tests/test_evidence_fusion.py), [`tests/test_flow_synthesis.py`](../tests/test_flow_synthesis.py), [`tests/test_logging.py`](../tests/test_logging.py), [`tests/test_onboarding_pipeline.py`](../tests/test_onboarding_pipeline.py), [`tests/test_safe_io.py`](../tests/test_safe_io.py) | pytest | Testing | Run under pytest; pytest references here are test-runner usage, not application framework detection logic. |

## 4. Authoritative Sources

There is no single source with authority over every kind of framework fact. The sources below are authoritative only for their stated fact category.

| Source | Produces | Consumers | Authority Level |
|---|---|---|---|
| [`analyzers/analyzers.py`](../analyzers/analyzers.py) (`GenericAnalyzer`, `NodeJsAnalyzer`, `PythonAnalyzer`, `PhpAnalyzer`) | Framework names in `RepositoryModel.frameworks`; dependency categories; patterns such as Next.js app/pages router, Laravel and Symfony layouts | `RepositoryModel`; architecture analyzer/concepts; archetype; onboarding; business/narrative and artifact consumers | **Primary** for current dependency/file/layout detection. Some consumers reinterpret names; this source does not establish runtime activation. |
| [`analyzers/scan_tooling.py`](../analyzers/scan_tooling.py) | Language, test-framework, build-tool and test-command labels, including pytest/Jest/JUnit/PHPUnit etc. | `RepositoryModel`; onboarding summary/learning path and report output | **Primary** for `test_frameworks` and tooling. Downstream mostly displays/rephrases its labels. |
| [`analyzers/ast/frameworks.py`](../analyzers/ast/frameworks.py) (`FRAMEWORK_RESOLVERS`, `FrameworkResolverRegistry`) | AST-observed Django/Flask/FastAPI/pytest declarations, normalized `Relationship` records, detector signals and resolution summaries | `RepositoryModel.relationships`, `framework_resolution`; architecture, call graph, entry-point, onboarding and artifact consumers | **Primary** for supported Python framework syntax and resolver status. Downstream consumers often reinterpret `framework_metadata`. |
| [`analyzers/ast/model_references.py`](../analyzers/ast/model_references.py) | Django ORM field relationship records | Repository relationship inventory, architecture analyzer’s AST relationship path, model-relationship artifact | **Primary** for the narrow Django model-field relationship feature; no general framework declaration source. |
| [`analyzers/api_inventory.py`](../analyzers/api_inventory.py) | Magento `webapi.xml` route declarations and supported OpenAPI/Swagger endpoint declarations | `RepositoryModel.api_inventory`; Knowledge Hub API section and generated API artifacts | **Primary** for Magento API XML and OpenAPI declaration extraction. It is independent of `FrameworkResolverRegistry`; downstream presents declarations but does not confirm deployed routes. |
| [`analyzers/architecture_concepts.py`](../analyzers/architecture_concepts.py) | System-type choices, framework key, framework-specific folder concepts | `architecture_components.py`, `architecture_relationships.py`, `architecture_scoring.py`, `architecture_analyzer.py` | **Secondary**; interprets `RepositoryModel.frameworks` to infer architecture labels. It does not detect framework dependencies. |
| [`analyzers/architecture_relationships.py`](../analyzers/architecture_relationships.py) (`_RELATION_RULES`) | Framework/layout component relationship conventions plus merged AST/lexical/config/documentation relationships | `ArchitectureModel.relationships`, diagrams, reports, domain/business consumers | **Secondary** for inferred conventions; **Derived** for merged relationships. Consumers generally render or rank the resulting relationships, but this module also reinterprets AST relations. |
| [`analyzers/scan_onboarding.py`](../analyzers/scan_onboarding.py) | Conventional filename entrypoints such as `manage.py`, `artisan`, `main.py`, and `index.ts` | Repository model; architecture entry-point discovery, onboarding, insights | **Primary** for filename candidates only; later consumers combine with framework/AST evidence. |
| [`analyzers/architecture_structure.py`](../analyzers/architecture_structure.py) | Architecture entrypoint candidates including Magento-specific paths | Architecture analyzer and downstream experience/reporting | **Secondary**; extends filename candidates based on detected framework and source availability. |
| [`analyzers/architectural_insights.py`](../analyzers/architectural_insights.py) | Route entrypoint dicts with type, framework, route, methods, evidence; Python decorator/main-guard entrypoints | Onboarding, technical plan, dashboard/Knowledge Hub, flows | **Derived**; transforms AST relationships and creates independent AST/file-based entrypoint facts. Consumers often use its type strings. |
| [`analyzers/architecture_analyzer.py`](../analyzers/architecture_analyzer.py) (`_FRAMEWORK_GUIDANCE`) | Human-readable architecture guidance and copied framework-name list | Architecture reports, business/narrative text, diagrams | **Derived** guidance, not detection authority. |
| [`analyzers/route_display.py`](../analyzers/route_display.py) | Human-readable Django regex route presentation | Onboarding experience and Knowledge Hub HTML | **Presentation Only**; reformats a route fact, does not detect or resolve it. |
| [`artifacts/labels.py`](../artifacts/labels.py) | Display-label overrides for FastAPI and pytest | Dashboard and Knowledge Hub | **Presentation Only**; generic title casing handles other framework names. |
| [`artifacts/knowledge_hub_data.py`](../artifacts/knowledge_hub_data.py) | Framework-group payload, status counts, scope counts, serialized relationship items | Knowledge Hub HTML, dashboard/output consumers | **Derived**; copies and groups source model facts, but unresolved/status filtering is duplicated in rendering paths. |
| [`artifacts/dashboard.py`](../artifacts/dashboard.py), [`artifacts/knowledge_hub.py`](../artifacts/knowledge_hub.py) | HTML cards, route summaries, labels, display status and explanatory text | End users | **Presentation Only**; they consume source model/payload but also contain hard-coded route types and special display policy. |
| [`README.md`](../README.md), [`skills/SKILL.md`](../skills/SKILL.md) | Human-facing description of supported detection/resolver behavior | Users and maintainers | **Derived documentation**; should reflect implementation, but is not executable authority and is not fully exhaustive. |

### Entrypoint authority is split

- **Filename candidates:** [`scan_onboarding.py`](../analyzers/scan_onboarding.py).
- **Framework-specific architecture additions:** [`architecture_structure.py`](../analyzers/architecture_structure.py), especially Magento.
- **Python decorator/main-guard candidates:** [`architectural_insights.py`](../analyzers/architectural_insights.py).
- **AST route handlers:** `HANDLES_ROUTE` relationships from [`ast/frameworks.py`](../analyzers/ast/frameworks.py), converted into entrypoint dictionaries in `architectural_insights.py`.
- **Final entrypoint presentation and selection:** `technical_onboarding.py`, `onboarding_experience.py`, dashboard/Knowledge Hub. They consume or select from prior results but apply their own route-type checks.

## 5. Framework Knowledge Flow

### Shared flow

```text
Files / manifests / dependency declarations
  ├─ scan tooling + language analyzers
  │    → RepositoryModel.frameworks / test_frameworks / dependencies / patterns
  ├─ Python parser + framework resolver registry
  │    → Symbols / Relationships / framework_resolution
  ├─ API specification and Magento XML collectors
  │    → api_inventory
  └─ conventional filename and AST entrypoint rules
       → RepositoryModel.entry_points / ArchitectureModel.entry_points /
          ArchitecturalInsights.entry_points

RepositoryModel
  → ArchitectureModel (framework names, framework guidance, inferred components/relations)
  → domain/business/narrative/onboarding consumers
  → Knowledge Hub/dashboard/report payloads
  → JSON / Markdown / Mermaid / HTML
```

The names and facts do not travel in one uniform declaration. `frameworks` is a list of strings; `framework_resolution` and `framework_metadata` are dictionaries; route entry points are `dict[str, Any]`; architecture relations have string evidence; and API declarations are separate dictionaries.

### Per-framework lifecycle

| Framework | Current lifecycle and transformations | Facts preserved, transformed, duplicated, or recreated? |
|---|---|---|
| **Django** | Manifest/dependency or `manage.py` detection → `RepositoryModel.frameworks` and pattern list → Python AST resolver emits URLconf/route relationships with structured `Evidence` and metadata → Django model-reference resolver emits separate ORM field relations → architecture uses Django for backend classification/guidance and includes AST relations → insights maps Django handler to `Django View` → onboarding/Knowledge Hub identify that type and separately simplify regex paths. `manage.py` can also become a filename-based CLI entrypoint. | AST route path/method/syntax and evidence are **preserved** in relationships, then **transformed** into generic entrypoint dicts and architecture evidence strings. Route type and “is route” facts are **duplicated** in multiple consumers. Django model references are a separate fact family. |
| **Flask** | Dependency/manifest detection → framework string in repository model → Python resolver emits route and blueprint relationships → architecture consumes normalized relationships without a dedicated Flask architecture rule set → insights maps route to `Flask Route` → onboarding and Knowledge Hub select and render route entries. | Relationship facts/provenance are **preserved then transformed**. The route category is **recreated** in each downstream string set/map. No general Flask-specific architecture convention layer is present. |
| **FastAPI** | Dependency/manifest detection → framework string → Python resolver emits route, router inclusion, and provider relationships with route/method/status/evidence → architecture/scoring selectively treats `DEPENDS_ON_PROVIDER` as FastAPI-specific and converts selected relations → insights creates `FastAPI Route` entries → technical onboarding, dashboard and Knowledge Hub render relationships/routes. | AST facts are **preserved** in repository relationships; architecture and entrypoint stages **transform** them; provider special cases and route-type checks are **duplicated**. |
| **React** | `react` dependency → `RepositoryModel.frameworks` → `framework_key` treats React as a UI architecture key → folder concepts and `_RELATION_RULES["react"]` infer components/relationships → framework guidance and generic model consumers → visualizations/reports/hub. | Name is mostly **preserved**. Directory labels and relationships are **derived** from layout. There is no React AST component/route resolver. |
| **Next.js** | `next` dependency → framework string; analyzer detects app/pages router patterns from directories → system classification and framework key treat Next.js as web/React-like → guidance text; architecture rules principally use the React key → generic display. | Framework name is **preserved**, while architecture key is **transformed** to React-like handling. Router pattern signals are separately **derived**; no Next.js AST route extraction. |
| **Vue** | `vue` dependency and `.vue` extension evidence → framework/language entries → system type recognizes Vue as web application → generic framework display. | Name is **preserved**; `.vue` extension is a language label rather than a separate resolved framework declaration. No Vue AST architecture rules found. |
| **Angular** | `@angular/core` dependency → framework string → generic model/technology outputs. | Name is **preserved**; no Angular-specific architecture, route, entrypoint, or AST facts are created. |
| **Express** | `express` dependency → framework string → system-type backend classification and guidance; `.js` ESM or `.ts`/`.tsx` declarations → bounded static route/bootstrap relationships → RouteFact and framework relationship consumers. Local ESM router imports and literal mount prefixes are resolved across files. | Name is **preserved**; source relationships and provenance are **derived** for supported syntax. CommonJS, dynamic mounts, and general JavaScript analysis are not supported. |
| **NestJS** | `nestjs`/`@nestjs/*` dependency → framework string → backend system classification and architecture guidance; `.ts`/`.tsx` decorators → bounded controller/module/provider/route relationships. | Name is **preserved**; supported declarations and evidence are **derived** by the TypeScript parser. |
| **Svelte** | `svelte` dependency and `.svelte` extension evidence → framework/language strings → generic consumers. | Names are **preserved**; no Svelte-specific architecture or AST resolution. |
| **Spring Boot** | Spring dependency or manifest text → `Spring Boot` framework string → `framework_key` does not choose Spring, but system classification/guidance use a Spring substring and architecture falls back to generic backend rules → generic outputs. | Name is **preserved**; system label/guidance are **derived**. No Spring AST resolver. |
| **.NET** | Presence of `.csproj` filename → framework string `.NET` → generic model/report outputs. | Name is **preserved**. No ASP.NET detector, .NET-specific architecture rules, or AST resolver found. |
| **Laravel** | `artisan` or `laravel/framework` dependency → framework string and Laravel patterns → Laravel architecture key, folder concepts and relation rules → architecture guidance → insights may label `artisan` as CLI and include Laravel framework context → generic reports. | Detection facts are **preserved**, patterns and relationships **derived**, and CLI/framework labels are **recreated** in consumers. No Laravel AST route resolver. |
| **Symfony** | `bin/console` or `symfony/*` dependency → framework string and optional directory-layout pattern → generic architecture/report consumers. | Name/pattern are **preserved**; no Symfony-specific architecture concepts or AST resolver found. |
| **Magento** | `magento/*` dependency → framework string → Magento business-application archetype and layout-based custom module/theme evidence → Magento-specific architecture concepts, description and entrypoints → `webapi.xml` collector creates separate service API route records → diagram fallback/Knowledge Hub explanatory notice. | Framework identity is **preserved**, while archetype/layout/API facts are **derived** by separate paths. API routes do not flow through the AST resolver. Magento-specific descriptions and association fallback are **recreated** across architecture and presentation. |
| **pytest** *(test framework)* | Python manifest/test layout recognition adds a test-framework label and marks dependency category → AST resolver detects pytest imports/dependency and emits fixture/use/parameterization relationships and summary → call resolver uses resolved fixture relationships to infer receiver types → labels, gap categorization, dashboard/hub test evidence. | Test-framework name is **preserved**. AST fixture facts and evidence are **preserved then transformed** for call inference and reports. The test label and resolver identity are separate inventories. |

### Flow conclusion

- **Preserved:** framework-name strings usually survive through `RepositoryModel.frameworks` and are copied into `ArchitectureModel.frameworks` and narrative/report models.
- **Transformed:** AST route relationships become entry-point dictionaries, architecture edges, recommendation text, and HTML summaries.
- **Duplicated:** route categories, framework-specific architecture vocabulary, system-type membership, and display conditions recur in consumers.
- **Recreated:** conventional entrypoint facts are independently discovered by filename scanning, architecture discovery, Python AST inspection, and Magento-specific path additions; they are later merged/deduplicated rather than originating in one entrypoint declaration.

## 6. Duplication Analysis

| Framework | Locations | Type of Duplication | Maintenance Risk |
|---|---|---|---|
| Django, Flask, FastAPI | [`architectural_insights.py`](../analyzers/architectural_insights.py) `_ROUTE_TYPES`; [`onboarding_experience.py`](../analyzers/onboarding_experience.py) `route_types`; [`knowledge_hub.py`](../artifacts/knowledge_hub.py) route-entry filter | Same route identity encoded as display type strings in three consumers; route checks also use substring conditions such as `"Route" in type` with an explicit Django exception. | **High** — a new resolver/framework route type can be resolved but omitted from onboarding or display. |
| Django | [`route_display.py`](../analyzers/route_display.py); [`onboarding_experience.py`](../analyzers/onboarding_experience.py); [`knowledge_hub.py`](../artifacts/knowledge_hub.py) | Django regex detection and human-readable pattern transformation are special-cased at display time and invoked in more than one rendering path. | **Medium** — changes to route metadata or display syntax need coordinated tests. |
| Django | [`ast/frameworks.py`](../analyzers/ast/frameworks.py); [`ast/model_references.py`](../analyzers/ast/model_references.py); [`skills/onboarding_skill.py`](../skills/onboarding_skill.py); [`skills/artifact_registry.py`](../skills/artifact_registry.py) | Django routes/URLconf and Django ORM fields use different resolver fact families and separate artifact descriptions/labels. | **Medium** — domain scope is split but intentional; the product-level Django schema is not unified. |
| FastAPI | [`architecture_relationships.py`](../analyzers/architecture_relationships.py); [`architecture_scoring.py`](../analyzers/architecture_scoring.py); [`ast/frameworks.py`](../analyzers/ast/frameworks.py) | AST resolver emits provider dependencies; architecture relation conversion and scoring each separately check `framework_metadata["framework"] == "fastapi"`. | **High** — relationship semantics can drift between architecture inclusion and scoring. |
| React / Next.js | [`analyzers.py`](../analyzers/analyzers.py); [`architecture_concepts.py`](../analyzers/architecture_concepts.py); [`architecture_analyzer.py`](../analyzers/architecture_analyzer.py); [`architecture_relationships.py`](../analyzers/architecture_relationships.py) | Dependency identities, system-type membership, React-key equivalence for Next, prose guidance, folder concepts, and relation conventions are separate mappings. | **Medium** — framework addition/renaming requires updates in separate inference layers. |
| Laravel | [`analyzers.py`](../analyzers/analyzers.py); [`architecture_concepts.py`](../analyzers/architecture_concepts.py); [`architecture_relationships.py`](../analyzers/architecture_relationships.py); [`architecture_analyzer.py`](../analyzers/architecture_analyzer.py); [`architectural_insights.py`](../analyzers/architectural_insights.py); [`scan_tooling.py`](../analyzers/scan_tooling.py) | Detection, directory patterns, architecture vocabulary/edges, guidance, CLI labeling, and build-tool wording repeat Laravel-specific knowledge. | **High** — one of the most distributed application-framework paths. |
| NestJS | [`analyzers.py`](../analyzers/analyzers.py); [`architecture_concepts.py`](../analyzers/architecture_concepts.py); [`architecture_relationships.py`](../analyzers/architecture_relationships.py); [`architecture_analyzer.py`](../analyzers/architecture_analyzer.py) | Dependency alias recognition, system classification, folder concepts, relation conventions, and guidance are separate. | **Medium** — architecture and detector mappings can diverge. |
| Spring Boot | [`analyzers.py`](../analyzers/analyzers.py); [`architecture_concepts.py`](../analyzers/architecture_concepts.py); [`architecture_analyzer.py`](../analyzers/architecture_analyzer.py) | Dependency/manifests detect Spring Boot; system classification and prose use broader Spring substring checks; framework key has no Spring-specific convention strategy. | **Medium** — recognized name and selected inference rules are not equivalent concepts. |
| Magento | [`analyzers.py`](../analyzers/analyzers.py); [`repository_archetype.py`](../analyzers/repository_archetype.py); [`architecture_concepts.py`](../analyzers/architecture_concepts.py); [`architecture_structure.py`](../analyzers/architecture_structure.py); [`api_inventory.py`](../analyzers/api_inventory.py); [`architecture_diagrams.py`](../artifacts/architecture_diagrams.py); [`knowledge_hub.py`](../artifacts/knowledge_hub.py) | Dependency detection, archetype/layout checks, architecture concepts/entrypoints, API XML extraction, no-flow fallback, and API explanatory text are separate Magento rules. | **High** — broad, cross-cutting special behavior, with distinct route inventories. |
| .NET | [`analyzers.py`](../analyzers/analyzers.py); [`skills/SKILL.md`](../skills/SKILL.md) | Code detects `.NET` from `.csproj`; docs also describe `.sln` as .NET/C#. Those are different detection surfaces. | **Low** — narrow but documentation/implementation coverage differs. |
| Symfony | [`analyzers.py`](../analyzers/analyzers.py); [`tests/test_onboarding_skill.py`](../tests/test_onboarding_skill.py) | Directory/dependency detection and end-to-end fixture naming; no further Symfony-specific consumer rules found. | **Low** — detection is fairly concentrated. |
| pytest | [`scan_tooling.py`](../analyzers/scan_tooling.py); [`analyzers.py`](../analyzers/analyzers.py); [`ast/frameworks.py`](../analyzers/ast/frameworks.py); [`resolution_gaps.py`](../analyzers/resolution_gaps.py); [`labels.py`](../artifacts/labels.py) | Test-framework recognition, dependency category, AST resolver, unresolved-call category, and label override are separate. | **Medium** — pytest has more semantic roles than other test tools. |
| All framework names | [`models/models.py`](../models/models.py); [`models/architecture_model.py`](../models/architecture_model.py); [`models/business_insights.py`](../models/business_insights.py); multiple artifact/narrative consumers | Framework identity is copied as plain `list[str]` values across three model layers and various payloads; meaning/authority of each list is not encoded. | **Medium** — low local complexity but broad schema drift risk. |
| All route-producing frameworks | [`models/symbols.py`](../models/symbols.py); [`models/architecture_model.py`](../models/architecture_model.py); [`models/onboarding_experience.py`](../models/onboarding_experience.py); Knowledge Hub payloads | Route fact is represented as generic relationship metadata, route-entry dictionaries, architecture relation strings, and serialized UI payloads. | **High** — metadata shape and evidence status can be lost or reinterpreted at conversions. |
| Framework display labels | [`artifacts/labels.py`](../artifacts/labels.py); dashboard and Knowledge Hub renderers | Only FastAPI and pytest have explicit label entries; other framework names fall through to generic title casing. | **Low** — intentionally generic presentation, but not a canonical list of supported frameworks. |
| Entrypoints generally | [`scan_onboarding.py`](../analyzers/scan_onboarding.py); [`architecture_structure.py`](../analyzers/architecture_structure.py); [`architectural_insights.py`](../analyzers/architectural_insights.py); [`technical_onboarding.py`](../analyzers/technical_onboarding.py); [`onboarding_experience.py`](../analyzers/onboarding_experience.py) | Filename conventions, framework-specific path candidates, Python AST decorators/main guards, AST route handlers, and final consumer prioritization run independently. | **High** — results can differ by entrypoint type and consumer filtering. |
| Documentation vs implementation | [`skills/SKILL.md`](../skills/SKILL.md), [`README.md`](../README.md), detector/resolver code | Supported-framework lists and resolver descriptions are maintained separately from executable mappings; docs do not fully enumerate current detector names. | **Medium** — users can infer different support levels than code actually implements. |

## 7. Consumer Analysis

“Could use canonical declaration?” assesses compatibility with the candidate shape in Section 9, without recommending a particular implementation. **With adapter** means the consumer uses only a subset but its current schema/API expects strings, dictionaries, or rendered text.

| Consumer | Required Inputs | Could Use Canonical Declaration? |
|---|---|---|
| [`analyzers/analyzers.py`](../analyzers/analyzers.py) | Manifest/dependency/path facts; recognized ecosystem and display name; dependency role and layout signals | **No, not as-is.** It is a producer; it would need to populate declarations from each existing detection path. |
| [`analyzers/scan_tooling.py`](../analyzers/scan_tooling.py) | Manifests, config files, test file patterns, recognized test tooling | **With adapter.** It needs test-framework/tool labels and command inference, not application routes. |
| [`analyzers/ast/frameworks.py`](../analyzers/ast/frameworks.py) | Parsed Python imports/declarations, dependency names, source spans, resolution context | **Partial.** Evidence and confidence align conceptually, but it produces individual relationships and dynamic status metadata rather than one declaration object per framework. |
| [`analyzers/ast/model_references.py`](../analyzers/ast/model_references.py) | Django model class/field syntax, target reference, source span | **Partial.** It could reference a Django declaration, but ORM relation facts are a separate capability/relationship kind. |
| [`analyzers/architecture_concepts.py`](../analyzers/architecture_concepts.py), [`architecture_components.py`](../analyzers/architecture_components.py) | Canonical framework identity/capabilities and repository paths/classes | **With adapter.** Can consume identity and architecture capability flags; current functions take framework strings. |
| [`analyzers/architecture_relationships.py`](../analyzers/architecture_relationships.py), [`architecture_scoring.py`](../analyzers/architecture_scoring.py) | Architecture components, framework convention rules, AST relationships and metadata | **Partial.** Identity/capability flags would help; relationship evidence and score contribution remain separate inputs. |
| [`analyzers/architecture_structure.py`](../analyzers/architecture_structure.py) | Framework-specific entrypoint conventions and known repository files | **With adapter.** Needs entrypoint declarations/heuristics, currently hard-coded for Magento. |
| [`analyzers/architecture_analyzer.py`](../analyzers/architecture_analyzer.py) | Framework identity, system type, guidance, architectural inference results | **With adapter.** It can render/use declaration labels and capabilities, but current output stores strings. |
| [`analyzers/repository_archetype.py`](../analyzers/repository_archetype.py) | Framework identities plus dependency/readme/layout evidence | **With adapter.** Could consume identity/evidence; archetype scoring remains its own inference. |
| [`analyzers/architectural_insights.py`](../analyzers/architectural_insights.py) | Framework route relationships, entrypoint facts, symbols, call graph, framework-to-route type mapping | **Partial.** Route and entrypoint fields fit; the consumer currently depends on relationship types and custom dict shape. |
| [`analyzers/technical_onboarding.py`](../analyzers/technical_onboarding.py), [`onboarding_experience.py`](../analyzers/onboarding_experience.py) | Route metadata, entrypoint type, source files, candidate flows | **With adapter.** Could use entrypoint/route declarations, but current input is mixed relationship and `dict[str, Any]` data. |
| [`analyzers/route_display.py`](../analyzers/route_display.py) | Framework-specific route syntax and route value | **With adapter.** It needs route syntax/display metadata only; it is presentation-oriented. |
| [`analyzers/resolution_gaps.py`](../analyzers/resolution_gaps.py) | Normalized framework/package identities for unresolved-call classification | **With adapter.** Needs names/aliases or package roots, not entrypoint declarations. |
| [`analyzers/repository_relevance.py`](../analyzers/repository_relevance.py), [`onboarding_analyzer.py`](../analyzers/onboarding_analyzer.py) | Framework names for dependency grouping and onboarding summary | **With adapter.** Requires display name and dependency/package association only. |
| [`analyzers/business_insights.py`](../analyzers/business_insights.py), [`narrative_generation.py`](../analyzers/narrative_generation.py) | Framework/platform names copied into business insight and narrative text | **With adapter.** Could consume a primary display name; does not need route declarations or raw AST evidence. |
| [`artifacts/knowledge_hub_data.py`](../artifacts/knowledge_hub_data.py) | Resolution summary, framework relationships, evidence scope/status, symbols | **Partial.** Could consume declaration and evidence references, but it builds its own relationship grouping/status payload. |
| [`artifacts/dashboard.py`](../artifacts/dashboard.py) | Framework group summaries, relationships, evidence, labels and resolution statuses | **With adapter.** The renderer needs display-ready labels, status, counts, and evidence links. |
| [`artifacts/knowledge_hub.py`](../artifacts/knowledge_hub.py) | Framework/route entries, API inventory, metadata/evidence, display labels | **With adapter.** The renderer requires a display-ready declaration/evidence view; should not own detection semantics. |
| [`artifacts/labels.py`](../artifacts/labels.py) | Framework identifier/name | **Yes, with a display-name field.** It only formats labels. |
| [`artifacts/architecture_diagrams.py`](../artifacts/architecture_diagrams.py), [`visualizations.py`](../artifacts/visualizations.py), [`architecture_reports.py`](../artifacts/architecture_reports.py) | Framework names/guidance and architecture model | **With adapter.** These need labels and selected capability/relationship summaries, not detector logic. |
| [`artifacts/business_reports.py`](../artifacts/business_reports.py), [`business_plan.py`](../artifacts/business_plan.py) | Platform display string from business insight/architecture model | **Yes, with adapter.** They only need display name/platform text. |
| [`skills/onboarding_skill.py`](../skills/onboarding_skill.py), [`skills/artifact_registry.py`](../skills/artifact_registry.py) | Serialized source model/resolution and artifact descriptions | **Partial.** Orchestration should pass declarations through; artifact descriptions remain output metadata. |
| [`README.md`](../README.md), [`skills/SKILL.md`](../skills/SKILL.md) | Current detector/resolver behavior and supported names | **No runtime use.** Documentation is manually synchronized, not a consumer of runtime declarations. |

Most consumers could use a canonical declaration **only after an adapter** because many currently require framework strings or emitted route dicts. Core type/identity/capability consumers are the easiest migration; source extraction and detailed HTML payload consumers are not plug-compatible.

## 8. Evidence Analysis

| Evidence Type | Location | Fields | Used By |
|---|---|---|---|
| `Evidence` | [`models/symbols.py`](../models/symbols.py) | `path`, `line`, `column`, `extract`, `detector` | AST parser/resolvers, `Relationship`, framework diagnostics/UI, evidence conversion. |
| `Relationship` framework evidence | [`models/symbols.py`](../models/symbols.py) | `source_id`, `target_id`, `relationship_type`, `confidence`, `direct_observation`, `evidence: list[Evidence]`, `framework_metadata: dict[str, object]` | Framework resolvers, architecture, call resolver, graph/insight analysis, dashboard and Knowledge Hub. Metadata includes framework/resolver IDs, declaration kind, route/methods, and resolution statuses. |
| `CallEdge` | [`models/symbols.py`](../models/symbols.py) | caller/callee IDs/name, source path/line, confidence, resolution type | Call graph and flow/hotspot analysis. It is derived from AST and some framework fixture relationships; it is not itself a framework declaration. |
| `ArchitectureRelationship.evidence` | [`models/architecture_model.py`](../models/architecture_model.py) | `list[str]`; relation also has source/target/type/description/confidence | Architecture map/reports/diagrams. AST provenance is rendered into strings such as `path:line`; structured detector identity and status do not have a dedicated field here. |
| `ArchitectureComponent.evidence` / `locations` | [`models/architecture_model.py`](../models/architecture_model.py) | `list[str]` | Architecture scoring, diagrams, reports, onboarding. Mixes source paths and evidence descriptions. |
| `CapabilityEvidence` | [`models/architectural_capability.py`](../models/architectural_capability.py) | `type`, `source`, `contribution`, `confidence`, `reason` | Architectural capabilities and evidence fusion/findings. |
| `WorkflowEvidence` | [`models/domain_workflow.py`](../models/domain_workflow.py) | `type`, `source`, `contribution`, `confidence` | Domain workflow synthesis and evidence fusion. |
| `EvidenceSource` | [`models/architectural_finding.py`](../models/architectural_finding.py) | `type`, `name`, `contribution`, `confidence`, `concept`, `origins` | [`evidence_fusion.py`](../analyzers/evidence_fusion.py), capability reasoning, workflow findings, Knowledge Hub. |
| `ReasoningStep`, `ReasoningChain`, `EvidenceLink` | [`models/architectural_finding.py`](../models/architectural_finding.py) | Action/linked evidence; target/supporting evidence/steps/confidence; source/target/relation | Finding traceability and Knowledge Hub outputs. They link normalized evidence records but do not retain source spans themselves. |
| `BusinessDomain.evidence` / integration evidence | [`models/domain_discovery.py`](../models/domain_discovery.py) | String paths or explanatory strings (plus confidence at parent domain/capability level) | Domain reports, business insights, narratives. Framework identity may only be indirect evidence through architecture integrations. |
| `WorkflowStage` and `DomainWorkflow` evidence links | [`models/domain_workflow.py`](../models/domain_workflow.py) | Stage/capability/flow labels; source module/artifact/flow lists; `WorkflowEvidence` | Workflow catalog, business synthesis, findings, Knowledge Hub. |
| Knowledge Hub framework items | Built in [`artifacts/knowledge_hub_data.py`](../artifacts/knowledge_hub_data.py) | Serialized `Relationship` fields plus source/target names, summary/status/scope counts | Dashboard/Knowledge Hub renderers and emitted JSON. This is a derived payload, not a separate evidence class. |
| API inventory declaration | [`analyzers/api_inventory.py`](../analyzers/api_inventory.py), [`analyzers/openapi_inventory.py`](../analyzers/openapi_inventory.py) | Dict fields such as direction/method/path/source/specification/service/resources/parameters | API inventory artifact and Knowledge Hub. Different from `Evidence`/`Relationship`; warnings are strings. |

### Overlapping concepts

- Several evidence records carry a **kind/type + source/name + confidence/contribution** tuple, but differ in identity and provenance semantics.
- AST `Evidence` has a source span and detector ID; `ArchitectureRelationship.evidence` usually has a formatted path/line string; `EvidenceSource.origins` are human-readable source labels.
- Framework `Relationship.framework_metadata` uses an open-ended dictionary for framework, resolver, declaration, and resolution details. Similar information is later copied into `ArchitecturalInsights` dicts and Knowledge Hub JSON.
- API declarations use yet another dictionary shape and do not share the AST resolver’s direct-observation/confidence schema.
- The same route may therefore exist as a structured AST relation, a derived architecture relation, an entrypoint dict, an API item, and one or more presentation strings. These are related but not identical concepts.

## 9. Canonical Declaration Readiness

The following is a **candidate contract for discussion only**; no model or implementation is added by this audit.

### Candidate fields

**Mandatory**

- `framework_id`: stable normalized identifier, such as `fastapi`, `laravel`, or `spring-boot`.
- `display_name`: user-facing name independent of identifier formatting.
- `ecosystem`: language/package ecosystem (for example Python, Node.js, PHP, Java, or .NET).
- `detection_status`: detected/unsupported/unknown distinction; dependency presence alone must not imply runtime activation.
- `evidence_refs`: references to source evidence that support the detection.
- `confidence`: bounded confidence for the detection or declaration, with semantics explicitly identified as heuristic rather than calibrated probability.

**Optional**

- `package_names` and `aliases`: dependency names/import roots mapped to canonical identity.
- `version_constraints` or observed versions when supported by manifest evidence.
- `capabilities`: explicit capability identifiers such as routes, router inclusion, providers, models, fixtures, or UI component conventions, each distinguishing supported static patterns from general framework features.
- `entry_points`: source-symbol/path references and kind; maintain separate confidence/status for conventional filename versus AST-observed facts.
- `routes`: path, syntax (`path`/regex/etc.), methods, handler reference, source span/evidence references, and resolution status.
- `resolver_id`/`detector_id`, `declaration_kind`, direct-versus-inferred state, unresolved/ambiguous/partial status, and explanatory diagnostics.
- `architecture_conventions`: optional framework-specific component/relationship hints, clearly labeled as inferred layout conventions rather than observations.

**Evidence references** should point to source evidence rather than embed a second copy of its text. A candidate evidence record would need repository-relative path, line/column or range, concise extract or stable source locator, detector identity, and evidence kind. Confidence should be attached to the claim it qualifies (framework detection, route target, architecture relation), not assumed to be one confidence for every fact in a framework.

### Readiness by consumer

| Consumer group | Could use candidate as-is? | Gap |
|---|---|---|
| Framework manifest detectors | **No** | Producers need to emit the candidate from dependency, manifest, and layout evidence; their input remains raw files/dependencies. |
| Python AST resolvers | **No** | They emit many per-declaration relationships and need parser-specific `Context`; the candidate would not replace symbol/relationship records. It could carry framework identity and capabilities. |
| Django model reference / Magento API collectors | **No** | These produce model/API declarations distinct from framework detection. They need evidence-linked relation/endpoint records that reference the declaration. |
| Architecture concepts and relation inference | **With adapter** | Need framework identity/capabilities and source relations; current APIs take plain strings and models. |
| Entrypoint and route consumers | **With adapter** | Candidate entrypoint/route shape is suitable, but current consumers expect route relationships or dictionaries with keys such as `type`, `framework`, `route`, and `http_methods`. |
| Onboarding/business/narrative | **With adapter** | Usually need display name/platform and selected capabilities; they should not require all raw evidence. |
| Dashboard/Knowledge Hub/report rendering | **With adapter** | Need presentation-ready names, evidence/status, and per-route data; current payload shapes differ. |
| Dependency aggregation/resolution gap classification | **With adapter** | Need canonical aliases/package roots and display names; no need for route or architecture fields. |
| Documentation | **No runtime compatibility** | Documentation could be generated or validated against a catalog in a future effort, but currently is hand-maintained. |

**Assessment:** A canonical framework declaration is justified as a future boundary, but it would **not replace** normalized symbols, relationships, API declarations, or architecture evidence. It should identify framework capability and anchor framework-related declarations to evidence, not become a generic container for every downstream inference.

## 10. Refactoring Impact Assessment

This is an estimated migration surface, not a work plan commitment.

### Likely change size

- **Core producers and models:** approximately **8–12 production files**: analyzer/detection and tooling paths, repository/AST orchestration and resolvers, plus relevant model contracts.
- **Architecture and entrypoint consumers:** approximately **7–10 production files**: concepts/components/relationships/scoring/structure, architectural insights, route display, onboarding/technical plans.
- **Business, narrative, and presentation consumers:** approximately **8–12 production files**: business/narrative models and analyzers, dashboard, Knowledge Hub data/renderer, labels, diagrams/reports, orchestration/artifact metadata.
- **Tests and docs:** approximately **12–20 test/doc/config files**, depending on whether the first milestone changes schemas or only adds adapters.
- **Overall:** expect roughly **25–35 production files**, **15–25 test files**, and **2–4 documentation/config files** for a complete migration of current paths. A staged compatibility layer could reduce simultaneous edits, but does not eliminate eventual payload/test updates.

### Regression risk and migration order

**Highest regression-risk areas**

1. Python resolver output contracts and summarized detection counts/statuses: route, fixture, URLconf, and evidence behavior is covered in depth by `test_framework_resolution.py` and `test_pytest_resolver.py`.
2. Route-entrypoint conversion and filtering: `architectural_insights.py` currently creates string types consumed in several downstream paths.
3. Knowledge Hub/dashboard serialization and rendering: the same status/evidence grouping exists in builders and renderers; generated output schemas are user-facing.
4. Architecture conventions/scoring: framework name-to-key rules affect component definitions, inferred relation types, and rank/significance.
5. Magento: API XML route inventory, custom module/theme inference, entrypoints, archetype decisions, and no-flow diagram fallback are separate behavior paths.

**Consumers to migrate first**

1. **Read-only generic consumers** using only framework names: visualization, generic architecture/business report platform text, and simple onboarding technology summaries.
2. **Architecture name/capability consumers** after identity conventions are mapped: architecture key, system type/guidance, and dependency grouping.
3. **Entrypoint/route consumers** after route and evidence mappings are stable: insight entrypoints, technical plan, onboarding experience, dashboard/Knowledge Hub.

These are recommended first because they can initially adapt from the existing string list or AST relationships without changing the evidence producers.

**Consumers to migrate last**

- **Framework resolver producers** and shared AST model/resolver contract. They define behavior and evidence quality; changing them before consumer expectations are mapped creates broad compatibility risk.
- **Knowledge Hub and dashboard serialized payloads/HTML**. Preserve existing artifact field names and output semantics until adapters and golden/schema checks demonstrate equivalence.
- **Magento API and architecture special cases**. Their route declarations are not generated by the framework resolver and must not be accidentally dropped into a Python-centric migration.
- **Documentation and legacy re-exports** last, after actual behavior and supported capability level are stable.

**Recommended implementation order after this mapping:** establish characterization tests and a framework/consumer matrix; add a compatibility adapter that reads existing strings/relationship metadata; migrate generic read-only consumers; migrate route/entrypoint consumers; migrate architecture convention/scoring rules; only then change producers and serialized output contracts. Keep framework detection, structural declarations, API inventory, and inferred architecture relationships distinguishable throughout.

## Final Recommendations

1. **What is the single most authoritative framework knowledge source today?**
   There is no universal one. For **detected application-framework identities**, `analyzers/analyzers.py` is the primary source that enriches `RepositoryModel.frameworks`. For **Python framework declarations and their evidence**, `analyzers/ast/frameworks.py` is authoritative. If forced to name one source for the broadest current framework inventory, it is `analyzers/analyzers.py`, but it is not authoritative for routes or architecture relationships.

2. **What framework has the most fragmented implementation?**
   **Django**, narrowly ahead of FastAPI and Laravel: it spans dependency/file detection, AST routes and URLconf, Django model references, architecture guidance/classification, route-entrypoint labels, CLI filename handling, regex-route display, and artifact descriptions. **Magento** is similarly cross-cutting but concentrated in specialized architecture/API behavior rather than generic route consumers.

3. **Which duplication would provide the highest architectural ROI if eliminated first?**
   The duplicated **route/entrypoint classification and conversion** from AST `HANDLES_ROUTE` relationships into framework-specific entry types, then repeated route-type checks in onboarding and Knowledge Hub. This has a direct, bounded migration path and reduces the chance that resolved routes disappear from one output.

4. **Is a canonical framework declaration justified?**
   **Yes**, to centralize identity, aliases, detection provenance, capabilities, and links to route/entrypoint declarations. It should not conflate framework detection with runtime activation or absorb every architecture inference.

5. **Is a canonical evidence/provenance layer justified?**
   **Yes.** Current source-span `Evidence`, generic relationship metadata, string architecture evidence, capability/workflow evidence, finding links, and API declaration dictionaries overlap but are not interchangeable. A shared provenance reference would reduce loss during conversion while retaining distinct claim types.

6. **What should be the first implementation milestone after this mapping exercise?**
   **Characterize current behavior and establish an adapter boundary for framework route/entrypoint facts**, without changing detector behavior or artifact schemas. Start with the Python resolver → `ArchitecturalInsights` → onboarding/Knowledge Hub path and verify parity for Django, Flask, and FastAPI; keep Magento API inventory out of that first milestone.
