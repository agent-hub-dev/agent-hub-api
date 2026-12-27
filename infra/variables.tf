variable "project_id" {
  description = "Google Cloud project ID."
  type        = string
  default     = "agent-hub-prod-518417"
}

variable "region" {
  description = "Region for all resources."
  type        = string
  default     = "europe-west1"
}

variable "github_repository_id" {
  description = "Numeric ID of the agent-hub-api GitHub repository (stays the same if the repo is renamed)."
  type        = string
  default     = "1504219694"
}

variable "github_web_repository_id" {
  description = "Numeric ID of the agent-hub-web GitHub repository (stays the same if the repo is renamed)."
  type        = string
  default     = "1503669354"
}
