# A root that calls the module. Outside this repo, replace the source with
# "git::https://github.com/freddiemcheart/moneyflow.git//deploy/gcp?ref=vX.Y.Z".

terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 7.0"
    }
  }
}

# The budget and proxy APIs refuse a user's sign-in without a quota project.
provider "google" {
  user_project_override = true
  billing_project       = var.project_id
}

provider "google-beta" {
  user_project_override = true
  billing_project       = var.project_id
}

variable "project_id" {
  type = string
}

variable "billing_account" {
  type = string
}

variable "people" {
  type = list(string)
}

variable "app_version" {
  type = string
}

variable "monthly_budget" {
  type = number
}

variable "oauth_client_id" {
  type = string
}

variable "oauth_client_secret" {
  type      = string
  sensitive = true
}

variable "programmatic_clients" {
  type    = list(string)
  default = []
}

variable "image" {
  type    = string
  default = null
}

variable "demo_data" {
  type    = bool
  default = false
}

variable "database_protected" {
  type    = bool
  default = true
}

variable "databases" {
  type    = list(string)
  default = ["moneyflow"]
}

variable "database" {
  type    = string
  default = "moneyflow"
}

variable "bank_tokens" {
  type    = list(string)
  default = []
}

variable "bank_load" {
  type    = bool
  default = false
}

variable "bank_schedule" {
  type    = string
  default = null
}

variable "bank_database" {
  type    = string
  default = null
}

variable "backup_days" {
  type    = number
  default = 30
}

variable "time_zone" {
  type    = string
  default = "Europe/Kyiv"
}

variable "checker_repository" {
  type    = string
  default = null
}

module "moneyflow" {
  source = "../"

  project_id           = var.project_id
  billing_account      = var.billing_account
  people               = var.people
  app_version          = var.app_version
  monthly_budget       = var.monthly_budget
  oauth_client_id      = var.oauth_client_id
  oauth_client_secret  = var.oauth_client_secret
  programmatic_clients = var.programmatic_clients
  image                = var.image
  demo_data            = var.demo_data
  database_protected   = var.database_protected
  databases            = var.databases
  database             = var.database
  bank_tokens          = var.bank_tokens
  bank_load            = var.bank_load
  bank_schedule        = var.bank_schedule
  bank_database        = var.bank_database
  backup_days          = var.backup_days
  time_zone            = var.time_zone
  checker_repository   = var.checker_repository
}

output "url" {
  value = module.moneyflow.url
}

output "project_number" {
  value = module.moneyflow.project_number
}

output "setup_job" {
  value = module.moneyflow.setup_job
}

output "checker_provider" {
  value = module.moneyflow.checker_provider
}

output "checker_account" {
  value = module.moneyflow.checker_account
}
