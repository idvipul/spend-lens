# Private endpoints: storage, Key Vault and Event Hubs each get a private IP address inside
# the SpendLens network, so Databricks clusters reach them without going over the internet.
#
# A private DNS zone makes the usual names point at those private IPs from inside the
# network. A cluster still asks for stspendlens....dfs.core.windows.net and gets 10.20.3.x;

locals {
  private_endpoints = {
    blob = {
      resource_id = azurerm_storage_account.lake.id
      subresource = "blob"
      dns_zone    = "privatelink.blob.core.windows.net"
    }
    dfs = {
      resource_id = azurerm_storage_account.lake.id
      subresource = "dfs" # the Data Lake (abfss://) side of the same storage account
      dns_zone    = "privatelink.dfs.core.windows.net"
    }
    vault = {
      resource_id = azurerm_key_vault.main.id
      subresource = "vault"
      dns_zone    = "privatelink.vaultcore.azure.net"
    }
    eventhubs = {
      resource_id = azurerm_eventhub_namespace.main.id
      subresource = "namespace"
      dns_zone    = "privatelink.servicebus.windows.net"
    }
  }
}

resource "azurerm_private_dns_zone" "main" {
  for_each = local.private_endpoints

  name                = each.value.dns_zone
  resource_group_name = azurerm_resource_group.main.name

  tags = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "main" {
  for_each = local.private_endpoints

  name                 = "link-${local.name}-${each.key}"
  private_dns_zone_id  = azurerm_private_dns_zone.main[each.key].id
  virtual_network_id   = azurerm_virtual_network.main.id
  registration_enabled = false

  tags = local.tags
}

resource "azurerm_private_endpoint" "main" {
  for_each = local.private_endpoints

  name                = "pe-${local.name}-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  subnet_id           = azurerm_subnet.endpoints.id

  private_service_connection {
    name                           = "psc-${local.name}-${each.key}"
    private_connection_resource_id = each.value.resource_id
    subresource_names              = [each.value.subresource]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.main[each.key].id]
  }

  tags = local.tags
}
