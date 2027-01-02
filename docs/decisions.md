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
`core` imports none of the other modules. When core needs something from outside (for example embeddings for memory), it declares a `typing.Protocol`; `llm` or `tools` implement it, and `create_app()` in `main.py` wires them together. Enforced in CI with import-linter.
Considered: letting `core` import `llm`; rejected because it ties the core to one model provider and creates import cycles.

## 2026-12-20: Private and unlicensed (superseded by "Public, all rights reserved")
Repos are private and have no open-source license, because the product may be sold. Revisit if a part is ever open-sourced.

## 2026-12-20: 7-day dependency cooldown
uv ignores package versions published in the last 7 days (`exclude-newer = "7 days"` in `[tool.uv]`), because most malicious uploads are found and removed within days. Lower bounds in `pyproject.toml` are set to versions older than the cooldown, so they still state what the code needs. The cost is that fixes, including security fixes, arrive up to 7 days late; an urgent fix can be let through for one package with `exclude-newer-package`.
Considered: no cooldown; rejected because agents install and run code, which makes supply-chain attacks a bigger risk.

## 2026-12-20: GitHub Actions pinned by commit SHA
Workflows use actions pinned to a full commit SHA, with the version as a comment, because a tag can be moved to different code (as in the 2025 tj-actions/changed-files attack). Dependabot opens PRs for new versions, with a 7-day cooldown.
Considered: version tags like `@v6`; rejected because they can change without any change in this repo.

## 2026-12-20: Public, all rights reserved
The repos are public so the work can be shown as a portfolio: the code, the pull requests and these decisions. There is no open-source license, so all rights are reserved: the code can be read and forked on GitHub, but not reused, redistributed or sold elsewhere. Commercial parts can later live in a separate private repo. Supersedes "Private and unlicensed".
Considered: staying private; rejected because the way the project is built is the main thing worth showing, and a private repo shows nothing.

## 2026-12-21: Container image
Multi-stage build with uv: the runtime image holds only Python and the installed virtualenv, with no uv, no source and no dev tools, and runs as a non-root user. Base images are pinned by digest and updated by Dependabot, the same approach as for GitHub Actions. The port comes from `PORT`, which Cloud Run sets.
Considered: a single-stage image; rejected because it ships build tools and source code, so it is larger and has more to attack.

## 2026-12-24: Trust Cloud Run's proxy headers
Cloud Run ends TLS at Google's front end and forwards plain HTTP with `X-Forwarded-Proto: https`. Uvicorn only trusts that header from `127.0.0.1` by default, so the app thought requests came over `http`, and redirects pointed to `http://`. The Cloud Run service sets `FORWARDED_ALLOW_IPS=*`. That is safe for the scheme, because the container can only be reached through Google's front end. It is not safe for the client IP: the client can send its own `X-Forwarded-For`, so `request.client.host` can be faked. Never use it for rate limiting or security decisions; limit per user or API key instead. Server settings read by Uvicorn itself, like `PORT` and `FORWARDED_ALLOW_IPS`, are set as environment variables on the service and don't go through `Settings`.
Considered: `--forwarded-allow-ips "*"` in the Dockerfile `CMD`; rejected so the image stays environment-agnostic. `ProxyHeadersMiddleware` configured from `Settings`; rejected for now as more code for one server-level setting.

## 2026-12-24: App environment is required
`app_env` has no default, so the app refuses to start when `AGENT_HUB_APP_ENV` is missing, instead of silently running production as `local`. On Cloud Run a bad deploy fails its startup check and the previous revision keeps serving. Local setups get the value from `.env` (copied from `.env.example`). `get_settings()` silences pyright's missing-argument error on that one line, because pydantic-settings fills the field from the environment at runtime.
Considered: defaulting to `prod`; rejected because local runs would then silently behave like production.

## 2026-12-24: Infrastructure as code with Terraform
The Cloud Run service, the image repository and the APIs are defined in `infra/` and were imported into Terraform, so the plan showed no changes to the live service. State lives in a versioned Cloud Storage bucket created by hand, because Terraform needs it before it can run. Terraform ignores the container image: deploys own the image, Terraform owns the settings declared in `infra/`.
Considered: keeping `gcloud` commands only; rejected because settings would live only in the cloud and in terminal history, not in reviewed code. Managing the image in Terraform too; rejected because every apply would fight with deploys.

## 2026-12-26: Dedicated runtime service account
The Cloud Run service runs as its own service account, `agent-hub-api`, with no roles, instead of the project's default compute account, which has the Editor role in this project. A bug in the public API can then reach nothing else in the project. Roles are added one at a time when an agent needs them. It also limits what the CI deployer can do later, because deploying needs permission to act as this account.
Considered: keeping the default account; rejected because its broad rights would be reachable through a public endpoint and, from step 1.5c, through CI.

## 2026-12-26: Keyless CI login with Workload Identity Federation
GitHub Actions logs in to Google with short-lived tokens through Workload Identity Federation instead of a service account key. GitHub signs tokens for every repository with the same issuer, so the provider only accepts tokens from this repository's ID and the `main` branch. CI acts as `github-deployer`, whose roles are each granted on a single resource: push to the image repository, deploy the service, and act as the runtime account only.
Considered: a service account key stored as a GitHub secret; rejected because it is a long-lived password that works from anywhere if it leaks. Matching on the repository name; rejected because a deleted or renamed repo's name can be taken by someone else.

