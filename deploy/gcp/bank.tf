locals {
  bank_tokens = toset(var.bank_tokens)
  bank_used   = length(var.bank_tokens) > 0 ? 1 : 0

  # A copy of the database is loaded by hand only.
  bank_button    = var.bank_load && local.bank_database == var.database
  bank_scheduled = local.bank_button && var.bank_schedule != null
}

# Empty: each token is put in by hand, so no value gets into the Terraform state.
resource "google_secret_manager_secret" "bank" {
  for_each = local.bank_tokens

  project   = var.project_id
  secret_id = each.value

  replication {
    auto {}
  }

  depends_on = [google_project_service.this]
}

# Logs who read a secret.
resource "google_project_iam_audit_config" "secrets" {
  count = local.bank_used

  project = var.project_id
  service = "secretmanager.googleapis.com"

  audit_log_config {
    log_type = "DATA_READ"
  }

  depends_on = [google_project_service.this]
}

# The account and its rights come before the job: new rights take minutes to work, and the
# job needs them when it is made.
resource "google_service_account" "bank" {
  count = local.bank_used

  project      = var.project_id
  account_id   = "moneyflow-bank"
  display_name = "MoneyFlow bank load"

  depends_on = [google_project_service.this]
}

resource "google_secret_manager_secret_iam_member" "bank" {
  for_each = local.bank_tokens

  project   = var.project_id
  secret_id = google_secret_manager_secret.bank[each.value].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.bank[0].member
}

resource "google_project_iam_member" "bank" {
  count = local.bank_used

  project = var.project_id
  role    = "roles/datastore.user"
  member  = google_service_account.bank[0].member

  condition {
    title      = "moneyflow-database-only"
    expression = local.database_conditions[local.bank_database]
  }
}

resource "google_cloud_run_v2_job" "bank" {
  count = var.bank_load ? 1 : 0

  project  = var.project_id
  location = var.region
  name     = "moneyflow-bank"

  # The job holds no data.
  deletion_protection = false

  template {
    task_count = 1

    template {
      # one(): without tokens there is no account, and the precondition below has to say so.
      service_account = one(google_service_account.bank[*].email)
      timeout         = "1800s"
      max_retries     = 0

      containers {
        image   = coalesce(var.image, local.released_image)
        command = ["python"]
        args    = ["-m", "moneyflow", "bank-load"]

        env {
          name  = "MONEYFLOW_DATABASE_URL"
          value = local.database_urls[local.bank_database]
        }

        env {
          name  = "TZ"
          value = var.time_zone
        }

        dynamic "env" {
          for_each = local.bank_tokens

          content {
            name = env.value

            value_source {
              secret_key_ref {
                secret = google_secret_manager_secret.bank[env.value].secret_id
                # A token is replaced with a new version, without an apply.
                version = "latest"
              }
            }
          }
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

  lifecycle {
    precondition {
      condition     = length(var.bank_tokens) > 0
      error_message = "bank_load needs bank_tokens. Set bank_tokens and apply, put each token into its secret, then set bank_load."
    }
  }

  depends_on = [
    google_cloud_run_v2_job.setup,
    google_secret_manager_secret_iam_member.bank,
    google_project_iam_member.bank,
  ]
}

# The app may start the job and can't change its settings.
resource "google_cloud_run_v2_job_iam_member" "app" {
  count = local.bank_button ? 1 : 0

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.bank[0].name
  role     = "roles/run.invoker"
  member   = google_service_account.app.member
}

resource "google_service_account" "schedule" {
  count = local.bank_scheduled ? 1 : 0

  project      = var.project_id
  account_id   = "moneyflow-schedule"
  display_name = "MoneyFlow schedule"

  depends_on = [google_project_service.this]
}

resource "google_cloud_run_v2_job_iam_member" "schedule" {
  count = local.bank_scheduled ? 1 : 0

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.bank[0].name
  role     = "roles/run.invoker"
  member   = google_service_account.schedule[0].member
}

resource "google_cloud_scheduler_job" "bank" {
  count = local.bank_scheduled ? 1 : 0

  project   = var.project_id
  region    = var.region
  name      = "moneyflow-bank"
  schedule  = var.bank_schedule
  time_zone = var.time_zone

  retry_config {
    retry_count = 3
  }

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/${google_cloud_run_v2_job.bank[0].id}:run"

    oauth_token {
      service_account_email = google_service_account.schedule[0].email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [
    google_project_service.this,
    google_cloud_run_v2_job_iam_member.schedule,
  ]
}
