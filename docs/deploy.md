# Deploy

How agent-hub-api gets to Google Cloud Run.
Every push to `main` is deployed by CI (the `deploy` job in `.github/workflows/ci.yml`). The manual deploy below is the fallback, for when CI is down. Terraform (`infra/`) manages the service settings.

## Overview

| What | Value |
| --- | --- |
| Project | `agent-hub-prod-518417` |
| Region | `europe-west1` |
| Image repository (Artifact Registry) | `agent-hub` |
| Image | `europe-west1-docker.pkg.dev/agent-hub-prod-518417/agent-hub/agent-hub-api:<git-sha>` |
| Cloud Run service | `agent-hub-api` |
| Service URL | https://agent-hub-api-1042302037361.europe-west1.run.app |

## Prerequisites

- [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) (`gcloud`), signed in
- Docker Desktop, running (`docker info` must work)
- Access to the project above
- [Terraform](https://developer.hashicorp.com/terraform/install) 1.17 or newer

## One-time setup

Already done. You only need these again on a new machine or a new project.

```powershell
# Sign in and set defaults
gcloud auth login
gcloud config set project agent-hub-prod-518417
gcloud config set run/region europe-west1
gcloud config set artifacts/location europe-west1

# Enable the APIs
gcloud services enable run.googleapis.com artifactregistry.googleapis.com

# Create the image repository
gcloud artifacts repositories create agent-hub --repository-format=docker --description="agent-hub container images"

# Let Docker push to it
gcloud auth configure-docker europe-west1-docker.pkg.dev

# Create the Terraform state bucket
gcloud storage buckets create gs://agent-hub-prod-518417-tfstate --location=europe-west1 --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://agent-hub-prod-518417-tfstate --versioning
```

A budget with alerts (50%, 90%, 100% of $10 a month) is set up in
Billing → Budgets & alerts.
The state bucket is created by hand because Terraform needs it before it can run.
On a new project, the order matters:

1. In `infra/variables.tf`, change `project_id`, `github_repository_id` and `github_web_repository_id` (the numeric IDs of the two GitHub repos: `gh api repos/<owner>/<repo> --jq .id`). In `infra/versions.tf`, change the bucket name, because the backend can't use variables.
2. Create the state bucket with the commands above, using the new project ID.
3. In `infra/`, run `terraform init`, then `terraform apply -target=google_artifact_registry_repository.agent_hub`. This enables the Artifact Registry API and creates the repository.
4. Run `terraform apply -target=google_secret_manager_secret_iam_member.api_runtime_reads_api_key`. This creates the empty API key secret and lets the API's account read it. Then add the first key version as described in "API key" below, and set its number in `infra/main.tf` (`AGENT_HUB_API_KEY`). The API service can't start while the secret has no version.
5. Build and push a first image with the tag used in `infra/main.tf`, or change that tag to the one you pushed.
6. Run `terraform apply` for the rest: the Cloud Run, IAM and Vertex AI APIs, the service accounts, both services, public access and the GitHub login. The web service starts with Google's `hello` placeholder image until web CI deploys it.
7. Run `terraform output`. Put `workload_identity_provider` and `deployer_service_account` into the `deploy` job in this repo's `.github/workflows/ci.yml`, and the three `web_*` values into agent-hub-web's deploy workflow.

## Deploy

Deploy from a clean working tree only (`git status` shows nothing to commit), so the image tag matches the code inside it.
Normally CI does this. Deploy by hand only when CI can't, and from `main`, so you never ship code that hasn't been released.

Run from the repo root:

```powershell
git checkout main
git pull --ff-only

$TAG = git rev-parse HEAD
$IMAGE = "europe-west1-docker.pkg.dev/agent-hub-prod-518417/agent-hub/agent-hub-api:$TAG"

docker build -t $IMAGE .
docker push $IMAGE

gcloud run deploy agent-hub-api --image $IMAGE
```

Images are tagged with the Git commit, so you always know which code is running.

Only the image changes here. The settings declared in `infra/` (environment variables, scaling, public access, service account) are changed with Terraform.

## Verify

```powershell
Invoke-RestMethod https://agent-hub-api-1042302037361.europe-west1.run.app/health
```

Expected: `status` is `ok`, `version` matches `pyproject.toml`, and `env` is `prod`.
The first request after a quiet period can take a few seconds (cold start).
Check the app sees `https` behind the proxy. The redirect must point to `https://`:

```powershell
curl.exe -sI https://agent-hub-api-1042302037361.europe-west1.run.app/health/
```

## Access and cost

- **Access:** the service is public at the network level (`allUsers` has `run.invoker`, set in `infra/main.tf`), so anyone can reach `/health`.
  The LLM endpoint (`POST /chat`) needs the API key and shares one rate limit, because every request costs tokens.
  FastAPI reads the whole request body before checking the key, so add a request size limit before real users.
- **Cost:** `max_instance_count = 1` in `infra/main.tf` caps how far traffic can scale the bill. With no traffic, Cloud Run scales to zero.
  A budget alert at $10 a month (50%, 90%, 100%) is set up in Billing.
    The budget only sends alerts, often hours late; it never stops spending. Gemini calls are limited in code: an API key, one shared rate limit (`AGENT_HUB_RATE_LIMIT_PER_MINUTE`) and a max output token cap per answer (`AGENT_HUB_MAX_OUTPUT_TOKENS`).
- **Client IP:** `request.client.host` can be faked through `X-Forwarded-For`. Rate-limit per user or API key, not per IP.

## Useful commands

```powershell
# Service details and URL
gcloud run services describe agent-hub-api

# List revisions (one per deploy)
gcloud run revisions list --service agent-hub-api

# Read logs
gcloud run services logs read agent-hub-api --limit 50

# List pushed images
gcloud artifacts docker images list europe-west1-docker.pkg.dev/agent-hub-prod-518417/agent-hub
```

## Roll back

**Preferred:** redeploy an older image tag with the deploy command above. The new revision gets the old code with today's settings.

**Faster, with care:** send all traffic to an earlier revision. Each revision keeps the settings it was created with, including its service account, so check that first:

```powershell
gcloud run revisions list --service agent-hub-api
gcloud run revisions describe <revision-name> --format="value(spec.serviceAccountName)"
gcloud run services update-traffic agent-hub-api --to-revisions <revision-name>=100
```

Only route traffic to a revision that runs as `agent-hub-api@agent-hub-prod-518417.iam.gserviceaccount.com`.
It must also pin an API key version that still works (`gcloud run revisions describe <revision-name>` lists it). If that version is only disabled, enable it first: `gcloud secrets versions enable <n> --secret=agent-hub-api-key`. If it was destroyed, that revision can't start new instances; roll back by redeploying an image instead.

After an `update-traffic` rollback, traffic stays pinned to that revision, and new deploys get no traffic.
When the fix is deployed, send traffic back to the latest revision:

```powershell
gcloud run services update-traffic agent-hub-api --to-latest
```

## API key

The LLM endpoints need `Authorization: Bearer <key>`. The key lives in Secret Manager (`agent-hub-api-key`); Terraform only creates the secret and pins which version the service reads. Each revision keeps the version number it was created with.

**Create or rotate** (the key never appears on screen):

```powershell
$key = uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
$file = Join-Path $env:TEMP "agent-hub-api-key.txt"
[IO.File]::WriteAllText($file, $key)   # no trailing line break, unlike a pipe
gcloud secrets versions add agent-hub-api-key --data-file=$file
Remove-Item $file
$key | Set-Clipboard
Remove-Variable key
```

Paste it into your password manager and your local `.env`. Then clear the clipboard, including Windows clipboard history (`Win+V`, then **Clear all**).

1. Set the new version number in `infra/main.tf` (`AGENT_HUB_API_KEY`), and apply.
2. Check the API answers with the new key.
3. **Disable** the old version (reversible): `gcloud secrets versions disable <old> --secret=agent-hub-api-key`.
4. After a week without rollbacks to revisions that use it, **destroy** it: `gcloud secrets versions destroy <old> --secret=agent-hub-api-key`. Destroying can't be undone.

**If a key leaks** (pasted somewhere, committed, logged): rotate at once, and destroy the leaked version right away instead of disabling it. Revisions pinned to it can no longer start; roll back by redeploying an image instead (see "Roll back").

Check a stored version without printing it (prints only `True` or `False`):

```powershell
uv run python -c "import subprocess,re; v=subprocess.run('gcloud secrets versions access <n> --secret=agent-hub-api-key',shell=True,capture_output=True).stdout; print(bool(re.fullmatch(rb'[A-Za-z0-9_-]{32,}',v)))"
```

## Infrastructure (Terraform)

The APIs, the image repository and the Cloud Run service settings are defined in `infra/`.
State is stored in the `agent-hub-prod-518417-tfstate` bucket (versioned, never public).

```powershell
gcloud auth application-default login   # once per machine
cd infra
terraform init
terraform plan                           # shows changes, changes nothing
terraform apply                          # only after reading the plan
```

| Setting | Why |
| --- | --- |
| `AGENT_HUB_APP_ENV=prod` | `Settings` reads it, so the app knows it runs in production |
| `FORWARDED_ALLOW_IPS=*` | Uvicorn trusts Cloud Run's proxy headers, so the app sees `https`. Safe for the scheme, but the client IP from `X-Forwarded-For` can be faked (see Access and cost). |
| `max_instance_count = 1` | Cost safety. With no traffic, Cloud Run scales to zero and costs nothing. It also keeps the in-memory rate limit correct: each instance would count on its own. |
| `allUsers` as `run.invoker` | Public URL, so anyone can reach `/health`. `/chat` needs the API key and shares one rate limit. |
| `agent-hub-api` service account | The service runs as its own identity, not the project's default account. It has two permissions: `agentHubLlmCaller` (`infra/vertex.tf`, only `aiplatform.endpoints.predict`, enough to call Gemini) and reading the `agent-hub-api-key` secret (`infra/secrets.tf`). Grant more one permission at a time, when a call fails with 403. |
| `AGENT_HUB_CORS_ORIGINS` | Both URLs of the web service, as a JSON list (`jsonencode`), so browsers on the web app can read API responses. Terraform reads the URLs from the service; nothing is typed by hand. |
| Workload Identity Federation (`github` pool) | CI logs in to Google without a key. The pool has one provider per repo (`agent-hub-api`, `agent-hub-web`), and each accepts only tokens from its own repository's `main` branch, checked by repository ID, which stays the same if a repo is renamed. |
| `github-deployer` service account | What this repo's CI deploys as: push to the `agent-hub` repository, deploy the `agent-hub-api` service, and act as `agent-hub-api` only. No project-wide roles. |
| `agent-hub-web` service (`infra/web.tf`) | The web app: public, `max_instance_count = 1`, runs as the `agent-hub-web` service account with no roles. Images go to their own `agent-hub-web` repository, so web CI can't overwrite API images. |
| `github-web-deployer` service account | What agent-hub-web's CI deploys as: push to the `agent-hub-web` repository, deploy the `agent-hub-web` service, and act as `agent-hub-web` only. It can't touch the API. |
| `AGENT_HUB_API_KEY` from Secret Manager | Callers of the LLM endpoints send it as `Authorization: Bearer <key>`. Terraform creates the secret and pins a version number; the value is added with gcloud, so it never appears in Terraform state. |

Terraform ignores the container image: deploys own it, so `terraform apply` never rolls back to an old image.
