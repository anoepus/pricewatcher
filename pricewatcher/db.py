"""Storing products and their prices in a local SQLite database.

Two tables: `products` (what we watch) and `prices` (every price we have seen).
Prices are stored as TEXT (str(Decimal)) so no precision is lost, and turned back
into Decimal when read. Because they are text, we never compare them in SQL
(MIN('899') would be bigger than MIN('1999')); we do that in Python instead.
"""

import os
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pricewatcher.models import PricePoint, Product, ScrapedProduct

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id           INTEGER PRIMARY KEY,
    url          TEXT NOT NULL UNIQUE,
    title        TEXT NOT NULL,
    currency     TEXT NOT NULL,
    target_price TEXT
);

CREATE TABLE IF NOT EXISTS prices (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    price      TEXT NOT NULL,
    checked_at TEXT NOT NULL
);
"""


# storing the database in the project folder is convenient for development, but not for a real user.
def database_path() -> Path:
    """Where the database lives: $PRICEWATCHER_DB if set, otherwise ~/.pricewatcher.db."""
    return Path(os.environ.get("PRICEWATCHER_DB", Path.home() / ".pricewatcher.db"))


def connect(path: Path | None = None) -> sqlite3.Connection:
    """Open the database and create the tables if they don't exist yet."""
    conn = sqlite3.connect(path or database_path())
    conn.row_factory = sqlite3.Row  # lets us read columns by name: row["title"]
    conn.execute("PRAGMA foreign_keys = ON")  # needed for ON DELETE CASCADE to work
    conn.executescript(SCHEMA)
    return conn


def add_product(
    conn: sqlite3.Connection, url: str, scraped: ScrapedProduct, target_price: Decimal | None
) -> int:
    """Save a new product and return its id."""
    with conn:  # commits when the block ends (or rolls back on an error)
        cursor = conn.execute(
            "INSERT INTO products (url, title, currency, target_price) VALUES (?, ?, ?, ?)",
            (url, scraped.title, scraped.currency, _to_text(target_price)),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def add_price(conn: sqlite3.Connection, product_id: int, price: Decimal) -> None:
    """Save a price we just saw for a product, with the current time in UTC."""
    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    with conn:
        conn.execute(
            "INSERT INTO prices (product_id, price, checked_at) VALUES (?, ?, ?)",
            (product_id, str(price), checked_at),
        )


def get_product(conn: sqlite3.Connection, product_id: int) -> Product | None:
    """Return the product with this id, or None if there is none."""
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    return _to_product(row) if row else None


def find_product_by_url(conn: sqlite3.Connection, url: str) -> Product | None:
    """Return the product with this URL, or None if we don't watch it yet."""
    row = conn.execute("SELECT * FROM products WHERE url = ?", (url,)).fetchone()
    return _to_product(row) if row else None


def list_products(conn: sqlite3.Connection) -> list[Product]:
    """Return all watched products, oldest first."""
    rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
    return [_to_product(row) for row in rows]


def get_prices(conn: sqlite3.Connection, product_id: int) -> list[PricePoint]:
    """Return all prices seen for a product, oldest first."""
    rows = conn.execute(
        "SELECT price, checked_at FROM prices WHERE product_id = ? ORDER BY checked_at, id",
        (product_id,),
    ).fetchall()
    return [
        PricePoint(
            price=Decimal(row["price"]), checked_at=datetime.fromisoformat(row["checked_at"])
        )
        for row in rows
    ]


def delete_product(conn: sqlite3.Connection, product_id: int) -> None:
    """Delete a product. Its prices are deleted too (ON DELETE CASCADE)."""
    with conn:
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))


def _to_product(row: sqlite3.Row) -> Product:
    """Turn a database row into a Product."""
    target = row["target_price"]
    return Product(
        id=row["id"],
        url=row["url"],
        title=row["title"],
        currency=row["currency"],
        target_price=Decimal(target) if target is not None else None,
    )


def _to_text(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None
