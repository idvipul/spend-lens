# Key Vault holds every secret (like the Event Hubs connection strings), so none sit in
# code, .env files or CI settings. Access is by Azure roles (RBAC), not vault policies.

resource "azurerm_key_vault" "main" {
  name                = "kv-${local.name}-${local.suffix}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"

  rbac_authorization_enabled = true
  soft_delete_retention_days = 7     # deleted secrets can be recovered for a week
  purge_protection_enabled   = false # dev only: lets terraform destroy clean up fully

  # Closed to the internet except your IP, so Terraform on your Mac can write secrets.
  # Databricks reads secrets through the private endpoint. During a deploy, the workflow
  # adds its runner's IP (ci_ips) and removes it again at the end.
  network_acls {
    default_action = "Deny"
    bypass         = "AzureServices"
    ip_rules       = concat(var.allowed_ips, var.ci_ips)
  }

  tags = local.tags
}

# You can create and read secrets. This is always you (owner_object_id), not whoever runs
# Terraform: GitHub Actions runs it too, and gets its own role in ci.tf.
resource "azurerm_role_assignment" "me_secrets_officer" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = var.owner_object_id
}

output "key_vault_uri" {
  value = azurerm_key_vault.main.vault_uri
}
