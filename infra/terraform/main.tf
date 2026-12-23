# The resource group that holds everything SpendLens creates in Azure, and shared names.

data "azurerm_client_config" "current" {}

locals {
  name = "${var.project}-${var.environment}"
  # Storage accounts and Key Vaults need names unique across all of Azure. A short,
  # stable suffix from the subscription id keeps names unique without a random value.
  suffix = substr(md5(var.subscription_id), 0, 6)
  tags = {
    project     = var.project
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

output "resource_group" {
  value = azurerm_resource_group.main.name
}
