"""Bounded static discovery for Express JavaScript/TypeScript and NestJS TypeScript."""
from __future__ import annotations

import ast
from bisect import bisect_right
from dataclasses import dataclass, field
import logging
from pathlib import Path
import re

from analyzers.ast.parser import ParseResult
from models.symbols import Evidence, Relationship, Symbol

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(
    r"(?P<comment>//[^\r\n]*|/\*[\s\S]*?\*/)"
    r"|(?P<string>`(?:\\.|[^`\\])*`|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")"
    r"|(?P<identifier>[$A-Za-z_][$\w]*)"
    r"|(?P<number>\d+(?:\.\d+)?)"
    r"|(?P<punctuation>=>|===|!==|==|!=|<=|>=|&&|\|\||\?\?|\.{3}|.)",
    re.S,
)
_OPENERS = {"(", "[", "{"}
_CLOSERS = {")": "(", "]": "[", "}": "{"}
_MODIFIERS = {
    "abstract", "async", "declare", "default", "export", "get", "override",
    "private", "protected", "public", "readonly", "static",
}
_HTTP_METHODS = {
    "get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "delete": "DELETE",
}
_RESOLVER_IDS = {
    "express": "typescript-express-static-v1",
    "nestjs": "typescript-nestjs-decorator-v1",
}


@dataclass(frozen=True)
class _Token:
    value: str
    kind: str
    line: int
    column: int


@dataclass
class _Class:
    symbol: Symbol
    token_index: int
    body_start: int
    body_end: int
    decorators: list[tuple[str, list[list[_Token]], _Token]] = field(default_factory=list)
    is_controller: bool = False
    is_module: bool = False
    controller_path: str | None = None
    module_members: dict[str, list[str]] = field(default_factory=dict)
    module_decorator_token: _Token | None = None
    method_decorators: dict[int, list[tuple[str, list[list[_Token]], _Token]]] = field(
        default_factory=dict,
    )
    method_tokens: dict[int, _Token] = field(default_factory=dict)


def _tokenize(source: str) -> tuple[list[_Token], dict[int, int]]:
    line_starts = [0]
    line_starts.extend(index + 1 for index, value in enumerate(source) if value == "\n")
    tokens: list[_Token] = []
    for match in _TOKEN_RE.finditer(source):
        kind = match.lastgroup or "punctuation"
        if kind == "comment" or (kind == "punctuation" and match.group().isspace()):
            continue
        line_index = bisect_right(line_starts, match.start()) - 1
        tokens.append(_Token(
            match.group(), kind, line_index + 1, match.start() - line_starts[line_index],
        ))

    pairs: dict[int, int] = {}
    stack: list[int] = []
    for index, token in enumerate(tokens):
        if token.value in _OPENERS:
            stack.append(index)
        elif token.value in _CLOSERS and stack and tokens[stack[-1]].value == _CLOSERS[token.value]:
            opener = stack.pop()
            pairs[opener] = index
            pairs[index] = opener
    return tokens, pairs


def _groups(tokens: list[_Token], pairs: dict[int, int], start: int, end: int) -> list[list[_Token]]:
    groups: list[list[_Token]] = []
    current: list[_Token] = []
    index = start
    while index < end:
        token = tokens[index]
        if token.value == ",":
            groups.append(current)
            current = []
            index += 1
            continue
        current.append(token)
        if token.value in _OPENERS and index in pairs and pairs[index] < end:
            closing = pairs[index]
            current.extend(tokens[index + 1:closing + 1])
            index = closing + 1
        else:
            index += 1
    if current or groups:
        groups.append(current)
    return groups


def _literal(group: list[_Token]) -> str | None:
    if len(group) != 1 or group[0].kind != "string":
        return None
    value = group[0].value
    if value.startswith("`"):
        inner = value[1:-1]
        return inner if "${" not in inner else None
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None
    return parsed if isinstance(parsed, str) else None


def _name(group: list[_Token]) -> str | None:
    if not group:
        return None
    if all(token.kind == "identifier" or token.value == "." for token in group):
        return "".join(token.value for token in group)
    if len(group) == 1 and group[0].kind == "identifier":
        return group[0].value
    return None


def _join_paths(prefix: str, suffix: str) -> str:
    parts = [part.strip("/") for part in (prefix, suffix) if part.strip("/")]
    return "/" + "/".join(parts) if parts else "/"


