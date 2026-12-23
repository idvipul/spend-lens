# The Azure Databricks workspace, and the identity Unity Catalog uses to reach the lake.
#
# New workspaces are joined to the region's Unity Catalog metastore automatically. The
# access connector is a managed identity: Unity Catalog signs in to storage as it, so no
# storage keys are ever handed to Databricks.

resource "azurerm_databricks_access_connector" "unity" {
  name                = "dbac-${local.name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location

  identity {
    type = "SystemAssigned"
  }

  tags = local.tags
}

resource "azurerm_role_assignment" "unity_reads_and_writes_lake" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.unity.identity[0].principal_id
}

resource "azurerm_databricks_workspace" "main" {
  name                        = "dbw-${local.name}"
  resource_group_name         = azurerm_resource_group.main.name
  location                    = azurerm_resource_group.main.location
  sku                         = var.databricks_sku
  managed_resource_group_name = "rg-${local.name}-databricks-managed" # where cluster VMs run

  tags = local.tags
}

output "databricks_url" {
  value = "https://${azurerm_databricks_workspace.main.workspace_url}"
}

output "access_connector_id" {
  description = "Used when creating the Unity Catalog storage credential."
  value       = azurerm_databricks_access_connector.unity.id
}
