.PHONY: setup lint format test check clean docker-build docker-run up down logs kafka-smoke data prices products receipt-sample receipts measure-receipts pipeline publish stream show api tf-init tf-plan tf-apply tf-destroy upload publish-azure bundle-validate bundle-deploy bundle-run-batch bundle-run-stream bootstrap tf-migrate-state

PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin
IMAGE := spendlens:dev
TF := terraform -chdir=infra/terraform

setup:  ## Create the virtual env, install the package, dev tools and Spark, install git hooks
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e ".[dev,spark,ai,api]"
	$(BIN)/pre-commit install

lint:  ## Check style and common bugs
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format:  ## Fix style
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

test:  ## Run the tests
	$(BIN)/pytest

check: lint test  ## Everything CI runs, locally
	$(BIN)/pre-commit run --all-files

clean:  ## Remove caches
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

docker-build:  ## Build the spendlens image
	docker build -t $(IMAGE) .

docker-run: docker-build  ## Run the image once
	docker run --rm $(IMAGE)

up:  ## Start local Kafka (Redpanda) and its console
	docker compose up -d --wait

down:  ## Stop local services (add -v to docker compose down to also delete data)
	docker compose down

logs:  ## Follow local service logs
	docker compose logs -f

kafka-smoke:  ## Send one message to local Kafka and read it back
	docker exec spendlens-redpanda rpk topic create smoke-test || true
	echo '{"hello": "spendlens"}' | docker exec -i spendlens-redpanda rpk topic produce smoke-test
	docker exec spendlens-redpanda rpk topic consume smoke-test --num 1

data:  ## Generate sample purchases and land them as events under data/
	$(BIN)/spendlens generate
	$(BIN)/spendlens ingest

prices:  ## Download India's retail food prices (about 26 MB) to data/landing/prices
	$(BIN)/spendlens prices

products:  ## Download packaged foods sold in India (reads 1.6 GB, keeps about 2 MB; 5 to 15 minutes)
	$(BIN)/spendlens products

receipt-sample:  ## Write a made-up receipt to data/receipts, to try make receipts with
	$(BIN)/spendlens receipts --sample

receipts:  ## Read the photos and PDFs in data/receipts with an AI model and land them (paid API)
	$(BIN)/spendlens receipts

LIMIT ?= 25
measure-receipts:  ## Measure reading accuracy on 25 receipts of each public dataset (paid API)
	$(BIN)/spendlens measure-receipts --dataset sroie --limit $(LIMIT)
	$(BIN)/spendlens measure-receipts --dataset cord --limit $(LIMIT)

pipeline:  ## Build the bronze, silver and gold Delta tables under data/lake
	$(BIN)/spendlens pipeline

publish:  ## Register the event schema and send landed events to local Kafka (needs make up)
	$(BIN)/spendlens register-schema
	$(BIN)/spendlens publish

stream:  ## Read new Kafka events into bronze with Spark streaming, then rebuild silver and gold
	$(BIN)/spendlens stream

show:  ## Print a lake table, for example: make show TABLE=gold.monthly_spend
	$(BIN)/spendlens show $(TABLE)

api:  ## Run the web API on http://127.0.0.1:8000 (keys from .env; docs at /docs)
	set -a; [ -f .env ] && . ./.env; set +a; $(BIN)/spendlens serve

tf-init:  ## Download the Terraform providers and connect to the state in Azure
	$(TF) init -backend-config=backend.hcl

bootstrap:  ## One time: create Terraform's state storage and the GitHub Actions identity
	infra/bootstrap/bootstrap.sh

tf-migrate-state:  ## One time, after make bootstrap: move the state from your Mac to Azure
	$(TF) init -migrate-state -backend-config=backend.hcl

tf-plan:  ## Show what Terraform would create or change in Azure, without changing anything
	$(TF) plan -out=tfplan

tf-apply:  ## Create or change the Azure resources exactly as the last tf-plan showed
	$(TF) apply tfplan

tf-destroy:  ## Delete every Azure resource Terraform created (asks first)
	$(TF) destroy


# The public web app (infra/web): its own Terraform and state, apart from the data platform.
# TAG is the image to run: by default this commit's short id, which the Web image workflow
# builds when the commit is on main. az login first.
.PHONY: web-init web-plan web-apply web-url web-destroy
TFW := terraform -chdir=infra/web
TAG ?= $(shell git rev-parse --short=7 HEAD)

web-init:  ## Download the providers and connect to the web app's state in Azure
	$(TFW) init -backend-config=backend.hcl

web-plan:  ## Show what would change for the web app, running image TAG
	$(TFW) plan -var image_tag=$(TAG) -out=tfplan

web-apply:  ## Create or update the web app exactly as the last web-plan showed
	$(TFW) apply tfplan

web-url:  ## Print the web app's public address
	@$(TFW) output -raw url; echo

web-destroy:  ## Delete the web app, its storage and every receipt in it (asks first)
	$(TFW) destroy -var image_tag=$(TAG)

# Azure and Databricks. Each value below is read from Terraform's outputs, so run
# make tf-apply first, and az login before any of these.
TF_OUT = $(TF) output -raw
DATABRICKS = DATABRICKS_HOST=$$($(TF_OUT) databricks_url) DATABRICKS_AUTH_TYPE=azure-cli databricks
BUNDLE_VARS = --var storage_account=$$($(TF_OUT) storage_account) \
	--var kafka_bootstrap=$$($(TF_OUT) kafka_bootstrap) --var alert_email=$$($(TF_OUT) alert_email)

upload:  ## Copy data/landing to the landing container in Azure storage (azcopy, signed in as az login)
	AZCOPY_AUTO_LOGIN_TYPE=AZCLI azcopy copy "data/landing/*" \
		"https://$$($(TF_OUT) storage_account).blob.core.windows.net/landing" --recursive --overwrite=ifSourceNewer

publish-azure:  ## Send landed events to Event Hubs, signed in with the producer secret from Key Vault
	SPENDLENS_KAFKA_BOOTSTRAP=$$($(TF_OUT) kafka_bootstrap) \
	SPENDLENS_KAFKA_CONNECTION_STRING="$$(az keyvault secret show --query value -o tsv \
		--id $$($(TF_OUT) key_vault_uri)secrets/eventhubs-producer-connection)" \
	$(BIN)/spendlens publish

bundle-validate:  ## Check the Databricks bundle (databricks.yml and resources/)
	$(DATABRICKS) bundle validate $(BUNDLE_VARS)

bundle-deploy:  ## Build the wheel and create or update the Databricks jobs
	$(DATABRICKS) bundle deploy $(BUNDLE_VARS)

bundle-run-batch:  ## Run the batch job once (landing files to gold) and wait for it
	$(DATABRICKS) bundle run spendlens_batch $(BUNDLE_VARS)

bundle-run-stream:  ## Run the stream job once (new Event Hubs messages to gold) and wait for it
	$(DATABRICKS) bundle run spendlens_stream $(BUNDLE_VARS)
