# APIs the project needs
resource "google_project_service" "run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "artifactregistry" {
  service            = "artifactregistry.googleapis.com"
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

# The API service
resource "google_cloud_run_v2_service" "api" {
  depends_on = [google_project_service.run]

  name     = "agent-hub-api"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    scaling {
      max_instance_count = 1
    }

    containers {
      # Initial image only. Deploys (manual now, CI from step 1.5) change it.
      image = "${var.region}-docker.pkg.dev/${var.project_id}/agent-hub/agent-hub-api:b3914cc"

      env {
        name  = "AGENT_HUB_APP_ENV"
        value = "prod"
      }
      env {
        name  = "FORWARDED_ALLOW_IPS"
        value = "*"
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
