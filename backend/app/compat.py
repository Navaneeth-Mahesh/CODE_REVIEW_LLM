"""Run without optional compiled extensions when the operating system refuses to load them.

Windows Application Control (and similar policies) can block individual ``.pyd`` files. SQLAlchemy
ships every compiled module together with the Python source it was built from, so it can run in pure
Python. Nothing here bypasses the policy: a blocked file stays blocked and is simply not used.

``enable_sqlalchemy()`` must run before anything imports SQLAlchemy; ``app/__init__.py`` does that.
Set ``CODECLARITY_PURE_PYTHON=1`` to force pure Python (useful for testing or to avoid the first
failed load attempt).
"""

import importlib
import importlib.machinery
import importlib.util
import logging
import os
import sys

log = logging.getLogger("codeclarity.compat")

# {"mode": "compiled" | "pure-python", "reason": str}
sqlalchemy_status: dict[str, str] = {"mode": "compiled", "reason": ""}


class _PureSQLAlchemyFinder:
    """Resolves SQLAlchemy's ``*_cy`` modules to their ``.py`` source instead of the extension."""

    def find_spec(self, fullname, path=None, target=None):
        if not (fullname.startswith("sqlalchemy.") and fullname.endswith("_cy")) or path is None:
            return None
        name = fullname.rsplit(".", 1)[1]
        for folder in path:
            source = os.path.join(folder, name + ".py")
            if os.path.isfile(source):
                loader = importlib.machinery.SourceFileLoader(fullname, source)
                return importlib.util.spec_from_file_location(fullname, source, loader=loader)
        return None


def _forget_sqlalchemy() -> None:
    for name in [m for m in sys.modules if m == "sqlalchemy" or m.startswith("sqlalchemy.")]:
        del sys.modules[name]


def _import_sqlalchemy() -> None:
    # Importing the ORM, the SQLite dialect and the cache-key module touches every compiled module.
    for name in ("sqlalchemy", "sqlalchemy.orm", "sqlalchemy.dialects.sqlite", "sqlalchemy.util._has_cython"):
        importlib.import_module(name)


def _use_pure_python(reason: str) -> None:
    _forget_sqlalchemy()
    if not any(isinstance(f, _PureSQLAlchemyFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _PureSQLAlchemyFinder())
    sqlalchemy_status.update(mode="pure-python", reason=reason)


def enable_sqlalchemy() -> dict[str, str]:
    if os.environ.get("CODECLARITY_PURE_PYTHON", "").strip().lower() in ("1", "true", "yes"):
        if "sqlalchemy" not in sys.modules:
            _use_pure_python("CODECLARITY_PURE_PYTHON is set")
            _import_sqlalchemy()
        return sqlalchemy_status
    try:
        _import_sqlalchemy()
    except (ImportError, OSError) as exc:
        if isinstance(exc, ModuleNotFoundError) and exc.name == "sqlalchemy":
            raise  # not installed at all
        reason = str(exc)
        log.warning("A compiled SQLAlchemy module could not be loaded (%s). Using pure Python.", reason)
        _use_pure_python(reason)
        _import_sqlalchemy()
    return sqlalchemy_status
