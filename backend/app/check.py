"""Environment check:  python -m app.check

Reports which compiled modules load on this computer and what CodeClarity does about any that do not.
It only reads; it changes no settings.
"""

import importlib
import platform
import sys

from app.compat import sqlalchemy_status
from app.services.code_parser import GRAMMARS, parser_status

REQUIRED = ["pydantic_core", "fastapi", "uvicorn", "sqlalchemy", "httpx"]
OPTIONAL = {"reportlab.platypus": "PDF export", "psycopg": "PostgreSQL databases (SQLite does not need it)"}


def _try(name: str) -> str:
    try:
        importlib.import_module(name)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return ""


def main() -> int:
    print(f"Python {platform.python_version()} on {platform.platform()}\n")
    broken = 0
    print("Required")
    for name in REQUIRED:
        error = _try(name)
        broken += bool(error)
        print(f"  {'FAIL' if error else 'ok  '}  {name}" + (f"  {error}" if error else ""))
    print(f"\nSQLAlchemy mode: {sqlalchemy_status['mode']}")
    if sqlalchemy_status["reason"]:
        print(f"  reason: {sqlalchemy_status['reason']}")

    print("\nSource parsers")
    unavailable = parser_status()
    for grammar in GRAMMARS:
        reason = unavailable.get(grammar)
        print(f"  {'fallback' if reason else 'native  '}  {grammar}" + (f"  {reason}" if reason else ""))

    print("\nOptional")
    for name, purpose in OPTIONAL.items():
        error = _try(name)
        print(f"  {'FAIL' if error else 'ok  '}  {name}: {purpose}" + (f"  {error}" if error else ""))

    if broken:
        print("\nA required module cannot be loaded, so the backend will not start. If the message mentions an "
              "Application Control policy, ask whoever manages this computer to review the file named in it.")
    else:
        print("\nThe backend can run on this computer.")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
