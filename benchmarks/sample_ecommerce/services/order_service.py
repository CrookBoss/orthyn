"""Order management service.

Owns the order lifecycle: creation, status updates, and payment coordination
with :class:`services.payment_service.PaymentService`. Also collaborates with
the user repository to resolve customer information.
"""

from repositories.user_repo import UserRepository
from services.payment_service import PaymentService


class OrderService:
    """Service that manages orders and delegates payment processing."""

    def __init__(self, payment_service: PaymentService) -> None:
        self._payment_service = payment_service
        self._user_repo = UserRepository()

    def place_order(self, order_id: int, amount: float) -> bool:
        """Create an order and trigger its payment flow."""
        return self._payment_service.process_payment(order_id, amount)

    def mark_paid(self, order_id: int) -> None:
        """Mark the order with ``order_id`` as paid."""
        pass

    def resolve_user(self, user_id: int):
        """Look up a user through the repository layer."""
        return self._user_repo.find_by_id(user_id)