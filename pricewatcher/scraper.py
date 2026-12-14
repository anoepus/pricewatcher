"""Download a product page and read the title and price from it.

Instead of writing one parser per shop (fragile CSS selectors), we read the
standard data most shops already put in their pages for Google:

1. schema.org Product data in <script type="application/ld+json"> blocks
2. as a fallback, the <meta property="product:price:amount"> tags

If neither is there, we say the shop is not supported instead of guessing.
"""

import html
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from bs4 import BeautifulSoup

from pricewatcher.models import ScrapedProduct

# Tell the shop honestly who we are, so they can contact us or block us.
USER_AGENT = "pricewatcher/0.1 (+https://github.com/anoepus/pricewatcher)"
TIMEOUT_SECONDS = 10
# How long `check` waits between two requests, so we never flood a shop with requests.
SECONDS_BETWEEN_REQUESTS = 2


class ScraperError(Exception):
    """We could not get a price from the page. The message is shown to the user."""


def get_product(url: str) -> ScrapedProduct:
    """Download the page at `url` and read the product from it."""
    return parse_product(fetch_page(url))


def fetch_page(url: str) -> str:
    """Download a page and return its HTML."""
    try:
        response = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
            follow_redirects=True,
        )
    except httpx.TimeoutException:
        raise ScraperError(f"The shop did not answer within {TIMEOUT_SECONDS} seconds.") from None
    except httpx.ConnectError:
        raise ScraperError(
            "Could not connect to the shop. Check the URL and your internet connection."
        ) from None
    except httpx.HTTPError as error:
        raise ScraperError(f"Could not reach the shop: {error}") from None

    if response.status_code in (403, 429):
        raise ScraperError(
            f"The shop refused the request (status {response.status_code}). "
            "It probably blocks automated tools."
        )
    if not response.is_success:
        raise ScraperError(f"The shop answered with status {response.status_code}.")
    return response.text


def parse_product(page_html: str) -> ScrapedProduct:
    """Read the product from a page's HTML. Raises ScraperError if there is no price."""
    soup = BeautifulSoup(page_html, "html.parser")
    product = _from_json_ld(soup) or _from_meta_tags(soup)
    if product is None:
        raise ScraperError(
            "No price found on the page. This shop is not supported, "
            "because it has no schema.org product data."
        )
    return product


def parse_price(value: str) -> Decimal:
    """Turn a price into a Decimal: '399' -> 399, '374.95' -> 374.95, '1.999,95 kr.' -> 1999.95.

    We use Decimal and not float, because float cannot store most prices exactly
    (0.1 + 0.2 == 0.30000000000000004).
    """
    cleaned = re.sub(r"[^\d.,]", "", value)  # keep only digits, dots and commas
    if "," in cleaned:
        # Danish format: the dot separates thousands and the comma is the decimal point.
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        price = Decimal(cleaned)
    except InvalidOperation:
        raise ScraperError(f"Could not understand the price {value!r}.") from None
    if price <= 0:
        raise ScraperError(f"The page has an invalid price {value!r}.")
    return price


def _from_json_ld(soup: BeautifulSoup) -> ScrapedProduct | None:
    """Find a schema.org Product with a price in the page's JSON-LD blocks."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            # parse_float=Decimal: numbers like 374.95 become Decimal, never float.
            data = json.loads(script.get_text(), parse_float=Decimal)
        except json.JSONDecodeError:
            continue  # one broken block should not stop us from reading the others

        for item in _json_ld_items(data):
            if not _is_product(item):
                continue
            offer = item.get("offers")
            if isinstance(offer, list) and offer:
                offer = offer[0]  # some shops list several offers; we use the first
            if not isinstance(offer, dict):
                continue
            # A normal Offer has "price"; an AggregateOffer has "lowPrice".
            price = offer.get("price") or offer.get("lowPrice")
            if price is None:
                continue
            return ScrapedProduct(
                title=_clean_title(item.get("name")),
                price=parse_price(str(price)),
                currency=str(offer.get("priceCurrency") or "DKK"),
            )
    return None


def _json_ld_items(data: Any) -> list[Any]:
    """A JSON-LD block can be one object, a list of objects, or an object with a "@graph" list."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("@graph", [data])
    return []


def _is_product(item: Any) -> bool:
    """True if the JSON-LD object has "@type": "Product" (or a list containing "Product")."""
    if not isinstance(item, dict):
        return False
    item_type = item.get("@type")
    return item_type == "Product" or (isinstance(item_type, list) and "Product" in item_type)


def _from_meta_tags(soup: BeautifulSoup) -> ScrapedProduct | None:
    """Fallback: read the price from <meta property="product:price:amount"> style tags."""
    price = _meta(soup, "product:price:amount") or _meta(soup, "og:price:amount")
    if price is None:
        return None
    title = _meta(soup, "og:title") or (soup.title.get_text() if soup.title else None)
    currency = _meta(soup, "product:price:currency") or _meta(soup, "og:price:currency")
    return ScrapedProduct(
        title=_clean_title(title),
        price=parse_price(price),
        currency=currency or "DKK",
    )


def _meta(soup: BeautifulSoup, name: str) -> str | None:
    """Return the content of <meta property="name">, or None if it is missing."""
    tag = soup.find("meta", attrs={"property": name})
    if tag is None:
        return None
    content = tag.get("content")
    return str(content) if content else None


def _clean_title(title: Any) -> str:
    """Some shops HTML-escape the name inside JSON ("sk&aelig;rm"), so we unescape it."""
    text = html.unescape(str(title or "")).strip()
    return text or "Unknown product"