## 2026-12-27: Deploy from CI on every push to main
The `deploy` job runs after `check`, `image` and `terraform` pass on a push to `main`. It builds the image, tests that exact image, pushes it and deploys it, so what was tested is what ships. It logs in through Workload Identity Federation; only this job may request a token. A running deploy is never cancelled; if several pushes queue up, only the newest waiting one runs. The job fails unless the new revision serves 100% of traffic.
Considered: reusing the image from the `image` job; rejected for now because passing it between jobs adds complexity, and testing inside the deploy job gives the same guarantee. Health-checking before switching traffic (`--no-traffic` plus a tag); deferred until there are real users.

## 2026-12-27: Web and API on separate domains
The web app calls the API on its own subdomain (for example `api.<domain>`, with the web app on `<agent>.<domain>`) instead of a same-origin `/api` path, so the frontend and the API deploy independently. They are different origins but the same site, because they share the registrable domain. The API therefore needs CORS with an exact list of allowed web origins (never `*`), configured through `Settings`, and `credentials: "include"` once there is cookie auth. Cookies can stay `SameSite=Lax` or `Strict`, which keeps their CSRF protection. The default `*.run.app` URLs count as separate sites, so authentication is tested on the real domain. In local development the Vite proxy forwards `/api/` to the API and strips the prefix, so the browser sees no CORS there; CORS must be tested against a deployed setup before the first release.
Considered: same origin, with each subdomain forwarding `/api` to Cloud Run; rejected to keep the frontend and the API independent, at the cost of CORS.

## 2026-12-30: Keyless Vertex AI access with a one-permission role
The API calls Gemini on Vertex AI as its own service account, through Application Default Credentials: no API key to store or leak, and the same billing and budget as the rest of the project. Requests stay in the EU: the client must use the `eu` multi-region endpoint (`aiplatform.eu.rep.googleapis.com`, location `eu`), never the global one. Tested on 2026-12-30: current Gemini models (3.1–3.8) aren't offered on single-region endpoints such as `europe-west1`, only on `eu` and `global`. The account gets a custom role with only `aiplatform.endpoints.predict`. It's granted project-wide, because Vertex AI has no per-model IAM, so the action is narrowed instead.
Considered: the Gemini Developer API with an API key; rejected because it brings the first secret into a keyless project. `roles/aiplatform.user`; rejected because it also allows training jobs, endpoint deployment and batch jobs. The global endpoint; rejected because Google then picks the region, anywhere in the world.

## 2026-12-31: The Google Cloud project has a default
`gcp_project` defaults to `agent-hub-prod-518417`, unlike `app_env`, which is required. There is only one project, so local runs and Cloud Run would set the same value anyway. The accepted risk: Gemini calls from a local run are billed to the production project. That's fine while I'm the only developer and calls cost fractions of a cent.
Considered: making it required like `app_env`; rejected for now because every container start in CI and Terraform would need it with no benefit. Revisit when a second project (for example staging) or a second developer exists.

## 2026-12-31: In-memory rate limit
The LLM endpoints share one sliding-window limit, kept in the API's memory and created once in `create_app`. It runs after the API key check, so requests without the key can't use it up. Counts reset when the instance restarts, and the limit is only correct with one instance (`max_instance_count = 1`). That's acceptable as one layer among several: only the key holder gets this far, each request has a token cap, and the durable daily token limit (2.6) and Vertex AI quotas sit behind it.
Considered: Redis (Memorystore) or a database; rejected for now because they cost money and add an `await` between the check and the update, which then needs an atomic operation. Revisit with more than one instance or more than one user.

## 2026-12-31: The web app sends the API key pasted by the user (for now)
The web chat box has a field where I paste the API key. It's kept only in JavaScript memory (no localStorage, sessionStorage or cookie) and sent as `Authorization: Bearer` with each request, so it's gone when the tab closes or reloads. Nothing secret is built into the web bundle, because everything in it is public. The API's CORS therefore allows the `Authorization` header and exposes `Retry-After`, without credentials, because CORS credentials mean cookies and there are none. The browser can't use `EventSource` for streaming, because it only sends GET and can't set headers, so the chat box uses `fetch` with `POST` and reads the response body as a stream. The accepted risks: an XSS bug in the web app could read the key while the tab is open, and the key has to be pasted again after each reload. That's acceptable while I'm the only user and the key only unlocks a rate-limited, token-capped endpoint. The main extra defence against XSS, a Content Security Policy, is still missing; it's added together with the chat box (2.5).
This is temporary: Google sign-in (Google Identity Services ID tokens, checked by the API against an allow-list) will replace the pasted key in the web app (roadmap 2.7), before a second user or any sale. The API key stays for `curl` and `/docs`.
Considered: Google sign-in now; postponed so step 2.5 stays focused on streaming. A proxy in the web server that adds the key; rejected because anyone who opens the web app could then spend tokens.

## 2027-01-02: Stream event types are written by hand in the web app
`POST /chat/stream` returns Server-Sent Events. The generated OpenAPI describes each event only as `data: string`, so the web app's generated `schema.ts` has no types for the `delta`, `done` and `error` events. The web app declares these three small types by hand, next to the code that reads the stream. The API's tests pin the exact JSON of each event, so a renamed field breaks an API test, even though the schema drift check can't see it.
Considered: describing the events by hand in the route's OpenAPI `responses`; postponed because it would be a second copy of the models to keep in sync. Revisit if the events grow or a second client appears.