class TypeScriptParser:
    language: str = "TypeScript"
    extensions: tuple[str, ...] = (".ts", ".tsx", ".js")

    def parse(self, root: Path, path: str) -> ParseResult:
        result = ParseResult()
        is_javascript = Path(path).suffix.lower() == ".js"
        language = "JavaScript" if is_javascript else self.language
        symbol_prefix = "javascript" if is_javascript else "typescript"
        try:
            resolved = (root / path).resolve()
            resolved.relative_to(root.resolve())
            source = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as exc:
            logger.warning("Cannot read source file %s: %s", path, exc)
            return result

        lines = source.splitlines()
        tokens, pairs = _tokenize(source)
        module_name = Path(path).with_suffix("").as_posix().replace("/", ".")
        module = Symbol(
            id=f"{symbol_prefix}:module:{path}", qualified_name=module_name, kind="module",
            language=language, path=path, start_line=1, end_line=max(1, len(lines)),
            parent_symbol_id=None, visibility="public",
            evidence=[Evidence(path, 1, 0, lines[0] if lines else "", f"{symbol_prefix}-static-v1")],
        )
        result.symbols.append(module)

        def evidence(token: _Token, detector: str) -> Evidence:
            extract = lines[token.line - 1] if 0 < token.line <= len(lines) else ""
            return Evidence(path, token.line, token.column, extract, detector)

        def add_relationship(
            source_id: str, target_id: str, relationship_type: str, framework: str,
            token: _Token, **metadata: object,
        ) -> Relationship:
            detector = (
                "javascript-express-static-v1"
                if is_javascript and framework == "express"
                else _RESOLVER_IDS[framework]
            )
            return Relationship(
                source_id, target_id, relationship_type, 0.9, True,
                [evidence(token, detector)],
                {
                    "framework": framework,
                    "resolver_id": detector,
                    "discovery_mechanism": detector,
                    **metadata,
                },
            )

        class_records: list[_Class] = []
        class_by_index: dict[int, _Class] = {}
        for index, token in enumerate(tokens[:-1]):
            if token.value != "class" or tokens[index + 1].kind != "identifier":
                continue
            body_start = next(
                (cursor for cursor in range(index + 2, len(tokens))
                 if tokens[cursor].value in {"{", ";"}),
                -1,
            )
            if body_start < 0 or tokens[body_start].value != "{" or body_start not in pairs:
                continue
            name_token = tokens[index + 1]
            symbol = Symbol(
                id=f"{symbol_prefix}:class:{path}:{name_token.line}:{name_token.column}",
                qualified_name=f"{module_name}.{name_token.value}", kind="class",
                language=language, path=path, start_line=name_token.line,
                end_line=tokens[pairs[body_start]].line, parent_symbol_id=module.id,
                visibility="private" if name_token.value.startswith("_") else "public",
                evidence=[evidence(token, f"{symbol_prefix}-declaration-v1")],
            )
            record = _Class(symbol, index, body_start, pairs[body_start])
            class_records.append(record)
            class_by_index[index] = record
            result.symbols.append(symbol)
            result.relationships.append(Relationship(
                module.id, symbol.id, "DECLARES", 1.0, True, symbol.evidence[:],
            ))

        def parse_decorator(index: int) -> tuple[str, list[list[_Token]], int] | None:
            if index >= len(tokens) or tokens[index].value != "@" or index + 1 >= len(tokens):
                return None
            cursor = index + 1
            if tokens[cursor].kind != "identifier":
                return None
            name_parts = [tokens[cursor].value]
            cursor += 1
            while cursor + 1 < len(tokens) and tokens[cursor].value == "." and tokens[cursor + 1].kind == "identifier":
                name_parts.extend((tokens[cursor].value, tokens[cursor + 1].value))
                cursor += 2
            arguments: list[list[_Token]] = []
            if cursor < len(tokens) and tokens[cursor].value == "(" and cursor in pairs:
                close = pairs[cursor]
                arguments = _groups(tokens, pairs, cursor + 1, close)
                cursor = close + 1
            return "".join(name_parts), arguments, cursor

        for index, token in enumerate(tokens):
            if token.value != "@":
                continue
            parsed = parse_decorator(index)
            if parsed is None:
                continue
            decorator_name, arguments, cursor = parsed
            next_decorator = cursor
            while next_decorator < len(tokens) and tokens[next_decorator].value == "@":
                following = parse_decorator(next_decorator)
                if following is None:
                    break
                next_decorator = following[2]
            declaration = next_decorator
            while declaration < len(tokens) and tokens[declaration].value in _MODIFIERS:
                declaration += 1
            if declaration < len(tokens) and tokens[declaration].value == "class":
                class_record = class_by_index.get(declaration)
                if class_record is not None:
                    class_record.decorators.append((decorator_name, arguments, token))
                continue
            owner = next(
                (item for item in class_records if item.body_start < index < item.body_end),
                None,
            )
            if owner is None or declaration + 1 >= len(tokens):
                continue
            if (
                tokens[declaration].kind == "identifier"
                and tokens[declaration + 1].value == "("
                and declaration + 1 in pairs
            ):
                method_token = tokens[declaration]
                owner.method_decorators.setdefault(declaration, []).append(
                    (decorator_name, arguments, token)
                )
                owner.method_tokens[declaration] = method_token

        all_symbols_by_name: dict[str, list[Symbol]] = {}
        all_symbols_by_id = {symbol.id: symbol for symbol in result.symbols}
        function_ranges: list[tuple[int, int, Symbol]] = []
        for index, token in enumerate(tokens[:-2]):
            if token.value == "function":
                name_index = index + 1
                if tokens[name_index].value == "*":
                    name_index += 1
                if name_index >= len(tokens) or tokens[name_index].kind != "identifier":
                    continue
                name_token = tokens[name_index]
                args_open = next(
                    (cursor for cursor in range(name_index + 1, len(tokens))
                     if tokens[cursor].value in {"(", ";", "{"}),
                    -1,
                )
                if args_open < 0 or tokens[args_open].value != "(" or args_open not in pairs:
                    continue
                body_open = next(
                    (cursor for cursor in range(pairs[args_open] + 1, len(tokens))
                     if tokens[cursor].value in {"{", ";"}),
                    -1,
                )
                end_index = pairs.get(body_open, body_open)
                symbol = Symbol(
                    id=f"{symbol_prefix}:function:{path}:{name_token.line}:{name_token.column}",
                    qualified_name=f"{module_name}.{name_token.value}", kind="function",
                    language=language, path=path, start_line=name_token.line,
                    end_line=tokens[end_index].line if end_index >= 0 else name_token.line,
                    parent_symbol_id=module.id, visibility="private" if name_token.value.startswith("_") else "public",
                    evidence=[evidence(token, f"{symbol_prefix}-declaration-v1")],
                )
                result.symbols.append(symbol)
                result.relationships.append(Relationship(
                    module.id, symbol.id, "DECLARES", 1.0, True, symbol.evidence[:],
                ))
                all_symbols_by_name.setdefault(name_token.value, []).append(symbol)
                function_ranges.append((index, max(index, end_index), symbol))
            if token.value in {"const", "let", "var"} and index + 2 < len(tokens):
                name_token = tokens[index + 1]
                if name_token.kind != "identifier":
                    continue
                equals = next(
                    (cursor for cursor in range(index + 2, min(len(tokens), index + 12))
                     if tokens[cursor].value in {"=", ";", "}"}),
                    -1,
                )
                if equals < 0 or tokens[equals].value != "=":
                    continue
                end = next(
                    (cursor for cursor in range(equals + 1, len(tokens))
                     if tokens[cursor].value == ";" or (
                         tokens[cursor].value == "}" and cursor not in pairs
                     )),
                    len(tokens),
                )
                arrow = next(
                    (cursor for cursor in range(equals + 1, end) if tokens[cursor].value == "=>"),
                    -1,
                )
                if arrow < 0:
                    continue
                body_open = next(
                    (cursor for cursor in range(arrow + 1, end) if tokens[cursor].value == "{"),
                    -1,
                )
                end_index = pairs.get(body_open, end - 1)
                symbol = Symbol(
                    id=f"{symbol_prefix}:function:{path}:{name_token.line}:{name_token.column}",
                    qualified_name=f"{module_name}.{name_token.value}", kind="function",
                    language=language, path=path, start_line=name_token.line,
                    end_line=tokens[end_index].line if end_index >= 0 else name_token.line,
                    parent_symbol_id=module.id, visibility="private" if name_token.value.startswith("_") else "public",
                    evidence=[evidence(name_token, f"{symbol_prefix}-declaration-v1")],
                )
                result.symbols.append(symbol)
                result.relationships.append(Relationship(
                    module.id, symbol.id, "DECLARES", 1.0, True, symbol.evidence[:],
                ))
                all_symbols_by_name.setdefault(name_token.value, []).append(symbol)
                function_ranges.append((index, max(index, end_index), symbol))

        for record in class_records:
            for name, arguments, decorator_token in record.decorators:
                terminal_name = name.rsplit(".", 1)[-1]
                if terminal_name == "Controller":
                    record.is_controller = True
                    record.controller_path = _literal(arguments[0]) if arguments else ""
                    result.relationships.append(add_relationship(
                        module.id, record.symbol.id, "IS_CONTROLLER", "nestjs", decorator_token,
                        class_name=record.symbol.qualified_name,
                    ))
                elif terminal_name == "Module":
                    record.is_module = True
                    record.module_members = {
                        "controllers": _decorator_array_members(arguments, "controllers"),
                        "providers": _decorator_array_members(arguments, "providers"),
                    }
                    record.module_decorator_token = decorator_token
                    result.relationships.append(add_relationship(
                        module.id, record.symbol.id, "IS_MODULE", "nestjs", decorator_token,
                        class_name=record.symbol.qualified_name,
                    ))
                elif terminal_name == "Injectable":
                    result.relationships.append(add_relationship(
                        module.id, record.symbol.id, "IS_PROVIDER", "nestjs", decorator_token,
                        class_name=record.symbol.qualified_name,
                    ))

        module_classes = [
            record for record in class_records
            if record.is_module
        ]
        controllers = [
            record for record in class_records if record.is_controller
        ]
        for nest_module in module_classes:
            members = nest_module.module_members
            for member_kind, relationship_type in (
                ("controllers", "DECLARES_CONTROLLER"), ("providers", "DECLARES_PROVIDER"),
            ):
                for member_name in members.get(member_kind, []):
                    target = next(
                        (symbol for symbol in result.symbols
                         if symbol.kind == "class" and symbol.qualified_name.rsplit(".", 1)[-1] == member_name),
                        None,
                    )
                    result.relationships.append(add_relationship(
                        nest_module.symbol.id,
                        target.id if target else f"unresolved:{symbol_prefix}:{member_name}",
                        relationship_type, "nestjs",
                        nest_module.module_decorator_token or tokens[nest_module.token_index],
                        member_name=member_name,
                        resolution_status="resolved" if target else "unresolved",
                    ))

        for record in controllers:
            method_decorators = record.method_decorators
            for method_index, decorators in method_decorators.items():
                method_token = record.method_tokens[method_index]
                method_symbol = Symbol(
                    id=f"{symbol_prefix}:method:{path}:{method_token.line}:{method_token.column}",
                    qualified_name=f"{record.symbol.qualified_name}.{method_token.value}",
                    kind="method", language=language, path=path,
                    start_line=method_token.line, end_line=method_token.line,
                    parent_symbol_id=record.symbol.id, visibility="private" if method_token.value.startswith("_") else "public",
                    evidence=[evidence(method_token, _RESOLVER_IDS["nestjs"])],
                )
                result.symbols.append(method_symbol)
                all_symbols_by_id[method_symbol.id] = method_symbol
                result.relationships.append(Relationship(
                    record.symbol.id, method_symbol.id, "DECLARES", 1.0, True,
                    method_symbol.evidence[:],
                ))
                controller_path = record.controller_path
                for name, arguments, decorator_token in decorators:
                    method = _HTTP_METHODS.get(name.rsplit(".", 1)[-1].lower())
                    if method is None:
                        continue
                    endpoint = _literal(arguments[0]) if arguments else ""
                    route = (
                        _join_paths(controller_path, endpoint)
                        if isinstance(controller_path, str) and isinstance(endpoint, str) else None
                    )
                    route_id = f"{symbol_prefix}:route:{path}:{decorator_token.line}:{decorator_token.column}"
                    metadata = {
                        "route": route,
                        "http_methods": [method],
                        "controller": record.symbol.qualified_name,
                        "controller_path": controller_path,
                    }
                    result.relationships.append(add_relationship(
                        method_symbol.id, route_id, "HANDLES_ROUTE", "nestjs", decorator_token,
                        **metadata,
                    ))
                    result.relationships.append(add_relationship(
                        record.symbol.id, route_id, "DECLARES_ROUTE", "nestjs", decorator_token,
                        handler=method_symbol.qualified_name,
                        **metadata,
                    ))

        express_names, router_names = _express_import_names(tokens, pairs)
        module_imports = _esm_import_bindings(tokens, pairs)
        if is_javascript and not any(
            specifier == "express" for specifier, _ in module_imports.values()
        ):
            express_names, router_names = set(), set()
        application_symbols: dict[str, Symbol] = {}
        router_symbols: dict[str, Symbol] = {}
        express_calls: list[tuple[int, str | None]] = []
        for index, token in enumerate(tokens[:-1]):
            if token.value != "(" or index not in pairs or index == 0:
                continue
            callee = tokens[index - 1]
            if callee.kind != "identifier":
                continue
            if callee.value in express_names and not (
                index > 1 and tokens[index - 2].value == "."
            ):
                assigned = _assigned_name(tokens, index - 1)
                express_calls.append((index - 1, assigned))
                if assigned:
                    application_symbols[assigned] = _add_named_symbol(
                        result, module, path, module_name, assigned, tokens, index - 1,
                        "application", evidence, language, symbol_prefix,
                        "javascript-express-static-v1" if is_javascript else "typescript-express-static-v1",
                    )
            if callee.value in router_names:
                assigned = _assigned_name(tokens, index - 1)
                if assigned:
                    router_symbols[assigned] = _add_named_symbol(
                        result, module, path, module_name, assigned, tokens, index - 1,
                        "router", evidence, language, symbol_prefix,
                        "javascript-express-static-v1" if is_javascript else "typescript-express-static-v1",
                    )

        mounts: list[tuple[str, str, str, _Token]] = []
        route_calls: list[tuple[int, str, str, list[list[_Token]], _Token]] = []
        for index, token in enumerate(tokens[:-3]):
            if token.value != "." or index == 0 or tokens[index + 1].kind != "identifier":
                continue
            method_name = tokens[index + 1].value.lower()
            if tokens[index + 2].value != "(" or index + 2 not in pairs:
                continue
            receiver = tokens[index - 1].value
            call_token = tokens[index + 1]
            args = _groups(tokens, pairs, index + 3, pairs[index + 2])
            if method_name == "use" and (receiver in application_symbols or receiver in router_symbols):
                prefix = _literal(args[0]) if args else ""
                prefix = prefix if prefix is not None else ""
                for group in args[1:] if args else []:
                    child = _name(group)
                    if child and child in router_symbols:
                        mounts.append((receiver, child, prefix, call_token))
                if args:
                    first_name = _name(args[0])
                    if first_name in router_symbols:
                        mounts.append((receiver, first_name, "", call_token))
                if is_javascript:
                    parent_symbol = application_symbols.get(receiver) or router_symbols.get(receiver)
                    first_child = _name(args[0]) if args else None
                    literal_prefix = _literal(args[0]) if args else None
                    if first_child in module_imports:
                        child_groups = args
                        mount_prefix: str | None = ""
                    elif isinstance(literal_prefix, str):
                        child_groups = args[1:]
                        mount_prefix = literal_prefix
                    else:
                        child_groups = args[1:] if args else []
                        mount_prefix = None if args else ""
                    if parent_symbol is not None:
                        for group in child_groups:
                            child = _name(group)
                            imported = module_imports.get(child or "")
                            if imported is None or not imported[0].startswith("."):
                                continue
                            specifier, imported_name = imported
                            result.relationships.append(add_relationship(
                                parent_symbol.id,
                                f"unresolved:javascript-router:{path}:{call_token.line}:{call_token.column}:{child}",
                                "MOUNTS_ROUTER", "express", call_token,
                                module_specifier=specifier,
                                import_name=imported_name,
                                local_name=child,
                                route_prefix=mount_prefix,
                            ))
            if method_name in _HTTP_METHODS and (receiver in application_symbols or receiver in router_symbols):
                route_calls.append((index, receiver, method_name, args, call_token))

        base_prefixes: dict[str, list[str]] = {}
        nested_mounts: dict[str, list[tuple[str, str]]] = {}
        for parent, child, prefix, _ in mounts:
            if parent in application_symbols:
                base_prefixes.setdefault(child, []).append(prefix)
            else:
                nested_mounts.setdefault(child, []).append((parent, prefix))

        def router_prefixes(name: str, visiting: frozenset[str] = frozenset()) -> list[str]:
            if name in visiting:
                return []
            values = list(base_prefixes.get(name, []))
            for parent, prefix in nested_mounts.get(name, []):
                values.extend(
                    _join_paths(parent_prefix, prefix)
                    for parent_prefix in router_prefixes(parent, visiting | {name})
                )
            return values or ([""] if name not in nested_mounts else [])

        for call_index, receiver, method_name, args, call_token in route_calls:
            if not args:
                continue
            endpoint = _literal(args[0])
            endpoint_prefixes = router_prefixes(receiver) if receiver in router_symbols else [""]
            if not endpoint_prefixes:
                endpoint_prefixes = [""]
            handlers = args[1:]
            if not handlers:
                continue
            owner_symbol = application_symbols.get(receiver) or router_symbols.get(receiver)
            if owner_symbol is None:
                continue
            for handler_group in handlers:
                handler = _express_handler(
                    handler_group, path, module_name, method_name, call_token,
                    result, module, all_symbols_by_name, all_symbols_by_id, evidence,
                    language, symbol_prefix,
                )
                if handler is None:
                    continue
                for prefix in endpoint_prefixes:
                    route = (
                        _join_paths(prefix, endpoint)
                        if isinstance(endpoint, str) else None
                    )
                    route_id = f"{symbol_prefix}:route:{path}:{call_token.line}:{call_token.column}:{handler.id}"
                    metadata = {
                        "route": route,
                        "http_methods": [_HTTP_METHODS[method_name]],
                        "router_owner": owner_symbol.id,
                    }
                    result.relationships.append(add_relationship(
                        handler.id, route_id, "HANDLES_ROUTE", "express", call_token,
                        **metadata,
                    ))
                    result.relationships.append(add_relationship(
                        owner_symbol.id, route_id, "DECLARES_ROUTE", "express", call_token,
                        handler=handler.qualified_name,
                        **metadata,
                    ))

        for call_index, assigned in express_calls:
            if assigned is None or assigned not in application_symbols:
                continue
            call_token = tokens[call_index]
            bootstrap_owner = _enclosing_function(function_ranges, call_index) or module
            listen_token = next(
                (
                    tokens[index + 2] for index in range(call_index + 1, len(tokens) - 2)
                    if tokens[index].value == assigned and tokens[index + 1].value == "."
                    and tokens[index + 2].value == "listen"
                ),
                None,
            )
            if listen_token is None:
                if is_javascript:
                    continue
                listen_token = call_token
            result.relationships.append(add_relationship(
                bootstrap_owner.id, f"{symbol_prefix}:application:{path}:{assigned}",
                "BOOTSTRAPS_APPLICATION", "express", listen_token,
                application=assigned,
            ))

        if is_javascript:
            for export_name, local_name, export_token in _esm_exports(tokens, pairs):
                router = router_symbols.get(local_name)
                application = application_symbols.get(local_name)
                if router is not None:
                    result.relationships.append(add_relationship(
                        module.id, router.id, "EXPORTS_ROUTER", "express",
                        export_token,
                        export_name=export_name,
                    ))
                elif application is not None:
                    result.relationships.append(add_relationship(
                        module.id, application.id, "EXPORTS_APPLICATION", "express",
                        export_token,
                        export_name=export_name,
                    ))

            for index, token in enumerate(tokens[:-3]):
                local_name = token.value
                imported = module_imports.get(local_name)
                if (
                    token.kind != "identifier" or imported is None
                    or tokens[index + 1].value != "."
                    or tokens[index + 2].value != "listen"
                    or tokens[index + 3].value != "("
                    or not imported[0].startswith(".")
                ):
                    continue
                specifier, imported_name = imported
                result.relationships.append(add_relationship(
                    module.id,
                    f"unresolved:javascript-application:{path}:{token.line}:{token.column}",
                    "BOOTSTRAPS_APPLICATION", "express", tokens[index + 2],
                    application=local_name,
                    module_specifier=specifier,
                    import_name=imported_name,
                    cross_module=True,
                ))

        nest_factory_calls = [
            index for index, token in enumerate(tokens[:-3])
            if token.value == "NestFactory" and tokens[index + 1].value == "."
            and tokens[index + 2].value == "create" and tokens[index + 3].value == "("
        ]
        for call_index in nest_factory_calls:
            nestjs_owner = next(
                (
                    symbol for start, end, symbol in function_ranges
                    if start < call_index < end
                    and symbol.qualified_name.rsplit(".", 1)[-1] == "bootstrap"
                ),
                module,
            )
            result.relationships.append(add_relationship(
                nestjs_owner.id, f"{symbol_prefix}:application:{path}:nestjs",
                "BOOTSTRAPS_APPLICATION", "nestjs", tokens[call_index],
                application="NestFactory.create",
            ))

        if is_javascript:
            express_relationships = [
                item for item in result.relationships
                if item.framework_metadata.get("resolver_id") == "javascript-express-static-v1"
            ]
            if not express_relationships:
                result.symbols = []
                result.relationships = []
            else:
                relevant_symbols = {
                    module.id,
                    *(symbol.id for symbol in application_symbols.values()),
                    *(symbol.id for symbol in router_symbols.values()),
                    *(
                        item.source_id for item in express_relationships
                        if item.relationship_type == "HANDLES_ROUTE"
                    ),
                    *(
                        item.target_id for item in express_relationships
                        if item.relationship_type in {"EXPORTS_ROUTER", "EXPORTS_APPLICATION"}
                    ),
                }
                result.symbols = [
                    symbol for symbol in result.symbols if symbol.id in relevant_symbols
                ]
                result.relationships = [
                    item for item in result.relationships
                    if item.framework_metadata.get("resolver_id") == "javascript-express-static-v1"
                    or (
                        item.relationship_type == "DECLARES"
                        and item.target_id in relevant_symbols
                    )
                ]

        result.source_lines = lines
        return result


