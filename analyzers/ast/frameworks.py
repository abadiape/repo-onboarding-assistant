"""Bounded framework convention resolvers over the static Python inventory."""
from __future__ import annotations

import ast
import json
from collections import defaultdict
from pathlib import Path
from typing import Protocol

from analyzers.constants import MAX_WARNINGS
from analyzers.ast.relationship_resolver import Context, _expression, _static_reference
from models.symbols import Evidence, Relationship, Symbol


class FrameworkResolver(Protocol):
    framework: str
    resolver_id: str

    def detect(self, contexts: list[Context]) -> bool: ...

    def resolve(self, contexts: list[Context]) -> list[Relationship]: ...


def _import_map(context: Context) -> dict[str, set[str]]:
    names: dict[str, set[str]] = defaultdict(set)
    for item, _ in context.imports:
        if item.name == "*":
            continue
        if item.name is not None:
            names[item.alias or item.name].add(
                ".".join(part for part in (item.module, item.name) if part)
            )
        else:
            bound = item.alias or item.module.split(".", 1)[0]
            names[bound].add(item.module if item.alias else bound)
    return names


def _qualified(context: Context, node: ast.AST) -> str:
    value = _expression(node)
    if not value:
        return ""
    head, dot, tail = value.partition(".")
    imports = _import_map(context).get(head, set())
    if len(imports) > 1:
        return ""
    imported = next(iter(imports), None)
    return imported + (dot + tail if dot else "") if imported else value


def _has_import(contexts: list[Context], prefixes: tuple[str, ...]) -> bool:
    return any(
        any(
            ".".join(part for part in (item.module, item.name) if part) == prefix
            or item.module == prefix
            or item.module.startswith(prefix + ".")
            for item, _ in context.imports
        )
        for context in contexts for prefix in prefixes
    )


def _has_dependency(contexts: list[Context], names: tuple[str, ...]) -> bool:
    expected = {name.casefold().replace("_", "-") for name in names}
    return any(context.framework_dependencies & expected for context in contexts)


def _import_dependency_signals(
    contexts: list[Context], imports: tuple[str, ...], dependency: str,
) -> list[str]:
    return (
        (["imports"] if _has_import(contexts, imports) else [])
        + (["dependencies"] if _has_dependency(contexts, (dependency,)) else [])
    )


def _evidence(context: Context, node: ast.AST, resolver_id: str) -> Evidence:
    return context.evidence(node, resolver_id)


def _route_id(context: Context, node: ast.AST) -> str:
    return f"python:route:{context.path}:{getattr(node, 'lineno', 1)}:{getattr(node, 'col_offset', 0)}"


def _endpoint_name(context: Context, node: ast.AST, scope: str) -> str:
    if _static_reference(node):
        return context.resolve(node, scope)
    return f"unresolved:python:{ast.unparse(node)}"


def _resolution_status(context: Context, node: ast.AST, scope: str, target: str) -> str:
    if not target.startswith("unresolved:"):
        return "resolved"
    name = _expression(node)
    current: str | None = scope
    while current:
        bindings = context.bindings.get(current, {})
        prefix = name
        while prefix:
            if prefix in bindings:
                candidates = bindings[prefix]
                if len(candidates - {""}) > 1 or ("" in candidates and candidates - {""}):
                    return "ambiguous"
                return "unresolved"
            prefix = prefix.rpartition(".")[0]
        symbol = context.by_id.get(current)
        current = symbol.parent_symbol_id if symbol else None
    return "unresolved"


def _object_status(
    context: Context, receiver: ast.AST,
    objects: dict[tuple[str, str], list[tuple[str, str]]], expected: set[str],
) -> str:
    name = _expression(receiver)
    if not name:
        return "unresolved"
    if "." in name:
        _, status, _ = _module_object_resolution(context, receiver, objects, expected)
        return status
    count = sum(
        kind in expected
        for (path, object_name), declarations in objects.items()
        if path == context.path and object_name == name
        for _, kind in declarations
    )
    return "resolved" if count == 1 else "ambiguous" if count > 1 else "unresolved"


def _module_object_resolution(
    context: Context, receiver: ast.AST,
    objects: dict[tuple[str, str], list[tuple[str, str]]],
    expected: set[str],
) -> tuple[str, str, list[str]]:
    if not isinstance(receiver, ast.Attribute) or not isinstance(receiver.value, ast.Name):
        name = _expression(receiver) or ast.unparse(receiver)
        return f"unresolved:python:{name}", "unresolved", []

    scope = context.scope.get(receiver, context.module_id)
    base_name = receiver.value.id
    current: str | None = scope
    binding_candidates: list[str] = []
    while current:
        bindings = context.bindings.get(current, {})
        if base_name in bindings:
            binding_candidates = sorted(
                candidate for candidate in bindings[base_name] if candidate and not candidate.startswith("unresolved:")
            )
            if len(bindings[base_name]) != 1 or "" in bindings[base_name]:
                return f"unresolved:python:{_expression(receiver)}", "ambiguous", binding_candidates
            break
        symbol = context.by_id.get(current)
        current = symbol.parent_symbol_id if symbol else None

    base_target = context.resolve(receiver.value, scope)
    if base_target.startswith("unresolved:"):
        if len(binding_candidates) > 1:
            return f"unresolved:python:{_expression(receiver)}", "ambiguous", binding_candidates
        return f"unresolved:python:{_expression(receiver)}", "unresolved", []

    module = context.by_id.get(base_target)
    if module is None or module.kind != "module":
        return f"unresolved:python:{_expression(receiver)}", "unresolved", []

    candidates = sorted(
        object_id
        for (path, object_name), declarations in objects.items()
        if path == module.path and object_name == receiver.attr
        for object_id, kind in declarations
        if kind in expected
    )
    name = _expression(receiver)
    if len(candidates) == 1:
        return candidates[0], "resolved", candidates
    if len(candidates) > 1:
        return f"unresolved:python:{name}", "ambiguous", candidates
    return f"unresolved:python:{name}", "unresolved", []


