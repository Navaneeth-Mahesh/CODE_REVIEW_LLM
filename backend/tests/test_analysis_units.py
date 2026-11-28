import pytest

from app.core.security import redact
from app.services import architecture_analyzer as arch
from app.services import dsa_detector, static_analysis
from app.services.code_parser import parse_file
from app.services.dependency_analyzer import check_vulnerabilities, parse_manifests
from app.services.secret_scan import scan_secrets
from app.services.semgrep_runner import run_semgrep, semgrep_binary


def rules(path, language, code):
    return {f["rule"] for f in static_analysis.analyze_file(path, language, code, parse_file(path, language, code))}


@pytest.mark.parametrize(
    "path,language,code,name",
    [
        ("a.py", "Python", "def add(a, b):\n    return a + b\n", "add"),
        ("a.js", "JavaScript", "const add = (a, b) => a + b;\n", "add"),
        ("a.ts", "TypeScript", "export function add(a: number) { return a }\n", "add"),
        ("A.java", "Java", "class A { int add(int a) { return a; } }", "add"),
        ("a.c", "C", "int add(int a) { return a; }", "add"),
        ("a.cpp", "C++", "int add(int a) { return a; }", "add"),
        ("a.go", "Go", "package a\nfunc add(a int) int { return a }", "add"),
        ("a.rs", "Rust", "fn add(a: i32) -> i32 { a }", "add"),
        ("a.rb", "Ruby", "def add(a)\n  a\nend", "add"),
        ("a.php", "PHP", "<?php function add($a) { return $a; }", "add"),
        ("A.cs", "C#", "class A { int add(int a) { return a; } }", "add"),
    ],
)
def test_parsers_extract_functions(path, language, code, name):
    parsed = parse_file(path, language, code)
    assert name in [s.name for s in parsed.symbols]
    assert not parsed.syntax_errors


def test_python_syntax_error_is_confirmed():
    assert "syntax-error" in rules("a.py", "Python", "def f(:\n  pass\n")


def test_python_rules():
    code = ("import os, sys\nimport pickle\n\ndef g():\n    unused = 1\n\ndef f(x, acc=[]):\n    try:\n        eval(x)\n"
            "    except:\n        pass\n    sys.exit()\n    q = f'SELECT * FROM t WHERE a={x}'\n    db.execute(q)\n"
            "    return pickle.loads(x)\n")
    found = rules("a.py", "Python", code)
    assert {"py-unused-import", "py-mutable-default", "py-unused-variable", "py-eval", "py-bare-except",
            "py-swallowed-exception", "py-sql-injection", "py-unsafe-deserialization"} <= found


def test_safe_python_has_no_findings():
    code = "import sqlite3\n\n\ndef get(conn: sqlite3.Connection, name: str):\n    return conn.execute('SELECT * FROM t WHERE n = ?', (name,))\n"
    assert rules("a.py", "Python", code) == set()


def test_javascript_rules():
    code = ("import { used, unused } from './x';\nvar a = 1;\nif (used == 2) { eval(a + '') }\n"
            "el.innerHTML = a;\ntry { used() } catch (e) {}\ndb.query(`SELECT * FROM t WHERE id = ${a}`);\n")
    found = rules("a.js", "JavaScript", code)
    assert {"js-unused-import", "js-var", "js-loose-equality", "js-eval", "js-inner-html", "js-empty-catch",
            "js-sql-injection"} <= found


def test_jsx_imports_count_as_used():
    code = "import React from 'react';\nimport Card from './Card';\nexport default () => <Card />;\n"
    assert "js-unused-import" not in rules("a.tsx", "TypeScript", code)


def test_duplicates():
    block = "\n".join(f"    total_value_{i} = compute_something(value_{i}, other_{i})" for i in range(14))
    findings = static_analysis.find_duplicates({"a.py": ("Python", block), "b.py": ("Python", block)})
    assert len(findings) == 1 and "b.py" in findings[0]["description"]


def test_secrets_are_found_masked_and_redacted():
    code = "key = 'AIzaSyA1234567890abcdefghijklmnopqrstuv'\npassword = \"hunter2hunter2\"\nurl='postgres://u:p4ssw0rd@h/db'\n"
    findings = scan_secrets("app/config.py", code)
    assert len(findings) == 3
    assert all("hunter2" not in f["snippet"] and "AIza" not in f["snippet"] for f in findings)
    clean = redact(code)
    assert "AIza" not in clean and "hunter2" not in clean and "p4ssw0rd" not in clean
    assert clean.count("\n") == code.count("\n")


