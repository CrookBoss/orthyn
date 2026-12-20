"""Frontend checkout UI layer.

Collects user input and calls the API layer. Must not import database
models directly.
"""

from api.routes import CheckoutRoutes  # legal: frontend -> api
from models.db_models import User  # architectural violation (1)


class CheckoutUI:
    """Frontend component that drives the checkout flow."""

    def __init__(self, routes: CheckoutRoutes) -> None:
        self._routes = routes

    def render_checkout(self, user_id: int, amount: float) -> None:
        """Render the checkout screen and submit the order."""
        # Architectural violation: frontend references a database model directly.
        user_model = User(user_id=user_id, email="", full_name="", created_at=None)
        print(f"Checking out for user {user_model.user_id}")
        result = self._routes.create_checkout(user_id, amount)
        print(result)
