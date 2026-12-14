"""The command-line interface: `pricewatcher add`, `list`, `remove`, `history` and `check`.

`pyproject.toml` has `pricewatcher = "pricewatcher.cli:app"` under
[project.scripts], so after installing, the `pricewatcher` command runs `app`.

This file only talks to the user. The real work happens in scraper.py and db.py.
Every expected error ends in a short red message and exit code 1, never a traceback.
"""

import sqlite3
import time
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from pricewatcher import db, scraper
from pricewatcher.models import PricePoint, Product

# load environment variables from the .env file in the project root, if it exists.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

app = typer.Typer(
    help="Watch product prices on web shops and see when they drop.",
    no_args_is_help=True,
)
console = Console()
error_console = Console(stderr=True)


@app.command()
def add(
    url: Annotated[str, typer.Argument(help="Link to the product page.")],
    target: Annotated[
        str | None, typer.Option(help="Tell me when the price is at or below this, e.g. 1999.")
    ] = None,
) -> None:
    """Start watching a product."""
    if not url.startswith(("http://", "https://")):
        fail("The URL must start with http:// or https://")
    target_price = parse_target(target) if target is not None else None

    with closing(open_database()) as conn:
        existing = db.find_product_by_url(conn, url)
        if existing:
            fail(f"You are already watching this product (#{existing.id}).")

        with console.status("Fetching the product page..."):
            try:
                scraped = scraper.get_product(url)
            except scraper.ScraperError as error:
                fail(str(error))

        product_id = db.add_product(conn, url, scraped, target_price)
        db.add_price(conn, product_id, scraped.price)

    price = format_price(scraped.price, scraped.currency)
    console.print(f'[green]✔[/green] Added #{product_id} "{escape(scraped.title)}": {price}')
    if target_price is not None and scraped.price <= target_price:
        console.print("[yellow]The price is already at or below your target.[/yellow]")


@app.command("list")
def list_products() -> None:
    """Show all watched products and their prices."""
    with closing(open_database()) as conn:
        products = db.list_products(conn)
        if not products:
            console.print("No products yet. Add one with: pricewatcher add URL")
            return

        table = Table()
        table.add_column("#", justify="right")
        table.add_column("Product", max_width=40)
        table.add_column("Now", justify="right")
        table.add_column("Lowest", justify="right")
        table.add_column("Target", justify="right")
        table.add_column("Change", justify="right")

        for product in products:
            prices = db.get_prices(conn, product.id)
            now = prices[-1].price if prices else None
            lowest = min(point.price for point in prices) if prices else None
            table.add_row(
                str(product.id),
                escape(product.title),
                format_price(now, product.currency),
                format_price(lowest, product.currency),
                format_price(product.target_price, product.currency),
                format_change(prices),
            )

    console.print(table)


