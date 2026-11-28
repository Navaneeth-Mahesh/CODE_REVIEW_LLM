"""CodeClarity backend."""

from app.compat import enable_sqlalchemy

# Must happen before any module imports SQLAlchemy.
enable_sqlalchemy()
