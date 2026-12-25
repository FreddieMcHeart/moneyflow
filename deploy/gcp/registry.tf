# A pull-through copy of ghcr.io: Cloud Run can't pull from there directly,
# and nobody needs Docker to install.
resource "google_artifact_registry_repository" "ghcr" {
  project       = var.project_id
  location      = var.region
  repository_id = "ghcr"
  format        = "DOCKER"
  mode          = "REMOTE_REPOSITORY"

  remote_repository_config {
    common_repository {
      uri = "https://ghcr.io"
    }
  }

  depends_on = [google_project_service.this]
}
