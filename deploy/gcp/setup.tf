# Creating indexes needs more rights than the app may have, so a job with its own
# account prepares the database before the service is updated.
resource "google_service_account" "setup" {
  project      = var.project_id
  account_id   = "moneyflow-setup"
  display_name = "MoneyFlow setup job"

  depends_on = [google_project_service.this]
}

resource "google_project_iam_member" "setup" {
  project = var.project_id
  role    = "roles/datastore.owner"
  member  = google_service_account.setup.member

  condition {
    title      = "moneyflow-database-only"
    expression = local.database_condition
  }
}

resource "google_project_iam_member" "app" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = google_service_account.app.member

  condition {
    title      = "moneyflow-database-only"
    expression = local.database_condition
  }
}

# A new value means a new run of the job.
resource "random_id" "setup" {
  byte_length = 4

  keepers = {
    app_version = var.app_version
    demo_data   = tostring(var.demo_data)
    database    = local.live.uid
  }
}

# Only for the released image: an image set by hand has nothing to migrate.
resource "google_cloud_run_v2_job" "setup" {
  count = var.image == null ? 1 : 0

  project  = var.project_id
  location = var.region
  name     = "moneyflow-setup"

  # The job holds no data and is replaced at every new run.
  deletion_protection = false

  # The apply waits for this run, and fails when it fails.
  run_execution_token = random_id.setup.hex

  template {
    template {
      service_account = google_service_account.setup.email
      timeout         = "3600s"
      # The next apply runs the job again and it goes on from where it stopped. Two full
      # runs would not fit in the apply's own timeout of 70 minutes.
      max_retries = 0

      containers {
        image   = local.released_image
        command = ["python"]
        args    = concat(["-m", "moneyflow", "migrate"], var.demo_data ? ["--demo"] : [])

        env {
          name  = "MONEYFLOW_DATABASE_URL"
          value = local.database_url
        }

        env {
          name  = "TZ"
          value = var.time_zone
        }

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
        }
      }
    }
  }

  # Longer than the job's own limit.
  timeouts {
    create = "70m"
    update = "70m"
  }

  lifecycle {
    # A new job for every run: after a failed update Terraform would see no change
    # and the next apply would update the service; a failed create is made again.
    replace_triggered_by = [random_id.setup]
  }

  depends_on = [google_project_iam_member.setup]
}
