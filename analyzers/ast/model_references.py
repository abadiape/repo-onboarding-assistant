"""Statically observed Django model field references, separate from calls."""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from analyzers.ast.relationship_resolver import Context, _static_reference
from models.symbols import Relationship, Symbol


def discover_model_references(contexts: list[Context]) -> list[Relationship]:
    if not contexts:
        return []
    classes: dict[tuple[str, str], list[Symbol]] = defaultdict(list)
    for symbol in contexts[0].by_id.values():
        if symbol.kind != "class":
            continue
        path = Path(symbol.path)
        if path.name == "models.py":
            app = path.parent.name
        elif "models" in path.parts:
            index = path.parts.index("models")
            app = path.parts[index - 1] if index else ""
        else:
            continue
        classes[app, symbol.qualified_name.rsplit(".", 1)[-1]].append(symbol)

    fields = {
        "unresolved:python:django.db.models.ForeignKey",
        "unresolved:python:django.db.models.OneToOneField",
        "unresolved:python:django.db.models.ManyToManyField",
    }
    results: list[Relationship] = []
    for context in contexts:
        for node in ast.walk(context.tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            scope = context.scope.get(node, context.module_id)
            source = context.by_id.get(scope)
            if not source or source.kind != "class":
                continue
            field_type = context.resolve(node.func, scope) if _static_reference(node.func) else ""
            if field_type not in fields:
                continue
            reference = node.args[0]
            expression = ast.unparse(reference)
            target_id = f"unresolved:django-model:{expression}"
            if isinstance(reference, ast.Constant) and isinstance(reference.value, str):
                name = reference.value
                if name == "self":
                    target_id = source.id
                elif "." in name:
                    app, model = name.rsplit(".", 1)
                    matches = classes.get((app, model), [])
                    if len(matches) == 1:
                        target_id = matches[0].id
                elif name.isidentifier():
                    target_id = context.resolve(ast.Name(id=name, ctx=ast.Load()), scope)
            elif _static_reference(reference):
                target_id = context.resolve(reference, scope)
            target = context.by_id.get(target_id)
            if target is None or target.kind != "class":
                target_id = f"unresolved:django-model:{expression}"
            results.append(Relationship(
                source.id, target_id, "MODEL_FIELD_REFERENCE",
                0.9 if target_id in context.by_id else 0.5, True,
                [context.evidence(node, "python-django-model-field")],
                {"field_type": field_type.rsplit(".", 1)[-1], "reference": expression},
            ))
    return results
