## PRICEWATCHER
Pricewatcher CLI for storing prices from product pages, and check if its gone up or down in price, compared to the current price fetched.

Stores all your products in a local hidden sqlite database in the home directory.

Use `pricewatcher add [URL]` to add a product page to your list. The `--target [PRICE]` flag sets a targeting price and alerts you on check when the product have hit the price point.

Se your product list using `pricewatcher list`

Check if the price is right by refetching every product page using `pricewatcher check`, and store the new price.

**# = Product ID**

Se the history of price checks from a product in your list using `pricewatcher history [#]`

Remove a product from your list `pricewatcher remove [#]`

`pricewatcher --help` for list of commands.

## Prod
### UV
Pricewatcher CLI uses UV to install.

install UV using brew:
`brew install uv`

### Install CLI
Install pricewatcher CLI with UV

`uv tool install .` in root of project.

## Dev
### UV
Developed with UV.

use `uv sync` to update the projects enviorment.

pricewatcher is the entry point.

run/test commands using `uv run pricewatcher [OPTIONS] COMMAND [ARGS]...`

### Reinstall
Reinstall pricewatcher after code change with UV

`uv tool install . --reinstall` in root

this installs a production state of the CLI using ~/.pricewatcher.db path instead of defined db path in .env (if set).

### Set dev (or prod) database
Set dev database path in .env when running pricewatcher from the project folder.

See `.env.example`

## Demo
Demo webpage used to demonstrate price changes and scraping schema.org meta data.

`python3 -m http.server 8000 --directory demo` starts demo site on `http://localhost:8000/headphones.html`

