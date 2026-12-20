"""Payment processing service.

Authorizes and captures payments for orders. Collaborates with
:class:`services.order_service.OrderService` to confirm payments.
"""

from benchmarks.sample_ecommerce.services.order_service import OrderService


class PaymentService:
    """Service that processes payments and notifies the order service."""

    def __init__(self, order_service: OrderService) -> None:
        self._order_service = order_service

    def process_payment(self, order_id: int, amount: float) -> bool:
        """Authorize and capture a payment for the given order."""
        if amount <= 0:
            return False
        self._order_service.mark_paid(order_id)
        return True