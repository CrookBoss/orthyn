"""Order management service.

Owns the order lifecycle: creation, status updates, and payment coordination
with :class:`services.payment_service.PaymentService`.
"""

from benchmarks.sample_ecommerce.services.payment_service import PaymentService


class OrderService:
    """Service that manages orders and delegates payment processing."""

    def __init__(self, payment_service: PaymentService) -> None:
        self._payment_service = payment_service

    def place_order(self, order_id: int, amount: float) -> bool:
        """Create an order and trigger its payment flow."""
        return self._payment_service.process_payment(order_id, amount)

    def mark_paid(self, order_id: int) -> None:
        """Mark the order with ``order_id`` as paid."""
        pass