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
  description = "Refuse to delete any of the databases. Set to false only in a project you will throw away."
  type        = bool
  default     = true
}

variable "databases" {
  description = "Firestore databases to look after. History is on for each."
  type        = list(string)
  default     = ["moneyflow"]

  validation {
    condition = length(var.databases) > 0 && alltrue([
      for d in var.databases :
      can(regex("^([a-z][a-z0-9-]{2,61}[a-z0-9]|\\(default\\))$", d)) && !can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", d))
    ])
    error_message = "databases needs at least one Firestore database name: 4 to 63 characters of a-z, 0-9 and -, from a letter to a letter or digit."
  }
}

variable "database" {
  description = "The live one of databases: the app, the setup job, the backups and the rights use it."
  type        = string
  default     = "moneyflow"
}

variable "bank_tokens" {
  description = "Names of the bank tokens, as the accounts name them (token_env). One empty secret is made for each."
  type        = list(string)
  default     = []
  nullable    = false

  validation {
    condition     = alltrue([for t in var.bank_tokens : can(regex("^[A-Za-z_][A-Za-z0-9_]*$", t))])
    error_message = "bank_tokens takes names of environment variables: letters, digits and _, not starting with a digit. Never a token itself."
  }

  validation {
    condition     = alltrue([for t in var.bank_tokens : t != "TZ" && !startswith(t, "MONEYFLOW_")])
    error_message = "bank_tokens can't take TZ or a name starting with MONEYFLOW_: the job sets those itself."
  }
}

variable "bank_load" {
  description = "Make the job that loads the bank, and the app's button for it. Every secret needs a value first."
  type        = bool
  default     = false
  nullable    = false
}

variable "bank_schedule" {
  description = "When the bank is loaded, as a cron line read in time_zone. null means no schedule."
  type        = string
  default     = null

  validation {
    condition     = var.bank_schedule == null ? true : trimspace(var.bank_schedule) != ""
    error_message = "bank_schedule can't be empty. Set a cron line, or null for no schedule."
  }
}

variable "bank_database" {
  description = "The one of databases the bank is loaded into. null means database. Another one gets no button and no schedule."
  type        = string
  default     = null
}

variable "backup_days" {
  description = "Days a daily backup is kept."
  type        = number
  default     = 30

  validation {
    condition     = var.backup_days >= 1 && var.backup_days <= 98 && floor(var.backup_days) == var.backup_days
    error_message = "backup_days must be a whole number from 1 to 98."
  }
}

variable "time_zone" {
  description = "Time zone of the service, the jobs and the bank schedule."
  type        = string
  default     = "Europe/Kyiv"
}

variable "checker_repository" {
  description = "GitHub repository (owner/repo) whose main branch may list the backups and read whether billing is on. null makes no checker."
  type        = string
  default     = null

  validation {
    condition     = var.checker_repository == null || can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.checker_repository))
    error_message = "checker_repository must look like owner/repo."
  }
}
