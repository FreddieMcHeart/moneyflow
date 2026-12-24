resource "google_project_service" "this" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "firestore.googleapis.com",
    "iam.googleapis.com",
    "iap.googleapis.com",
    "run.googleapis.com",
  ])

  project = var.project_id
  service = each.value

  # Removing the module must not switch an API off under its other users.
  disable_on_destroy = false
}

data "google_project" "this" {
  project_id = var.project_id

  # No depends_on: adding an API would make the number unknown and replace the proxy settings.
}
