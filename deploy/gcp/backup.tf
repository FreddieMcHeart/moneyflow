# Backups stay when the schedule or the database is deleted.
resource "google_firestore_backup_schedule" "daily" {
  project   = var.project_id
  database  = local.live.name
  retention = "${var.backup_days * 24 * 60 * 60}s"

  daily_recurrence {}
}
