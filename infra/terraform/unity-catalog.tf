# Unity Catalog: the tables, who may reach the storage behind them, and the secrets.
#
# storage credential   spendlens-lake: signs in to storage as the access connector
# external locations   one per container, so Databricks may use those folders
# catalog              spendlens, with schemas bronze, silver and gold and ops; its managed
#                      tables are stored in the lake container
# secret scope         spendlens: reads secrets straight from Key Vault, so jobs ask for
#                      "eventhubs-consumer-connection" and never see Key Vault keys
#
# These are Databricks objects, so the databricks provider creates them, signed in as you.
# You are a workspace admin because you created the workspace, which is enough here.

resource "databricks_storage_credential" "lake" {
  name    = "${var.project}-lake"
  comment = "The access connector's managed identity. Managed by Terraform."

  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.unity.id
  }

  # The identity needs its storage role before Unity Catalog checks the credential.
  depends_on = [azurerm_role_assignment.unity_reads_and_writes_lake]
}

resource "databricks_external_location" "containers" {
  for_each = azurerm_storage_container.lake

  name            = "${var.project}-${each.key}"
  url             = "abfss://${each.key}@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lake.name
  read_only       = each.key == "landing" # jobs only read landing; you upload with make upload
  comment         = "The ${each.key} container. Managed by Terraform."
}

resource "databricks_catalog" "spendlens" {
  name         = var.project
  storage_root = "${databricks_external_location.containers["lake"].url}${var.project}"
  comment      = "SpendLens tables: bronze, silver and gold. Managed by Terraform."
}

resource "databricks_schema" "layers" {
  for_each = toset(["bronze", "silver", "gold", "ops"]) # ops: quality check results

  catalog_name = databricks_catalog.spendlens.name
  name         = each.key
  comment      = "The ${each.key} schema. Managed by Terraform."
}

# Azure Databricks reads Key Vault as its own Microsoft app, which needs a role there.
# Its object id differs per directory; make bootstrap prints yours. (It is a variable, not a
# lookup, because looking up apps needs directory permissions GitHub Actions doesn't have.)
resource "azurerm_role_assignment" "databricks_reads_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = var.azure_databricks_object_id
}

resource "databricks_secret_scope" "spendlens" {
  name = var.project

  keyvault_metadata {
    resource_id = azurerm_key_vault.main.id
    dns_name    = azurerm_key_vault.main.vault_uri
  }

  depends_on = [azurerm_role_assignment.databricks_reads_secrets]
}

output "catalog" {
  value = databricks_catalog.spendlens.name
}
