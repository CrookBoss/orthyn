"""Database models for the sample e-commerce project.

Defines the core data entities (User, Product, Order) used across the
application. This is the bottom-most layer in the architecture; it does not
import from any other application layer.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class User:
    """Represents a registered customer."""

    user_id: int
    email: str
    full_name: str
    created_at: datetime


@dataclass
class Product:
    """Represents a purchasable item in the catalog."""

    product_id: int
    name: str
    price: float
    stock_quantity: int


@dataclass
class Order:
    """Represents a customer order."""

    order_id: int
    user_id: int
    product_id: int
    quantity: int
    total_price: float
    status: str = "pending"
    created_at: Optional[datetime] = None