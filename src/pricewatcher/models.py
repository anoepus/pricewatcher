"""The data the app works with, as plain dataclasses."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass
class ScrapedProduct:
    """What we managed to read from a product page."""

    title: str
    price: Decimal
    currency: str


@dataclass
class Product:
    """A product we are watching, as stored in the database."""

    id: int
    url: str
    title: str
    currency: str
    target_price: Decimal | None


@dataclass
class PricePoint:
    """One price we saw for a product at a given time."""

    price: Decimal
    checked_at: datetime
