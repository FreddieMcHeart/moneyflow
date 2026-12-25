variable "project_id" {
  description = "ID of an existing GCP project with billing linked."
  type        = string
}

variable "billing_account" {
  description = "Billing account of the project (XXXXXX-XXXXXX-XXXXXX). The budget is made on it."
  type        = string
}

variable "people" {
  description = "Google account emails that may open the app."
  type        = list(string)

  validation {
    condition     = length(var.people) > 0 && alltrue([for p in var.people : can(regex("^[^:@ ]+@[^@ ]+$", p))])
    error_message = "people needs at least one plain email address, without a \"user:\" prefix."
  }
}

variable "app_version" {
  description = "Released version of MoneyFlow (X.Y.Z). Picks the image when image is null."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.app_version))
    error_message = "app_version must look like 1.2.3, without a leading v."
  }
}

variable "monthly_budget" {
  description = "Monthly budget in whole units of the billing account's currency. Alerts only."
  type        = number

  validation {
    condition     = var.monthly_budget > 0 && floor(var.monthly_budget) == var.monthly_budget
    error_message = "monthly_budget must be a positive whole number."
  }
}

variable "oauth_client_id" {
  description = "Client id of the Web OAuth client the proxy signs people in with."
  type        = string
}

variable "oauth_client_secret" {
  description = "Secret of that client. It ends up in the Terraform state."
  type        = string
  sensitive   = true
}

variable "region" {
  description = "Region of the service and the image repository."
  type        = string
  default     = "europe-west1"
}

variable "programmatic_clients" {
  description = "OAuth client ids whose ID tokens the proxy accepts."
  type        = list(string)
  default     = []
}

variable "image" {
  description = "Container image to run instead of the released one, without the setup job. null means the image of app_version."
  type        = string
  default     = null
}

variable "min_instances" {
  description = "Instances kept running. 1 avoids a slow first page and costs money all month."
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Most instances Cloud Run may start."
  type        = number
  default     = 1
}

variable "demo_data" {
  description = "Load made-up data when the database has none."
  type        = bool
  default     = false
}

variable "database_protected" {
  description = "Refuse to delete the database. Set to false only in a project you will throw away."
  type        = bool
  default     = true
}
