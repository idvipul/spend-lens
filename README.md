# SpendLens

**AI data engineering on Azure Databricks: turn grocery orders, bills and invoices into a clean, governed record of what a household buys, with spend reports and warranty reminders.**

SpendLens is purchase-centric: every order, receipt or invoice becomes one purchase record, and that same record feeds spend reports, price history and an asset view (what you own, its warranty and its return deadline). It is built on open datasets and synthetic Indian data first, so the whole pipeline runs end to end without anyone's personal data.

> Status: week 1 of a 5-week core build (Dec 17, 2026 to Jan 24, 2027). See [Roadmap](#roadmap).

## Use cases

| | Input | Output |
|---|---|---|
| **1. Spend and fees** | A grocery or food-delivery order | Monthly report of where money went, including delivery, handling, small-cart and platform fees |
| **2. Invoice to warranty** | An appliance or gadget invoice (PDF or photo) | The item, its warranty end date and return deadline, and a weekly "expiring soon" alert |

Sample report line: *"You spent ₹X on groceries in December across N orders, and ₹Y of that was fees."* Every number comes from a Gold table query; the LLM writes words, never arithmetic.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        A[Open datasets<br/>Complete Journey, Open Food Facts]
        B[Synthetic Indian orders]
        C[Receipts and invoices<br/>CORD, SROIE, PDFs]
    end
    subgraph Ingest
        K[(Kafka topic<br/>spend-events<br/>Event Hubs / Redpanda)]
        L[(Unity Catalog volumes<br/>landing.files, landing.docs)]
    end
    subgraph Lakehouse["Azure Databricks + Unity Catalog"]
        BR[Bronze<br/>raw + lineage]
        SI[Silver<br/>parsed, checked, scrubbed]
        GO[Gold<br/>star schema + marts]
        Q[Quarantine]
    end
    LLM[LLM extraction<br/>Pydantic schemas]
    OUT[Reports, alerts,<br/>SQL dashboard]

    A --> L
    B --> K
    C --> L
    L -- Auto Loader --> BR
    K -- Structured Streaming --> BR
    BR --> SI
    SI -. fails a rule .-> Q
    C --> LLM --> SI
    SI --> GO --> OUT
```

## Stack

| Area | Tools |
|---|---|
| Cloud | Azure: ADLS Gen2, Azure Databricks (Premium), Event Hubs (Kafka API), Key Vault |
| Processing | PySpark, Auto Loader, Spark Structured Streaming, Delta Lake, Flink (comparison, later) |
| Governance | Unity Catalog: catalogs, schemas, volumes, lineage, row filters |
| Quality | Lakeflow expectations, quarantine tables, PII scrubber |
| AI | LLM structured extraction with Pydantic and Instructor, MLflow evaluation |
| Delivery | Databricks Asset Bundles, GitHub Actions |
| Local dev | Python 3.11+, Redpanda (Kafka API) in Docker |

## Data model

Medallion layers in one catalog per environment (`spendlens_dev`):

| Schema | Holds |
|---|---|
| `landing` | Volumes for files before they are read |
| `bronze` | Data exactly as received, plus `_source_file`, `_dataset`, `_dataset_version`, `_ingested_at` |
| `silver` | Purchases, line items, document extractions, quarantine |
| `gold` | `fact_purchase`, `fact_line_item`, dimensions, `monthly_spend`, `fees_by_merchant`, `expiring_soon` |
| `ml` | Prompts, evaluation sets, registered models |
| `ops` | Data quality results, stream progress, LLM calls (tokens, cost, latency) |

Every input publishes the same versioned event envelope (`event_id`, `event_type`, `schema_version`, `event_time` separate from `ingested_at`, and a `storage_uri` for files, which never go on Kafka). `event_id` is derived from the source record, so replays are idempotent. See [`src/spendlens/common/envelope.py`](src/spendlens/common/envelope.py).

## Datasets

| Dataset | Used for | Licence |
|---|---|---|
| [dunnhumby The Complete Journey](https://www.dunnhumby.com/source-files/) via [completejourney-py](https://pypi.org/project/completejourney-py/) | Batch history, Kafka replay | Package MIT; simulated data for educational use |
| [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) | Receipt extraction accuracy | CC BY 4.0 |
| [SROIE](https://huggingface.co/datasets/Voxel51/scanned_receipts) | Second extraction test set | CC BY 4.0 (Hugging Face copy) |
| [Open Food Facts](https://huggingface.co/datasets/openfoodfacts/product-database), India subset | Brand and pack-size enrichment | ODbL |
| Synthetic Indian orders (generated here) | Indian apps, rupees and fees | This repo |

Raw files stay out of Git; `configs/datasets.yaml` is the registry, and each download writes a `_manifest.json` with file checksums.

Contains information from Open Food Facts, which is made available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/).

## Quickstart

```bash
git clone https://github.com/idvipul/spend-lens.git && cd spend-lens
make setup                 # .venv with dev and data extras
make test                  # unit tests
make synth                 # 30 days of synthetic Indian orders -> data/raw/synthetic_orders/v1
make data                  # download week 1 open datasets -> data/raw/
```

Then, with the Azure resources and Unity Catalog in place ([week 1 checklist](docs/week1-checklist.md)):

```bash
databricks auth login --host https://adb-<id>.<n>.azuredatabricks.net
make upload                # data/raw -> /Volumes/spendlens_dev/landing/files
make deploy                # build the wheel, deploy the bundle
make bronze                # Auto Loader: landing -> bronze
```

## Repository layout

```
configs/datasets.yaml           dataset registry (source, licence, use)
src/spendlens/common/           event envelope
src/spendlens/ingest/           dataset downloads, synthetic order generator
src/spendlens/pipelines/bronze/ Auto Loader sources and ingest
databricks.yml                  Asset Bundle
databricks/resources/           job definitions
databricks/jobs/                job entry points
databricks/sql/                 Unity Catalog setup, exit-check queries
docker-compose.yml              local Redpanda (Kafka API) and Console
tests/unit/                     unit tests
docs/                           checklists and decisions
```

Folders for silver, gold, streaming and AI are added in the week they are built.

## Roadmap

| Week | Dates | Focus | Exit check | Status |
|---|---|---|---|---|
| 1 | Dec 17 to 27 | Azure, Unity Catalog, datasets, Auto Loader into bronze, synthetic generator | Every bronze row traces to its file and dataset version | In progress |
| 2 | Dec 28 to Jan 3 | Silver and gold, quality rules, quarantine, PII scrubber, marts | Rerun gives the same counts; bad rows land in quarantine | |
| 3 | Jan 4 to 10 | Kafka (Event Hubs / Redpanda), Structured Streaming, replay producer | Restart test: no duplicates, no gaps | |
| 4 | Jan 11 to 17 | Document parsing and LLM extraction with evaluation | Field accuracy measured on three sets | |
| 5 | Jan 18 to 24 | Both use cases, monitoring, CI deploy, demo | Order and invoice flow end to end | |

After the core: Gmail forwarding (allowlisted senders only), upload API and Telegram bot, RAG over invoices, subscriptions, Flink comparison, price and inflation, Terraform.

## Results

Filled in from measured runs as the build progresses.

| Metric | Value |
|---|---|
| Bronze rows with full lineage | |
| Rerun duplicates | |
| Stream lag (p95) | |
| Extraction field accuracy (CORD / SROIE / Indian invoices) | |
| LLM cost per 1,000 documents | |

## Privacy by design

SpendLens never reads bank accounts, UPI apps or SMS. Free text is scrubbed of OTPs, card-like numbers, UPI ids and phone numbers before it reaches silver. Reports show a coverage figure so nobody mistakes it for a full bank statement.