def _decorator_array_members(
    arguments: list[list[_Token]], property_name: str,
) -> list[str]:
    if not arguments:
        return []
    group = arguments[0]
    for index, token in enumerate(group[:-2]):
        if token.value == property_name and group[index + 1].value == ":" and group[index + 2].value == "[":
            local_pairs: dict[int, int] = {}
            stack: list[int] = []
            for position in range(index + 2, len(group)):
                value = group[position].value
                if value in _OPENERS:
                    stack.append(position)
                elif value in _CLOSERS and stack and group[stack[-1]].value == _CLOSERS[value]:
                    opening = stack.pop()
                    local_pairs[opening] = position
                    if opening == index + 2:
                        values = []
                        for item in _groups(group, local_pairs, opening + 1, position):
                            name = _name(item)
                            if name:
                                values.append(name.rsplit(".", 1)[-1])
                        return values
    return []


def _express_import_names(
    tokens: list[_Token], pairs: dict[int, int],
) -> tuple[set[str], set[str]]:
    express_names = {"express"}
    router_names = {"Router"}
    for index, token in enumerate(tokens):
        if token.value != "import":
            continue
        source_index = next(
            (cursor for cursor in range(index + 1, len(tokens))
             if tokens[cursor].kind == "string"),
            -1,
        )
        if (
            source_index < 0 or _literal([tokens[source_index]]) != "express"
            or source_index == index + 1
        ):
            continue
        clause_end = next(
            (cursor for cursor in range(source_index - 1, index, -1)
             if tokens[cursor].value == "from"),
            source_index,
        )
        for item in _groups(tokens, pairs, index + 1, clause_end):
            if not item:
                continue
            if item[0].value == "*":
                local = item[-1].value
                express_names.add(local)
                continue
            if item[0].value == "{":
                if len(item) < 2 or item[0].value not in _OPENERS:
                    continue
                close = len(item) - 1
                for imported in _groups(item, _token_pairs(item), 1, close):
                    if not imported or imported[0].kind != "identifier":
                        continue
                    original = imported[0].value
                    local = imported[-1].value if len(imported) >= 3 and imported[1].value == "as" else original
                    if original == "Router":
                        router_names.add(local)
            elif item[0].kind == "identifier":
                express_names.add(item[0].value)
    return express_names, router_names


