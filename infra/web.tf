# The web app (agent-hub-web): a static Vite build served by a small container.
# Its CI builds and deploys the image; Terraform owns everything else.

# Web images, kept apart from the API's so web CI can't overwrite API images
resource "google_artifact_registry_repository" "web" {
  depends_on = [google_project_service.artifactregistry]

  repository_id = "agent-hub-web"
  location      = var.region
  format        = "DOCKER"
  description   = "agent-hub-web container images"
}

# Identity the web app runs as. No roles: it only serves files.
resource "google_service_account" "web_runtime" {
  depends_on = [google_project_service.iam]

  account_id   = "agent-hub-web"
  display_name = "agent-hub-web runtime"
  description  = "Runs the agent-hub-web Cloud Run service."
}

# The web service
resource "google_cloud_run_v2_service" "web" {
  depends_on = [google_project_service.run]

  name     = "agent-hub-web"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.web_runtime.email

    scaling {
      max_instance_count = 1
    }

    containers {
      # Placeholder until the first deploy from agent-hub-web's CI replaces it.
      image = "us-docker.pkg.dev/cloudrun/container/hello"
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

# Anyone can open the web app
resource "google_cloud_run_v2_service_iam_member" "web_public" {
  name     = google_cloud_run_v2_service.web.name
  location = google_cloud_run_v2_service.web.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# CI login for agent-hub-web: same pool as the API, its own provider and deployer
resource "google_iam_workload_identity_pool_provider" "github_web" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "agent-hub-web"
  display_name                       = "agent-hub-web"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
    "attribute.ref"           = "assertion.ref"
  }

  attribute_condition = "assertion.repository_id == '${var.github_web_repository_id}' && assertion.ref == 'refs/heads/main'"
}

# The identity web CI deploys as
resource "google_service_account" "web_deployer" {
  depends_on = [google_project_service.iam]

  account_id   = "github-web-deployer"
  display_name = "GitHub Actions web deployer"
  description  = "Pushes images and deploys agent-hub-web from CI."
}

# Only workflows from agent-hub-web may act as the web deployer
resource "google_service_account_iam_member" "web_deployer_from_github" {
  service_account_id = google_service_account.web_deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository_id/${var.github_web_repository_id}"
}

# What the web deployer may do: each grant on one resource, never project-wide
resource "google_artifact_registry_repository_iam_member" "web_deployer_push" {
  repository = google_artifact_registry_repository.web.name
  location   = google_artifact_registry_repository.web.location
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.web_deployer.email}"
}

resource "google_cloud_run_v2_service_iam_member" "web_deployer_deploy" {
  name     = google_cloud_run_v2_service.web.name
  location = google_cloud_run_v2_service.web.location
  role     = "roles/run.developer"
  member   = "serviceAccount:${google_service_account.web_deployer.email}"
}

# Deploying a revision means "run it as agent-hub-web": allowed for that account only
resource "google_service_account_iam_member" "web_deployer_acts_as_runtime" {
  service_account_id = google_service_account.web_runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.web_deployer.email}"
}
