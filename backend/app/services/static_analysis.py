"""Built-in static rules. Source code is only parsed, never imported or executed."""

import ast
import hashlib
import re
from collections import Counter, defaultdict

from app.services import fallback_parser
from app.services.code_parser import ParsedFile, parse_tree, text_of, walk
from app.services.findings import make_finding

JS = ("JavaScript", "TypeScript")
MAX_PER_RULE_PER_FILE = 15


def _line(content_lines: list[str], line: int) -> str:
    return content_lines[line - 1].strip() if 0 < line <= len(content_lines) else ""


class Collector:
    def __init__(self, path: str, content: str):
        self.path = path
        self.lines = content.split("\n")
        self.findings: list[dict] = []
        self._count: Counter = Counter()

    def add(self, rule, line, title, severity, category, description, why, fix, kind="quality", confidence="high"):
        self._count[rule] += 1
        if self._count[rule] > MAX_PER_RULE_PER_FILE:
            return
        self.findings.append(
            make_finding(
                rule=rule, title=title, severity=severity, path=self.path, line=line,
                description=description, why=why, fix=fix, category=category, kind=kind,
                confidence=confidence, snippet=_line(self.lines, line),
            )
        )


# --------------------------------------------------------------------------- Python

SQL_RE = re.compile(r"(?is)\b(select\s.+\sfrom|insert\s+into|update\s+\S+\s+set|delete\s+from)\b")


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _dynamic_string(node: ast.AST) -> str:
    """Return the literal parts of a string built at runtime, or ''."""
    if isinstance(node, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in node.values):
        return " ? ".join(v.value for v in node.values if isinstance(v, ast.Constant))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        literals = [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        if literals and any(isinstance(n, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)) for n in ast.walk(node)):
            return " ? ".join(literals)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        if isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str):
            return node.func.value.value
    return ""


