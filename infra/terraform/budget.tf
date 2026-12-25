# A monthly budget on the whole subscription, so cluster VMs in Databricks' own resource
# group count too. Azure emails you at 50% and 80% of actual spend, and when the month is
# forecast to go over. A budget only warns; it never stops anything.

resource "azurerm_consumption_budget_subscription" "monthly" {
  name            = "budget-${local.name}"
  subscription_id = "/subscriptions/${var.subscription_id}"
  amount          = var.monthly_budget
  time_grain      = "Monthly"

  time_period {
    start_date = var.budget_start
  }

  notification {
    enabled        = true
    threshold      = 50
    threshold_type = "Actual"
    operator       = "GreaterThan"
    contact_emails = [var.alert_email]
  }

  notification {
    enabled        = true
    threshold      = 80
    threshold_type = "Actual"
    operator       = "GreaterThan"
    contact_emails = [var.alert_email]
  }

  notification {
    enabled        = true
    threshold      = 100
    threshold_type = "Forecasted"
    operator       = "GreaterThan"
    contact_emails = [var.alert_email]
  }
}

output "alert_email" {
  description = "Where alerts go; the Databricks bundle uses it for job failure emails."
  value       = var.alert_email
}
