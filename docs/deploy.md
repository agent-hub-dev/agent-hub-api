# Deploy

How to deploy agent-hub-api to Google Cloud Run by hand.
This is temporary: Terraform (step 1.4) and deploy from CI (step 1.5) will replace it.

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
```

A budget with alerts (50%, 90%, 100% of $10 a month) is set up in
Billing → Budgets & alerts.

## Deploy

Deploy from a clean working tree only (`git status` shows nothing to commit), so the image tag matches the code inside it.
For now this deploys `develop`; from step 1.5, CI deploys `main`.

Run from the repo root:

```powershell
git checkout develop
git pull --ff-only

$TAG = git rev-parse --short HEAD
$IMAGE = "europe-west1-docker.pkg.dev/agent-hub-prod-518417/agent-hub/agent-hub-api:$TAG"

docker build -t $IMAGE .
docker push $IMAGE

gcloud run deploy agent-hub-api `
  --image $IMAGE `
  --set-env-vars "AGENT_HUB_APP_ENV=prod,FORWARDED_ALLOW_IPS=*" `
  --allow-unauthenticated `
  --max-instances 1
```

Images are tagged with the Git commit, so you always know which code is running.

| Flag | Why |
| --- | --- |
| `AGENT_HUB_APP_ENV=prod` | `Settings` reads it, so the app knows it runs in production |
| `FORWARDED_ALLOW_IPS=*` | Uvicorn trusts Cloud Run's proxy headers, so the app sees `https`. Safe for the scheme, but the client IP from `X-Forwarded-For` can be faked (see Access and cost).
| `--allow-unauthenticated` | Public URL. Fine while there's no private data. Revisit before adding real endpoints. |
| `--max-instances 1` | Cost safety. With no traffic, Cloud Run scales to zero and costs nothing. |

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

- **Access:** the service is public (`--allow-unauthenticated`). That's fine while it only serves `/health`.
  Before adding any LLM-backed endpoint, add auth and rate limiting, because every request will cost tokens.
- **Cost:** `--max-instances 1` caps how far traffic can scale the bill. With no traffic, Cloud Run scales to zero.
  A budget alert at $10 a month (50%, 90%, 100%) is set up in Billing.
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

Send all traffic to an earlier revision:

```powershell
gcloud run revisions list --service agent-hub-api
gcloud run services update-traffic agent-hub-api --to-revisions <revision-name>=100
```

Or redeploy an older image tag with the deploy command above.

After a rollback, traffic stays pinned to that revision, and new deploys get no traffic.
When the fix is deployed, send traffic back to the latest revision:

```powershell
gcloud run services update-traffic agent-hub-api --to-latest
```
