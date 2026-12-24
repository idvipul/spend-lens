# Event Hubs is Azure's managed Kafka. The Standard tier has the Kafka endpoint, so the
# publish and stream code from the streaming branch works against it with new settings:
#   bootstrap  <namespace>.servicebus.windows.net:9093
#   sign-in    SASL_SSL, PLAIN, user "$ConnectionString", password = a connection string
# Each side gets its own key with only the right it needs: producer sends, consumer listens.

resource "azurerm_eventhub_namespace" "main" {
  name                = "evhns-${local.name}-${local.suffix}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "Standard" # Basic has no Kafka endpoint
  capacity            = 1          # one throughput unit: about 1 MB/s in, 2 MB/s out

  # Closed to the internet except your IP, so spendlens publish works from your Mac.
  # Databricks reads through the private endpoint.
  network_rulesets = [{
    default_action                 = "Deny"
    public_network_access_enabled  = true
    trusted_service_access_enabled = true
    ip_rule                        = [for ip in var.allowed_ips : { ip_mask = ip, action = "Allow" }]
    virtual_network_rule           = []
  }]

  tags = local.tags
}

resource "azurerm_eventhub" "purchase_events" {
  name              = "purchase-events" # same name as the local Kafka topic
  namespace_id      = azurerm_eventhub_namespace.main.id
  partition_count   = 3
  message_retention = 1 # days; bronze keeps the history, so Event Hubs needn't
}

resource "azurerm_eventhub_consumer_group" "spark" {
  name                = "spark-bronze"
  namespace_name      = azurerm_eventhub_namespace.main.name
  eventhub_name       = azurerm_eventhub.purchase_events.name
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_eventhub_authorization_rule" "producer" {
  name                = "producer"
  namespace_name      = azurerm_eventhub_namespace.main.name
  eventhub_name       = azurerm_eventhub.purchase_events.name
  resource_group_name = azurerm_resource_group.main.name
  send                = true
}

resource "azurerm_eventhub_authorization_rule" "consumer" {
  name                = "consumer"
  namespace_name      = azurerm_eventhub_namespace.main.name
  eventhub_name       = azurerm_eventhub.purchase_events.name
  resource_group_name = azurerm_resource_group.main.name
  listen              = true
}

# The connection strings go straight into Key Vault; Terraform never prints them.
resource "azurerm_key_vault_secret" "eventhubs_producer" {
  name         = "eventhubs-producer-connection"
  value        = azurerm_eventhub_authorization_rule.producer.primary_connection_string
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.me_secrets_officer]
}

resource "azurerm_key_vault_secret" "eventhubs_consumer" {
  name         = "eventhubs-consumer-connection"
  value        = azurerm_eventhub_authorization_rule.consumer.primary_connection_string
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.me_secrets_officer]
}

output "kafka_bootstrap" {
  description = "Use as SPENDLENS_KAFKA_BOOTSTRAP to point publish and stream at Event Hubs."
  value       = "${azurerm_eventhub_namespace.main.name}.servicebus.windows.net:9093"
}