class PythonRules(ast.NodeVisitor):
    def __init__(self, c: Collector, tree: ast.Module):
        self.c = c
        self.tree = tree
        self.sql_vars: dict[str, int] = {}
        self.loop_depth = 0
        self.string_vars: set[str] = set()

    def run(self):
        self._unused_imports()
        self.visit(self.tree)

    def _unused_imports(self):
        if self.c.path.endswith("__init__.py"):
            return
        imported: dict[str, int] = {}
        for node in self.tree.body:
            if isinstance(node, ast.Import):
                for a in node.names:
                    imported[a.asname or a.name.split(".")[0]] = node.lineno
            elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                for a in node.names:
                    if a.name != "*":
                        imported[a.asname or a.name] = node.lineno
        used = {n.id for n in ast.walk(self.tree) if isinstance(n, ast.Name)}
        # Names referenced only in string annotations or __all__.
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 200:
                used.update(re.findall(r"[A-Za-z_]\w*", node.value))
        for name, line in imported.items():
            if name not in used and "noqa" not in _line(self.c.lines, line):
                self.c.add("py-unused-import", line, f"Unused import '{name}'", "low", "unused",
                           f"'{name}' is imported but never referenced in this file.",
                           "Unused imports add noise and can slow start-up.",
                           "Remove the import, or mark it with # noqa if it is re-exported on purpose.",
                           confidence="medium")

    def _function(self, node):
        defaults = node.args.defaults + [d for d in node.args.kw_defaults if d]
        for d in defaults:
            if isinstance(d, (ast.List, ast.Dict, ast.Set)) or (
                isinstance(d, ast.Call) and _dotted(d.func) in ("list", "dict", "set")):
                self.c.add("py-mutable-default", d.lineno, "Mutable default argument", "medium", "logic",
                           f"Function '{node.name}' uses a mutable object as a default value.",
                           "The same object is shared by every call, so changes leak between calls.",
                           "Use None as the default and create the object inside the function.")
        # Unused locals: plain assignments to a name that is never read anywhere in the function.
        assigned: dict[str, int] = {}
        loads: set[str] = set()
        skip: set[str] = set()
        for child in ast.walk(node):
            if isinstance(child, (ast.Global, ast.Nonlocal)):
                skip.update(child.names)
            elif isinstance(child, ast.Name) and not isinstance(child.ctx, ast.Store):
                loads.add(child.id)
            elif isinstance(child, ast.AugAssign) and isinstance(child.target, ast.Name):
                loads.add(child.target.id)
            elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                targets = child.targets if isinstance(child, ast.Assign) else [child.target]
                if getattr(child, "value", None) is None:
                    continue
                for t in targets:
                    if isinstance(t, ast.Name):
                        assigned.setdefault(t.id, child.lineno)
        dynamic = any(isinstance(n, ast.Call) and _dotted(n.func) in ("locals", "eval", "exec") for n in ast.walk(node))
        if not dynamic:
            for name, line in assigned.items():
                if name not in loads and name not in skip and not name.startswith("_"):
                    self.c.add("py-unused-variable", line, f"Unused variable '{name}'", "low", "unused",
                               f"'{name}' is assigned in '{node.name}' but never read.",
                               "It usually indicates leftover code or a typo.",
                               "Remove the assignment or use the value.")
        length = (node.end_lineno or node.lineno) - node.lineno + 1
        if length > 80:
            self.c.add("long-function", node.lineno, f"Long function '{node.name}' ({length} lines)", "low",
                       "practice", "This function is long.", "Long functions are harder to test and review.",
                       "Split it into smaller functions with one responsibility each.")
        params = [a for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")]
        routed = any("." in _dotted(getattr(d, "func", d)) for d in node.decorator_list)
        if len(params) > 7 and not routed:
            self.c.add("many-parameters", node.lineno, f"'{node.name}' takes {len(params)} parameters", "info",
                       "practice", "Many parameters make calls error-prone.", "Callers can easily mix up arguments.",
                       "Group related values into a dataclass or object.")
        outer_depth, outer_strings = self.loop_depth, self.string_vars
        self.loop_depth, self.string_vars = 0, set()
        self.generic_visit(node)
        self.loop_depth, self.string_vars = outer_depth, outer_strings

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def _loop(self, node):
        self.loop_depth += 1
        self.generic_visit(node)
        self.loop_depth -= 1

    visit_For = visit_AsyncFor = visit_While = _loop

    def visit_Assign(self, node):
        if _dynamic_string(node.value) and SQL_RE.search(_dynamic_string(node.value)):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    self.sql_vars[t.id] = node.lineno
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            self.string_vars.update(t.id for t in node.targets if isinstance(t, ast.Name))
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "DEBUG" and isinstance(node.value, ast.Constant) and node.value.value is True:
                self.c.add("py-debug-true", node.lineno, "DEBUG is enabled", "medium", "configuration",
                           "DEBUG = True is hardcoded.", "Debug mode can expose stack traces and settings.",
                           "Read the flag from an environment variable that defaults to False.", "security")
        self.generic_visit(node)

    def visit_AugAssign(self, node):
        if (self.loop_depth and isinstance(node.op, ast.Add) and isinstance(node.target, ast.Name)
                and node.target.id in self.string_vars):
            self.c.add("py-string-concat-loop", node.lineno, "String concatenation inside a loop", "low",
                       "performance", f"'{node.target.id}' is extended with += in a loop.",
                       "Repeated concatenation can copy the string each time (quadratic work).",
                       "Collect the parts in a list and ''.join() them.", confidence="medium")
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.type is None:
            self.c.add("py-bare-except", node.lineno, "Bare except clause", "medium", "practice",
                       "This handler catches every exception, including KeyboardInterrupt.",
                       "It hides real errors and makes the program hard to stop.",
                       "Catch the specific exceptions you expect.")
        if all(isinstance(s, ast.Pass) for s in node.body) and (
            node.type is None or _dotted(node.type) in ("Exception", "BaseException")):
            self.c.add("py-swallowed-exception", node.lineno, "Exception silently ignored", "medium", "runtime",
                       "A broad exception is caught and discarded.", "Failures become invisible.",
                       "Log the error or handle it explicitly.")
        self.generic_visit(node)

    def visit_Compare(self, node):
        for op, right in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(right, ast.Constant) and right.value is None:
                self.c.add("py-eq-none", node.lineno, "Comparison to None with == or !=", "info", "practice",
                           "None should be compared by identity.", "== can be overridden by objects.",
                           "Use 'is None' or 'is not None'.", confidence="medium")
            if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Constant) and type(right.value) in (str, int):
                self.c.add("py-is-literal", node.lineno, "'is' used to compare with a literal", "medium", "logic",
                           "'is' checks identity, not equality.", "The result depends on interpreter internals.",
                           "Use == or !=.")
        self.generic_visit(node)

    def visit_Call(self, node):
        name = _dotted(node.func)
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        true = lambda v: isinstance(v, ast.Constant) and v.value is True
        false = lambda v: isinstance(v, ast.Constant) and v.value is False
        add = self.c.add
        line = node.lineno
        if name in ("eval", "exec") and node.args and not isinstance(node.args[0], ast.Constant):
            add("py-eval", line, f"Dynamic {name}() call", "high", "injection",
                f"{name}() runs a value built at runtime as code.",
                "If any part comes from a user, they can run arbitrary code.",
                "Use ast.literal_eval or an explicit dispatch table.", "security")
        if name.startswith("subprocess.") and true(kw.get("shell")):
            dynamic = bool(node.args) and not isinstance(node.args[0], ast.Constant)
            add("py-shell-true", line, "Subprocess runs through the shell", "high" if dynamic else "low",
                "injection", "shell=True is used" + (" with a non-literal command." if dynamic else "."),
                "Shell metacharacters in the command can run extra programs.",
                "Pass a list of arguments and remove shell=True.", "security")
        if name in ("os.system", "os.popen") and node.args and not isinstance(node.args[0], ast.Constant):
            add("py-os-system", line, "Shell command built at runtime", "high", "injection",
                f"{name}() receives a non-literal command.", "This can allow command injection.",
                "Use subprocess.run with an argument list.", "security")
        if name in ("pickle.load", "pickle.loads", "dill.loads", "marshal.loads"):
            add("py-unsafe-deserialization", line, "Unsafe deserialization", "medium", "deserialization",
                f"{name}() can execute code while loading.", "Loading untrusted data can compromise the host.",
                "Use JSON or verify the data comes from a trusted source.", "security")
        if name == "yaml.load" and "Loader" not in kw and len(node.args) < 2:
            add("py-yaml-load", line, "yaml.load without a safe loader", "high", "deserialization",
                "yaml.load is called without specifying a Loader.", "Unsafe loaders can construct arbitrary objects.",
                "Use yaml.safe_load.", "security")
        if false(kw.get("verify")) and name.split(".")[0] in ("requests", "httpx", "session", "client"):
            add("py-tls-disabled", line, "TLS certificate verification disabled", "high", "transport",
                "verify=False disables certificate checks.", "Traffic can be intercepted.",
                "Remove verify=False and configure a CA bundle if needed.", "security")
        if name in ("hashlib.md5", "hashlib.sha1") and not false(kw.get("usedforsecurity")):
            add("py-weak-hash", line, f"Weak hash function ({name.split('.')[1]})", "medium", "cryptography",
                "This hash is broken for security purposes.",
                "It is unsafe for passwords or signatures; non-security checksums are fine.",
                "Use SHA-256, or bcrypt/argon2 for passwords.", "security", "medium")
        if name.endswith("jwt.decode") or name == "jwt.decode":
            opts = kw.get("options")
            if false(kw.get("verify")) or (opts is not None and "'verify_signature', value=False" in ast.dump(opts)) or (
                opts is not None and re.search(r"verify_signature['\"]?\s*:\s*False", ast.unparse(opts))):
                add("py-jwt-unverified", line, "JWT signature verification disabled", "critical", "authentication",
                    "The token is decoded without verifying its signature.", "Anyone can forge tokens.",
                    "Verify the signature with a key and an explicit algorithms list.", "security")
        if name.endswith(".run") and true(kw.get("debug")):
            add("py-flask-debug", line, "Web server started in debug mode", "high", "configuration",
                "debug=True is passed to run().", "The interactive debugger allows remote code execution.",
                "Disable debug mode outside local development.", "security")
        if kw.get("allow_origins") is not None and "'*'" in ast.unparse(kw["allow_origins"]):
            add("cors-wildcard", line, "CORS allows every origin", "medium", "configuration",
                "allow_origins contains '*'.", "Any website can call this API from a browser.",
                "List the exact origins you trust.", "security")
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("execute", "executemany", "executescript", "raw", "text") and node.args:
            arg = node.args[0]
            literal = _dynamic_string(arg)
            variable = isinstance(arg, ast.Name) and arg.id in self.sql_vars
            if (literal and SQL_RE.search(literal)) or variable:
                add("py-sql-injection", line, "Possible SQL injection", "high", "injection",
                    "A SQL statement is assembled from variables before being executed.",
                    "If a value is user-controlled, an attacker can change the query.",
                    "Use parameterised queries: execute(sql, params).", "security", "medium")
        if name == "open" and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id in ("filename", "user_path", "file_name"):
            add("py-path-from-variable", line, "File path taken directly from a variable", "low", "input",
                f"open() receives '{node.args[0].id}'.", "If user-controlled, it may allow reading other files.",
                "Resolve the path and confirm it stays inside an allowed directory.", "security", "low")
        self.generic_visit(node)


