# Monitoring: logs in one place, and emails when Azure sees trouble.
#
# Log Analytics   one workspace where Databricks and Event Hubs send their logs, so you can
#                 search them with KQL in the portal (Logs). Capped at 1 GB a day.
# Action group    who gets alert emails: alert_email.
# Metric alerts   Event Hubs refusing requests (throttled, over its throughput unit) or
#                 failing on its side (server errors).
#
# The rest of the alerting lives elsewhere: Databricks emails when a job fails or runs
# long (resources/jobs.yml), a failed data quality check fails the job, and the budget
# emails on cost (budget.tf).

resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = 30 # the first 31 days are included in the price
  daily_quota_gb      = 1  # stop collecting for the day after 1 GB, so logs can't run up a bill

  tags = local.tags
}

# Databricks: who ran which job and cluster, Unity Catalog access, and secret reads.
# Azure renames and drops Databricks log categories over time, so ask Azure which ones this
# workspace offers and send all of them; the daily cap keeps the cost down.
data "azurerm_monitor_diagnostic_categories" "databricks" {
  resource_id = azurerm_databricks_workspace.main.id
}

locals {
  databricks_log_categories = toset(data.azurerm_monitor_diagnostic_categories.databricks.log_category_types)
}

resource "azurerm_monitor_diagnostic_setting" "databricks" {
  count = length(local.databricks_log_categories) > 0 ? 1 : 0

  name                       = "to-log-analytics"
  target_resource_id         = azurerm_databricks_workspace.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  dynamic "enabled_log" {
    for_each = local.databricks_log_categories
    content {
      category = enabled_log.value
    }
  }
}

# Event Hubs: its operations log and every metric (messages in and out, errors, throttling).
resource "azurerm_monitor_diagnostic_setting" "eventhubs" {
  name                       = "to-log-analytics"
  target_resource_id         = azurerm_eventhub_namespace.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  enabled_log {
    category = "OperationalLogs"
  }

  enabled_metric {
    category = "AllMetrics"
  }
}

resource "azurerm_monitor_action_group" "email" {
  name                = "ag-${local.name}-email"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "spendlens" # at most 12 characters; shown in the email

  email_receiver {
    name                    = "owner"
    email_address           = var.alert_email
    use_common_alert_schema = true
  }

  tags = local.tags
}

locals {
  eventhubs_alerts = {
    throttled = {
      metric      = "ThrottledRequests"
      description = "Event Hubs refused requests because one throughput unit was not enough."
    }
    server-errors = {
      metric      = "ServerErrors"
      description = "Event Hubs failed requests on its side."
    }
  }
}

resource "azurerm_monitor_metric_alert" "eventhubs" {
  for_each = local.eventhubs_alerts

  name                = "alert-${local.name}-eventhubs-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  scopes              = [azurerm_eventhub_namespace.main.id]
  description         = each.value.description
  severity            = 2       # warning
  frequency           = "PT5M"  # check every 5 minutes
  window_size         = "PT15M" # over the last 15 minutes

  criteria {
    metric_namespace = "Microsoft.EventHub/namespaces"
    metric_name      = each.value.metric
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 0
  }

  action {
    action_group_id = azurerm_monitor_action_group.email.id
  }

  tags = local.tags
}

output "log_analytics_workspace" {
  value = azurerm_log_analytics_workspace.main.name
}
