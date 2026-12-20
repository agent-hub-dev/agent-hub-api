set windows-shell := ["pwsh", "-NoLogo", "-Command"]

# Lint and check formatting
lint:
    uv run ruff check .
    uv run ruff format --check .

# Fix lint issues and format code
format:
    uv run ruff check --fix .
    uv run ruff format .

# Type check (pyright strict)
typecheck:
    uv run pyright

# Check architecture rules
arch:
    uv run lint-imports

# Run tests
test:
    uv run pytest

# Everything CI will run
check: lint typecheck arch test
