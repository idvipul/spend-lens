# What GitHub Actions needs inside SpendLens, so it can deploy on every merge to main.
#
# The GitHub identity itself (an app registration that trusts GitHub's sign-in tokens, with
# Contributor on the subscription) is made once by infra/bootstrap/bootstrap.sh; its
# client id goes in ci_client_id and its object id in ci_object_id. Leave both empty and
# none of this is created, so Terraform still works from your Mac alone.
#
# In Azure       Key Vault Secrets Officer, so Terraform can manage the Event Hubs secrets
# In Databricks  a workspace admin (to deploy the bundle; admins can also read every secret
#                scope, so its stream job can read Event Hubs), and full rights on the
#                spendlens catalog and the three external locations (its jobs write the tables)

locals {
  ci = var.ci_client_id != "" ? 1 : 0
}

resource "azurerm_role_assignment" "ci_secrets_officer" {
  count = local.ci

  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = var.ci_object_id
}

resource "databricks_service_principal" "ci" {
  count = local.ci

  application_id       = var.ci_client_id
  display_name         = "${var.project}-github"
  allow_cluster_create = true
  force                = true # adopt it if Azure already added it on its first sign-in
}

data "databricks_group" "admins" {
  count = local.ci

  display_name = "admins"
}

resource "databricks_group_member" "ci_admin" {
  count = local.ci

  group_id  = data.databricks_group.admins[0].id
  member_id = databricks_service_principal.ci[0].id
}

resource "databricks_grant" "ci_catalog" {
  count = local.ci

  catalog    = databricks_catalog.spendlens.name
  principal  = var.ci_client_id
  privileges = ["ALL_PRIVILEGES"]
}

resource "databricks_grant" "ci_locations" {
  for_each = local.ci == 1 ? databricks_external_location.containers : {}

  external_location = each.value.name
  principal         = var.ci_client_id
  privileges        = ["ALL_PRIVILEGES"]
}

resource "databricks_grant" "ci_credential" {
  count = local.ci

  storage_credential = databricks_storage_credential.lake.name
  principal          = var.ci_client_id
  privileges         = ["ALL_PRIVILEGES"]
}
