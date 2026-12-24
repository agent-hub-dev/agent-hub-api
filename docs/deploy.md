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

# Let Docker push to
