resource "google_project_service" "this" {
  for_each = toset(concat(
    [
      "artifactregistry.googleapis.com",
      "billingbudgets.googleapis.com",
      "firestore.googleapis.com",
      "iam.googleapis.com",
      "iap.googleapis.com",
      "logging.googleapis.com",
      "run.googleapis.com",
    ],
    var.checker_repository == null ? [] : [
      "cloudbilling.googleapis.com",
      "iamcredentials.googleapis.com",
      "sts.googleapis.com",
    ],
    length(var.bank_tokens) == 0 ? [] : [
      "cloudscheduler.googleapis.com",
      "secretmanager.googleapis.com",
    ],
  ))

  project = var.project_id
  service = each.value

  # Removing the module must not switch an API off under its other users.
  disable_on_destroy = false
}

data "google_project" "this" {
  project_id = var.project_id

  # No depends_on: adding an API would make the number unknown and replace the proxy settings.
}
