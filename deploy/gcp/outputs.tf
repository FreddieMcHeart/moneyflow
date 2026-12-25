output "url" {
  description = "Address of the app."
  value       = google_cloud_run_v2_service.this.uri
}

output "project_number" {
  description = "Number of the project."
  value       = data.google_project.this.number
}

output "setup_job" {
  description = "Name of the job that prepares the database. null when image is set."
  value       = one(google_cloud_run_v2_job.setup[*].name)
}
