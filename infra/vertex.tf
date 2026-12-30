# Vertex AI: the API calls Gemini as its own service account, with no API key.

resource "google_project_service" "aiplatform" {
  service            = "aiplatform.googleapis.com"
  disable_on_destroy = false
}

# The API may call models, nothing else (no training, no managing endpoints).
# Project-wide because Vertex AI has no per-model IAM: this is the one grant that
# can't be scoped to a single resource. Cost is limited in code and by the budget.
resource "google_project_iam_member" "api_runtime_vertex_user" {
  depends_on = [google_project_service.aiplatform]

  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.api_runtime.email}"
}
