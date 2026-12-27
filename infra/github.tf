# APIs needed to swap a GitHub token for a short-lived Google token
resource "google_project_service" "sts" {
  service            = "sts.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "iamcredentials" {
  service            = "iamcredentials.googleapis.com"
  disable_on_destroy = false
}

# Trusts GitHub's OIDC tokens. Each provider in the pool decides which repo and branch it accepts.
resource "google_iam_workload_identity_pool" "github" {
  depends_on = [google_project_service.sts]

  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
}

# agent-hub-api: only this repo's main branch
resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "agent-hub-api"
  display_name                       = "agent-hub-api"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
    "attribute.ref"           = "assertion.ref"
  }

  # Every GitHub repo gets tokens from the same issuer: this is what keeps others out.
  attribute_condition = "assertion.repository_id == '${var.github_repository_id}' && assertion.ref == 'refs/heads/main'"
}

# The identity CI deploys as
resource "google_service_account" "deployer" {
  depends_on = [google_project_service.iam]

  account_id   = "github-deployer"
  display_name = "GitHub Actions deployer"
  description  = "Pushes images and deploys agent-hub-api from CI."
}

# Workflows from this repo (that pass the condition above) may act as the deployer
# Any provider in the github pool can use this. The main-branch check lives only in the provider's attribute_condition.
resource "google_service_account_iam_member" "deployer_from_github" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository_id/${var.github_repository_id}"
}

# What the deployer may do: each grant on one resource, never project-wide
resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  repository = google_artifact_registry_repository.agent_hub.name
  location   = google_artifact_registry_repository.agent_hub.location
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_cloud_run_v2_service_iam_member" "deployer_deploy" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.developer"
  member   = "serviceAccount:${google_service_account.deployer.email}"
}

# Deploying a revision means "run it as agent-hub-api": allowed for that account only
resource "google_service_account_iam_member" "deployer_acts_as_runtime" {
  service_account_id = google_service_account.api_runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer.email}"
}
