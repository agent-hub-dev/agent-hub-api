# Roadmap

Each phase ends with something working and teaches one AI Engineering skill. Each phase has a detailed step-by-step guide (kept privately).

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
| 0.4 Settings | `feat/settings` | [x] |
| 0.5 Health endpoint | `feat/health-endpoint` | [x] |
| 0.6 Continuous integration | `chore/ci` | [x] |
| 0.7 Getting started docs | `docs/getting-started` | [x] |

Tick a step in the same PR that completes it.

**Deferred:** add an import-linter `independence` contract for `agent_hub.agents.*` in the same PR as the first agent (Phase 3).

## Phase 0: Web steps (agent-hub-web)

Web PRs can't change this repo, so these rows are ticked together when web Phase 0 is done.

| Step | Branch | Done |
|---|---|---|
| W0.1 Repository hygiene | `chore/repo-setup` | [x] |
| W0.2 Vite scaffold | `chore/scaffold` | [x] |
| W0.3 Tooling | `chore/tooling` | [x] |
| W0.4 API proxy | `feat/api-proxy` | [x] |
| W0.5 Health page | `feat/health-page` | [x] |
| W0.6 CI | `chore/ci` | [x] |
| W0.7 Schema drift check | `chore/schema-drift` | [x] |

W0.7 is a scheduled web workflow that regenerates `schema.ts` from the deployed API's `/openapi.json` and fails when it changes. It isn't a required PR check, so an API deploy never blocks unrelated web PRs. It also goes red while web `develop` is ahead of the released API.

## Phase 1: Deploy to Cloud Run

| Step | Branch | Done |
|---|---|---|
| 1.1 Dockerfile | `feat/dockerfile` | [x] |
| 1.2 Google Cloud setup | (account setup) | [x] |
| 1.3 First manual deploy | `docs/deploy` | [x] |
| 1.4 Infrastructure as code | `chore/terraform` | [x] |
| 1.5a Runtime service account | `chore/runtime-service-account` | [x] |
| 1.5b Keyless GitHub login (WIF) | `chore/github-wif` | [x] |
| 1.5c Deploy from CI | `chore/deploy-workflow` | [x] |

**Deferred:**
- Remove the Editor role from the default compute service account, after checking that nothing else uses it.
- Add an HTTP startup probe on `/health`, and before real users deploy new revisions with `--no-traffic` and a tag, test them, then switch traffic.

## Phase 1: Web steps (first web deploy)

Web PRs can't change this repo, so web rows are ticked here once they're merged.

| Step | Repo | Branch | Done |
|---|---|---|---|
| W1.1 CORS | api | `feat/cors` | [x] |
| W1.2 Hosting infrastructure (Cloud Run, Terraform in `infra/`) | api | `chore/web-infra` | [x] |
| W1.3 Deploy from CI | web | `chore/deploy-workflow` | [x] |
| W1.4 First releases: API `v0.3.0`, then web `v0.1.0` (scheduled drift runs compare `main`) | both | `chore/release-prep-0.1.0`, release PRs | [x] |
| W1.5 Custom domains (`agent.kyzed.com`, `agent-api.kyzed.com`) as Cloud Run domain mappings in Terraform, without the extra proxy; the web domain added to the API's CORS | both | `chore/custom-domain` | [ ] |

**Planned with the chat box (2.5):** a Content Security Policy for the web app. Its `connect-src` must name the API's URL, so the header is built per deploy. It matters more once the page holds the API key.

## Phase 2: First LLM call

| Step | Branch | Done |
|---|---|---|
| 2.1 Vertex AI access (custom role, keyless) | `chore/vertex-ai` | [x] |
| 2.2 LLM client in `agent_hub/llm/` | `feat/llm-client` | [x] |
| 2.3 Protect the endpoint: API key, rate limit (the output token cap takes effect with `/chat`) | `feat/llm-guardrails`, `feat/api-key-auth`, `feat/rate-limit` | [x] |
| 2.4 First endpoint `POST /chat`, with token usage logging (cost is worked out from tokens, since prices change) | `feat/chat-endpoint` | [x] |
| 2.5 Streaming (Server-Sent Events) and a chat box in the web app | `feat/chat-streaming` | [ ] |
| 2.6 Cost control: daily token limit, Vertex quotas, model choice | `feat/cost-control` | [ ] |
| 2.7 Google sign-in in the web app replaces the pasted API key (ID tokens checked by the API, email allow-list) | `feat/google-sign-in` | [ ] |
