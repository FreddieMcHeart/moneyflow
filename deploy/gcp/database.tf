resource "google_firestore_database" "this" {
  # A restore makes a new database: a new name in a single resource would replace the old one.
  for_each = toset(var.databases)

  project     = var.project_id
  name        = each.value
  location_id = var.region
  type        = "FIRESTORE_NATIVE"

  database_edition                    = "ENTERPRISE"
  mongodb_compatible_data_access_mode = "DATA_ACCESS_MODE_ENABLED"

  delete_protection_state = var.database_protected ? "DELETE_PROTECTION_ENABLED" : "DELETE_PROTECTION_DISABLED"
  # ABANDON: a protected database that leaves the list or is destroyed is only forgotten.
  deletion_policy = var.database_protected ? "ABANDON" : "DELETE"

  # 7 days of history, for a wrong edit noticed before the week is over.
  point_in_time_recovery_enablement = "POINT_IN_TIME_RECOVERY_ENABLED"

  lifecycle {
    # Here and not in the variable: a validation can't read another variable in Terraform 1.6.
    precondition {
      condition     = contains(var.databases, var.database)
      error_message = "database must be one of databases."
    }

    precondition {
      condition     = contains(var.databases, local.bank_database)
      error_message = "bank_database must be one of databases."
    }
  }

  depends_on = [google_project_service.this]
}

moved {
  from = google_firestore_database.this
  to   = google_firestore_database.this["moneyflow"]
}

locals {
  live          = google_firestore_database.this[var.database]
  bank_database = coalesce(var.bank_database, var.database)

  # No password: the service and the jobs sign in as their own service account.
  database_urls = {
    for name, db in google_firestore_database.this :
    name => "mongodb://${db.uid}.${db.location_id}.firestore.goog:443/${db.name}?loadBalanced=true&tls=true&retryWrites=false&authMechanism=MONGODB-OIDC&authMechanismProperties=ENVIRONMENT:gcp,TOKEN_RESOURCE:FIRESTORE"
  }

  # Limits a project grant to one database.
  database_conditions = {
    for name, db in google_firestore_database.this :
    name => "resource.name == \"projects/${var.project_id}/databases/${db.name}\""
  }

  database_url       = local.database_urls[var.database]
  database_condition = local.database_conditions[var.database]
}
