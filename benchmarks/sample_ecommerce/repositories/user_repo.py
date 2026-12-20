"""Data access layer for user-related entities.

Persists and retrieves :class:`models.db_models.User` instances. This layer
sits above ``models`` and below ``services``.
"""

from benchmarks.sample_ecommerce.models.db_models import User


class UserRepository:
    """Repository that handles CRUD operations for :class:`User`."""

    def __init__(self) -> None:
        self._users: dict[int, User] = {}

    def save(self, user: User) -> None:
        """Persist a :class:`User` instance in memory."""
        self._users[user.user_id] = user

    def find_by_id(self, user_id: int) -> User | None:
        """Return the :class:`User` with the given id, or ``None`` if missing."""
        return self._users.get(user_id)

    def find_by_email(self, email: str) -> User | None:
        """Return the first :class:`User`` matching ``email``."""
        for user in self._users.values():
            if user.email == email:
                return user
        return None