def _esm_import_bindings(
    tokens: list[_Token], pairs: dict[int, int],
) -> dict[str, tuple[str, str]]:
    bindings: dict[str, tuple[str, str]] = {}
    for index, token in enumerate(tokens[:-1]):
        if (
            token.value != "import" or tokens[index + 1].value == "("
            or tokens[index + 1].kind == "string"
        ):
            continue
        from_index = next(
            (
                cursor for cursor in range(index + 1, len(tokens) - 1)
                if tokens[cursor].value == "from"
                and tokens[cursor + 1].kind == "string"
            ),
            -1,
        )
        if from_index < 0:
            continue
        specifier = _literal([tokens[from_index + 1]])
        if specifier is None:
            continue
        for group in _groups(tokens, pairs, index + 1, from_index):
            if not group:
                continue
            if group[0].kind == "identifier" and group[0].value != "type":
                bindings[group[0].value] = (specifier, "default")
            elif group[0].value == "*" and len(group) >= 3 and group[1].value == "as":
                bindings[group[-1].value] = (specifier, "*")
            elif group[0].value == "{" and len(group) >= 2:
                for imported in _groups(group, _token_pairs(group), 1, len(group) - 1):
                    if not imported or imported[0].kind != "identifier":
                        continue
                    original = imported[0].value
                    local = (
                        imported[-1].value
                        if len(imported) >= 3 and imported[1].value == "as"
                        else original
                    )
                    bindings[local] = (specifier, original)
    return bindings


