"""Discover lexical Python calls using the existing relationship contexts."""
from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass

from analyzers.ast.parser import Import
from analyzers.ast.relationship_resolver import Context, _expression, _static_reference
from models.symbols import CallEdge, Relationship, Symbol


@dataclass(frozen=True)
class CallConfidence:
    exact: float = 1.0
    imported: float = 0.8
    framework: float = 0.6
    heuristic: float = 0.3
    unresolved: float = 0.0


def discover_calls(
    contexts: list[Context], relationships: list[Relationship],
    confidence: CallConfidence = CallConfidence(),
) -> list[CallEdge]:
    if not contexts:
        return []
    by_id = contexts[0].by_id
    children = contexts[0].children
    contexts_by_module = {context.module_id: context for context in contexts}
    imports_by_binding: dict[tuple[str, str], list[tuple[Import, Relationship]]] = {}
    for context in contexts:
        for item, relation in context.imports:
            if item.name and item.name != "*":
                imports_by_binding.setdefault((item.source_id, item.alias or item.name), []).append((item, relation))

    def imported_target(item: Import, relation: Relationship, seen: set[tuple[str, str]]) -> str | None:
        target = by_id.get(relation.target_id)
        if target is None or item.name is None:
            return None
        if target.kind != "module":
            return target.id if target.kind in {"function", "method", "class"} else None
        if target.qualified_name.rsplit(".", 1)[-1] == item.name:
            return None
        exported = contexts_by_module.get(target.id)
        key = (target.id, item.name)
        if exported is None or key in seen:
            return None
        entries = imports_by_binding.get(key, [])
        if len(entries) != 1:
            return None
        nested_item, nested_relation = entries[0]
        if exported.bindings.get(target.id, {}).get(item.name) != {nested_relation.target_id}:
            return None
        return imported_target(nested_item, nested_relation, seen | {key})

    reexports: list[tuple[Context, str, str, str]] = []
    for context in contexts:
        for item, relation in context.imports:
            if not item.name or item.name == "*":
                continue
            binding = item.alias or item.name
            if context.bindings.get(item.source_id, {}).get(binding) != {relation.target_id}:
                continue
            target_id = imported_target(item, relation, set())
            if target_id and target_id != relation.target_id:
                reexports.append((context, item.source_id, binding, target_id))
    for context, scope, binding, target_id in reexports:
        context.bindings[scope][binding] = {target_id}

    bases: dict[str, set[str]] = defaultdict(set)
    unknown_bases: set[str] = set()
    fixture_names: dict[str, set[str]] = defaultdict(set)
    fixture_targets: dict[tuple[str, str], str] = {}
    for relation in relationships:
        if relation.relationship_type in {"INHERITS", "IMPLEMENTS"}:
            if relation.target_id in by_id:
                bases[relation.source_id].add(relation.target_id)
            else:
                unknown_bases.add(relation.source_id)
        if (
            relation.relationship_type == "USES_FIXTURE"
            and relation.target_id in by_id
            and relation.framework_metadata.get("resolution_status") == "resolved"
        ):
            names = relation.framework_metadata.get("fixture_names")
            if isinstance(names, list):
                fixture_names[relation.source_id].update(name for name in names if isinstance(name, str))
                for name in names:
                    if isinstance(name, str):
                        fixture_targets[relation.source_id, name] = relation.target_id
            name = relation.framework_metadata.get("fixture")
            if isinstance(name, str):
                fixture_names[relation.source_id].add(name)
                fixture_targets[relation.source_id, name] = relation.target_id

    method_cache: dict[tuple[str, str], Symbol | None] = {}
    decorators = {
        symbol.id: {_expression(item) for item in node.decorator_list}
        for context in contexts for node, symbol in context.declarations.items()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    return_classes: dict[str, str] = {}
    for context in contexts:
        for node, symbol in context.declarations.items():
            if not isinstance(node, ast.FunctionDef) or len(node.body) != 1:
                continue
            statement = node.body[0]
            if not isinstance(statement, ast.Return) or not isinstance(statement.value, ast.Call):
                continue
            reference = statement.value.func
            if not _static_reference(reference):
                continue
            returned_class = by_id.get(context.resolve(reference, symbol.id))
            if returned_class and returned_class.kind == "class":
                return_classes[symbol.id] = returned_class.id

    def method(class_id: str, name: str) -> Symbol | None:
        key = (class_id, name)
        if key in method_cache:
            return method_cache[key]
        level = {class_id}
        seen: set[str] = set()
        while level:
            matches = [
                symbol for current in level
                for symbol in children.get((current, name), []) if symbol.kind == "method"
            ]
            if matches:
                method_cache[key] = matches[0] if len(matches) == 1 else None
                return method_cache[key]
            if level & unknown_bases:
                break
            if any(len(bases.get(current, ())) > 1 for current in level):
                break
            seen.update(level)
            level = {base for current in level for base in bases.get(current, ()) if base not in seen}
        method_cache[key] = None
        return None

    edges: list[CallEdge] = []
    for context in contexts:
        # A receiver is inferred only when it has a single, statically typed binding.
        receiver_candidates: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        writes: dict[tuple[str, str], int] = defaultdict(int)
        class_receivers: dict[str, tuple[str, str, str]] = {}
        for node, symbol in context.declarations.items():
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
            positional_args = (*node.args.posonlyargs, *node.args.args)
            parent = by_id.get(symbol.parent_symbol_id or "")
            if parent and parent.kind == "class" and positional_args and "staticmethod" not in decorators[symbol.id]:
                kind = "classmethod" if "classmethod" in decorators[symbol.id] else "instance"
                class_receivers[symbol.id] = (positional_args[0].arg, parent.id, kind)
            for arg in args:
                annotated = False
                if arg.annotation and _static_reference(arg.annotation):
                    annotation_target = by_id.get(
                        context.resolve(arg.annotation, context.scope[node])
                    )
                    if annotation_target and annotation_target.kind == "class":
                        kind = "framework" if arg.arg in fixture_names[symbol.id] else "heuristic"
                        receiver_candidates[(symbol.id, arg.arg)].append(
                            (annotation_target.id, kind)
                        )
                        annotated = True
                fixture_id = fixture_targets.get((symbol.id, arg.arg))
                if not annotated and fixture_id in return_classes:
                    receiver_candidates[(symbol.id, arg.arg)].append((return_classes[fixture_id], "framework"))
                writes[(symbol.id, arg.arg)] += 1
            for optional_arg in (node.args.vararg, node.args.kwarg):
                if optional_arg:
                    writes[(symbol.id, optional_arg.arg)] += 1

        calls: list[ast.Call] = []
        for node in ast.walk(context.tree):
            scope = context.scope.get(node, context.module_id)
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                writes[(scope, node.id)] += 1
            if isinstance(node, ast.Call):
                calls.append(node)
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = node.value
                class_ref = value.func if isinstance(value, ast.Call) else (
                    node.annotation if isinstance(node, ast.AnnAssign) and value is None else None
                )
                if class_ref is None or not _static_reference(class_ref):
                    continue
                class_reference = by_id.get(context.resolve(class_ref, scope))
                class_id = (
                    class_reference.id
                    if class_reference and class_reference.kind == "class" else None
                )
                if (
                    class_id is None and class_reference and class_reference.kind == "function"
                    and not decorators.get(class_reference.id)
                    and class_reference.id in return_classes
                    and isinstance(value, ast.Call)
                ):
                    class_id = return_classes[class_reference.id]
                if class_id is not None:
                    for assigned in targets:
                        if isinstance(assigned, ast.Name):
                            receiver_candidates[(scope, assigned.id)].append((class_id, "heuristic"))

        imported: dict[str, set[str]] = defaultdict(set)
        for item, _ in context.imports:
            if item.name != "*":
                imported[item.source_id].add(item.alias or item.name or item.module.split(".")[0])

        def is_imported(scope: str, name: str) -> bool:
            current: str | None = scope
            root = name.split(".")[0]
            while current:
                if root in context.bindings.get(current, {}):
                    return root in imported.get(current, set())
                symbol = by_id.get(current)
                parent = by_id.get(symbol.parent_symbol_id or "") if symbol else None
                current = (parent.parent_symbol_id if symbol and symbol.kind in {"function", "method"}
                           and parent and parent.kind == "class" else symbol.parent_symbol_id if symbol else None)
            return False

        cache: dict[tuple[str, str], tuple[str | None, str, float]] = {}
        for call in calls:
            scope = context.scope.get(call, context.module_id)
            name = ast.unparse(call.func)
            key = (scope, name)
            if key not in cache:
                target: Symbol | None = None
                resolution = "unresolved"
                score = confidence.unresolved
                if _static_reference(call.func):
                    target = by_id.get(context.resolve(call.func, scope))
                    if target and target.kind in {"function", "method", "class"}:
                        resolution = "imported" if is_imported(scope, name) else "direct"
                        score = confidence.imported if resolution == "imported" else confidence.exact
                    else:
                        target = None
                    if target is None and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
                        receiver = call.func.value.id
                        class_receiver = class_receivers.get(scope)
                        candidates = receiver_candidates.get((scope, receiver), [])
                        if class_receiver and receiver == class_receiver[0] and writes[(scope, receiver)] == 1:
                            target = method(class_receiver[1], call.func.attr)
                            resolution, score = class_receiver[2], confidence.exact
                        elif (len(candidates) == 1 and writes[(scope, receiver)] == 1
                              and receiver not in imported.get(scope, set())):
                            target = method(candidates[0][0], call.func.attr)
                            resolution = "framework" if candidates[0][1] == "framework" else "instance"
                            score = confidence.framework if resolution == "framework" else confidence.heuristic
                    if target and resolution in {"direct", "imported"} and target.kind == "method":
                        if "classmethod" in decorators.get(target.id, set()):
                            resolution = "classmethod"
                cache[key] = (target.id if target else None, resolution if target else "unresolved",
                              score if target else confidence.unresolved)
            target_id, resolution, score = cache[key]
            edges.append(CallEdge(scope, target_id, name, context.path, call.lineno, score, resolution))
    return sorted(edges, key=lambda edge: (edge.file_path, edge.line_number, edge.caller_id, edge.callee_name))
