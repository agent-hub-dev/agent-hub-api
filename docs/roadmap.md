# Roadmap

Each phase ends with something working and teaches one AI Engineering skill. The detailed step-by-step guide: [agent-hub — Technical Design & Build Guide](https://claude.ai/artifact/PSGAYBLJ1nNCSTLqCyAJUQ)

## Phases

| Phase | Output | What I learn |
|---|---|---|
| 0 | API and web skeletons, CI | uv, FastAPI, Vite, project structure |
| 1 | Deployed on Cloud Run from `main` | Docker, Terraform, CI/CD |
| 2 | First LLM call | Vertex AI / Gemini, streaming, cost control |
| 3 | `learn` agent v1 | Chat with history, Postgres, memory |
| 4 | RAG over my notes and sources | Embeddings, pgvector, chunking |
| 5 | Tools and the agent loop | Tool calling, human approval enforced in code |
| 6 | Evals and observability | Measuring quality, logging, tracing |

Then: the `money` and `apply` agents on the same core.

## Phase 0: API steps

| Step | Branch | Done |
|---|---|---|
| 0.1 Repository hygiene | `chore/repo-setup` | [x] |
| 0.2 Project scaffold | `chore/scaffold` | [x] |
| 0.3 Tooling and task runner | `chore/tooling` | [x] |
| 0.4 Settings | `feat/settings` | [ ] |
| 0.5 Health endpoint | `feat/health-endpoint` | [ ] |
| 0.6 Continuous integration | `chore/ci` | [ ] |
| 0.7 Getting started docs | `docs/getting-started` | [ ] |

Tick a step in the same PR that completes it.

**Deferred:** add an import-linter `independence` contract for `agent_hub.agents.*` in the same PR as the first agent (Phase 3).