def _esm_exports(
    tokens: list[_Token], pairs: dict[int, int],
) -> list[tuple[str, str, _Token]]:
    exports: list[tuple[str, str, _Token]] = []
    for index, token in enumerate(tokens):
        if token.value != "export" or index + 1 >= len(tokens):
            continue
        if (
            tokens[index + 1].value == "default"
            and index + 2 < len(tokens)
            and tokens[index + 2].kind == "identifier"
        ):
            exports.append(("default", tokens[index + 2].value, token))
        elif tokens[index + 1].value == "{" and index + 1 in pairs:
            for group in _groups(tokens, pairs, index + 2, pairs[index + 1]):
                if not group or group[0].kind != "identifier":
                    continue
                exported = (
                    group[-1].value
                    if len(group) >= 3 and group[1].value == "as"
                    else group[0].value
                )
                exports.append((exported, group[0].value, token))
    return exports


def _assigned_name(tokens: list[_Token], call_index: int) -> str | None:
    boundary = call_index
    while boundary > 0 and tokens[boundary - 1].value not in {";", "{", "}"}:
        boundary -= 1
    equals = next(
        (index for index in range(call_index - 1, boundary - 1, -1) if tokens[index].value == "="),
        -1,
    )
    if equals < 0:
        return None
    for index in range(equals - 1, boundary - 1, -1):
        if tokens[index].kind == "identifier" and tokens[index].value in {"const", "let", "var"}:
            candidate = tokens[index + 1] if index + 1 < equals else None
            return candidate.value if candidate and candidate.kind == "identifier" else None
    return None