@app.command()
def remove(
    product_id: Annotated[int, typer.Argument(help="The # shown by `pricewatcher list`.")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Don't ask for confirmation.")] = False,
) -> None:
    """Stop watching a product and delete its price history."""
    with closing(open_database()) as conn:
        product = db.get_product(conn, product_id)
        if product is None:
            fail(f"No product #{product_id}. See `pricewatcher list`.")
        if not yes and not typer.confirm(f'Remove "{product.title}" and its price history?'):
            console.print("Nothing was removed.")
            return
        db.delete_product(conn, product_id)

    console.print(f'[green]✔[/green] Removed "{escape(product.title)}"')


@app.command()
def history(
    product_id: Annotated[int, typer.Argument(help="The # shown by `pricewatcher list`.")],
    limit: Annotated[
        int, typer.Option("--limit", "-n", min=1, help="How many of the newest prices to show.")
    ] = 20,
) -> None:
    """Show every price we have seen for one product."""
    with closing(open_database()) as conn:
        product = db.get_product(conn, product_id)
        if product is None:
            fail(f"No product #{product_id}. See `pricewatcher list`.")
        prices = db.get_prices(conn, product_id)

    if not prices:
        console.print(f'No prices for "{escape(product.title)}" yet. Run: pricewatcher check')
        return

    table = Table(title=escape(product.title))
    table.add_column("Checked")
    table.add_column("Price", justify="right")
    table.add_column("")  # ▼ / ▲ compared with the check before

    # Loop over *all* prices, so even the oldest row we show is compared with the one before it.
    rows: list[tuple[str, str, str]] = []
    for number, point in enumerate(prices):
        previous = prices[number - 1].price if number > 0 else None
        if previous is None or point.price == previous:
            arrow = ""
        elif point.price < previous:
            arrow = "[green]▼[/green]"
        else:
            arrow = "[red]▲[/red]"
        checked = point.checked_at.astimezone().strftime("%Y-%m-%d %H:%M")  # UTC -> local time
        rows.append((checked, format_price(point.price, product.currency), arrow))

    for row in rows[-limit:]:  # only the newest `limit` rows
        table.add_row(*row)
    console.print(table)

    shown = [point.price for point in prices[-limit:]]
    lowest = format_price(min(point.price for point in prices), product.currency)
    highest = format_price(max(point.price for point in prices), product.currency)
    console.print(f"{sparkline(shown)}  lowest {lowest} · highest {highest} · {len(prices)} checks")
    if len(prices) > limit:
        console.print(f"Showing the newest {limit}. Use --limit to see more.")


@app.command()
def check(
    quiet: Annotated[
        bool, typer.Option("--quiet", "-q", help="Only print alerts and errors (for cron).")
    ] = False,
) -> None:
    """Fetch the current price of every product and tell me if it dropped."""
    with closing(open_database()) as conn:
        products = db.list_products(conn)
        if not products:
            if not quiet:
                console.print("No products yet. Add one with: pricewatcher add URL")
            return

        failed = 0
        for number, product in enumerate(products):
            if number > 0:
                # Be polite: wait between requests so we don't hammer the shops.
                time.sleep(scraper.SECONDS_BETWEEN_REQUESTS)

            old_prices = db.get_prices(conn, product.id)
            previous = old_prices[-1].price if old_prices else None

            with console.status(f"Checking #{product.id} {escape(product.title)}..."):
                try:
                    scraped = scraper.get_product(product.url)
                except scraper.ScraperError as error:
                    # One shop failing should not stop us from checking the others.
                    failed += 1
                    error_console.print(
                        f"[red]✘ #{product.id} {escape(product.title)}: {escape(str(error))}[/red]"
                    )
                    continue

            db.add_price(conn, product.id, scraped.price)

            alert = price_alert(product, previous, scraped.price)
            if alert:
                console.print(alert)
            elif not quiet:
                price = format_price(scraped.price, product.currency)
                console.print(f"  #{product.id} {escape(product.title)}: {price}")

    if not quiet:
        console.print(f"Checked {len(products)} products, {failed} failed.")
    if failed == len(products):
        # Every check failed (no internet?), so tell cron/the shell that something is wrong.
        raise typer.Exit(code=1)


def price_alert(product: Product, previous: Decimal | None, now: Decimal) -> str | None:
    """Return an alert if the price reached the target or dropped since last time, else None."""
    price = format_price(now, product.currency)
    title = escape(product.title)
    target = product.target_price

    # Only alert when the price *crosses* the target. Otherwise cron would repeat the
    # same alert every few hours for as long as the price stays low.
    if target is not None and now <= target and (previous is None or previous > target):
        target_text = format_price(target, product.currency)
        return f"🔔 [bold]{title}[/bold] is now {price} (your target: {target_text})"

    if previous is not None and now < previous:
        percent = (previous - now) / previous * 100
        old = format_price(previous, product.currency)
        return f"🔔 [bold]{title}[/bold] dropped from {old} to {price} (▼ {percent:.0f}%)"

    return None


def open_database() -> sqlite3.Connection:
    """Open the database, or stop with a readable message if that fails."""
    try:
        return db.connect()
    except sqlite3.Error as error:
        fail(f"Could not open the database {db.database_path()}: {error}")


def parse_target(text: str) -> Decimal:
    """Read the --target value. Accepts '1999', '1999.95' and '1999,95'."""
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        fail(f"--target must be a number, like 1999 or 1999.95 (got {text!r}).")
    if not value.is_finite() or value <= 0:
        fail("--target must be a positive number.")
    return value


def format_price(value: Decimal | None, currency: str) -> str:
    """Danish style: 2499 -> '2.499 kr', 1999.95 -> '1.999,95 kr'. 
    Other currencies get their currency code instead of kr."""
    if value is None:
        return "—"
    text = f"{value:,.2f}"  # '1,999.95' (English separators)
    text = text.replace(",", "X").replace(".", ",").replace("X", ".")  # swap them: '1.999,95'
    text = text.removesuffix(",00")
    return f"{text} kr" if currency == "DKK" else f"{text} {currency}"


def format_change(prices: list[PricePoint]) -> str:
    """The change from the previous price to the newest one, like '▼ 8%' in green."""
    if len(prices) < 2:
        return "—"
    previous, now = prices[-2].price, prices[-1].price
    if now == previous:
        return "—"
    percent = abs(now - previous) / previous * 100
    if now < previous:
        return f"[green]▼ {percent:.0f}%[/green]"
    return f"[red]▲ {percent:.0f}%[/red]"


SPARK_CHARS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[Decimal]) -> str:
    """A tiny chart made of text: [400, 380, 420] -> '▄▁█'. Lowest is ▁, highest is █."""
    lowest, highest = min(values), max(values)
    if lowest == highest:
        return SPARK_CHARS[0] * len(values)  # the price never changed: a flat line
    steps = len(SPARK_CHARS) - 1
    # Scale every value to 0..1 between lowest and highest, then pick the matching block.
    return "".join(SPARK_CHARS[int((v - lowest) / (highest - lowest) * steps)] for v in values)


def fail(message: str) -> NoReturn:
    """Print an error in red and stop with exit code 1."""
    error_console.print(f"[red]✘ {escape(message)}[/red]")
    raise typer.Exit(code=1)
