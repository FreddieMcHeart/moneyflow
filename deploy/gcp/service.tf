locals {
  released_image = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.ghcr.repository_id}/freddiemcheart/moneyflow:${var.app_version}"
}

# The app's own identity. It has no rights yet.
resource "google_service_account" "app" {
  project      = var.project_id
  account_id   = "moneyflow-app"
  display_name = "MoneyFlow app"

  depends_on = [google_project_service.this]
}

resource "google_cloud_run_v2_service" "this" {
  project     = var.project_id
  location    = var.region
  name        = "moneyflow"
  iap_enabled = true

  # The service holds no data, so terraform destroy may remove it.
  deletion_protection = false

  template {
    service_account = google_service_account.app.email

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = coalesce(var.image, local.released_image)

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        # CPU is billed only while a request runs.
        cpu_idle          = true
        startup_cpu_boost = true
      }
    }
  }

  depends_on = [google_project_service.this]
}
