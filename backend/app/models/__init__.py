"""Import every model here so Alembic's autogenerate sees the full metadata."""

from app.models.user import User

__all__ = ["User"]
