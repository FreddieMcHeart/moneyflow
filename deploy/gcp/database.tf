resource "google_firestore_database" "this" {
  project     = var.project_id
  name        = "moneyflow"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"

  database_edition                    = "ENTERPRISE"
  mongodb_compatible_data_access_mode = "DATA_ACCESS_MODE_ENABLED"

  delete_protection_state = var.database_protected ? "DELETE_PROTECTION_ENABLED" : "DELETE_PROTECTION_DISABLED"
  # ABANDON: terraform destroy forgets a protected database and leaves it in the project.
  deletion_policy = var.database_protected ? "ABANDON" : "DELETE"

  depends_on = [google_project_service.this]
}

locals {
  # No password: the service and the job sign in as their own service account.
  database_url = "mongodb://${google_firestore_database.this.uid}.${google_firestore_database.this.location_id}.firestore.goog:443/${google_firestore_database.this.name}?loadBalanced=true&tls=true&retryWrites=false&authMechanism=MONGODB-OIDC&authMechanismProperties=ENVIRONMENT:gcp,TOKEN_RESOURCE:FIRESTORE"

  # Limits a project grant to this one database.
  database_condition = "resource.name == \"projects/${var.project_id}/databases/${google_firestore_database.this.name}\""
}
