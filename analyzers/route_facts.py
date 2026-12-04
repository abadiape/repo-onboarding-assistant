"""Adapt existing route relationships to canonical route facts."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from models.route_fact import RouteFact
from models.symbols import Relationship, Symbol

_ROUTE_TYPES = {
    "fastapi": "FastAPI Route",
    "flask": "Flask Route",
    "django": "Django View",
    "express": "Express Route",
    "nestjs": "NestJS Route",
}
_GENERIC_ROUTE_TYPE = "Framework Route"
_ENTRY_ROUTE_TYPES = frozenset((*_ROUTE_TYPES.values(), _GENERIC_ROUTE_TYPE))


def build_route_fact(relation: Relationship, handler: Symbol) -> RouteFact:
    """Adapt a HANDLES_ROUTE relationship and its resolved handler."""
    if relation.relationship_type != "HANDLES_ROUTE" or relation.source_id != handler.id:
        raise ValueError("A route fact requires a HANDLES_ROUTE relationship and its handler")
    metadata = relation.framework_metadata
    framework = str(metadata.get("framework", ""))
    route = metadata.get("route")
    methods = metadata.get("http_methods")
    return RouteFact(
        framework=framework,
        route_path=str(route) if route is not None else None,
        http_methods=tuple(str(method) for method in methods) if isinstance(methods, list) else (),
        handler_name=handler.qualified_name,
        source_file=handler.path,
        confidence=relation.confidence,
        direct_observation=relation.direct_observation,
        route_type=_ROUTE_TYPES.get(framework.lower(), _GENERIC_ROUTE_TYPE),
    )


def iter_route_facts(
    relationships: Iterable[Relationship], symbols: Mapping[str, Symbol],
) -> Iterator[tuple[RouteFact, Relationship, Symbol]]:
    """Keep the original evidence alongside facts for existing artifact fields."""
    for relation in relationships:
        if relation.relationship_type == "HANDLES_ROUTE":
            handler = symbols.get(relation.source_id)
            if handler is not None:
                yield build_route_fact(relation, handler), relation, handler


def extract_route_facts(
    relationships: Iterable[Relationship], symbols: Mapping[str, Symbol],
) -> list[RouteFact]:
    """Extract facts for route relationships with resolved handlers."""
    return [fact for fact, _, _ in iter_route_facts(relationships, symbols)]


def is_route_entry(item: Mapping[str, Any]) -> bool:
    """Recognize route facts serialized in the existing entry-point schema."""
    return item.get("type") in _ENTRY_ROUTE_TYPES


def is_django_route_entry(item: Mapping[str, Any]) -> bool:
    """Recognize a Django route in the existing entry-point schema."""
    return item.get("type") == _ROUTE_TYPES["django"]
