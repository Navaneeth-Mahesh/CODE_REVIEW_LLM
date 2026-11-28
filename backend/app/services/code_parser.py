"""Tree-sitter based extraction of symbols, imports, calls and syntax errors.

The Tree-sitter core and every grammar are native modules, loaded on first use. If one cannot be
loaded (for example because an application control policy blocks the file), only that language
switches to the pure-Python parser in ``fallback_parser``; everything else keeps working.
"""

from __future__ import annotations

import ast
import logging
import threading
from importlib import import_module
from typing import Any

from app.services import fallback_parser
from app.services.code_types import ParsedFile, Symbol

log = logging.getLogger("codeclarity.parser")
Node = Any  # tree_sitter.Node; the package is imported lazily

GRAMMARS = {
    "python": ("tree_sitter_python", "language"),
    "javascript": ("tree_sitter_javascript", "language"),
    "typescript": ("tree_sitter_typescript", "language_typescript"),
    "tsx": ("tree_sitter_typescript", "language_tsx"),
    "java": ("tree_sitter_java", "language"),
    "c": ("tree_sitter_c", "language"),
    "cpp": ("tree_sitter_cpp", "language"),
    "go": ("tree_sitter_go", "language"),
    "rust": ("tree_sitter_rust", "language"),
    "ruby": ("tree_sitter_ruby", "language"),
    "php": ("tree_sitter_php", "language_php"),
    "csharp": ("tree_sitter_c_sharp", "language"),
}
LANGUAGE_TO_GRAMMAR = {
    "Python": "python", "JavaScript": "javascript", "TypeScript": "typescript", "Java": "java",
    "C": "c", "C++": "cpp", "Go": "go", "Rust": "rust", "Ruby": "ruby", "PHP": "php", "C#": "csharp",
}

FUNCTION_TYPES = {
    "function_definition", "function_declaration", "generator_function_declaration",
    "method_definition", "method_declaration", "constructor_declaration", "function_item",
    "method", "singleton_method", "local_function_statement",
}
ANON_FUNCTION_TYPES = {"arrow_function", "function_expression", "function", "func_literal"}
CLASS_TYPES = {
    "class_definition": "class", "class_declaration": "class", "abstract_class_declaration": "class",
    "class_specifier": "class", "struct_specifier": "struct", "struct_item": "struct",
    "struct_declaration": "struct", "interface_declaration": "interface", "enum_declaration": "enum",
    "enum_item": "enum", "trait_item": "trait", "trait_declaration": "trait", "type_spec": "type",
    "record_declaration": "class", "class": "class", "module": "module", "impl_item": "impl",
}
BRANCH_TYPES = {
    "if_statement", "elif_clause", "for_statement", "for_in_statement", "while_statement",
    "case_clause", "switch_case", "catch_clause", "except_clause", "conditional_expression",
    "ternary_expression", "if_expression", "while_expression", "for_expression", "match_arm",
    "enhanced_for_statement", "foreach_statement", "do_statement", "if", "elsif", "unless",
    "while", "for", "when", "rescue", "for_range_loop", "if_modifier", "unless_modifier",
}
LOOP_TYPES = {
    "for_statement", "for_in_statement", "while_statement", "do_statement", "while_expression",
    "for_expression", "loop_expression", "enhanced_for_statement", "foreach_statement",
    "for_range_loop", "while", "for", "for_in_clause",
}
CALL_TYPES = {
    "call", "call_expression", "method_invocation", "invocation_expression",
    "function_call_expression", "member_call_expression", "new_expression", "macro_invocation",
}


_languages: dict[str, Any] = {}
_unavailable: dict[str, str] = {}
_lock = threading.Lock()


def load_grammar(grammar: str):
    """Return (Parser class, Language) or None. Failures are remembered and logged once."""
    with _lock:
        if grammar in _unavailable:
            return None
        try:
            if grammar not in _languages:
                core = import_module("tree_sitter")
                module, attr = GRAMMARS[grammar]
                language = core.Language(getattr(import_module(module), attr)())
                core.Parser(language)  # fails early on a version mismatch
                _languages[grammar] = (core.Parser, language)
        except Exception as exc:  # ImportError for blocked DLLs; ValueError/OSError for broken builds
            _unavailable[grammar] = f"{type(exc).__name__}: {exc}"[:300]
            log.warning("Tree-sitter grammar '%s' is unavailable, using the fallback parser. %s", grammar, _unavailable[grammar])
            return None
        return _languages[grammar]


