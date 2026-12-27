output "workload_identity_provider" {
  description = "Full provider name for google-github-actions/auth."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "deployer_service_account" {
  description = "Service account CI deploys as."
  value       = google_service_account.deployer.email
}

output "web_url" {
  description = "Main URL of the web app."
  value       = google_cloud_run_v2_service.web.uri
}

output "web_workload_identity_provider" {
  description = "Full provider name for google-github-actions/auth in agent-hub-web."
  value       = google_iam_workload_identity_pool_provider.github_web.name
}

output "web_deployer_service_account" {
  description = "Service account agent-hub-web's CI deploys as."
  value       = google_service_account.web_deployer.email
}
