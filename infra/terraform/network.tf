# SpendLens's own private network in Azure (a virtual network, or VNet).
#
#   10.20.0.0/16   the SpendLens network
#   10.20.1.0/24   snet-dbw-host        Databricks cluster machines (host side)
#   10.20.2.0/24   snet-dbw-container   Databricks cluster machines (container side)
#   10.20.3.0/24   snet-endpoints       private endpoints for storage, Key Vault, Event Hubs
#
# Databricks clusters get no public IP addresses. Their outbound traffic, like package
# downloads and the link to the Databricks control plane, leaves through one NAT gateway
# with one fixed public IP. Azure no longer gives new subnets a default way out.

locals {
  address_space = "10.20.0.0/16"
  subnets = {
    host      = "10.20.1.0/24"
    container = "10.20.2.0/24"
  }
}

resource "azurerm_virtual_network" "main" {
  name                = "vnet-${local.name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  address_space       = [local.address_space]

  tags = local.tags
}

# Databricks needs two subnets of its own, handed over (delegated) to it.
resource "azurerm_subnet" "databricks" {
  for_each = local.subnets

  name                            = "snet-dbw-${each.key}"
  resource_group_name             = azurerm_resource_group.main.name
  virtual_network_name            = azurerm_virtual_network.main.name
  address_prefixes                = [each.value]
  default_outbound_access_enabled = false # traffic out goes through the NAT gateway

  delegation {
    name = "databricks"
    service_delegation {
      name = "Microsoft.Databricks/workspaces"
      actions = [
        "Microsoft.Network/virtualNetworks/subnets/join/action",
        "Microsoft.Network/virtualNetworks/subnets/prepareNetworkPolicies/action",
        "Microsoft.Network/virtualNetworks/subnets/unprepareNetworkPolicies/action",
      ]
    }
  }
}

# A firewall rule set for the two subnets. Databricks adds and manages the rules it needs.
resource "azurerm_network_security_group" "databricks" {
  name                = "nsg-${local.name}-databricks"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location

  tags = local.tags
}

resource "azurerm_subnet_network_security_group_association" "databricks" {
  for_each = azurerm_subnet.databricks

  subnet_id                 = each.value.id
  network_security_group_id = azurerm_network_security_group.databricks.id
}

# The one way out to the internet for the Databricks subnets.
resource "azurerm_public_ip" "nat" {
  name                = "pip-${local.name}-nat"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  allocation_method   = "Static"
  sku                 = "Standard"

  tags = local.tags
}

resource "azurerm_nat_gateway" "main" {
  name                = "ng-${local.name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku_name            = "Standard"

  tags = local.tags
}

resource "azurerm_nat_gateway_public_ip_association" "main" {
  nat_gateway_id       = azurerm_nat_gateway.main.id
  public_ip_address_id = azurerm_public_ip.nat.id
}

resource "azurerm_subnet_nat_gateway_association" "databricks" {
  for_each = azurerm_subnet.databricks

  subnet_id      = each.value.id
  nat_gateway_id = azurerm_nat_gateway.main.id
}

# Private endpoints (see private-endpoints.tf) get their private IP addresses here.
resource "azurerm_subnet" "endpoints" {
  name                            = "snet-endpoints"
  resource_group_name             = azurerm_resource_group.main.name
  virtual_network_name            = azurerm_virtual_network.main.name
  address_prefixes                = ["10.20.3.0/24"]
  default_outbound_access_enabled = false
}

output "nat_public_ip" {
  description = "The address Databricks clusters use on the internet."
  value       = azurerm_public_ip.nat.ip_address
}
