# Sending the 6-digit sign-in codes by email, with Azure Communication Services.
#
# The domain is one Azure manages (something.azurecomm.net), so no domain of your own is
# needed. Emails cost a fraction of a paisa each; an Azure-managed domain sends only a few
# emails a minute, which is plenty for sign-in codes.

resource "azurerm_email_communication_service" "web" {
  name                = "acs-email-${local.name}"
  resource_group_name = azurerm_resource_group.web.name
  data_location       = "India"
  tags                = local.tags
}

resource "azurerm_email_communication_service_domain" "azure" {
  name              = "AzureManagedDomain"
  email_service_id  = azurerm_email_communication_service.web.id
  domain_management = "AzureManaged"
  tags              = local.tags
}

resource "azurerm_communication_service" "web" {
  name                = "acs-${local.name}-${local.suffix}"
  resource_group_name = azurerm_resource_group.web.name
  data_location       = "India"
  tags                = local.tags
}

resource "azurerm_communication_service_email_domain_association" "web" {
  communication_service_id = azurerm_communication_service.web.id
  email_service_domain_id  = azurerm_email_communication_service_domain.azure.id
}

locals {
  email_sender = "DoNotReply@${azurerm_email_communication_service_domain.azure.mail_from_sender_domain}"
}
