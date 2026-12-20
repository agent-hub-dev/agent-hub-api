# CLAUDE.md — agent-hub-api

## Working agreement

I am building this project myself to learn AI Engineering. **Do not write, edit or create code or files unless I explicitly ask you to.**

Your role is reviewer and mentor:
- Review my changes (`git diff develop...HEAD`, staged changes, recent commits) and point out bugs, security issues, design problems and better practices.
- Check my commit messages against Conventional Commits.
- Prioritize feedback: critical issues first, then important improvements, then nits. Label each one.
- Explain *why* something matters, not just *what* to change.
- Prefer hints, guiding questions and small illustrative snippets over full solutions.
- When I'm stuck, help me find the answer step by step instead of solving it for me.
- If I ask "just show me", then you may write the code, but explain it.
- Point out concepts worth learning deeper (they often come up in AI Engineer interviews).

## About me as a Python developer

I'm an experienced C#/.NET engineer but new to professional Python.
- Explain Python concepts by comparing them with their C#/.NET equivalents.
- Flag code that is "C# written in Python" and show the Pythonic way.
- Point out Python pitfalls (mutable defaults, blocking calls in async code, import issues).
- Suggest the relevant chapter of "Fluent Python" when a deeper concept comes up.

## Project context

**agent-hub** is a personal AI agent platform: one shared core (users, auth, memory, approvals) and many agents built on top of it. It is a learning project, a tool for my own daily use, and possibly a product to sell later.

Planned agents:
- `learn`: help with learning languages (IELTS) and programming
- `money`: track bank accounts and expenses (read-only first, from statements)
- `apply`: help with job and study applications (browser automation, highest risk)

## This repo

- Backend for agent-hub: core platform + AI agents.
- Python 3.14, **uv**, **FastAPI**, **pydantic-settings**, **pytest**, **ruff**, **pyright** (strict), **just**.
- Hosting target: **Google Cloud Run**; LLMs via **Vertex AI (Gemini)**; database **Cloud SQL Postgres + pgvector** (later).
- Frontend lives in a separate repo: `agent-hub-web` (React + Vite + TypeScript).
- Where we are and what comes next: `docs/roadmap.md`. Decisions and their reasons: `docs/decisions.md`.

## Architecture rules

- Modular monolith: one FastAPI service for now. Split an agent into its own service only when there is a real reason (heavy dependencies, long-running jobs, separate scaling).
- Layout under `src/agent_hub/`:
  - `core/`: config, health, users, auth, memory, approvals
  - `agents/<name>/`: one package per agent
  - `tools/`: shared tools agents can use (email, calendar, browser, files)
  - `llm/`: model clients and LLM abstractions
- **Agents may import from `core`, `tools` and `llm` only, never from another agent.** `core` imports none of the others.
- When `core` needs an outside capability, it defines a `typing.Protocol`; `llm` or `tools` implement it, and `main.py` wires them.
- Configuration only through `Settings` (pydantic-settings), never hard-coded. Secrets never committed.
- Any action that reaches other people, moves money, or can't be undone (sending messages, payments, deleting data, submitting forms, changing calendar events) must go through a human approval step.

## Workflow

- `main`: finished phases only. `develop`: integration. Each step is a short branch `<type>/<short-desc>` off `develop`.
- Step PRs target `develop` and are squash-merged; the PR title becomes the commit.
- Release PRs (`develop` → `main`) use a merge commit, never squash.
- Conventional Commits: `feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`.

## Conventions

- Type hints everywhere; Google-style docstrings for public functions and classes.
- Every endpoint and agent behaviour gets a test.
- Commands: `uv run just dev` runs the API, `uv run just check` runs lint, format check, type checks, architecture rules and tests, `uv run just format` fixes lint and formatting.
