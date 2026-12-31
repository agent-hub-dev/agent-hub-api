# APIs the project needs
resource "google_project_service" "run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "artifactregistry" {
  service            = "artifactregistry.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "iam" {
  service            = "iam.googleapis.com"
  disable_on_destroy = false
}

# Where Docker images are stored
resource "google_artifact_registry_repository" "agent_hub" {
  depends_on = [google_project_service.artifactregistry]

  repository_id = "agent-hub"
  location      = var.region
  format        = "DOCKER"
  description   = "agent-hub container images"
}

# Identity the API runs as. It may call Gemini (infra/vertex.tf) and read its API key
# (infra/secrets.tf), nothing else. Grant more only when it's needed.
resource "google_service_account" "api_runtime" {
  depends_on = [google_project_service.iam]

  account_id   = "agent-hub-api"
  display_name = "agent-hub-api runtime"
  description  = "Runs the agent-hub-api Cloud Run service."
}

# The API service
resource "google_cloud_run_v2_service" "api" {
  # The service reads the API key when an instance starts, so it may only change after
  # its account can read the secret
  depends_on = [
    google_project_service.run,
    google_secret_manager_secret_iam_member.api_runtime_reads_api_key,
  ]

  name     = "agent-hub-api"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.api_runtime.email

    scaling {
      # Caps the cost, and keeps the in-memory rate limit correct: each instance would
      # count on its own (src/agent_hub/core/rate_limit.py)
      max_instance_count = 1
    }

    containers {
      # Initial image only. Deploys (CI on push to main, manual as fallback) change it.
      image = "${var.region}-docker.pkg.dev/${var.project_id}/agent-hub/agent-hub-api:b3914cc"

      env {
        name  = "AGENT_HUB_APP_ENV"
        value = "prod"
      }
      env {
        name  = "FORWARDED_ALLOW_IPS"
        value = "*"
      }
      env {
        # Every URL of the web service (Cloud Run gives each service two), as the JSON
        # list the API expects. A plain URL would stop the API from starting.
        name  = "AGENT_HUB_CORS_ORIGINS"
        value = jsonencode(google_cloud_run_v2_service.web.urls)
      }
      env {
        # Read from Secret Manager when an instance starts; the value is never in
        # Terraform. Pinned, so a new version only takes effect through a reviewed change.
        # To rotate: add a version with gcloud, change the number here, apply, then
        # destroy the old version (see docs/deploy.md).
        name = "AGENT_HUB_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.api_key.secret_id
            version = "2"
          }
        }
      }
    }
  }

  lifecycle {
    # Deploys own the image; Terraform owns the settings declared here.
    ignore_changes = [
      template[0].containers[0].image,
      client,
      client_version,
    ]
  }
}

# Anyone can call the service (same as --allow-unauthenticated)
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}
