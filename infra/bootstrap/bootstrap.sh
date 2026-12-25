#!/usr/bin/env bash
# One-time setup that Terraform itself needs before it can run from GitHub Actions.
# Run it once, after make tf-apply has worked from your Mac:
#
#   make bootstrap
#
# It creates two things, and is safe to run again (it reuses what already exists):
#
# 1. A place for Terraform's state: storage account st<project>tfstate<suffix> in resource
#    group rg-<project>-tfstate, container "tfstate". Signed in with Microsoft Entra ID only
#    (no storage keys), with versioning, so an older state can be restored.
# 2. An identity for GitHub Actions: app registration "<project>-github", with a federated
#    credential that trusts GitHub's sign-in tokens for jobs in this repository's
#    "azure-dev" environment. No password or secret is created: GitHub proves who it is
#    on each run.
#
# At the end it prints the values to add as GitHub Actions secrets, and writes
# infra/terraform/backend.hcl for Terraform's state location.

set -euo pipefail

PROJECT="${PROJECT:-spendlens}"
LOCATION="${LOCATION:-centralindia}"
REPO="${REPO:-idvipul/spend-lens}"

SUBSCRIPTION_ID="$(az account show --query id -o tsv)"
TENANT_ID="$(az account show --query tenantId -o tsv)"
ME="$(az ad signed-in-user show --query id -o tsv)"
SUFFIX="$(printf '%s' "$SUBSCRIPTION_ID" | md5sum 2>/dev/null | cut -c1-6 || printf '%s' "$SUBSCRIPTION_ID" | md5 | cut -c1-6)"

STATE_RG="rg-${PROJECT}-tfstate"
STATE_ACCOUNT="st${PROJECT}tfstate${SUFFIX}"
SCOPE="/subscriptions/${SUBSCRIPTION_ID}"

echo "== Terraform state storage: ${STATE_ACCOUNT}"
az group create --name "$STATE_RG" --location "$LOCATION" --tags project="$PROJECT" managed_by=bootstrap -o none
az storage account create --name "$STATE_ACCOUNT" --resource-group "$STATE_RG" --location "$LOCATION" \
  --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 --https-only true \
  --allow-blob-public-access false --allow-shared-key-access false -o none
az storage account blob-service-properties update --account-name "$STATE_ACCOUNT" \
  --resource-group "$STATE_RG" --enable-versioning true -o none
STATE_ID="$(az storage account show --name "$STATE_ACCOUNT" --resource-group "$STATE_RG" --query id -o tsv)"

assign() { # principal role scope; does nothing if the role is already there
  az role assignment create --assignee-object-id "$1" --assignee-principal-type "$4" \
    --role "$2" --scope "$3" -o none 2>/dev/null || true
}
assign "$ME" "Storage Blob Data Contributor" "$STATE_ID" User
echo "   waiting 30 seconds for your storage role to take effect"
sleep 30
az storage container create --name tfstate --account-name "$STATE_ACCOUNT" --auth-mode login -o none

echo "== GitHub Actions identity: ${PROJECT}-github"
APP_ID="$(az ad app list --display-name "${PROJECT}-github" --query '[0].appId' -o tsv)"
if [ -z "$APP_ID" ]; then
  APP_ID="$(az ad app create --display-name "${PROJECT}-github" --query appId -o tsv)"
fi
SP_ID="$(az ad sp show --id "$APP_ID" --query id -o tsv 2>/dev/null || az ad sp create --id "$APP_ID" --query id -o tsv)"

federate() { # name subject
  if ! az ad app federated-credential show --id "$APP_ID" --federated-credential-id "$1" -o none 2>/dev/null; then
    az ad app federated-credential create --id "$APP_ID" -o none --parameters \
      "{\"name\":\"$1\",\"issuer\":\"https://token.actions.githubusercontent.com\",\"subject\":\"$2\",\"audiences\":[\"api://AzureADTokenExchange\"]}"
  fi
}
# The deploy workflow runs in the GitHub environment "azure-dev", so its token says
# "environment:azure-dev"; only jobs in that environment of this repository are trusted.
federate github-azure-dev "repo:${REPO}:environment:azure-dev"

# What GitHub Actions may do: create and change resources, give roles to the identities
# SpendLens needs, and read and write Terraform's state.
assign "$SP_ID" "Contributor" "$SCOPE" ServicePrincipal
assign "$SP_ID" "Role Based Access Control Administrator" "$SCOPE" ServicePrincipal
assign "$SP_ID" "Storage Blob Data Contributor" "$STATE_ID" ServicePrincipal

cat > infra/terraform/backend.hcl <<EOF
# Where Terraform keeps its state. Written by infra/bootstrap/bootstrap.sh.
resource_group_name  = "${STATE_RG}"
storage_account_name = "${STATE_ACCOUNT}"
container_name       = "tfstate"
key                  = "${PROJECT}-dev.tfstate"
use_azuread_auth     = true
EOF

AZDB_ID="$(az ad sp show --id 2ff814a6-3304-4ab8-85cb-cd0e6f879c1d --query id -o tsv)"

cat <<EOF

Done. Wrote infra/terraform/backend.hcl.

Add these in GitHub: repository Settings > Secrets and variables > Actions > New repository secret.

  AZURE_CLIENT_ID             ${APP_ID}
  AZURE_TENANT_ID             ${TENANT_ID}
  AZURE_SUBSCRIPTION_ID       ${SUBSCRIPTION_ID}
  CI_OBJECT_ID                ${SP_ID}
  AZURE_DATABRICKS_OBJECT_ID  ${AZDB_ID}
  ALERT_EMAIL                 (the alert_email in your terraform.tfvars)
  ALLOWED_IPS                 (the allowed_ips in your terraform.tfvars, like ["203.0.113.10"])

And add these two lines to infra/terraform/terraform.tfvars:

  ci_client_id               = "${APP_ID}"
  ci_object_id               = "${SP_ID}"
  azure_databricks_object_id = "${AZDB_ID}"

Then move Terraform's state into Azure with: make tf-migrate-state
EOF
