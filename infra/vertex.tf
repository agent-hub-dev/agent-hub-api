# Vertex AI: the API calls Gemini as its own service account, with no API key.

resource "google_project_service" "aiplatform" {
  service            = "aiplatform.googleapis.com"
  disable_on_destroy = false
}

# Only what a Gemini call needs: generate, stream and count tokens all use
# aiplatform.endpoints.predict (tested as the service account). The predefined
# roles/aiplatform.user would also allow training jobs, endpoint deployment and
# batch jobs. Add a permission here only when a call fails with 403.
resource "google_project_iam_custom_role" "llm_caller" {
  depends_on = [google_project_service.iam]

  role_id     = "agentHubLlmCaller"
  title       = "agent-hub LLM caller"
  description = "Calls models on Vertex AI. Nothing else."
  permissions = ["aiplatform.endpoints.predict"]
}

# Project-wide because Vertex AI has no per-model IAM. The action is narrowed by
# the custom role instead. Cost isn't limited by IAM: the budget only alerts, so
# the first LLM endpoint needs auth, rate limits and a max output token cap.
resource "google_project_iam_member" "api_runtime_llm_caller" {
  project = var.project_id
  role    = google_project_iam_custom_role.llm_caller.id
  member  = "serviceAccount:${google_service_account.api_runtime.email}"
}
