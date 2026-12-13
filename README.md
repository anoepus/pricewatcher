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

### Set dev (or prod) database
Set dev (or prod) database path in .env

See `.env.example`