def _add_named_symbol(
    result: ParseResult, module: Symbol, path: str, module_name: str, name: str,
    tokens: list[_Token], call_index: int, kind: str, evidence_factory,
    language: str, symbol_prefix: str, detector: str,
) -> Symbol:
    boundary = call_index
    while boundary > 0 and tokens[boundary - 1].value not in {";", "{", "}"}:
        boundary -= 1
    assignment_index = next(
        (index for index in range(call_index - 1, boundary - 1, -1)
         if tokens[index].value in {"const", "let", "var"}),
        call_index,
    )
    token = tokens[assignment_index + 1] if assignment_index + 1 < len(tokens) else tokens[call_index]
    symbol = Symbol(
        id=f"{symbol_prefix}:{kind}:{path}:{token.line}:{token.column}",
        qualified_name=f"{module_name}.{name}", kind=kind, language=language,
        path=path, start_line=token.line, end_line=token.line,
        parent_symbol_id=module.id, visibility="private" if name.startswith("_") else "public",
        evidence=[evidence_factory(token, detector)],
    )
    result.symbols.append(symbol)
    result.relationships.append(Relationship(
        module.id, symbol.id, "DECLARES", 1.0, True, symbol.evidence[:],
    ))
    return symbol


def _express_handler(
    group: list[_Token], path: str, module_name: str, method: str, call_token: _Token,
    result: ParseResult, module: Symbol, symbols_by_name: dict[str, list[Symbol]],
    symbols_by_id: dict[str, Symbol], evidence_factory, language: str, symbol_prefix: str,
) -> Symbol | None:
    if not group:
        return None
    inline = any(token.value == "=>" for token in group) or group[0].value == "function"
    identifiers = [token for token in group if token.kind == "identifier"]
    if not identifiers:
        return None
    name_token = identifiers[-1]
    if inline:
        name = f"anonymous_{method}_{call_token.line}"
        symbol = Symbol(
            id=f"{symbol_prefix}:route-handler:{path}:{call_token.line}:{call_token.column}:{name}",
            qualified_name=f"{module_name}.{name}", kind="route_handler",
            language=language, path=path, start_line=call_token.line,
            end_line=call_token.line, parent_symbol_id=module.id, visibility="private",
            evidence=[evidence_factory(group[0], f"{symbol_prefix}-express-handler-v1")],
        )
        result.symbols.append(symbol)
        symbols_by_id[symbol.id] = symbol
        symbols_by_name.setdefault(name, []).append(symbol)
        return symbol
    name = name_token.value
    matches = symbols_by_name.get(name, [])
    if len(matches) == 1:
        return matches[0]
    qualified = _name(group) or name
    final_name = qualified.rsplit(".", 1)[-1]
    symbol = Symbol(
        id=f"{symbol_prefix}:route-handler-reference:{path}:{call_token.line}:{call_token.column}:{final_name}",
        qualified_name=f"{module_name}.{qualified}", kind="route_handler",
        language=language, path=path, start_line=call_token.line,
        end_line=call_token.line, parent_symbol_id=module.id, visibility="public",
        evidence=[evidence_factory(name_token, f"{symbol_prefix}-express-handler-reference-v1")],
    )
    result.symbols.append(symbol)
    symbols_by_id[symbol.id] = symbol
    symbols_by_name.setdefault(final_name, []).append(symbol)
    return symbol


def _enclosing_function(
    ranges: list[tuple[int, int, Symbol]], token_index: int,
) -> Symbol | None:
    matches = [
        (end - start, symbol) for start, end, symbol in ranges
        if start <= token_index <= end
    ]
    return min(matches, default=(0, None), key=lambda item: item[0])[1]


def _token_pairs(tokens: list[_Token]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for index, token in enumerate(tokens):
        if token.value in _OPENERS:
            stack.append(index)
        elif token.value in _CLOSERS and stack and tokens[stack[-1]].value == _CLOSERS[token.value]:
            opening = stack.pop()
            pairs[opening] = index
            pairs[index] = opening
    return pairs
