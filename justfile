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

# Run the API locally with auto-reload
dev:
    uv run uvicorn agent_hub.main:create_app --factory --reload --reload-dir src

# Build the API container image
docker-build:
    docker build -t agent-hub-api:local .

# Build and run the API container on http://localhost:8080
docker-run: docker-build
    docker run --rm -p 8080:8080 -e AGENT_HUB_APP_ENV=local agent-hub-api:local