def unavailable_grammars() -> dict[str, str]:
    return dict(_unavailable)


def parser_status() -> dict[str, str]:
    """Check every grammar; maps each unavailable one to the reason."""
    for grammar in GRAMMARS:
        load_grammar(grammar)
    return unavailable_grammars()


def reset_parsers() -> None:
    """Forget what has been loaded. Used by tests."""
    with _lock:
        _languages.clear()
        _unavailable.clear()


def grammar_for(path: str, language: str) -> str | None:
    lower = path.lower()
    if lower.endswith(".tsx"):
        return "tsx"
    return LANGUAGE_TO_GRAMMAR.get(language)


def parse_tree(path: str, language: str, content: str):
    """A Tree-sitter tree, or None if there is no grammar for the file or it cannot be loaded."""
    grammar = grammar_for(path, language)
    loaded = load_grammar(grammar) if grammar else None
    if not loaded:
        return None
    parser_class, ts_language = loaded
    return parser_class(ts_language).parse(content.encode("utf-8"))


def text_of(node: Node | None) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


def walk(node: Node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _declarator_name(node: Node) -> str:
    """C and C++ nest the function name inside declarator chains."""
    current = node.child_by_field_name("declarator")
    while current is not None:
        inner = current.child_by_field_name("declarator")
        if inner is None:
            if current.type in ("reference_declarator", "pointer_declarator", "parenthesized_declarator"):
                named = current.named_children
                current = named[-1] if named else None
                continue
            return text_of(current)
        current = inner
    return ""


def _symbol_name(node: Node) -> str:
    name = node.child_by_field_name("name")
    if name is not None:
        return text_of(name)
    if node.type in ("function_definition",):
        return _declarator_name(node)
    if node.type == "impl_item":
        return text_of(node.child_by_field_name("type"))
    return ""


def _anonymous_name(node: Node) -> tuple[str, Node]:
    """Name arrow functions from the variable or property they are assigned to."""
    parent = node.parent
    if parent is None:
        return "", node
    # const x = useCallback(() => ..., [])
    if parent.type == "arguments" and parent.parent is not None and parent.parent.type == "call_expression":
        callee = text_of(parent.parent.child_by_field_name("function"))
        if callee.split(".")[-1] in ("useCallback", "memo", "forwardRef"):
            parent, node = parent.parent.parent, parent.parent
            if parent is None:
                return "", node
    if parent.type in ("variable_declarator", "public_field_definition", "field_definition"):
        name = parent.child_by_field_name("name") or parent.child_by_field_name("property")
        outer = parent.parent if parent.type == "variable_declarator" and parent.parent else parent
        return text_of(name), outer
    if parent.type == "pair":
        return text_of(parent.child_by_field_name("key")).strip("'\""), parent
    if parent.type == "assignment_expression":
        return text_of(parent.child_by_field_name("left")), parent
    return "", node


def _call_name(node: Node) -> str:
    target = (
        node.child_by_field_name("function")
        or node.child_by_field_name("name")
        or node.child_by_field_name("method")
        or node.child_by_field_name("constructor")
        or node.child_by_field_name("macro")
    )
    if target is None:
        return ""
    name = text_of(target)
    obj = node.child_by_field_name("object") or node.child_by_field_name("receiver")
    if obj is not None:
        name = f"{text_of(obj)}.{name}"
    return name if len(name) <= 80 and "\n" not in name else name.split(".")[-1][:80]


def _body_metrics(root: Node, symbol: Symbol) -> None:
    calls: dict[str, None] = {}
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if node is not root and (
            node.type in FUNCTION_TYPES or (node.type in CLASS_TYPES and node.is_named and node.child_count > 1)
        ):
            continue
        if node.is_named:
            if node.type in BRANCH_TYPES:
                symbol.complexity += 1
            if node.type == "boolean_operator" or (
                node.type == "binary_expression"
                and text_of(node.child_by_field_name("operator")) in ("&&", "||", "??")
            ):
                symbol.complexity += 1
            if node.type in LOOP_TYPES:
                depth += 1
                symbol.loop_depth = max(symbol.loop_depth, depth)
            if node.type in CALL_TYPES:
                name = _call_name(node)
                if name:
                    calls[name] = None
                    bare = {symbol.name, f"self.{symbol.name}", f"this.{symbol.name}"}
                    if symbol.kind == "method":
                        bare = {f"self.{symbol.name}", f"this.{symbol.name}", f"cls.{symbol.name}"}
                        if symbol.path.endswith((".java", ".cs", ".cpp", ".rb")):
                            bare.add(symbol.name)
                    if name in bare:
                        symbol.recursive = True
        stack.extend((child, depth) for child in node.children)
    symbol.calls = list(calls)[:60]


def _doc_for(node: Node) -> str:
    body = node.child_by_field_name("body")
    if body is not None and body.named_children:
        first = body.named_children[0]
        if first.type == "expression_statement" and first.named_children:
            first = first.named_children[0]
        if first.type == "string":
            return text_of(first).strip("rRbBuU\"' \n")[:600]
    target = node
    while target.parent is not None and target.parent.type in ("export_statement", "decorated_definition"):
        target = target.parent
    comments: list[str] = []
    sibling = target.prev_named_sibling
    line = target.start_point[0]
    while sibling is not None and sibling.type in ("comment", "line_comment", "block_comment"):
        if line - sibling.end_point[0] > 1:
            break
        comments.insert(0, text_of(sibling))
        line = sibling.start_point[0]
        sibling = sibling.prev_named_sibling
    cleaned = "\n".join(comments)
    for token in ("/**", "/*", "*/", "///", "//"):
        cleaned = cleaned.replace(token, "")
    return "\n".join(l.strip().lstrip("*# ").rstrip() for l in cleaned.splitlines()).strip()[:600]


def _signature(node: Node, lines: list[str]) -> str:
    start = node.start_point[0]
    body = node.child_by_field_name("body")
    if body is not None and body.start_point[0] >= start:
        raw = node.text[: body.start_byte - node.start_byte].decode("utf-8", "replace")
        raw = " ".join(raw.split()).rstrip("{: ")
        if raw:
            return raw[:220]
    return lines[start].strip().rstrip("{")[:220] if start < len(lines) else ""


def _string_value(node: Node | None) -> str:
    return text_of(node).strip("\"'`<>")


def _extract_import(node: Node, grammar: str) -> list[dict]:
    line = node.start_point[0] + 1
    found: list[dict] = []

    def add(module: str, names: list[str] | None = None):
        if module:
            found.append({"module": module.strip(), "names": names or [], "line": line})

    kind = node.type
    if grammar == "python":
        if kind == "import_statement":
            for child in node.named_children:
                target = child.child_by_field_name("name") if child.type == "aliased_import" else child
                add(text_of(target))
        elif kind == "import_from_statement":
            module = node.child_by_field_name("module_name")
            names = [
                text_of(c.child_by_field_name("name") if c.type == "aliased_import" else c)
                for c in node.children_by_field_name("name")
            ]
            add(text_of(module), names)
    elif grammar in ("javascript", "typescript", "tsx"):
        if kind in ("import_statement", "export_statement"):
            add(_string_value(node.child_by_field_name("source")))
        elif kind == "call_expression":
            fn = text_of(node.child_by_field_name("function"))
            args = node.child_by_field_name("arguments")
            if fn in ("require", "import") and args is not None and args.named_children:
                first = args.named_children[0]
                if first.type == "string":
                    add(_string_value(first))
    elif grammar == "java" and kind == "import_declaration":
        add(text_of(node).removeprefix("import").replace("static ", "").rstrip(";"))
    elif grammar in ("c", "cpp") and kind == "preproc_include":
        target = node.child_by_field_name("path")
        if target is not None and target.type == "string_literal":
            add(_string_value(target))
        else:
            add("<" + _string_value(target) + ">")
    elif grammar == "go" and kind == "import_spec":
        add(_string_value(node.child_by_field_name("path")))
    elif grammar == "rust":
        if kind == "use_declaration":
            add(text_of(node.child_by_field_name("argument")))
        elif kind == "mod_item" and node.child_by_field_name("body") is None:
            add("mod:" + text_of(node.child_by_field_name("name")))
    elif grammar == "ruby" and kind == "call":
        method = text_of(node.child_by_field_name("method"))
        args = node.child_by_field_name("arguments")
        if method in ("require", "require_relative") and args is not None and args.named_children:
            value = _string_value(args.named_children[0])
            add(("rel:" if method == "require_relative" else "") + value)
    elif grammar == "php":
        if kind in ("require_expression", "require_once_expression", "include_expression", "include_once_expression"):
            for child in walk(node):
                if child.type == "string_content":
                    add("rel:" + text_of(child))
        elif kind == "namespace_use_clause":
            add(text_of(node).split(" as ")[0])
    elif grammar == "csharp" and kind == "using_directive":
        add(text_of(node).removeprefix("using").rstrip(";"))
    return found


def parse_file(path: str, language: str, content: str) -> ParsedFile:
    grammar = grammar_for(path, language)
    if not grammar:
        return ParsedFile()
    try:
        tree = parse_tree(path, language, content)
        if tree is not None:
            return _read_tree(tree, grammar, path, content)
    except Exception:
        log.warning("Tree-sitter failed on a %s file; using the fallback parser.", language, exc_info=True)
    return fallback_parser.parse(path, language, content)


def _read_tree(tree, grammar: str, path: str, content: str) -> ParsedFile:
    result = ParsedFile(parsed=True)
    lines = content.split("\n")

    if grammar == "python":
        try:
            ast.parse(content)
        except SyntaxError as exc:
            result.syntax_errors.append(
                {"line": exc.lineno or 1, "message": exc.msg or "invalid syntax", "confirmed": True}
            )
        except (ValueError, RecursionError, MemoryError):
            pass

    # (node, enclosing class name, inside function)
    stack = [(tree.root_node, "", False)]
    while stack:
        node, parent, in_function = stack.pop()
        child_parent, child_in_function = parent, in_function
        kind = node.type

        if node.is_named:
            result.imports.extend(_extract_import(node, grammar))

        if (node.is_error or node.is_missing) and grammar != "python" and len(result.syntax_errors) < 10:
            message = f"missing {node.type!r}" if node.is_missing else "unexpected or unparseable syntax"
            result.syntax_errors.append(
                {"line": node.start_point[0] + 1, "message": message, "confirmed": False}
            )
            if node.is_error:
                stack.extend((c, parent, in_function) for c in reversed(node.children))
                continue

        symbol = None
        outer = node
        if node.is_named and kind in FUNCTION_TYPES:
            name = _symbol_name(node)
            if name:
                is_method = bool(parent) and not in_function
                symbol = ("method" if is_method else "function", name)
        elif node.is_named and kind in ANON_FUNCTION_TYPES:
            name, outer = _anonymous_name(node)
            if name:
                symbol = ("method" if parent and not in_function else "function", name)
        elif node.is_named and kind in CLASS_TYPES and node.parent is not None:
            # C-style `struct Foo x;` is a reference, not a definition.
            if kind in ("class_specifier", "struct_specifier") and node.child_by_field_name("body") is None:
                pass
            elif kind == "module" and grammar != "ruby":
                pass
            else:
                name = _symbol_name(node)
                if name:
                    class_kind = CLASS_TYPES[kind]
                    if class_kind != "impl":
                        symbol = (class_kind, name)
                    child_parent, child_in_function = name, False

        if symbol:
            sym_kind, name = symbol
            item = Symbol(
                name=name[:120],
                kind=sym_kind,
                path=path,
                start_line=outer.start_point[0] + 1,
                end_line=outer.end_point[0] + 1,
                signature=_signature(node if outer is node else outer, lines),
                parent=parent,
                doc=_doc_for(outer),
            )
            if sym_kind in ("function", "method"):
                _body_metrics(node, item)
                child_in_function = True
            result.symbols.append(item)

        stack.extend((c, child_parent, child_in_function) for c in reversed(node.children))

    return result