# --------------------------------------------------------------------------- JavaScript / TypeScript

# Line patterns used only when the JavaScript or TypeScript grammar cannot be loaded.
# (rule, pattern on code without comments and strings, title, severity, category, kind, description, why, fix)
JS_FALLBACK_RULES = (
    ("js-eval", r"(?<![\w.])eval\s*\(\s*(?![\s)])", "Dynamic eval() call", "high", "injection", "security",
     "eval runs a runtime string as code.", "User input reaching eval allows script execution.", "Use JSON.parse or explicit logic."),
    ("js-new-function", r"\bnew\s+Function\s*\(", "new Function() constructor", "high", "injection", "security",
     "Code is compiled from strings.", "It carries the same risk as eval.", "Replace with regular functions."),
    ("js-inner-html", r"\.(?:inner|outer)HTML\s*=(?!=)\s*[A-Za-z_$(]", "Dynamic HTML assignment", "medium", "xss", "security",
     "HTML receives a non-literal value.", "Unescaped user data here causes cross-site scripting.", "Use textContent, or sanitise the HTML."),
    ("react-dangerous-html", r"\bdangerouslySetInnerHTML\s*=", "dangerouslySetInnerHTML", "medium", "xss", "security",
     "Raw HTML is injected into a React element.", "Unsanitised content causes cross-site scripting.", "Sanitise the HTML or render it as text."),
    ("js-debugger", r"(?<![\w.])debugger\s*;?\s*$", "debugger statement", "medium", "practice", "quality",
     "A debugger statement is left in the code.", "It pauses execution when dev tools are open.", "Remove it."),
    ("js-empty-catch", r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}", "Empty catch block", "medium", "runtime", "quality",
     "Errors are caught and ignored.", "Failures become invisible.", "Handle or log the error, or comment why it is safe to ignore."),
    ("js-var", r"(?<![\w.$])var\s+[A-Za-z_$\[{]", "'var' declaration", "info", "practice", "quality",
     "var is function-scoped and hoisted.", "It causes surprising behaviour in blocks and closures.", "Use const, or let if the value changes."),
    ("js-loose-equality", r"(?<![=!<>])(?:==|!=)(?!=)(?!\s*null\b)", "Loose equality", "low", "logic", "quality",
     "Loose equality converts types before comparing.", "It can make unequal values match.", "Use === or !== instead."),
    ("js-console-log", r"\bconsole\.log\s*\(", "console.log left in code", "info", "practice", "quality",
     "Debug output is printed.", "It can leak data and clutters the console.", "Remove it or use a logger."),
)


