# The request log holds whole addresses, with search text and category names.
# The app's own lines on stdout and stderr are other logs and stay.
resource "google_logging_project_exclusion" "requests" {
  project = var.project_id
  name    = "${google_cloud_run_v2_service.this.name}-request-log"

  filter = join(" AND ", [
    "resource.type=\"cloud_run_revision\"",
    "resource.labels.service_name=\"${google_cloud_run_v2_service.this.name}\"",
    "resource.labels.location=\"${google_cloud_run_v2_service.this.location}\"",
    "logName=\"projects/${var.project_id}/logs/run.googleapis.com%2Frequests\"",
  ])

  depends_on = [google_project_service.this]
}
