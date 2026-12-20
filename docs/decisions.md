# Decisions

Short record of decisions and why. Newest at the bottom.

## 2026-12-20: Project name agent-hub
Internal project name. The public brand name is undecided and can change without renaming repos or services.

## 2026-12-20: Two repos, agent-hub-api and agent-hub-web
Backend and frontend use different languages and share no code, so two repos stay clean and independent. API types in the frontend are generated from the backend's OpenAPI schema to keep them in sync. Docs live in agent-hub-api.

## 2026-12-20: Python only for the backend
The AI ecosystem and the AI Engineer job market are Python-first. One backend language keeps things simple. No .NET.

## 2026-12-20: Python 3.14
Mature and fully supported by the libraries this project needs. Python 3.15 (released October 2026) is too new for some packages; move to it later by changing `.python-version` and running the tests.

## 2026-12-20: Modular monolith first
Core and agents live in one FastAPI service as separate modules. Agents import only from `core`, `tools` and `llm`, never from each other, so any agent can be split into its own service later when there is a real reason (heavy dependencies such as browser automation, long-running jobs, separate scaling).

## 2026-12-20: Tooling
uv for packages and Python versions, ruff for lint and format, pyright in strict mode for type checks, pytest for tests. just is the task runner because it works the same on Windows, macOS and Linux, unlike make.

## 2026-12-20: Git workflow
`main` holds finished phases; `develop` integrates finished steps. Each step is a short branch off `develop`, reviewed in a pull request and **squash-merged**, so `develop` has one clean commit per step. At the end of a phase, `develop` goes into `main` with a **merge commit**, never a squash, so the two branches keep a shared history. Line endings are LF everywhere, enforced by `.gitattributes`.
Considered: squashing into `main` too; rejected because `main` and `develop` would drift apart and later release PRs would conflict.

## 2026-12-20: Google Cloud
Cloud Run for services, Vertex AI (Gemini) for models, Cloud SQL Postgres with pgvector for data and embeddings, Cloud Storage for files, Secret Manager for secrets. Billing on the business account.

## 2026-12-20: Human approval for risky actions
Any agent action that reaches other people, moves money, or can't be undone (sending messages, payments, deleting data, submitting forms, changing calendar events) requires my explicit approval.

## 2026-12-20: Core defines interfaces, outer modules implement them
`core` imports none of the other modules. When core needs something from outside (for example embeddings for memory), it declares a `typing.Protocol`; `llm` or `tools` implement it, and `create_app()` in `main.py` wires them together. Will be enforced in CI with import-linter (added in step 0.3).
Considered: letting `core` import `llm`; rejected because it ties the core to one model provider and creates import cycles.

## 2026-12-20: Private and unlicensed
Repos are private and have no open-source license, because the product may be sold. Revisit if a part is ever open-sourced.