def _named_receiver(receiver: ast.AST, accepted: set[str], suffixes: tuple[str, ...]) -> bool:
    name = _expression(receiver).rsplit(".", 1)[-1].lower()
    return name in accepted or any(name.endswith(suffix) for suffix in suffixes)


def _framework_receiver(
    context: Context, receiver: ast.AST, accepted: set[str], suffixes: tuple[str, ...],
) -> bool:
    if _named_receiver(receiver, accepted, suffixes):
        return True
    binding = _expression(receiver).rsplit(".", 1)[-1]
    for item, _ in context.imports:
        imported_name = item.alias or item.name or item.module.split(".", 1)[0]
        original_name = item.name or item.module.rsplit(".", 1)[-1]
        if imported_name == binding and (
            original_name.lower() in accepted
            or any(original_name.lower().endswith(suffix) for suffix in suffixes)
        ):
            return True
    return False


def _literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _literal_strings(node: ast.AST | None) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [item.value for item in node.elts if isinstance(item, ast.Constant) and isinstance(item.value, str)]
    return []


def _pytest_parameterization(
    decorator: ast.Call,
) -> tuple[list[str], int | None, dict[str, str], list[str]]:
    names_node = decorator.args[0]
    if isinstance(names_node, ast.Constant) and isinstance(names_node.value, str):
        parameter_names = [
            value.strip() for value in names_node.value.split(",") if value.strip()
        ]
        names_complete = True
    elif isinstance(names_node, (ast.List, ast.Tuple)):
        parameter_names = [
            item.value for item in names_node.elts
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        ]
        names_complete = all(
            isinstance(item, ast.Constant) and isinstance(item.value, str)
            for item in names_node.elts
        )
    else:
        parameter_names = []
        names_complete = False

    values_node = decorator.args[1]
    case_count = len(values_node.elts) if isinstance(values_node, (ast.List, ast.Tuple)) else None
    indirect_keyword = next(
        (keyword for keyword in decorator.keywords if keyword.arg == "indirect"),
        None,
    )
    indirect_node = indirect_keyword.value if indirect_keyword is not None else None
    warnings: list[str] = []
    if not names_complete:
        warnings.append(
            "Parameter names are dynamic or partially dynamic; only literal names are retained."
        )

    if indirect_keyword is None:
        supplies = {name: "direct" for name in parameter_names}
    elif isinstance(indirect_node, ast.Constant) and indirect_node.value is False:
        supplies = {name: "direct" for name in parameter_names}
    elif isinstance(indirect_node, ast.Constant) and indirect_node.value is True:
        supplies = {name: "indirect" for name in parameter_names}
    elif isinstance(indirect_node, (ast.List, ast.Tuple)):
        selected_names = {
            item.value for item in indirect_node.elts
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        }
        indirect_complete = all(
            isinstance(item, ast.Constant) and isinstance(item.value, str)
            for item in indirect_node.elts
        )
        supplies = {
            name: (
                "indirect" if name in selected_names
                else "direct" if indirect_complete
                else "uncertain"
            )
            for name in parameter_names
        }
        if not indirect_complete:
            warnings.append(
                "The indirect name list contains dynamic entries; other names are uncertain."
            )
    else:
        supplies = {name: "uncertain" for name in parameter_names}
        warnings.append(
            "The indirect option is dynamic or unsupported; parameter supply is uncertain."
        )

    return parameter_names, case_count, supplies, warnings