def test_placeholders_are_not_secrets():
    assert scan_secrets("a.py", "password = 'changeme'\napi_key = '${API_KEY}'\nsecret = os.environ['X']\n") == []


def test_dsa_requires_evidence():
    code = "def hello(name):\n    return 'hi ' + name\n"
    assert dsa_detector.detect("a.py", "Python", code, parse_file("a.py", "Python", code)) == []
    code = ("def search(a, t):\n    lo, hi = 0, len(a) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n"
            "        if a[mid] < t: lo = mid + 1\n        else: hi = mid - 1\n\n"
            "def walk(n):\n    return walk(n - 1) if n else 0\n")
    found = {h["concept"] for h in dsa_detector.detect("a.py", "Python", code, parse_file("a.py", "Python", code))}
    assert {"searching", "recursion"} <= found and "graph" not in found


def test_import_resolution_and_http_matching():
    files = {"api/main.py": "", "api/util/db.py": "", "web/src/a.ts": "", "web/src/lib/b.ts": "",
             "web/tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
    resolver = arch.Resolver(files)
    assert resolver.resolve("api/main.py", "Python", {"module": "util.db", "names": []}) == ["api/util/db.py"]
    assert resolver.resolve("web/src/a.ts", "TypeScript", {"module": "@/lib/b", "names": []}) == ["web/src/lib/b.ts"]
    assert resolver.resolve("web/src/a.ts", "TypeScript", {"module": "./lib/b", "names": []}) == ["web/src/lib/b.ts"]
    assert resolver.resolve("web/src/a.ts", "TypeScript", {"module": "react", "names": []}) == []
    routes = arch.find_routes("api/main.py", "Python", "@router.get('/users/{id}')\ndef u(id): ...\n")
    calls = arch.find_http_calls("web/src/a.ts", "TypeScript", "fetch(`/users/${id}`); fetch('/unknown')")
    edges = arch.match_calls(calls, routes)
    assert len(edges) == 1 and edges[0]["target"] == "api/main.py"


def test_manifests_and_osv_unavailable():
    deps, problems = parse_manifests({"requirements.txt": "flask==2.0.0\nrequests>=2\n", "package.json": "{bad"})
    assert [(d["name"], d["version"]) for d in deps] == [("flask", "2.0.0"), ("requests", "")]
    assert problems

    import httpx

    def fail(_request):
        raise httpx.ConnectError("offline")

    findings, status = check_vulnerabilities(deps, True, httpx.Client(transport=httpx.MockTransport(fail)))
    assert findings == [] and status["status"] == "unavailable"

    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"results": [{"vulns": [{"id": "GHSA-x"}]}]})))
    findings, status = check_vulnerabilities(deps, True, ok)
    assert len(findings) == 1 and status["status"] == "completed"


def test_semgrep_bundled_rules(settings):
    """Runs only when a real Semgrep is available (set SEMGREP_TEST_PATH)."""
    import os

    configured = settings.model_copy(update={"semgrep_path": os.environ.get("SEMGREP_TEST_PATH", "semgrep")})
    if not semgrep_binary(configured):
        pytest.skip("Semgrep is not installed")
    files = {
        "a.py": "from flask import request\n\ndef f():\n    p = request.args['p']\n    return open(p).read()\n",
        "b.js": "app.get('/x', (req, res) => { res.redirect(req.query.url); res.send(req.query.name) });\n",
    }
    findings, status = run_semgrep(files, configured)
    assert status["status"] == "completed", status
    assert {f["rule"] for f in findings} >= {"python-path-traversal", "js-open-redirect", "js-xss-response"}


def test_catch_all_routes_do_not_create_connections():
    routes = [{"method": "GET", "route": "/{full_path:path}", "path": "api/main.py", "line": 1}]
    calls = [{"method": "GET", "url": "/api${path}", "path": "web/a.ts", "line": 1}]
    assert arch.match_calls(calls, routes) == []


def test_example_connection_strings_are_not_critical():
    sample = scan_secrets("lib/engine.py", "url = 'postgresql://scott:tiger@localhost/test'\n")
    real = scan_secrets("lib/engine.py", "url = 'postgresql://svc:Zq8!kd02mfLs@db.internal.corp/prod'\n")
    assert sample[0]["severity"] == "low" and real[0]["severity"] == "critical"
