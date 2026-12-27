# Lets a GitHub workflow see from outside the project that backups are made and billing
# is on. It signs in without a key and can't read a document.
resource "google_iam_workload_identity_pool" "checker" {
  count = var.checker_repository == null ? 0 : 1

  project                   = var.project_id
  workload_identity_pool_id = "moneyflow-checker"

  depends_on = [google_project_service.this]
}

resource "google_iam_workload_identity_pool_provider" "checker" {
  count = var.checker_repository == null ? 0 : 1

  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.checker[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  # Without it any repository on GitHub could ask for a token.
  attribute_condition = "assertion.repository == \"${var.checker_repository}\" && assertion.ref == \"refs/heads/main\""

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "checker" {
  count = var.checker_repository == null ? 0 : 1

  project      = var.project_id
  account_id   = "moneyflow-checker"
  display_name = "MoneyFlow backup checker"

  depends_on = [google_project_service.this]
}

resource "google_service_account_iam_member" "checker" {
  count = var.checker_repository == null ? 0 : 1

  service_account_id = google_service_account.checker[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.checker[0].name}/attribute.repository/${var.checker_repository}"
}

resource "google_project_iam_member" "checker_backups" {
  count = var.checker_repository == null ? 0 : 1

  project = var.project_id
  role    = "roles/datastore.backupsViewer"
  member  = google_service_account.checker[0].member
}

# No predefined role reads whether billing is on and nothing else.
resource "google_project_iam_custom_role" "checker" {
  count = var.checker_repository == null ? 0 : 1

  project     = var.project_id
  role_id     = "moneyflowBillingState"
  title       = "MoneyFlow billing state"
  permissions = ["resourcemanager.projects.get"]

  depends_on = [google_project_service.this]
}

resource "google_project_iam_member" "checker_billing" {
  count = var.checker_repository == null ? 0 : 1

  project = var.project_id
  role    = google_project_iam_custom_role.checker[0].name
  member  = google_service_account.checker[0].member
}

# A role on the project and not on the bank job: gcloud lists runs by project and label.
# It shows how runs of every job in the project ended, who started them and their settings
# (the address of the database, the names of the secrets), never the value of a secret.
# The role doesn't wait for bank_load: Google keeps a deleted role id reserved for weeks.
resource "google_project_iam_custom_role" "checker_runs" {
  count = var.checker_repository == null ? 0 : 1

  project     = var.project_id
  role_id     = "moneyflowJobRuns"
  title       = "MoneyFlow job runs"
  permissions = ["run.executions.list"]

  depends_on = [google_project_service.this]
}

resource "google_project_iam_member" "checker_runs" {
  count = var.checker_repository != null && var.bank_load ? 1 : 0

  project = var.project_id
  role    = google_project_iam_custom_role.checker_runs[0].name
  member  = google_service_account.checker[0].member
}
