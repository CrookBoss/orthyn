"""HTTP API route definitions for the checkout flow.

Exposes endpoints that orchestrate the frontend request through the service
layer. Must not reach directly into the repositories layer.
"""

from benchmarks.sample_ecommerce.repositories.user_repo import UserRepository  # architectural violation (2)
from benchmarks.sample_ecommerce.services.payment_service import PaymentService


class CheckoutRoutes:
    """Defines the checkout API endpoints."""

    def __init__(self, payment_service: PaymentService) -> None:
        self._payment_service = payment_service
        # Directly instantiated repository bypasses the services layer.
        self._user_repo = UserRepository()

    def create_checkout(self, user_id: int, amount: float) -> dict:
        """Handle a checkout request from the frontend."""
        user = self._user_repo.find_by_id(user_id)  # bypasses services layer
        if user is None:
            return {"error": "user not found"}
        success = self._payment_service.process_payment(1, amount)
        return {"checkout_id": 1, "paid": success}