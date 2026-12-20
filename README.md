# agent-hub-api

Backend for **agent-hub**, a personal AI agent platform: one shared core (users, auth, memory, approvals) and a set of agents built on top of it, each handling one area of work. Built with Python and FastAPI, hosted on Google Cloud Run.

The web client lives in [agent-hub-web](https://github.com/agent-hub-dev/agent-hub-web).

## Getting started

### Prerequisites
- [uv](https://docs.astral.sh/uv/) (installs Python 3.14 for you)
- Git
- [Docker](https://docs.docker.com/get-docker/) (only for running the API in a container)

### Setup
```bash
git clone git@github.com:agent-hub-dev/agent-hub-api.git
cd agent-hub-api
uv sync
cp .env.example .env
```
On Windows PowerShell, use `Copy-Item .env.example .env` instead of `cp`.

### Run the API
```bash
uv run just dev
```
- Health check: http://localhost:8000/health
- API docs: http://localhost:8000/docs

Or in a container, as on Cloud Run:
```bash
uv run just docker-run
```
The container serves on port 8080: http://localhost:8080/health

### Check your changes
```bash
uv run just check     # lint, format, types, architecture rules, tests
uv run just format    # fix lint and formatting issues
```

### Project docs
- `docs/roadmap.md`: phases and where we are
- `docs/decisions.md`: decisions and why they were made
- `CLAUDE.md`: working agreement for Claude Code reviews

## License

Copyright © 2026 Hamid Reza Esmaeili. All rights reserved. No license is granted.