def _parameter_expressions(
    declaration: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[tuple[str, ast.AST]]:
    arguments = declaration.args
    result: list[tuple[str, ast.AST]] = []
    positional = [*arguments.posonlyargs, *arguments.args]
    default_start = len(positional) - len(arguments.defaults)
    for index, argument in enumerate(positional):
        if argument.annotation is not None:
            result.append((argument.arg, argument.annotation))
        if index >= default_start:
            result.append((argument.arg, arguments.defaults[index - default_start]))
    for argument, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        if argument.annotation is not None:
            result.append((argument.arg, argument.annotation))
        if default is not None:
            result.append((argument.arg, default))
    for optional_argument in (arguments.vararg, arguments.kwarg):
        if optional_argument and optional_argument.annotation is not None:
            result.append((optional_argument.arg, optional_argument.annotation))
    return result


def _object_declarations(
    contexts: list[Context], framework: str,
) -> dict[tuple[str, str], list[tuple[str, str]]]:
    constructors = {
        "fastapi": {
            "fastapi.FastAPI": "application", "fastapi.APIRouter": "router",
            "fastapi.routing.APIRouter": "router",
        },
        "flask": {"flask.Flask": "application", "flask.Blueprint": "blueprint"},
    }[framework]
    objects: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for context in contexts:
        for node in ast.walk(context.tree):
            targets: list[ast.expr]
            value: ast.expr | None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                targets, value = [node.target], node.value
            else:
                continue
            if value is None:
                continue
            if not isinstance(value, ast.Call):
                continue
            kind = constructors.get(_qualified(context, value.func))
            if not kind:
                continue
            for target in targets:
                if isinstance(target, ast.Name):
                    object_id = f"python:framework-object:{context.path}:{target.id}:{node.lineno}"
                    objects[(context.path, target.id)].append((object_id, kind))
    return objects


def _object_endpoint(
    context: Context, receiver: ast.AST,
    objects: dict[tuple[str, str], list[tuple[str, str]]],
    expected: set[str],
) -> str:
    name = _expression(receiver)
    if not name:
        return f"unresolved:python:{name or ast.unparse(receiver)}"
    if "." in name:
        endpoint, _, _ = _module_object_resolution(context, receiver, objects, expected)
        return endpoint
    found = [
        object_id for (path, object_name), declarations in objects.items()
        if path == context.path and object_name == name
        for object_id, kind in declarations if kind in expected
    ]
    return found[0] if len(found) == 1 else f"unresolved:python:{name}"


def _framework_relationship(
    source: str, target: str, kind: str, confidence: float, context: Context,
    node: ast.AST, framework: str, resolver_id: str, direct: bool,
    **metadata: object,
) -> Relationship:
    return Relationship(
        source, target, kind, confidence, direct,
        [_evidence(context, node, resolver_id)],
        {"framework": framework, "resolver_id": resolver_id, **metadata},
    )


class FastAPIResolver:
    framework = "fastapi"
    resolver_id = "python-fastapi-static-v1"

    def detect(self, contexts: list[Context]) -> bool:
        return _has_import(contexts, ("fastapi",)) or _has_dependency(contexts, ("fastapi",))

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return _import_dependency_signals(contexts, ("fastapi",), self.framework)

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        if not self.detect(contexts):
            return []
        objects = _object_declarations(contexts, self.framework)
        result: list[Relationship] = []
        route_methods = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH",
                         "delete": "DELETE", "options": "OPTIONS", "head": "HEAD"}
        for context in contexts:
            for node, handler in context.declarations.items():
                if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    call = decorator if isinstance(decorator, ast.Call) else None
                    func = call.func if call else decorator
                    if not isinstance(func, ast.Attribute):
                        continue
                    method = func.attr.lower()
                    if method not in {*route_methods, "api_route"}:
                        continue
                    if not (
                        _framework_receiver(context, func.value, {"app", "application", "router"}, ("_app", "_router"))
                        or _object_status(context, func.value, objects, {"application", "router"}) != "unresolved"
                    ):
                        continue
                    receiver = _object_endpoint(
                        context, func.value, objects, {"application", "router"}
                    )
                    path = _literal_string(call.args[0]) if call and call.args else None
                    methods = [route_methods[method]] if method in route_methods else []
                    if method == "api_route" and call:
                        methods_node = next(
                            (kw.value for kw in call.keywords if kw.arg == "methods"), None
                        )
                        methods = [value.upper() for value in _literal_strings(methods_node)]
                    route = _route_id(context, decorator)
                    route_evidence_node = decorator
                    receiver_status = _object_status(
                        context, func.value, objects, {"application", "router"}
                    )
                    metadata = {
                        "declaration_kind": "route",
                        "route": path,
                        "http_methods": methods,
                        "receiver": _expression(func.value),
                        "receiver_resolution_status": receiver_status,
                        "resolution_status": "resolved" if path is not None else "partial",
                    }
                    result.append(_framework_relationship(
                        receiver, route, "DECLARES_ROUTE", (
                            1.0 if receiver_status == "resolved" and path is not None
                            else 0.7 if receiver_status == "resolved" else 0.6
                        ), context, route_evidence_node,
                        self.framework, self.resolver_id, True, **metadata,
                    ))
                    result.append(_framework_relationship(
                        handler.id, route, "HANDLES_ROUTE", 1.0, context, route_evidence_node,
                        self.framework, self.resolver_id, True, **metadata,
                    ))
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                dependency_expressions = _parameter_expressions(node)
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call):
                        continue
                    dependencies = next(
                        (keyword.value for keyword in decorator.keywords if keyword.arg == "dependencies"),
                        None,
                    )
                    if dependencies is not None:
                        dependency_expressions.append(("", dependencies))
                seen_dependencies: set[ast.Call] = set()
                for parameter, expression in dependency_expressions:
                    for candidate in ast.walk(expression):
                        if (
                            not isinstance(candidate, ast.Call)
                            or not _qualified(context, candidate.func).startswith("fastapi.")
                            or not _qualified(context, candidate.func).endswith(".Depends")
                            or not candidate.args or candidate in seen_dependencies
                        ):
                            continue
                        seen_dependencies.add(candidate)
                        provider = _endpoint_name(
                            context, candidate.args[0], context.scope.get(candidate, handler.id)
                        )
                        provider_status = _resolution_status(
                            context, candidate.args[0], context.scope.get(candidate, handler.id), provider,
                        )
                        result.append(_framework_relationship(
                            handler.id, provider, "DEPENDS_ON_PROVIDER",
                            0.9 if provider_status == "resolved" else 0.6,
                            context, candidate, self.framework, self.resolver_id, True,
                            declaration_kind="dependency", provider=_expression(candidate.args[0]),
                            parameter=parameter or None, resolution_status=provider_status,
                        ))
            for node in ast.walk(context.tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr != "include_router" or not node.args:
                    continue
                if not (
                    _framework_receiver(context, node.func.value, {"app", "application", "router"}, ("_app", "_router"))
                    or _object_status(context, node.func.value, objects, {"application", "router"}) != "unresolved"
                ):
                    continue
                application = _object_endpoint(context, node.func.value, objects, {"application", "router"})
                router = _object_endpoint(context, node.args[0], objects, {"router"})
                application_status = _object_status(
                    context, node.func.value, objects, {"application", "router"}
                )
                router_status = _object_status(context, node.args[0], objects, {"router"})
                result.append(_framework_relationship(
                    application, router, "INCLUDES_ROUTER", (
                        1.0 if application_status == "resolved" and router_status == "resolved" else 0.6
                    ), context, node,
                    self.framework, self.resolver_id, True,
                    declaration_kind="router_inclusion", receiver=_expression(node.func.value),
                    included_router=_expression(node.args[0]),
                    receiver_resolution_status=application_status,
                    prefix=_literal_string(next(
                        (keyword.value for keyword in node.keywords if keyword.arg == "prefix"), None
                    )),
                    resolution_status=router_status,
                ))
        return result


class FlaskResolver:
    framework = "flask"
    resolver_id = "python-flask-static-v1"

    def detect(self, contexts: list[Context]) -> bool:
        return _has_import(contexts, ("flask",)) or _has_dependency(contexts, ("flask",))

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return _import_dependency_signals(contexts, ("flask",), self.framework)

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        if not self.detect(contexts):
            return []
        objects = _object_declarations(contexts, self.framework)
        result: list[Relationship] = []
        for context in contexts:
            for node, handler in context.declarations.items():
                if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    call = decorator if isinstance(decorator, ast.Call) else None
                    func = call.func if call else decorator
                    if not isinstance(func, ast.Attribute) or func.attr != "route":
                        continue
                    if not (
                        _framework_receiver(context, func.value, {"app", "application", "blueprint", "bp"}, ("_app", "_blueprint"))
                        or _object_status(context, func.value, objects, {"application", "blueprint"}) != "unresolved"
                    ):
                        continue
                    receiver = _object_endpoint(
                        context, func.value, objects, {"application", "blueprint"}
                    )
                    path = _literal_string(call.args[0]) if call and call.args else None
                    methods_node = next(
                        (kw.value for kw in call.keywords if kw.arg == "methods"), None
                    ) if call else None
                    methods = [value.upper() for value in _literal_strings(methods_node)]
                    route = _route_id(context, decorator)
                    receiver_status = _object_status(
                        context, func.value, objects, {"application", "blueprint"}
                    )
                    metadata = {
                        "declaration_kind": "route", "route": path,
                        "http_methods": methods, "receiver": _expression(func.value),
                        "receiver_resolution_status": receiver_status,
                        "resolution_status": "resolved" if path is not None else "partial",
                    }
                    result.append(_framework_relationship(
                        receiver, route, "DECLARES_ROUTE", (
                            1.0 if receiver_status == "resolved" and path is not None
                            else 0.7 if receiver_status == "resolved" else 0.6
                        ), context, decorator,
                        self.framework, self.resolver_id, True, **metadata,
                    ))
                    result.append(_framework_relationship(
                        handler.id, route, "HANDLES_ROUTE", 1.0, context, decorator,
                        self.framework, self.resolver_id, True, **metadata,
                    ))
            for node in ast.walk(context.tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr != "register_blueprint" or not node.args:
                    continue
                if not (
                    _framework_receiver(context, node.func.value, {"app", "application"}, ("_app",))
                    or _object_status(context, node.func.value, objects, {"application"}) != "unresolved"
                ):
                    continue
                application = _object_endpoint(context, node.func.value, objects, {"application"})
                blueprint = _object_endpoint(context, node.args[0], objects, {"blueprint"})
                application_status = _object_status(context, node.func.value, objects, {"application"})
                blueprint_status = _object_status(context, node.args[0], objects, {"blueprint"})
                _, _, blueprint_candidates = _module_object_resolution(
                    context, node.args[0], objects, {"blueprint"}
                )
                registration_metadata: dict[str, object] = {
                    "declaration_kind": "blueprint_registration",
                    "receiver": _expression(node.func.value),
                    "registration_method": "register_blueprint",
                    "resolution_status": blueprint_status,
                    "receiver_resolution_status": application_status,
                    "url_prefix": _literal_string(next(
                        (keyword.value for keyword in node.keywords if keyword.arg == "url_prefix"), None
                    )),
                    "observed_target": _expression(node.args[0]),
                    "resolution_strategy": "local-module-alias-and-framework-object",
                }
                if blueprint_status == "ambiguous":
                    registration_metadata["candidate_target_ids"] = blueprint_candidates
                result.append(_framework_relationship(
                    application, blueprint, "REGISTERS_COMPONENT", (
                        1.0 if application_status == "resolved" and blueprint_status == "resolved" else 0.6
                    ), context, node,
                    self.framework, self.resolver_id, True, **registration_metadata,
                ))
        return result


class DjangoResolver:
    framework = "django"
    resolver_id = "python-django-static-v1"

    def detect(self, contexts: list[Context]) -> bool:
        return (
            _has_import(contexts, ("django.urls", "django.conf"))
            or _has_dependency(contexts, ("django",))
        )

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return _import_dependency_signals(contexts, ("django.urls", "django.conf"), self.framework)

    def _view_target(self, context: Context, node: ast.AST, scope: str) -> str:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "as_view":
            return context.resolve(node.func.value, scope) if _static_reference(node.func.value) else f"unresolved:python:{ast.unparse(node.func.value)}"
        if isinstance(node, ast.Call) and _qualified(context, node.func).endswith(".include"):
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                matches = [symbol.id for symbol in context.by_id.values()
                           if symbol.kind == "module" and symbol.qualified_name == node.args[0].value]
                return matches[0] if len(matches) == 1 else f"unresolved:python:{node.args[0].value}"
            if node.args and _static_reference(node.args[0]):
                target = context.resolve(node.args[0], scope)
                symbol = context.by_id.get(target)
                return target if symbol and symbol.kind == "module" else f"unresolved:python:{_expression(node.args[0])}"
        if _static_reference(node):
            return context.resolve(node, scope)
        return f"unresolved:python:{ast.unparse(node)}"

    def _view_status(self, context: Context, node: ast.AST, scope: str, target: str) -> str:
        if isinstance(node, ast.Call) and _qualified(context, node.func).endswith(".include") and node.args:
            literal = _literal_string(node.args[0])
            if literal is not None:
                matches = [
                    symbol.id for symbol in context.by_id.values()
                    if symbol.kind == "module" and symbol.qualified_name == literal
                ]
                return "resolved" if len(matches) == 1 else "ambiguous" if len(matches) > 1 else "unresolved"
        return _resolution_status(context, node, scope, target)

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        if not self.detect(contexts):
            return []
        result: list[Relationship] = []
        for context in contexts:
            for node in ast.walk(context.tree):
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(isinstance(target, ast.Name) and target.id == "ROOT_URLCONF" for target in targets):
                    value = _literal_string(node.value)
                    if value is not None:
                        matches = [
                            symbol.id for symbol in context.by_id.values()
                            if symbol.kind == "module" and symbol.qualified_name == value
                        ]
                        target = matches[0] if len(matches) == 1 else f"unresolved:python:{value}"
                        result.append(_framework_relationship(
                            context.module_id, target, "CONFIGURES_URLCONF",
                            1.0 if len(matches) == 1 else 0.7, context, node,
                            self.framework, self.resolver_id, True,
                            declaration_kind="literal_setting", setting="ROOT_URLCONF",
                            configured_value=value,
                            resolution_status="resolved" if len(matches) == 1 else "unresolved",
                            activation="unknown",
                        ))
                if not any(isinstance(target, ast.Name) and target.id == "urlpatterns" for target in targets):
                    continue
                if not isinstance(node.value, (ast.List, ast.Tuple)):
                    continue
                for route_call in node.value.elts:
                    if not isinstance(route_call, ast.Call):
                        continue
                    function = _qualified(context, route_call.func)
                    if function not in {"django.urls.path", "django.urls.re_path"}:
                        continue
                    if len(route_call.args) < 2:
                        continue
                    route = _route_id(context, route_call)
                    pattern = _literal_string(route_call.args[0])
                    target_node = route_call.args[1]
                    scope = context.scope.get(route_call, context.module_id)
                    wrapper = None
                    if (
                        isinstance(target_node, ast.Call)
                        and len(target_node.args) == 1
                        and not isinstance(target_node.args[0], ast.Starred)
                        and not target_node.keywords
                        and context.resolve(target_node.func, scope)
                        == "unresolved:python:django.views.decorators.csrf.csrf_exempt"
                    ):
                        wrapper = "django.views.decorators.csrf.csrf_exempt"
                        target_node = target_node.args[0]
                    target = self._view_target(context, target_node, scope)
                    name_node = next((kw.value for kw in route_call.keywords if kw.arg == "name"), None)
                    route_name = _literal_string(name_node)
                    include_call = isinstance(target_node, ast.Call) and _qualified(context, target_node.func).endswith(".include")
                    relation_source, relation_target, relation_type = (
                        (route, target, "INCLUDES_ROUTER")
                        if include_call else (target, route, "HANDLES_ROUTE")
                    )
                    target_status = self._view_status(
                        context, target_node, scope, target,
                    )
                    metadata = {
                        "declaration_kind": "url_pattern", "route": pattern,
                        "route_syntax": "regex" if function == "django.urls.re_path" else "path",
                        "route_name": route_name, "urlconf": context.path,
                        "resolution_status": target_status,
                    }
                    if wrapper:
                        metadata["view_wrapper"] = wrapper
                    result.append(_framework_relationship(
                        context.module_id, route, "DECLARES_ROUTE", 1.0, context, route_call,
                        self.framework, self.resolver_id, True,
                        **{**metadata, "resolution_status": "resolved"},
                    ))
                    result.append(_framework_relationship(
                        relation_source, relation_target, relation_type,
                        1.0 if target_status == "resolved" else 0.6,
                        context, route_call, self.framework, self.resolver_id, True, **metadata,
                    ))
        return result

    def diagnostics(self, contexts: list[Context]) -> list[dict[str, object]]:
        if not self.detect(contexts):
            return []
        warnings: list[dict[str, object]] = []
        for context in contexts:
            has_django_import = _has_import([context], ("django.urls", "django.conf"))
            for node in ast.walk(context.tree):
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                is_urlpatterns = any(
                    isinstance(target, ast.Name) and target.id == "urlpatterns" for target in targets
                )
                is_root_setting = any(
                    isinstance(target, ast.Name) and target.id == "ROOT_URLCONF" for target in targets
                )
                if not is_urlpatterns and not is_root_setting:
                    continue
                if isinstance(node.value, (ast.List, ast.Tuple)):
                    continue
                if is_root_setting and _literal_string(node.value) is not None:
                    continue
                if is_urlpatterns and not has_django_import:
                    continue
                evidence = context.evidence(node, self.resolver_id)
                warnings.append({
                    "framework": self.framework, "resolver_id": self.resolver_id,
                    "path": evidence.path, "line": evidence.line,
                    "message": (
                        "Skipped dynamic urlpatterns; only literal lists and tuples are expanded."
                        if is_urlpatterns else "Skipped dynamic ROOT_URLCONF; only literal strings are linked."
                    ),
                })
        return warnings[:MAX_WARNINGS]


class PytestResolver:
    framework = "pytest"
    resolver_id = "python-pytest-fixture-v1"

    def detect(self, contexts: list[Context]) -> bool:
        return _has_import(contexts, ("pytest",)) or _has_dependency(contexts, ("pytest",))

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return _import_dependency_signals(contexts, ("pytest",), self.framework)

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        if not self.detect(contexts):
            return []
        fixtures: dict[str, list[Symbol]] = defaultdict(list)
        fixture_nodes: dict[str, tuple[Context, ast.FunctionDef | ast.AsyncFunctionDef]] = {}
        explicitly_named_fixtures: set[str] = set()
        for context in contexts:
            for node, symbol in context.declarations.items():
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    func = decorator.func if isinstance(decorator, ast.Call) else decorator
                    if _qualified(context, func) != "pytest.fixture":
                        continue
                    call = decorator if isinstance(decorator, ast.Call) else None
                    name_node = next((kw.value for kw in call.keywords if kw.arg == "name"), None) if call else None
                    fixture_name = _literal_string(name_node) or node.name
                    fixtures[fixture_name].append(symbol)
                    fixture_nodes[symbol.id] = (context, node)
                    if _literal_string(name_node) is not None:
                        explicitly_named_fixtures.add(symbol.id)
        for context in contexts:
            for item, relation in context.imports:
                target = relation.target_id
                alias = item.alias or item.name
                if (
                    alias and target in fixture_nodes and target not in explicitly_named_fixtures
                ):
                    fixtures[alias].append(context.by_id[target])
        fixture_dependencies: list[Relationship] = []
        for symbol_id, (context, fixture_node) in fixture_nodes.items():
            fixture = context.by_id[symbol_id]
            for argument in (*fixture_node.args.posonlyargs, *fixture_node.args.args, *fixture_node.args.kwonlyargs):
                matches = fixtures.get(argument.arg, [])
                target = matches[0].id if len(matches) == 1 else f"unresolved:python:{argument.arg}"
                status = "resolved" if len(matches) == 1 else "ambiguous" if len(matches) > 1 else "unresolved"
                fixture_dependencies.append(_framework_relationship(
                    fixture.id, target, "DEPENDS_ON_PROVIDER", 1.0 if len(matches) == 1 else 0.6,
                    context, argument, self.framework, self.resolver_id, True,
                    declaration_kind="fixture_dependency", fixture=argument.arg,
                    resolution_status=status,
                ))
        result = list(fixture_dependencies)
        fixture_uses: dict[tuple[str, str], Relationship] = {}

        def add_fixture_use(
            context: Context, consumer: Symbol, evidence_node: ast.AST,
            fixture_name: str, declaration_source: str,
        ) -> None:
            matches = fixtures.get(fixture_name, [])
            target = matches[0].id if len(matches) == 1 else f"unresolved:python:{fixture_name}"
            status = "resolved" if len(matches) == 1 else "ambiguous" if len(matches) > 1 else "unresolved"
            relationship = _framework_relationship(
                consumer.id, target, "USES_FIXTURE",
                1.0 if len(matches) == 1 else 0.6,
                context, evidence_node, self.framework, self.resolver_id, True,
                declaration_kind="fixture_use", fixture=fixture_name,
                declaration_sources=[declaration_source],
                resolution_status=status,
            )
            key = (consumer.id, target)
            existing = fixture_uses.get(key)
            if existing is None:
                fixture_uses[key] = relationship
                return

            existing.evidence.extend(
                evidence for evidence in relationship.evidence if evidence not in existing.evidence
            )
            declaration_sources = existing.framework_metadata.get("declaration_sources", [])
            assert isinstance(declaration_sources, list)
            sources = set(declaration_sources)
            new_sources = relationship.framework_metadata["declaration_sources"]
            assert isinstance(new_sources, list)
            sources.update(new_sources)
            existing.framework_metadata["declaration_sources"] = sorted(sources)
            fixture_names = existing.framework_metadata.get("fixture_names", [])
            assert isinstance(fixture_names, list)
            names = set(fixture_names)
            names.update((str(existing.framework_metadata["fixture"]), fixture_name))
            existing.framework_metadata["fixture_names"] = sorted(names)
            existing.framework_metadata["fixture"] = min(names)

        for context in contexts:
            for node, symbol in context.declarations.items():
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                path = Path(context.path)
                is_test_file = (
                    any(part in {"test", "tests"} for part in path.parts[:-1])
                    or path.name.startswith("test_")
                    or path.name.endswith("_test.py")
                )
                is_test = is_test_file and node.name.startswith("test")
                if not is_test:
                    continue
                parameterizations: list[
                    tuple[ast.Call, list[str], int | None, dict[str, str], list[str]]
                ] = []
                for decorator in node.decorator_list:
                    if (
                        not isinstance(decorator, ast.Call)
                        or _qualified(context, decorator.func) != "pytest.mark.parametrize"
                        or len(decorator.args) < 2
                    ):
                        continue
                    names, case_count, supplies, warnings = _pytest_parameterization(decorator)
                    parameterizations.append((decorator, names, case_count, supplies, warnings))

                supply_states: dict[str, set[str]] = defaultdict(set)
                for _, _, _, supplies, _ in parameterizations:
                    for name, state in supplies.items():
                        supply_states[name].add(state)
                precedence = {"direct": 1, "uncertain": 2, "indirect": 3}
                supply_by_name = {
                    name: max(states, key=precedence.__getitem__)
                    for name, states in supply_states.items()
                }
                conflicts = {
                    name for name, states in supply_states.items() if len(states) > 1
                }
                for decorator, names, case_count, supplies, declaration_warnings in parameterizations:
                    warnings = list(declaration_warnings)
                    declaration_conflicts = conflicts.intersection(supplies)
                    if declaration_conflicts:
                        conflict_names = ", ".join(sorted(declaration_conflicts))
                        warnings.append(
                            f"Conflicting parameterization declarations for {conflict_names}; "
                            "indirect semantics take precedence over uncertainty and direct supply."
                        )
                    target = (
                        f"python:parameterization:{context.path}:{decorator.lineno}:{decorator.col_offset}"
                    )
                    result.append(_framework_relationship(
                        symbol.id, target, "PARAMETRIZES_TEST",
                        1.0 if not warnings else 0.6, context, decorator,
                        self.framework, self.resolver_id, True,
                        declaration_kind="parameterized_test",
                        parameter_names=names,
                        case_count=case_count,
                        resolution_status="partial" if warnings else "resolved",
                        **({"classification_warnings": sorted(set(warnings))} if warnings else {}),
                    ))

                for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                    if argument.arg in {"self", "cls"}:
                        continue
                    supply = supply_by_name.get(argument.arg)
                    if supply in {"direct", "uncertain"}:
                        continue
                    if supply == "indirect":
                        add_fixture_use(context, symbol, argument, argument.arg, "indirect_parameter")
                    else:
                        add_fixture_use(context, symbol, argument, argument.arg, "function_parameter")

                for decorator in node.decorator_list:
                    if (
                        not isinstance(decorator, ast.Call)
                        or _qualified(context, decorator.func) != "pytest.mark.usefixtures"
                    ):
                        continue
                    for fixture_argument in decorator.args:
                        literal_fixture_name = _literal_string(fixture_argument)
                        if literal_fixture_name:
                            add_fixture_use(
                                context, symbol, decorator, literal_fixture_name, "usefixtures"
                            )
        result.extend(fixture_uses.values())
        return result

    def diagnostics(self, contexts: list[Context]) -> list[dict[str, object]]:
        if not self.detect(contexts):
            return []
        warnings: list[dict[str, object]] = []
        for context in contexts:
            for node, _ in context.declarations.items():
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                path = Path(context.path)
                is_test_file = (
                    any(part in {"test", "tests"} for part in path.parts[:-1])
                    or path.name.startswith("test_")
                    or path.name.endswith("_test.py")
                )
                if not (is_test_file and node.name.startswith("test")):
                    continue
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call):
                        continue
                    function = _qualified(context, decorator.func)
                    messages: list[str] = []
                    if function == "pytest.mark.parametrize" and len(decorator.args) >= 2:
                        *_, declaration_warnings = _pytest_parameterization(decorator)
                        messages.extend(declaration_warnings)
                    elif function == "pytest.mark.usefixtures":
                        if (
                            not decorator.args
                            or any(not _literal_string(argument) for argument in decorator.args)
                            or decorator.keywords
                        ):
                            messages.append(
                                "Skipped dynamic or malformed pytest.mark.usefixtures arguments; "
                                "only literal fixture names are resolved."
                            )
                    for message in messages:
                        evidence = context.evidence(decorator, self.resolver_id)
                        warnings.append({
                            "framework": self.framework,
                            "resolver_id": self.resolver_id,
                            "path": evidence.path,
                            "line": evidence.line,
                            "message": message,
                        })
        return warnings[:MAX_WARNINGS]


class StaticRegistrationResolver:
    framework = "static-registration"
    resolver_id = "python-named-registration-v1"
    is_convention = True
    methods = {"register", "add", "bind", "include_router"}

    def detect(self, contexts: list[Context]) -> bool:
        receivers = ("registry", "container", "router", "provider")
        return any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in self.methods
            and _expression(node.func.value)
            and any(
                _expression(node.func.value).rsplit(".", 1)[-1].lower() == part
                or _expression(node.func.value).rsplit(".", 1)[-1].lower().endswith("_" + part)
                for part in receivers
            )
            for context in contexts for node in ast.walk(context.tree)
        )

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return (
            (["dependencies"] if _has_dependency(contexts, (self.framework,)) else [])
            + ["named declarations"]
        )

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        if not self.detect(contexts):
            return []
        result: list[Relationship] = []
        for context in contexts:
            for node in ast.walk(context.tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                method = node.func.attr
                receiver = _expression(node.func.value)
                if method not in self.methods or not receiver or not node.args:
                    continue
                receiver_name = receiver.rsplit(".", 1)[-1].lower()
                scope = context.scope.get(node, context.module_id)
                if method in {"register", "add", "include_router"} and any(
                    receiver_name == part or receiver_name.endswith("_" + part)
                    for part in ("registry", "container", "router")
                ):
                    for argument in node.args:
                        if not _static_reference(argument):
                            continue
                        target = context.resolve(argument, scope)
                        result.append(Relationship(
                            context.resolve(node.func.value, scope), target, "REGISTERS",
                            0.8, True, [context.evidence(node, self.resolver_id)],
                            {
                                "framework": self.framework, "resolver_id": self.resolver_id,
                                "declaration_kind": "registration", "registration_method": method,
                                "resolution_status": _resolution_status(context, argument, scope, target),
                            },
                        ))
                if method not in {"register", "add", "bind"}:
                    continue
                if not any(
                    receiver_name == part or receiver_name.endswith("_" + part)
                    for part in ("registry", "container", "router", "provider")
                ):
                    continue
                if method == "bind" and len(node.args) >= 2:
                    token = _endpoint_name(context, node.args[0], scope)
                    implementation = _endpoint_name(context, node.args[1], scope)
                    token_status = _resolution_status(context, node.args[0], scope, token)
                    implementation_status = _resolution_status(context, node.args[1], scope, implementation)
                    binding_status = (
                        "ambiguous" if "ambiguous" in {token_status, implementation_status}
                        else "unresolved" if "unresolved" in {token_status, implementation_status}
                        else "resolved"
                    )
                    result.append(_framework_relationship(
                        token, implementation, "BINDS_IMPLEMENTATION",
                        0.9 if binding_status == "resolved" else 0.6, context, node,
                        self.framework, self.resolver_id, True,
                        declaration_kind="binding", receiver=receiver, registration_method=method,
                        dependency_token=_expression(node.args[0]),
                        resolution_status=binding_status,
                    ))
                    continue
                for argument in node.args:
                    if not _static_reference(argument):
                        continue
                    target = _endpoint_name(context, argument, scope)
                    status = _resolution_status(context, argument, scope, target)
                    receiver_status = _resolution_status(
                        context, node.func.value, scope, context.resolve(node.func.value, scope),
                    )
                    relation_status = (
                        "ambiguous" if "ambiguous" in {status, receiver_status}
                        else "unresolved" if "unresolved" in {status, receiver_status}
                        else "resolved"
                    )
                    result.append(_framework_relationship(
                        context.resolve(node.func.value, scope), target, "REGISTERS_COMPONENT",
                        0.9 if relation_status == "resolved" else 0.6,
                        context, node, self.framework, self.resolver_id, True,
                        declaration_kind="registration", receiver=receiver, registration_method=method,
                        component=_expression(argument),
                        receiver_resolution_status=receiver_status,
                        resolution_status=relation_status,
                    ))
        return result

    def diagnostics(self, contexts: list[Context]) -> list[dict[str, object]]:
        warnings: list[dict[str, object]] = []
        receivers = ("registry", "container", "router", "provider")
        for context in contexts:
            for node in ast.walk(context.tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                receiver = _expression(node.func.value).rsplit(".", 1)[-1].lower()
                if node.func.attr not in self.methods or not any(
                    receiver == name or receiver.endswith("_" + name) for name in receivers
                ):
                    continue
                arguments = node.args[:2] if node.func.attr == "bind" else node.args
                if arguments and all(_static_reference(argument) for argument in arguments):
                    continue
                evidence = context.evidence(node, self.resolver_id)
                warnings.append({
                    "framework": self.framework, "resolver_id": self.resolver_id,
                    "path": evidence.path, "line": evidence.line,
                    "message": "Skipped dynamic registration arguments; only direct names and attributes are linked.",
                })
        return warnings[:MAX_WARNINGS]


FRAMEWORK_RESOLVERS: tuple[FrameworkResolver, ...] = (
    FastAPIResolver(), FlaskResolver(), DjangoResolver(), PytestResolver(), StaticRegistrationResolver(),
)


class FrameworkResolverRegistry:
    def __init__(self, resolvers: tuple[FrameworkResolver, ...] | None = None) -> None:
        if resolvers is None:
            resolvers = FRAMEWORK_RESOLVERS
        self.resolvers = tuple(sorted(resolvers, key=lambda item: (item.framework, item.resolver_id)))

    def detect(self, contexts: list[Context]) -> list[str]:
        return [
            resolver.framework for resolver in self.resolvers
            if resolver.detect(contexts) and not getattr(resolver, "is_convention", False)
        ]

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        relationships = [
            relationship
            for resolver in self.resolvers if resolver.detect(contexts)
            for relationship in resolver.resolve(contexts)
        ]
        unique: dict[tuple[str, str, str, str], Relationship] = {}
        for relationship in relationships:
            metadata = json.dumps(relationship.framework_metadata, sort_keys=True, separators=(",", ":"))
            key = (relationship.source_id, relationship.target_id, relationship.relationship_type, metadata)
            existing = unique.get(key)
            if existing is None:
                unique[key] = relationship
            else:
                existing.evidence.extend(
                    evidence for evidence in relationship.evidence if evidence not in existing.evidence
                )
        return sorted(
            unique.values(),
            key=lambda item: (
                item.framework_metadata.get("framework", ""),
                item.relationship_type, item.source_id, item.target_id,
                item.evidence[0].path if item.evidence else "",
                item.evidence[0].line if item.evidence else 0,
            ),
        )

    def diagnostics(self, contexts: list[Context]) -> list[dict[str, object]]:
        warnings = []
        for resolver in self.resolvers:
            collect = getattr(resolver, "diagnostics", None)
            if collect is not None:
                warnings.extend(collect(contexts))
        return sorted(
            warnings,
            key=lambda item: (str(item.get("framework", "")), str(item.get("path", "")), int(item.get("line", 0))),
        )[:MAX_WARNINGS]


def summarize_framework_resolution(
    contexts: list[Context], relationships: list[Relationship],
    registry: FrameworkResolverRegistry | None = None,
) -> dict[str, object]:
    registry = registry or FrameworkResolverRegistry()
    detected = registry.detect(contexts)
    summaries: dict[str, object] = {}
    conventions = [
        resolver.framework for resolver in registry.resolvers
        if resolver.detect(contexts) and getattr(resolver, "is_convention", False)
    ]
    for framework in [*detected, *conventions]:
        matches = [
            relation for relation in relationships
            if relation.framework_metadata.get("framework") == framework
        ]
        ambiguous = [
            relation for relation in matches
            if relation.framework_metadata.get("resolution_status") == "ambiguous"
            or relation.framework_metadata.get("receiver_resolution_status") == "ambiguous"
        ]
        unresolved = [
            relation for relation in matches
            if relation.framework_metadata.get("resolution_status") != "ambiguous"
            and relation.framework_metadata.get("receiver_resolution_status") != "ambiguous"
            and (
                relation.framework_metadata.get("resolution_status") == "unresolved"
                or (
                    "resolution_status" not in relation.framework_metadata
                    and (
                        relation.source_id.startswith("unresolved:")
                        or relation.target_id.startswith("unresolved:")
                    )
                )
            )
        ]
        partial = [
            relation for relation in matches
            if relation.framework_metadata.get("resolution_status") == "partial"
        ]
        summaries[framework] = {
            "detected": True,
            "detection_signals": list(dict.fromkeys(
                signal for resolver in registry.resolvers
                if resolver.framework == framework and resolver.detect(contexts)
                for collect in [getattr(resolver, "detection_signals", None)]
                if collect is not None
                for signal in collect(contexts)
            )),
            "relationship_count": len(matches),
            "unresolved_count": len(unresolved),
            "ambiguous_count": len(ambiguous),
            "partial_count": len(partial),
            "diagnostic_warnings": [
                warning for warning in registry.diagnostics(contexts)
                if warning.get("framework") == framework
            ],
            "relationship_types": sorted({relation.relationship_type for relation in matches}),
            "resolver_ids": sorted({
                str(relation.framework_metadata["resolver_id"])
                for relation in matches if "resolver_id" in relation.framework_metadata
            }),
        }
    return {
        "detected_frameworks": detected,
        "detected_conventions": conventions,
        "diagnostic_warnings": registry.diagnostics(contexts),
        "frameworks": summaries,
    }