def _js_fallback_rules(c: Collector, language: str, content: str):
    code = fallback_parser.mask(content, language)
    for rule, pattern, title, severity, category, kind, description, why, fix in JS_FALLBACK_RULES:
        for match in re.finditer(pattern, code, re.M):
            c.add(rule, code.count("\n", 0, match.start()) + 1, title, severity, category, description, why, fix, kind, "medium")


def _js_rules(c: Collector, path: str, language: str, content: str):
    tree = parse_tree(path, language, content)
    if tree is None:
        _js_fallback_rules(c, language, content)
        return
    identifiers: Counter = Counter()
    declared: list[tuple[str, int, str]] = []
    jsx = False
    for node in walk(tree.root_node):
        if not node.is_named:
            continue
        t, line = node.type, node.start_point[0] + 1
        if t in ("identifier", "type_identifier", "shorthand_property_identifier",
                 "shorthand_property_identifier_pattern"):
            identifiers[text_of(node)] += 1
        elif t.startswith("jsx_"):
            jsx = True
        if t == "import_clause":
            for sub in walk(node):
                if sub.type == "import_specifier":
                    local = sub.child_by_field_name("alias") or sub.child_by_field_name("name")
                    declared.append((text_of(local), line, "import"))
                elif sub.type == "identifier" and sub.parent.type in ("import_clause", "namespace_import"):
                    declared.append((text_of(sub), line, "import"))
        elif t == "variable_declarator":
            name = node.child_by_field_name("name")
            declaration = node.parent
            exported = declaration is not None and declaration.parent is not None and declaration.parent.type == "export_statement"
            top_script = declaration is not None and declaration.parent is not None and declaration.parent.type == "program"
            if name is not None and name.type == "identifier" and not exported:
                has_modules = re.search(r"(?m)^\s*(import|export)\b|module\.exports|require\(", content)
                if not top_script or has_modules:
                    declared.append((text_of(name), line, "variable"))
        elif t == "variable_declaration":
            c.add("js-var", line, "'var' declaration", "info", "practice",
                  "var is function-scoped and hoisted.", "It causes surprising behaviour in blocks and closures.",
                  "Use const, or let if the value changes.")
        elif t == "binary_expression":
            op = text_of(node.child_by_field_name("operator"))
            right = text_of(node.child_by_field_name("right"))
            if op in ("==", "!=") and right != "null":
                c.add("js-loose-equality", line, f"Loose equality '{op}'", "low", "logic",
                      "Loose equality converts types before comparing.", "It can make unequal values match.",
                      f"Use '{op}=' instead.")
        elif t == "debugger_statement":
            c.add("js-debugger", line, "debugger statement", "medium", "practice",
                  "A debugger statement is left in the code.", "It pauses execution when dev tools are open.",
                  "Remove it.")
        elif t == "catch_clause":
            body = node.child_by_field_name("body")
            if body is not None and not body.named_children:
                c.add("js-empty-catch", line, "Empty catch block", "medium", "runtime",
                      "Errors are caught and ignored.", "Failures become invisible.",
                      "Handle or log the error, or comment why it is safe to ignore.")
        elif t == "await_expression":
            p = node.parent
            while p is not None and p.type not in ("function_declaration", "arrow_function", "method_definition", "function_expression"):
                if p.type in ("for_statement", "for_in_statement", "while_statement"):
                    if "await" not in text_of(p).split("(")[0]:
                        c.add("js-await-in-loop", line, "await inside a loop", "low", "performance",
                              "Each iteration waits for the previous one.",
                              "Independent requests could run concurrently.",
                              "If order does not matter, collect promises and use Promise.all.", confidence="medium")
                    break
                p = p.parent
        elif t in ("call_expression", "new_expression"):
            fn = text_of(node.child_by_field_name("function") or node.child_by_field_name("constructor"))
            args = node.child_by_field_name("arguments")
            first = args.named_children[0] if args is not None and args.named_children else None
            dynamic = first is not None and first.type != "string" and not (
                first.type == "template_string" and "${" not in text_of(first))
            if fn == "eval" and dynamic:
                c.add("js-eval", line, "Dynamic eval() call", "high", "injection", "eval runs a runtime string as code.",
                      "User input reaching eval allows script execution.", "Use JSON.parse or explicit logic.", "security")
            elif fn == "Function" and t == "new_expression":
                c.add("js-new-function", line, "new Function() constructor", "high", "injection",
                      "Code is compiled from strings.", "It carries the same risk as eval.",
                      "Replace with regular functions.", "security")
            elif fn == "document.write":
                c.add("js-document-write", line, "document.write", "medium", "xss", "Raw HTML is written to the page.",
                      "It can introduce cross-site scripting and blocks rendering.", "Use DOM APIs.", "security")
            elif fn == "console.log":
                c.add("js-console-log", line, "console.log left in code", "info", "practice",
                      "Debug output is printed.", "It can leak data and clutters the console.",
                      "Remove it or use a logger.")
            elif re.search(r"(^|\.)(exec|execSync)$", fn) and dynamic and re.search(r"child_process", content) and first.type in ("template_string", "binary_expression", "identifier"):
                c.add("js-command-injection", line, "Shell command built at runtime", "high", "injection",
                      "A non-literal command is executed by a shell.", "This can allow command injection.",
                      "Use execFile or spawn with an argument array.", "security", "medium")
            elif re.search(r"\.(query|execute|raw|\$queryRawUnsafe|\$executeRawUnsafe)$", fn) and dynamic:
                value = text_of(first)
                if SQL_RE.search(value) and (first.type == "binary_expression" or "${" in value):
                    c.add("js-sql-injection", line, "Possible SQL injection", "high", "injection",
                          "A SQL statement is assembled from variables before being executed.",
                          "If a value is user-controlled, an attacker can change the query.",
                          "Use placeholders and pass values separately.", "security", "medium")
            elif fn.endswith("localStorage.setItem") and first is not None and re.search(r"(?i)token|jwt|password|secret", text_of(first)):
                c.add("js-token-localstorage", line, "Sensitive value stored in localStorage", "medium", "exposure",
                      "A token or secret is saved in localStorage.", "Any injected script can read it.",
                      "Prefer HttpOnly cookies.", "security", "medium")
            elif fn == "cors" and (first is None):
                c.add("cors-wildcard", line, "CORS allows every origin", "medium", "configuration",
                      "cors() is used with default settings.", "Any website can call this API from a browser.",
                      "Pass an explicit origin list.", "security", "medium")
        elif t == "assignment_expression":
            left = text_of(node.child_by_field_name("left"))
            right = node.child_by_field_name("right")
            if left.endswith((".innerHTML", ".outerHTML")) and right is not None and right.type != "string" and not (
                right.type == "template_string" and "${" not in text_of(right)):
                c.add("js-inner-html", line, "Dynamic HTML assignment", "medium", "xss",
                      f"{left.split('.')[-1]} receives a non-literal value.",
                      "Unescaped user data here causes cross-site scripting.",
                      "Use textContent, or sanitise the HTML.", "security", "medium")
        elif t == "jsx_attribute":
            if node.children and text_of(node.children[0]) == "dangerouslySetInnerHTML":
                c.add("react-dangerous-html", line, "dangerouslySetInnerHTML", "medium", "xss",
                      "Raw HTML is injected into a React element.", "Unsanitised content causes cross-site scripting.",
                      "Sanitise the HTML or render it as text.", "security", "medium")
        elif t == "pair":
            key = text_of(node.child_by_field_name("key"))
            value = text_of(node.child_by_field_name("value"))
            if key == "rejectUnauthorized" and value == "false":
                c.add("js-tls-disabled", line, "TLS certificate verification disabled", "high", "transport",
                      "rejectUnauthorized is false.", "Traffic can be intercepted.", "Remove this option.", "security")
            if key == "origin" and value in ("'*'", '"*"'):
                c.add("cors-wildcard", line, "CORS allows every origin", "medium", "configuration",
                      "origin is '*'.", "Any website can call this API from a browser.",
                      "List the exact origins you trust.", "security", "medium")

    # An identifier that appears only at its declaration is never used.
    for name, line, what in declared:
        if identifiers[name] == 1 and not name.startswith("_") and not (name == "React" and jsx):
            c.add(f"js-unused-{what}", line, f"Unused {what} '{name}'", "low", "unused",
                  f"'{name}' is declared but never referenced in this file.",
                  "It adds noise and may indicate a mistake.", "Remove it or use it.", confidence="medium")


