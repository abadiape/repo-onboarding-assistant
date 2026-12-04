"""Display labels shared by artifact renderers."""
from __future__ import annotations

_FRAMEWORK_LABELS = {
    "dotnet": ".NET",
    "fastapi": "FastAPI",
    "nestjs": "NestJS",
    "next": "Next.js",
    "pytest": "pytest",
    "spring-boot": "Spring Boot",
}

_RELATIONSHIP_LABELS = {
    "BINDS_IMPLEMENTATION": "Implementation binding",
    "CONFIGURES_URLCONF": "URL configuration",
    "DECLARES_ROUTE": "Route declaration",
    "DEPENDS_ON_PROVIDER": "Provider dependency",
    "HANDLES_ROUTE": "Route handler",
    "INCLUDES_ROUTER": "Router inclusion",
    "PARAMETRIZES_TEST": "Parameterized test",
    "REGISTERS": "Component registration",
    "REGISTERS_COMPONENT": "Component registration",
    "USES_FIXTURE": "Fixture use",
}

# Group headings use the plural form; REGISTERS has no plural heading of its own.
_PLURAL_RELATIONSHIP_LABELS = {
    "BINDS_IMPLEMENTATION": "Implementation bindings",
    "CONFIGURES_URLCONF": "URL configuration",
    "DECLARES_ROUTE": "Route declarations",
    "DEPENDS_ON_PROVIDER": "Provider dependencies",
    "HANDLES_ROUTE": "Route handlers",
    "INCLUDES_ROUTER": "Router inclusions",
    "PARAMETRIZES_TEST": "Parameterized tests",
    "REGISTERS_COMPONENT": "Component registrations",
    "USES_FIXTURE": "Fixture uses",
}


def framework_label(name: str) -> str:
    return _FRAMEWORK_LABELS.get(name.casefold(), name.replace("_", " ").title())


def relationship_label(relationship_type: str, *, plural: bool = False) -> str:
    labels = _PLURAL_RELATIONSHIP_LABELS if plural else _RELATIONSHIP_LABELS
    return labels.get(
        relationship_type,
        relationship_type.replace("_", " ").lower().capitalize(),
    )
