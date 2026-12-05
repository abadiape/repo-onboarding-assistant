# API inventory

The API Inventory reads local OpenAPI 3.x and Swagger 2.0 JSON/YAML documents
and supported Magento route declarations. It reports declared operations,
methods, paths, and available source locations.

Specification direction is unknown. External references are not fetched, and
outbound service calls are not yet inventoried. A listed endpoint is a
declaration, not proof that the endpoint is configured, deployed, reachable,
or used.

Framework routes and handlers are found only for supported source patterns.
Express discovery covers TypeScript and ESM JavaScript routes, literal router
prefixes, and supported local router imports; it does not resolve CommonJS
imports or dynamic router mounts. NestJS discovery covers TypeScript
controllers, endpoints, modules, and providers. Python framework discovery
uses supported Django, Flask, and FastAPI conventions.

The output is evidence for human investigation. Verify declarations against
runtime configuration and deployment sources before making operational
claims.
