# A monthly budget on the web app's resource group alone, so it keeps watching after the
# data platform (and its subscription budget) is destroyed. Azure emails at 80% of actual
# spend and when the month is forecast to go over. A budget only warns; it stops nothing.

resource "azurerm_consumption_budget_resource_group" "web" {
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.web.id
  amount            = var.monthly_budget
  time_grain        = "Monthly"

  time_period {
    start_date = var.budget_start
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