# --------------------------------------------------------------------------- generic and cross-file

def _generic_rules(c: Collector, content: str, language: str):
    if len(c.lines) > 600:
        c.add("large-file", 1, f"Large file ({len(c.lines)} lines)", "info", "practice",
              "This file is very long.", "Large files usually mix several responsibilities.",
              "Split it into focused modules.")
    for number, text in enumerate(c.lines, 1):
        marker = re.search(r"(?:#|//|/\*|--)\s*(TODO|FIXME|HACK|XXX)\b", text)
        if marker:
            c.add("todo-comment", number, f"{marker.group(1)} comment", "info", "practice",
                  "Unfinished work is marked in a comment.", "It may point to missing behaviour.",
                  "Resolve it or track it in your issue system.")
        if language in ("C", "C++") and re.search(r"(?<![\w.])(gets|strcpy|strcat|sprintf)\s*\(", text) and not text.lstrip().startswith(("//", "*")):
            c.add("c-unsafe-function", number, "Unbounded C string function", "high", "memory",
                  "This function does not check the destination size.", "It can overflow buffers.",
                  "Use fgets, strncpy/strlcpy or snprintf.", "security", "medium")


def analyze_file(path: str, language: str, content: str, parsed: ParsedFile) -> list[dict]:
    c = Collector(path, content)
    for error in parsed.syntax_errors[:5]:
        sure = error["confirmed"]
        c.add("syntax-error", error["line"], "Syntax error" if sure else "Possible syntax problem",
              "high" if sure else "low", "syntax", f"Parser reported: {error['message']}.",
              "Code that does not parse cannot run." if sure else
              "The parser could not understand this section. Newer language features can cause false positives.",
              "Check the syntax at this line.", confidence="high" if sure else "low")
    if language == "Python":
        try:
            tree = ast.parse(content)
            PythonRules(c, tree).run()
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            pass
    elif language in JS:
        _js_rules(c, path, language, content)
    if language:
        _generic_rules(c, content, language)
    return c.findings


