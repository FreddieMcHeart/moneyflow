# Alerts only: a budget does not stop spending. The emails go to the billing
# account's admins and users.
resource "google_billing_budget" "this" {
  billing_account = var.billing_account
  display_name    = "moneyflow-${var.project_id}"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]

    # Count spend before credits: on a credit-funded account the alerts would never fire.
    credit_types_treatment = "EXCLUDE_ALL_CREDITS"
  }

  # No currency_code: the billing account's currency applies.
  amount {
    specified_amount {
      units = tostring(var.monthly_budget)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }

  threshold_rules {
    threshold_percent = 0.9
  }

  threshold_rules {
    threshold_percent = 1.0
  }

  threshold_rules {
    threshold_percent = 1.0
    spend_basis       = "FORECASTED_SPEND"
  }

  depends_on = [google_project_service.this]
}
