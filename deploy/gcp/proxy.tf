# Identity-Aware Proxy calls the service as this account.
resource "google_project_service_identity" "iap" {
  provider = google-beta

  project = var.project_id
  service = "iap.googleapis.com"

  depends_on = [google_project_service.this]
}

# The only caller of the service: everyone else comes in through the proxy.
resource "google_cloud_run_v2_service_iam_member" "iap_invoker" {
  project  = var.project_id
  location = google_cloud_run_v2_service.this.location
  name     = google_cloud_run_v2_service.this.name
  role     = "roles/run.invoker"
  member   = google_project_service_identity.iap.member
}

resource "google_iap_web_cloud_run_service_iam_member" "people" {
  for_each = toset(var.people)

  project                = var.project_id
  location               = google_cloud_run_v2_service.this.location
  cloud_run_service_name = google_cloud_run_v2_service.this.name
  role                   = "roles/iap.httpsResourceAccessor"
  member                 = "user:${each.value}"
}

resource "google_iap_settings" "this" {
  name = "projects/${data.google_project.this.number}/iap_web/cloud_run-${var.region}/services/${google_cloud_run_v2_service.this.name}"

  access_settings {
    oauth_settings {
      client_id            = var.oauth_client_id
      client_secret        = var.oauth_client_secret
      programmatic_clients = var.programmatic_clients
    }
  }
}
