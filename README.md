## PRICEWATCHER

pricewatcher CLI for storing prices from product pages, and check if its gone up or down compared to the current price fetched.

Easy way to check if the price is right using `pricewatcher check` in the terminal.

Stores all products in a local sqlite database.

`pricewatcher add [URL]`

## Prod
### UV
Production code uses UV to install.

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

