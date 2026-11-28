"""Behaviour when compiled extensions cannot be loaded, as under Windows Application Control.

Blocking is simulated by making the import raise the same ImportError Windows produces. The tests run
the real fallback code; they do not need (or change) any system policy.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import code_parser, fallback_parser, static_analysis
from tests.conftest import analyse, upload

BACKEND = Path(__file__).resolve().parents[1]
BLOCKED = "DLL load failed while importing _binding: An Application Control policy has blocked this file."


def block_modules(monkeypatch, *names: str):
    real = code_parser.import_module

    def fake(name, *args):
        if name in names:
            raise ImportError(BLOCKED)
        return real(name, *args)

    monkeypatch.setattr(code_parser, "import_module", fake)
    code_parser.reset_parsers()  # forget grammars loaded before the block


@pytest.fixture(autouse=True)
def _fresh_parsers():
    code_parser.reset_parsers()
    yield
    code_parser.reset_parsers()


CASES = [
    ("a.py", "Python", "def add(a, b):\n    return a + b\n"),
    ("a.js", "JavaScript", "const add = (a, b) => a + b;\n"),
    ("a.ts", "TypeScript", "export function add(a: number) { return a }\n"),
    ("A.java", "Java", "class A { int add(int a) { return a; } }"),
    ("a.c", "C", "int add(int a) { return a; }"),
    ("a.cpp", "C++", "int add(int a) { return a; }"),
    ("a.go", "Go", "package a\nfunc add(a int) int { return a }"),
    ("a.rs", "Rust", "fn add(a: i32) -> i32 { a }"),
    ("a.rb", "Ruby", "def add(a)\n  a\nend"),
    ("a.php", "PHP", "<?php function add($a) { return $a; }"),
    ("A.cs", "C#", "class A { int add(int a) { return a; } }"),
]


@pytest.mark.parametrize("path,language,code", CASES)
def test_every_language_works_without_tree_sitter(monkeypatch, path, language, code):
    block_modules(monkeypatch, "tree_sitter")
    parsed = code_parser.parse_file(path, language, code)
    assert parsed.parsed and parsed.engine == "fallback"
    assert "add" in [s.name for s in parsed.symbols]
    assert not parsed.syntax_errors


def test_one_blocked_grammar_affects_only_that_language(monkeypatch):
    block_modules(monkeypatch, "tree_sitter_c_sharp")
    csharp = code_parser.parse_file("A.cs", "C#", "class A { int add(int a) { return a; } }")
    java = code_parser.parse_file("A.java", "Java", "class A { int add(int a) { return a; } }")
    assert csharp.engine == "fallback" and "add" in [s.name for s in csharp.symbols]
    assert java.engine == "tree-sitter"
    assert list(code_parser.unavailable_grammars()) == ["csharp"]
    assert "Application Control" in code_parser.unavailable_grammars()["csharp"]


def test_failed_grammar_is_only_tried_once(monkeypatch):
    attempts = []

    def fake(name, *args):
        attempts.append(name)
        raise ImportError(BLOCKED)

    monkeypatch.setattr(code_parser, "import_module", fake)
    for _ in range(3):
        code_parser.parse_file("A.cs", "C#", "class A {}")
    assert len(attempts) == 1


CSHARP = '''using System;
using System.Collections.Generic;

namespace Demo;

/// <summary>Handles orders.</summary>
[ApiController]
public sealed class OrderService : BaseService
{
    private readonly string _pattern = @"brace { ""quoted"" }";
    public string Name => _name;

    public OrderService(string name) : base(name)
    {
        _name = name;
    }

    // if (x) { not code }
    [HttpGet("{id}")]
    public async Task<List<Order>> GetOrdersAsync(int id, CancellationToken token = default)
    {
        var list = new List<Order>() { };
        for (int i = 0; i < id; i++)
        {
            foreach (var order in Source())
            {
                if (order != null && order.Id > 0) list.Add(order);
            }
        }
        using (var stream = Open()) { stream.Read(); }
        Console.WriteLine($"done {id} }}");
        return list;
    }

    public int Fact(int n) => n < 2 ? 1 : n * Fact(n - 1);
}
'''


def test_csharp_fallback_details():
    parsed = fallback_parser.parse("OrderService.cs", "C#", CSHARP)
    found = {s.name: s for s in parsed.symbols}
    assert set(found) == {"OrderService", "GetOrdersAsync", "Fact"} and len(parsed.symbols) == 4
    assert [s.kind for s in parsed.symbols] == ["class", "method", "method", "method"]
    orders = found["GetOrdersAsync"]
    assert orders.parent == "OrderService" and (orders.start_line, orders.end_line) == (19, 33)
    assert orders.loop_depth == 2 and orders.complexity >= 5
    assert "Source" in orders.calls and "list.Add" in orders.calls
    assert found["Fact"].recursive
    assert parsed.symbols[0].end_line == 36
    assert [i["module"] for i in parsed.imports] == ["System", "System.Collections.Generic"]


@pytest.mark.parametrize("path,language,code,expected", [
    ("a.go", "Go", 'package a\nimport (\n\t"fmt"\n)\ntype T struct { n int }\nfunc (t *T) Show() { fmt.Println("}") }\n', {"T", "Show"}),
    ("a.rs", "Rust", "struct S;\nimpl<'a> S {\n    fn br(c: char) -> bool { c == '{' }\n}\nfn main() {}\n", {"S", "br", "main"}),
    ("a.cpp", "C++", "#define B {\nclass T { public: T() : a(0) {} int get() const { return a; } };\nint T::two() { return 2; }\n", {"T", "get", "T::two"}),
    ("a.js", "JavaScript", "const re = /[{]/;\nclass A { go() { return `}${1}`; } }\nexport const f = useCallback(async (x) => { await x(); }, []);\n", {"A", "go", "f"}),
    ("a.rb", "Ruby", "module Shop\n  class Cart\n    def total(items)\n      items.each do |i|\n      end\n    end\n  end\nend\n", {"Shop", "Cart", "total"}),
    ("bad.py", "Python", "class A:\n    def ok(self):\n        pass\n\ndef broken(:\n    pass\n", {"A", "ok", "broken"}),
])
def test_fallback_handles_tricky_code(path, language, code, expected):
    assert expected <= {s.name for s in fallback_parser.parse(path, language, code).symbols}


@pytest.mark.parametrize("language", sorted(code_parser.LANGUAGE_TO_GRAMMAR))
def test_fallback_never_fails_on_malformed_input(language):
    for code in ("", "{{{{", "}}}}", '"unterminated', "/* open", "def (", "class", "=>=>=>", "\x00\udcff" * 3):
        fallback_parser.parse("x", language, code)


def test_javascript_rules_still_run_without_grammar(monkeypatch):
    block_modules(monkeypatch, "tree_sitter_javascript")
    code = "var a = 1;\nif (a == 2) { eval(a + '') }\nel.innerHTML = a;\ntry { go() } catch (e) {}\n// eval(commented)\n"
    findings = static_analysis.analyze_file("a.js", "JavaScript", code, code_parser.parse_file("a.js", "JavaScript", code))
    assert {"js-var", "js-loose-equality", "js-eval", "js-inner-html", "js-empty-catch"} <= {f["rule"] for f in findings}
    assert [f["line"] for f in findings if f["rule"] == "js-eval"] == [2]


def test_project_analysis_completes_with_a_blocked_grammar(monkeypatch, client):
    block_modules(monkeypatch, "tree_sitter_c_sharp")
    project_id = upload(client, {"Api/Program.cs": CSHARP, "app/main.py": "def run():\n    return 1\n"}).json()["id"]
    state = analyse(client, project_id)
    assert state["status"] == "completed_with_warnings"
    result = client.get(f"/api/projects/{project_id}/analysis").json()
    assert {"GetOrdersAsync", "run"} <= {s["name"] for s in result["symbols"]}
    assert result["coverage"]["fallback_parsed"] == {"C#": 1}
    assert any("fallback parser" in w and "C#" in w for w in result["warnings"])
    assert result["coverage"]["failed_files"] == []


def test_one_crashing_file_does_not_stop_the_analysis(monkeypatch, client):
    real = code_parser.parse_file

    def explode(path, language, content):
        if path.endswith(".cs"):
            raise RuntimeError("parser crashed")
        return real(path, language, content)

    monkeypatch.setattr(code_parser, "parse_file", explode)
    project_id = upload(client, {"A.cs": "class A {}", "main.py": "def run():\n    return 1\n"}).json()["id"]
    analyse(client, project_id)
    result = client.get(f"/api/projects/{project_id}/analysis").json()
    assert result["coverage"]["failed_files"] == ["A.cs"]
    assert "run" in {s["name"] for s in result["symbols"]}


def test_pdf_export_reports_a_blocked_library(monkeypatch, client, project):
    monkeypatch.setitem(sys.modules, "app.services.report_pdf", None)
    response = client.get(f"/api/projects/{project}/report.pdf")
    assert response.status_code == 503 and "PDF export is unavailable" in response.json()["detail"]


# A fresh interpreter in which loading any compiled SQLAlchemy or Tree-sitter file fails, which is what
# an application control policy does. The pure-Python .py files stay loadable.
_BLOCKING_SCRIPT = r'''
import importlib.machinery as machinery, sys

real = machinery.ExtensionFileLoader.create_module
blocked = []

def create_module(self, spec):
    if spec.name.startswith(("sqlalchemy", "tree_sitter")):
        blocked.append(spec.name)
        raise ImportError("DLL load failed while importing %s: An Application Control policy has blocked this file." % spec.name)
    return real(self, spec)

machinery.ExtensionFileLoader.create_module = create_module

from app.compat import sqlalchemy_status
from app.database.session import SessionLocal, init_db
from app.main import app
from app.models.project import Project
from app.services.code_parser import parse_file
from sqlalchemy import select
from sqlalchemy.util import immutabledict

init_db()
with SessionLocal() as db:
    db.add(Project(owner_id="o", name="pure", meta={"a": [1]}))
    db.commit()
    assert db.scalars(select(Project).where(Project.name == "pure")).one().meta == {"a": [1]}
assert dict(immutabledict({"x": 1})) == {"x": 1}
assert "add" in [s.name for s in parse_file("A.cs", "C#", "class A { int add(int a) { return a; } }").symbols]
installed_compiled = bool(blocked) and any(m.startswith("sqlalchemy") for m in blocked)
print(sqlalchemy_status["mode"], installed_compiled)
'''


def _run(script: str, tmp_path, **env):
    environment = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/pure.db", **env}
    return subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=environment, capture_output=True, text=True, timeout=120)


def test_backend_runs_when_compiled_files_are_blocked(tmp_path):
    result = _run(_BLOCKING_SCRIPT, tmp_path, CODECLARITY_PURE_PYTHON="")
    assert result.returncode == 0, result.stderr
    mode, had_compiled = result.stdout.split()
    # With a pure-Python SQLAlchemy installation there is nothing to block.
    assert mode == ("pure-python" if had_compiled == "True" else "compiled")


def test_pure_python_mode_can_be_forced(tmp_path):
    script = ("from app.compat import sqlalchemy_status\nimport sqlalchemy.sql._cache_key_cy as m\n"
              "print(sqlalchemy_status['mode'], m.__file__.endswith('.py'))")
    result = _run(script, tmp_path, CODECLARITY_PURE_PYTHON="1")
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["pure-python", "True"]
