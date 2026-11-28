"""Pure-Python parser used when a native Tree-sitter grammar cannot be loaded.

Python uses the standard ``ast`` module and is exact. Other languages are scanned after comments and
string literals have been blanked out, matching braces (or ``end`` for Ruby) to find definitions.
That is less precise than Tree-sitter, so it never reports syntax errors it cannot be sure about,
and the analysis tells the user which files were read this way.
"""

import ast
import bisect
import re
import warnings
from itertools import islice

from app.services.code_types import ParsedFile, Symbol

MAX_SYMBOLS = 3000

# --------------------------------------------------------------------------- Python (ast)

_PY_BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.match_case)
_PY_LOOPS = (ast.For, ast.AsyncFor, ast.While, ast.comprehension)


def _py_dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif parts:
        parts.append("?")
    return ".".join(reversed(parts))[:80]


def _py_metrics(function: ast.AST, symbol: Symbol) -> None:
    calls: dict[str, None] = {}
    stack = [(child, 0) for child in function.body]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, _PY_BRANCHES):
            symbol.complexity += 1
        if isinstance(node, ast.BoolOp):
            symbol.complexity += len(node.values) - 1
        if isinstance(node, _PY_LOOPS):
            depth += 1
            symbol.loop_depth = max(symbol.loop_depth, depth)
        if isinstance(node, ast.Call):
            name = _py_dotted(node.func)
            if name:
                calls[name] = None
                own = {f"self.{symbol.name}", f"cls.{symbol.name}"}
                if symbol.kind == "function":
                    own.add(symbol.name)
                if name in own:
                    symbol.recursive = True
        stack.extend((child, depth) for child in ast.iter_child_nodes(node))
    symbol.calls = sorted(calls)[:60]