def find_duplicates(files: dict[str, tuple[str, str]], window: int = 10, limit: int = 25) -> list[dict]:
    """files: path -> (language, content). Reports identical blocks of `window` meaningful lines."""
    seen: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for path, (language, content) in files.items():
        if language in ("", "HTML", "CSS", "SCSS", "Sass", "Less", "SQL"):
            continue
        meaningful = []
        for number, line in enumerate(content.split("\n"), 1):
            s = " ".join(line.split())
            if len(s) < 3 or s.startswith(("#", "//", "*", "/*", "import ", "from ", "using ")):
                continue
            meaningful.append((number, s))
        for i in range(len(meaningful) - window + 1):
            block = "\n".join(s for _, s in meaningful[i : i + window])
            if len(block) < 220:
                continue
            seen[hashlib.sha1(block.encode(), usedforsecurity=False).hexdigest()].append((path, meaningful[i][0], meaningful[i + window - 1][0]))
    findings: list[dict] = []
    covered: dict[str, int] = {}
    for places in sorted(seen.values(), key=lambda p: (p[0][0], p[0][1])):
        if len(places) < 2:
            continue
        first, second = places[0], places[1]
        if first[0] == second[0] and second[1] <= first[2]:
            continue
        if first[1] <= covered.get(first[0], 0):
            covered[first[0]] = max(covered[first[0]], first[2])
            continue
        covered[first[0]] = first[2]
        findings.append(
            make_finding(
                rule="duplicate-code", title="Duplicated code block", severity="low", path=first[0],
                line=first[1], end_line=first[2], category="duplication", confidence="high",
                description=f"At least {window} lines starting here also appear in {second[0]} at line {second[1]}.",
                why="Fixes must be repeated in every copy, and copies drift apart.",
                fix="Move the shared logic into one function or module.",
            )
        )
        if len(findings) >= limit:
            break
    return findings
