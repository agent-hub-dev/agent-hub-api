# Secrets the API reads at runtime. Terraform creates the containers and decides who may
# read them; the values are added with gcloud, so they never appear in Terraform state.

resource "google_project_service" "secretmanager" {
  service            = "secretmanager.googleapis.com"
  disable_on_destroy = false
}

# The key that callers send as `Authorization: Bearer <key>`
resource "google_secret_manager_secret" "api_key" {
  depends_on = [google_project_service.secretmanager]

  secret_id = "agent-hub-api-key"

  # Stored only in the API's region, not replicated worldwide
  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
}

# Only the API's runtime account may read it, and only this one secret
resource "google_secret_manager_secret_iam_member" "api_runtime_reads_api_key" {
  secret_id = google_secret_manager_secret.api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api_runtime.email}"
}
