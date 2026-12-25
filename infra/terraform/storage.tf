# The data lake: one ADLS Gen2 storage account (Blob storage with real folders switched on).
#
# landing      raw event files arrive here, as data/landing does on your Mac
# lake         bronze, silver and gold Delta tables, owned by Unity Catalog
# checkpoints  where streaming jobs remember how far they have read

resource "azurerm_storage_account" "lake" {
  name                     = "st${var.project}${var.environment}${local.suffix}"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_kind             = "StorageV2"
  account_tier             = "Standard"
  account_replication_type = "LRS" # three copies in one data centre; enough for dev

  is_hns_enabled                  = true # hierarchical namespace = ADLS Gen2
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false

  # Closed to the internet except your IP. Databricks clusters come in through the
  # private endpoints; Unity Catalog's access connector is let in by name.
  network_rules {
    default_action = "Deny"
    bypass         = ["AzureServices"]
    ip_rules       = var.allowed_ips

    private_link_access {
      endpoint_resource_id = azurerm_databricks_access_connector.unity.id
    }
  }

  tags = local.tags
}

resource "azurerm_storage_container" "lake" {
  for_each = toset(["landing", "lake", "checkpoints"])

  name                  = each.key
  storage_account_id    = azurerm_storage_account.lake.id
  container_access_type = "private"
}

# You can upload landing files and look at the lake from your Mac (make upload). Always you
# (owner_object_id), whether Terraform runs on your Mac or in GitHub Actions.
resource "azurerm_role_assignment" "me_lake_contributor" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = var.owner_object_id
}

output "storage_account" {
  value = azurerm_storage_account.lake.name
}

output "lake_url" {
  description = "Base address for Delta tables, used by Unity Catalog's external location."
  value       = "abfss://lake@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
}