def _parse_python(path: str, content: str) -> ParsedFile:
    result = ParsedFile(parsed=True, engine="fallback")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(content)
    except SyntaxError as exc:
        result.syntax_errors.append({"line": exc.lineno or 1, "message": exc.msg or "invalid syntax", "confirmed": True})
        _python_lines(path, content, result)
        return result
    except (ValueError, RecursionError, MemoryError):
        _python_lines(path, content, result)
        return result

    lines = content.split("\n")
    stack = [(node, "", False) for node in reversed(tree.body)]
    while stack:
        node, parent, in_function = stack.pop()
        if isinstance(node, ast.Import):
            result.imports.extend({"module": a.name, "names": [], "line": node.lineno} for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            result.imports.append({"module": module, "names": [a.name for a in node.names], "line": node.lineno})
        child_parent, child_in_function = parent, in_function
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            is_class = isinstance(node, ast.ClassDef)
            kind = "class" if is_class else ("method" if parent and not in_function else "function")
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            symbol = Symbol(
                name=node.name, kind=kind, path=path, start_line=start, end_line=node.end_lineno or node.lineno,
                signature=lines[node.lineno - 1].strip().rstrip(":")[:220], parent=parent,
                doc=(ast.get_docstring(node) or "")[:600],
            )
            if is_class:
                child_parent, child_in_function = node.name, False
            else:
                _py_metrics(node, symbol)
                child_in_function = True
            result.symbols.append(symbol)
        stack.extend((c, child_parent, child_in_function) for c in reversed(list(ast.iter_child_nodes(node))))
    return result


def _python_lines(path: str, content: str, result: ParsedFile) -> None:
    """A file with a syntax error still gets its definitions listed, by indentation."""
    lines = content.split("\n")
    for index, line in enumerate(lines):
        match = re.match(r"(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)", line)
        if not match:
            continue
        indent = len(match.group(1))
        end = index
        for later in range(index + 1, len(lines)):
            text = lines[later]
            if text.strip() and len(text) - len(text.lstrip()) <= indent:
                break
            if text.strip():
                end = later
        kind = "class" if match.group(2) == "class" else ("method" if indent else "function")
        result.symbols.append(Symbol(name=match.group(3), kind=kind, path=path, start_line=index + 1,
                                     end_line=end + 1, signature=line.strip().rstrip(":")[:220]))


# --------------------------------------------------------------------------- masking

def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def mask(content: str, language: str) -> str:
    """Replace comments and string contents with spaces, keeping every offset and newline."""
    parts = []
    if language in ("C#",):
        parts += [r'\$*"""[\s\S]*?(?:"""|\Z)', r'(?:\$@|@\$|@)"(?:""|[^"])*(?:"|\Z)']
    if language == "Rust":
        parts += [r'b?r(?P<hashes>#*)"[\s\S]*?(?:"(?P=hashes)|\Z)']
    if language == "C++":
        parts += [r'R"(?P<delim>[^()\s\\]{0,16})\([\s\S]*?(?:\)(?P=delim)"|\Z)']
    if language == "Java":
        parts += [r'"""[\s\S]*?(?:"""|\Z)']
    parts.append(r"/\*[\s\S]*?(?:\*/|\Z)")
    parts.append(r"//[^\n]*")
    if language == "PHP":
        parts.append(r"#(?!\[)[^\n]*")
    parts.append(r'"(?:\\.|[^"\\\n])*(?:"|(?=\n)|\Z)')
    if language in ("JavaScript", "TypeScript"):
        parts.append(r"'(?:\\.|[^'\\\n])*(?:'|(?=\n)|\Z)")
        parts.append(r"`(?:\\.|[^`\\])*(?:`|\Z)")
        # A slash after an operator or opening bracket starts a regular expression.
        parts.append(r"(?:(?<=[(,=:\[!&|?{};])|(?<=[(,=:\[!&|?{};] )|(?<=return ))/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n])+/")
    elif language == "PHP":
        parts.append(r"'(?:\\.|[^'\\])*(?:'|\Z)")
    elif language == "Go":
        parts.append(r"`[^`]*(?:`|\Z)")
        parts.append(r"'(?:\\[^'\n]{1,10}|[^'\\\n])'")
    else:
        parts.append(r"'(?:\\[^'\n]{1,10}|[^'\\\n])'")
    masked = re.sub("|".join(parts), lambda m: _blank(m.group(0)), content)
    if language in ("C", "C++", "C#"):
        # Preprocessor lines (with continuations) must not unbalance braces.
        masked = re.sub(r"(?m)^[ \t]*#(?:[^\n]*\\\n)*[^\n]*", lambda m: _blank(m.group(0)), masked)
    return masked


# --------------------------------------------------------------------------- brace languages

_CONTROL = {
    "if", "else", "for", "foreach", "while", "do", "switch", "case", "catch", "try", "finally", "return", "using",
    "lock", "fixed", "new", "sizeof", "typeof", "nameof", "await", "throw", "synchronized", "checked", "unchecked",
    "match", "loop", "unless", "elseif", "function", "func", "fn", "delegate", "stackalloc", "default", "in", "when",
}
_CALL_SKIP = _CONTROL - {"new"}
_TYPE_RE = re.compile(
    r"(?<![\w.$])(class|struct|interface|enum|record|trait|namespace|union|object)\s+"
    r"(?:(?:class|struct)\s+)?([A-Za-z_$][\w$]*)"
)
_TYPE_KIND = {"class": "class", "record": "class", "struct": "struct", "union": "struct", "interface": "interface",
              "enum": "enum", "trait": "trait"}
_GENERIC = r"(?:\s*<[^<>(){};]*(?:<[^<>(){};]*>[^<>(){};]*)*>)?"
_NAME_BEFORE_PAREN = re.compile(r"(~?[A-Za-z_$][\w$]*(?:::~?[A-Za-z_]\w*)*)" + _GENERIC + r"\s*$")
_CALL_RE = re.compile(r"(?<![\w$])((?:[A-Za-z_$][\w$]*(?:\.|->|::))*[A-Za-z_$][\w$]*)" + _GENERIC + r"\s*!?\(")
_LOOP_RE = re.compile(r"(?<![\w$.])(for|foreach|while|loop|do)(?![\w$])")
_BRANCH_RE = re.compile(r"(?<![\w$.])(?:if|for|foreach|while|case|catch|loop)(?![\w$])|&&|\|\||\?\?|(?<![?<])\?(?![?.:>)\],;])")


def _match_paren(text: str, close: int) -> int:
    """Index of the '(' matching the ')' at `close`, or -1."""
    depth = 0
    for index in range(close, -1, -1):
        if text[index] == ")":
            depth += 1
        elif text[index] == "(":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _braces(masked: str) -> dict[int, int]:
    pairs, stack = {}, []
    for match in re.finditer(r"[{}]", masked):
        if match.group() == "{":
            stack.append(match.start())
        elif stack:
            pairs[stack.pop()] = match.start()
    for opening in stack:
        pairs[opening] = len(masked) - 1
    return pairs


def _header_start(masked: str, brace: int) -> int:
    """Where the statement that opens this brace begins, ignoring brackets such as `for(;;)`."""
    depth = 0
    for index in range(brace - 1, max(-1, brace - 1500), -1):
        char = masked[index]
        if char in ")]":
            depth += 1
        elif char in "([":
            if depth == 0:
                return index + 1
            depth -= 1
        elif depth == 0 and char in ";{}":
            return index + 1
    return max(0, brace - 1500)


_WRAPPER_RE = re.compile(r"(?:useCallback|memo|forwardRef)(?:<[^()]*>)?\(\s*$")
_TYPE_ONLY_RE = re.compile(r"\s*(?:void|never|boolean|string|number|unknown|Promise<[^\n;{}()]*>)\s*(?=[;,)}\n|]|$)")


def _arrow_end(masked: str, body: int, language: str) -> int:
    """Last offset of an arrow function whose body is a single expression."""
    depth = 0
    for index in range(body, min(len(masked), body + 5000)):
        char = masked[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return index - 1
            depth -= 1
        elif char == ";" and depth == 0:
            return index
        elif char == "\n" and depth == 0 and language != "C#" and masked[body:index].strip():
            return index - 1
    return min(len(masked), body + 5000) - 1


def _function_name(header: str, language: str, in_type: bool) -> str:
    """The function this header declares, or ''."""
    text = header.rstrip()
    if language in ("JavaScript", "TypeScript"):
        arrow = re.search(
            r"(?:(?:const|let|var)\s+([A-Za-z_$][\w$]*)(?:\s*:[^=]+)?|([A-Za-z_$][\w$.]*))\s*[=:]\s*(?:async\s+)?"
            r"(?:(?:React\.)?(?:useCallback|memo|forwardRef)\(\s*(?:async\s+)?)?(?:function\b[^(]*)?"
            r"(?:\([^()]*(?:\([^()]*\)[^()]*)*\)(?:\s*:\s*[^=]+?)?|[A-Za-z_$][\w$]*)\s*(?:=>)?$", text)
        if arrow and (text.endswith("=>") or "function" in arrow.group(0)):
            return arrow.group(1) or arrow.group(2)
    # Drop what may legally sit between the parameter list and the body.
    if language == "C#":
        text = re.sub(r"\s+where\s+[\w]+\s*:.*$", "", text, flags=re.S)
        text = re.sub(r"\)\s*:\s*(?:base|this)\s*\(.*\)$", ")", text, flags=re.S)
    elif language == "Java":
        text = re.sub(r"\)\s*throws\s+[\w.,\s<>]+$", ")", text)
    elif language == "C++":
        text = re.sub(r"\)\s*:\s*(?!:)[A-Za-z_].*[)}]$", ")", text, flags=re.S)
        text = re.sub(r"\)(?:\s*(?:const|noexcept(?:\([^()]*\))?|override|final|&&?))*(?:\s*->\s*[\w:<>*&\s]+)?$", ")", text)
    elif language in ("TypeScript", "PHP"):
        text = re.sub(r"\)\s*:\s*[^(){};=]+(?:\{[^{}]*\})?$", ")", text)
    elif language == "Rust":
        text = re.sub(r"\)\s*(?:->\s*[^{;]+?)?(?:\s*where\s[^{;]+)?$", ")", text, flags=re.S)
    elif language == "Go":
        match = re.search(r"(?<![\w.])func\s*(?:\([^()]*\)\s*)?([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\(", text)
        return match.group(1) if match else ""
    if not text.endswith(")"):
        return ""
    opening = _match_paren(text, len(text) - 1)
    if opening < 0:
        return ""
    before = text[:opening]
    named = _NAME_BEFORE_PAREN.search(before)
    if not named:
        return ""
    name = named.group(1)
    prefix = before[: named.start()].rstrip()
    if name in _CONTROL or name.split("::")[-1] in _CONTROL:
        return ""
    if prefix.endswith((".", "=", "(", ",", "->")) or re.search(r"(?<![\w$])(?:new|return|else|await|throw)$", prefix):
        return ""
    if language == "Rust":
        return name if re.search(r"(?<![\w])fn$", prefix) else ""
    if language == "PHP":
        return name if re.search(r"(?<![\w])function\s*&?$", prefix) else ""
    if language in ("JavaScript", "TypeScript"):
        if re.search(r"(?<![\w$])function\s*\*?$", prefix):
            return name
        return name if in_type else ""
    # C-family: a definition has a return type before the name, unless it is a constructor.
    if not prefix and not in_type:
        return ""
    return name


def _line_finder(content: str):
    starts = [0] + [m.end() for m in re.finditer(r"\n", content)]
    return lambda offset: bisect.bisect_right(starts, offset)


def _brace_metrics(body: str, symbol: Symbol) -> None:
    symbol.complexity = 1 + len(_BRANCH_RE.findall(body))
    calls: dict[str, None] = {}
    for match in _CALL_RE.finditer(body):
        name = match.group(1).replace("->", ".")
        if name.split(".")[-1] in _CALL_SKIP:
            continue
        calls[name] = None
        if name in (symbol.name, f"this.{symbol.name}", f"self.{symbol.name}"):
            symbol.recursive = True
    symbol.calls = list(calls)[:60]
    depth, open_loops, pending, parens = 0, [], False, 0
    for token in re.finditer(r"[{}();]|(?<![\w$.])(?:for|foreach|while|loop|do)(?![\w$])", body):
        value = token.group()
        if value == "(":
            parens += 1
        elif value == ")":
            parens -= 1
        elif value == "{":
            depth += 1
            if pending and parens <= 0:
                open_loops.append(depth)
                pending = False
        elif value == "}":
            if open_loops and open_loops[-1] == depth:
                open_loops.pop()
            depth -= 1
        elif value == ";":
            if parens <= 0:
                pending = False
        elif _LOOP_RE.fullmatch(value):
            pending = True
            symbol.loop_depth = max(symbol.loop_depth, len(open_loops) + 1)


def _comment_above(lines: list[str], start: int) -> str:
    comments: list[str] = []
    index = start - 2
    while index >= 0 and re.match(r"\s*(?://|/\*|\*|\[)", lines[index]):
        if not lines[index].lstrip().startswith("["):
            comments.insert(0, lines[index].strip())
        index -= 1
    text = "\n".join(comments)
    for token in ("/**", "/*", "*/", "///", "//"):
        text = text.replace(token, "")
    text = re.sub(r"</?summary>", "", text)
    return "\n".join(l.strip().lstrip("* ").rstrip() for l in text.splitlines()).strip()[:600]


def _imports(content: str, masked: str, language: str) -> list[dict]:
    patterns = {
        "C#": [r"(?m)^[ \t]*(?:global\s+)?using\s+((?:static\s+)?(?:\w+\s*=\s*)?[\w.]+(?:<[\w.,\s]+>)?)\s*;"],
        "Java": [r"(?m)^[ \t]*import\s+(?:static\s+)?([\w.*]+)\s*;"],
        "C": [r"""(?m)^[ \t]*#[ \t]*include[ \t]*(<[^>\n]+>|"[^"\n]+")"""],
        "C++": [r"""(?m)^[ \t]*#[ \t]*include[ \t]*(<[^>\n]+>|"[^"\n]+")"""],
        "Go": [r'(?m)^[ \t]*import\s+(?:[\w.]+\s+)?"([^"\n]+)"', r'(?m)^[ \t]+(?:[\w.]+\s+)?"([^"\s]+)"[ \t]*$'],
        "Rust": [r"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);", r"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;"],
        "PHP": [r"""(?<![\w$])(?:require|include)(?:_once)?\b[^;\n]*?['"]([^'"\n]+)['"]""", r"(?m)^[ \t]*use\s+([\w\\]+)"],
        "JavaScript": [r"""(?m)(?<![\w$.])(?:import|export)\s[^;'"]*?from\s*['"]([^'"\n]+)['"]""",
                       r"""(?m)^[ \t]*import\s*['"]([^'"\n]+)['"]""",
                       r"""(?<![\w$.])(?:require|import)\s*\(\s*['"]([^'"\n]+)['"]"""],
    }
    patterns["TypeScript"] = patterns["JavaScript"]
    found = []
    line_of = _line_finder(content)
    for index, pattern in enumerate(patterns.get(language, [])):
        for match in re.finditer(pattern, content):
            # Ignore matches that sit inside a comment (their first character was blanked).
            first = match.start() + len(match.group(0)) - len(match.group(0).lstrip())
            if first < len(masked) and masked[first] == " " and language not in ("C", "C++", "C#") and match.group(0).lstrip()[0] != '"':
                continue
            module = match.group(1).strip()
            if language in ("C", "C++"):
                module = module if module.startswith("<") else module.strip('"')
            elif language == "PHP" and index == 0:
                module = "rel:" + module
            elif language == "Rust" and index == 1:
                module = "mod:" + module
            elif language == "C#":
                if re.match(r"\(|var\s", module):
                    continue
            found.append({"module": module, "names": [], "line": line_of(match.start(1))})
    return sorted(found, key=lambda i: i["line"])


def _parse_braces(path: str, language: str, content: str) -> ParsedFile:
    result = ParsedFile(parsed=True, engine="fallback")
    masked = mask(content, language)
    result.imports = _imports(content, masked, language)
    pairs = _braces(masked)
    line_of = _line_finder(content)
    lines = content.split("\n")
    # Stack of enclosing definitions: (end offset, kind, name)
    scopes: list[tuple[int, str, str]] = []

    candidates: list[tuple[int, int, int]] = [(brace, _header_start(masked, brace), end) for brace, end in pairs.items()]
    # Expression-bodied members and arrow functions have no brace of their own.
    arrow = (r"=>(?!\s*\{)" if language in ("C#", "JavaScript", "TypeScript") else None)
    if arrow:
        # The end is only worked out for arrows that turn out to declare a function.
        candidates.extend((m.start(), _header_start(masked, m.start()), -1) for m in islice(re.finditer(arrow, masked), MAX_SYMBOLS * 2))
    candidates.sort()

    for brace, start, end in candidates:
        if len(result.symbols) >= MAX_SYMBOLS:
            break
        scopes = [s for s in scopes if s[0] > brace]
        is_arrow = masked[brace] == "="
        if language in ("JavaScript", "TypeScript"):
            # `const run = useCallback(async () => {` starts before the wrapper's parenthesis.
            wrapper = _WRAPPER_RE.search(masked, max(0, start - 60), start)
            if wrapper:
                start = _header_start(masked, wrapper.start())
            # `onOpen: (path: string) => void` declares a type, not a function.
            if is_arrow and language == "TypeScript" and _TYPE_ONLY_RE.match(masked, brace + 2):
                continue
        header = masked[start:brace]
        if is_arrow:
            header = header + ("=>" if language in ("JavaScript", "TypeScript") else "")
        # Attributes and annotations are not part of the declaration.
        cleaned = re.sub(r"^\s*(?:(?:\[[^\[\]]*\]|@[\w.]+(?:\([^()]*\))?)\s*)+", "", header).strip()
        if not cleaned:
            continue
        offset = start + len(header[: len(header) - len(header.lstrip())])
        parent_type = next((s for s in reversed(scopes) if s[1] == "type"), None)
        in_function = any(s[1] == "function" for s in scopes)
        directly_in_type = bool(scopes) and scopes[-1][1] == "type"

        type_match = None if is_arrow else _TYPE_RE.search(cleaned)
        go_type = re.search(r"(?<![\w])type\s+(\w+)\s+(struct|interface)$", cleaned) if language == "Go" else None
        impl = re.match(r"(?:unsafe\s+)?impl\b[^{]*?(?:\sfor\s+)?([A-Za-z_]\w*)(?:\s*<[^{]*>)?\s*(?:where[^{]*)?$", cleaned) if language == "Rust" else None
        if impl:
            scopes.append((end, "type", impl.group(1)))
            continue
        if go_type:
            result.symbols.append(Symbol(name=go_type.group(1), kind="type", path=path, start_line=line_of(offset),
                                         end_line=line_of(end), signature=" ".join(cleaned.split())[:220]))
            scopes.append((end, "type", go_type.group(1)))
            continue
        if type_match and (type_match.group(1) == "record" or not re.search(r"\)\s*$", cleaned)) and "=" not in cleaned[: type_match.start()]:
            keyword, name = type_match.group(1), type_match.group(2)
            if keyword in _TYPE_KIND:
                result.symbols.append(Symbol(
                    name=name, kind=_TYPE_KIND[keyword], path=path, start_line=line_of(offset), end_line=line_of(end),
                    signature=" ".join(content[offset:brace].split())[:220],
                    parent=parent_type[2] if parent_type else "", doc=_comment_above(lines, line_of(offset)),
                ))
                scopes.append((end, "type", name))
            continue

        name = _function_name(cleaned, language, directly_in_type)
        if not name:
            # `Prop => value;` in C# is a property, not a function.
            continue
        if "::" in name:  # keep `Class::method`, as the Tree-sitter parser does
            parent_name = name.rsplit("::", 1)[0]
        else:
            parent_name = parent_type[2] if parent_type else ""
        if language == "Go":
            receiver = re.search(r"func\s*\(\s*\w+\s+\*?(\w+)", cleaned)
            parent_name = receiver.group(1) if receiver else ""
        if is_arrow:
            end = _arrow_end(masked, brace + 2, language)
        symbol = Symbol(
            name=name[:120], kind="method" if parent_name and not in_function else "function", path=path,
            start_line=line_of(offset), end_line=line_of(end),
            signature=" ".join(content[offset:brace].split()).rstrip("=> ")[:220], parent=parent_name,
            doc=_comment_above(lines, line_of(offset)),
        )
        body_start = brace + (2 if is_arrow else 1)
        _brace_metrics(masked[body_start : end + (1 if is_arrow else 0)], symbol)
        result.symbols.append(symbol)
        scopes.append((end, "function", name))
    if language == "Rust":  # unit and tuple structs have no braces
        for match in re.finditer(r"(?<![\w])struct\s+(\w+)(?:\s*<[^{};()]*>)?\s*(?:\([^{};]*\))?\s*;", masked):
            line = line_of(match.start())
            result.symbols.append(Symbol(name=match.group(1), kind="struct", path=path, start_line=line,
                                         end_line=line_of(match.end() - 1), signature=lines[line - 1].strip()[:220]))
        result.symbols.sort(key=lambda s: s.start_line)
    return result


# --------------------------------------------------------------------------- Ruby

def _parse_ruby(path: str, content: str) -> ParsedFile:
    result = ParsedFile(parsed=True, engine="fallback")
    lines = content.split("\n")
    parents: list[tuple[int, str]] = []  # (end line, name)
    for index, line in enumerate(lines):
        require = re.match(r"""\s*(require_relative|require)\s*\(?\s*['"]([^'"]+)['"]""", line)
        if require:
            prefix = "rel:" if require.group(1) == "require_relative" else ""
            result.imports.append({"module": prefix + require.group(2), "names": [], "line": index + 1})
        match = re.match(r"(\s*)(?:private\s+|protected\s+|public\s+)?(def|class|module)\s+((?:self\.)?[A-Za-z_][\w:]*[?!=]?)", line)
        if not match:
            continue
        indent, keyword, name = len(match.group(1)), match.group(2), match.group(3).removeprefix("self.")
        end = index
        endless = keyword == "def" and re.search(r"\)\s*=\s|def\s+[\w.?!]+\s+=\s", line)
        if not endless and not re.search(r";\s*end\s*$", line):
            for later in range(index + 1, len(lines)):
                text = lines[later]
                if re.match(r"\s*end\b", text) and len(text) - len(text.lstrip()) <= indent:
                    end = later
                    break
                end = later
        parents = [p for p in parents if p[0] > index]
        parent = parents[-1][1] if parents else ""
        kind = ("method" if parent else "function") if keyword == "def" else keyword
        symbol = Symbol(name=name, kind=kind, path=path, start_line=index + 1, end_line=end + 1,
                        signature=line.strip()[:220], parent=parent)
        if keyword == "def":
            body = "\n".join(re.sub(r"""#.*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", " ", l) for l in lines[index + 1 : end])
            symbol.complexity = 1 + len(re.findall(r"(?<![\w.])(?:if|elsif|unless|while|until|for|when|rescue)(?![\w?])|&&|\|\|", body))
            calls = dict.fromkeys(re.findall(r"((?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*[?!]?)\(", body))
            symbol.calls = list(calls)[:60]
            symbol.recursive = name in calls or f"self.{name}" in calls
            symbol.loop_depth = 1 if re.search(r"(?<![\w.])(?:while|until|for)(?![\w?])|\.(?:each|map|times)\b", body) else 0
        else:
            parents.append((end, name))
        result.symbols.append(symbol)
    return result


def parse(path: str, language: str, content: str) -> ParsedFile:
    if language == "Python":
        return _parse_python(path, content)
    if language == "Ruby":
        return _parse_ruby(path, content)
    return _parse_braces(path, language, content)
