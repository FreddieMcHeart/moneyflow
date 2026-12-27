locals {
  released_image = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.ghcr.repository_id}/freddiemcheart/moneyflow:${var.app_version}"
}

# The app's own identity. It may read and write its database, nothing more.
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

      env {
        name  = "MONEYFLOW_AUTH"
        value = "iap"
      }

      env {
        name  = "MONEYFLOW_PEOPLE"
        value = join(",", var.people)
      }

      env {
        name  = "MONEYFLOW_IAP_AUDIENCE"
        value = "/projects/${data.google_project.this.number}/locations/${var.region}/services/moneyflow"
      }

      env {
        name  = "MONEYFLOW_DATABASE_URL"
        value = local.database_url
      }

      # The app takes today's date from the server's clock.
      env {
        name  = "TZ"
        value = var.time_zone
      }

      dynamic "env" {
        for_each = local.bank_button ? [google_cloud_run_v2_job.bank[0].id] : []

        content {
          name  = "MONEYFLOW_BANK_JOB"
          value = env.value
        }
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

  # The new version goes live only after the setup job has prepared the database.
  depends_on = [
    google_project_service.this,
    google_project_iam_member.app,
    google_cloud_run_v2_job.setup,
    google_cloud_run_v2_job_iam_member.app,
  ]
}
