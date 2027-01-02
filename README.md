# SpendLens

**SpendLens shows where a household's money goes, from online orders, bills and receipts.**

It turns scattered purchases into one clean, checked record of what you bought, where, and what it really cost, then answers plain questions about it. Under the hood it is an end-to-end data engineering and AI project on Azure Databricks, built on open datasets first so the whole pipeline runs without anyone's personal data.

## What you get

A monthly summary across everything you shop and pay for. Here is a sample for November 2026:

| | Amount | Details |
|---|---:|---|
| Grocery apps | ₹8,450 | 23 orders, ₹910 in fees |
| Food delivery | ₹4,120 | 9 orders, ₹380 in fees |
| Online shopping | ₹5,600 | 4 orders |
| Bills and subscriptions | ₹2,310 | Electricity, mobile and 2 streaming plans |
| **Total tracked** | **₹20,480** | **40 entries** |

With insights under it:

- **Convenience cost you ₹1,290** in delivery, handling and platform fees.
- **Food delivery is up 35%** from October.
- **A streaming plan rises from ₹149 to ₹179** at next month's renewal.
- **Coverage:** about 70% of what you said you spend, so you know how complete the picture is.
- **Budget:** ₹4,150 of your ₹5,000 monthly budget is used, so ₹850 is left for the month.

And answers to everyday questions:

| You ask | SpendLens answers |
|---|---|
| Where did my money go this month? | "You spent ₹8,450 on grocery apps across 23 orders, and ₹910 of that was fees." |
| What is convenience costing me? | "8 of your QuickCart orders were under the free-delivery minimum, which cost you ₹240 in small-cart fees." |
| Are my groceries getting pricier? | "Milk costs you 12% more than in August." |
| When do I lose the right to return something? *(later phase)* | "The return window for your headphones closes on Friday." |

Every number comes from a SQL query on clean tables. Where an AI model is used, it writes the words, never the arithmetic.

## Who it is for

| Person | What they do | What they get | Phase |
|---|---|---|---|
| Someone who orders on grocery and food apps | Uploads order invoices or screenshots | Monthly fees per app, so they see what convenience costs | 1 on open and synthetic data, 3 with their own orders |
| A household tracking its own spending | Uploads bills, receipts and subscription screenshots | One report across shops, bills and subscriptions, with what changed and why | 2 and 3 |
| Anyone who buys gadgets or clothes | Uploads the invoice once | A reminder before the return window or warranty ends | 3 |

Phase 1 runs entirely on open and synthetic data, so the full pipeline can be built and tested before anyone shares their own purchases.

## How your data gets in

For now, by manual upload. A simple upload page takes:

- **Invoice PDFs** from shopping, grocery and food apps
- **Receipt photos** from shops
- **Screenshots** of orders, bills and subscription pages, such as an electricity bill or a streaming plan

SpendLens reads the merchant, date, items, fees and total from each one. Invoices and PDFs are the most reliable; screenshots are a fallback when nothing else is available.

SpendLens is a data platform first. The upload page is a small web app, and reports arrive by email and on a SQL dashboard. Automatic sources come later (see [Future integrations](#future-integrations)).

## How it works

1. **Collect.** Orders, bills and receipts arrive as files or as events on a Kafka topic, all in one shared format.
2. **Clean and check.** Data moves through bronze (as received), silver (parsed, deduplicated, checked) and gold (ready for reports). Rows that fail a rule go to a quarantine table.
3. **Report.** Gold tables feed the monthly summary, alerts and a SQL dashboard.

### One order, end to end

An order arrives as an event. QuickCart is a made-up app in the synthetic data, standing in for quick-commerce apps like Blinkit or Zepto, so the repository uses no real brand names or customer data.

```json
{
  "event_type": "order_placed",
  "source": "synthetic_orders",
  "event_time": "2026-11-14T19:42:10+05:30",
  "payload": {
    "app": "QuickCart",
    "items": [{"name": "Toned milk 500 ml", "quantity": 2, "unit_price": "28.00"}],
    "item_total": "56.00",
    "delivery_fee": "30.00",
    "small_cart_fee": "15.00",
    "handling_fee": "9.00",
    "total": "110.00"
  }
}
```

It becomes one row in the gold purchase table:

| order_date | app | items_total | fees_total | total |
|---|---|---|---|---|
| 2026-11-14 | QuickCart | 56.00 | 54.00 | 110.00 |

That row is what the monthly summary adds up. Every event carries a stable id, so loading the same order twice never counts it twice.

### One receipt, end to end

Put a photo or PDF in `data/receipts` and run `make receipts`. An AI model copies the merchant, date, items, fees and total. Plain code then checks that they add up to the printed total. A receipt that passes becomes the same kind of event as any order; one that doesn't goes to quarantine with the reason. The same file is never read or counted twice.

`make receipt-sample` writes a made-up receipt to try it with. Reading needs a Claude API account and is paid per receipt.

### Batch and streaming

SpendLens uses both, with the same order format in each:

- **Batch:** large files, such as months of sample orders or years of government retail prices, land in storage and Auto Loader loads them into bronze tables.
- **Streaming:** orders are replayed as live events through Kafka (Azure Event Hubs, or Redpanda locally) and Spark Structured Streaming reads them into bronze within seconds.

Both meet in the same silver and gold tables, so a report counts an order the same way however it arrived.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        A[Open Indian data<br/>retail prices, product data]
        B[Synthetic Indian orders]
        C[Receipts and bills<br/>later phase]
    end
    subgraph Ingest
        K[(Kafka topic<br/>Event Hubs / Redpanda)]
        L[(Unity Catalog volumes)]
    end
    subgraph Lakehouse["Azure Databricks + Unity Catalog"]
        BR[Bronze<br/>as received + lineage]
        SI[Silver<br/>parsed, checked]
        GO[Gold<br/>purchases + marts]
        Q[Quarantine]
    end
    LLM[AI extraction<br/>later phase]
    OUT[Monthly summary,<br/>alerts, dashboard]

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

## Phases

| Phase | What it adds |
|---|---|
| 1. Spend analysis on open data | Synthetic Indian orders at large volume and India's monthly retail prices, batch and streaming ingestion, medallion layers, data quality checks, spend and fee reports |
| 2. Receipts and bills with AI | Reading receipt photos and PDF bills with an AI model, measured for accuracy; matching items to products; price changes over time |
| 3. Your own inputs | The upload page for invoice PDFs, receipt photos and screenshots, and purchase records with return and warranty reminders |

## Future integrations

Ideas for after the core phases, each optional for the user:

- **Gmail:** forward order and bill emails from senders you allow; one-time passwords and other personal details are removed first.
- **Telegram bot:** send a receipt photo or screenshot from your phone.
- **UPI and bank data:** only through India's regulated, consent-based Account Aggregator framework and a licensed partner, never by reading UPI apps or SMS.
- **More spend types:** cabs, fuel, medicines and travel.
- **Shared spends:** split orders with flatmates or family and see who owes whom.

## Datasets

| Dataset | Used for | Where it comes from | Licence |
|---|---|---|---|
| Synthetic Indian orders | Orders and bills from made-up Indian apps and billers, in rupees with app fees, at any volume | Generated in this repository | This repository |
| [India food prices](https://data.humdata.org/dataset/wfp-food-prices-for-india), World Food Programme, from the Department of Consumer Affairs | Monthly retail prices of essentials such as milk, atta, onion and oil in five zones of India since 1994, to compare your prices with the market | Humanitarian Data Exchange (`make prices`) | [CC BY-IGO](https://creativecommons.org/licenses/by/3.0/igo/) |
| [Open Food Facts](https://world.openfoodfacts.org/data), India subset | Brands, pack sizes and categories, to say what each grocery item is | Open Food Facts daily export (`make products`) | [ODbL](https://opendatacommons.org/licenses/odbl/1-0/) |
| [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) and [SROIE](https://huggingface.co/datasets/Voxel51/scanned_receipts) | Measuring how accurately receipts are read | Hugging Face (`make measure-receipts`) | CC BY 4.0 |

Raw data files never go into Git.

Market prices: World Food Programme Price Database, using data from the Department of Consumer Affairs, Government of India, under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). SpendLens averages the zones and compares them with purchases; WFP does not endorse this project.

Contains information from Open Food Facts, which is made available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/).

## Tech stack

| Area | Tools |
|---|---|
| Cloud | Azure: ADLS Gen2, Azure Databricks, Event Hubs, Key Vault, Container Apps |
| Processing | PySpark, Auto Loader, Structured Streaming, Delta Lake |
| Governance | Unity Catalog: catalogs, volumes, lineage, access control |
| Quality | Data quality checks, quarantine tables, sums checked by code |
| AI | Claude reads receipts into typed fields (Pydantic), accuracy measured on public labelled receipts |
| Delivery | Docker, GitHub Container Registry, Databricks Asset Bundles, Terraform, GitHub Actions |

## Privacy by design

- SpendLens works from orders, bills and receipts you share. It does not read bank accounts, UPI apps or SMS; any future bank or UPI link would be opt-in and through a regulated channel.
- Removing one-time passwords, card-like numbers, UPI ids and phone numbers in code, before data reaches silver, is planned.
- Receipt files you choose to read are sent to the Claude API, and nothing else is. The model is told to leave out names, phone numbers, addresses, UPI ids and card numbers.
- Secrets live in Azure Key Vault or as Azure Container Apps secrets, never in code or Git.
- Reports will show a coverage figure, so nobody mistakes them for a full bank statement.

## Getting started

Needs Python 3.11 or newer, Git and Docker.

```bash
git clone https://github.com/idvipul/spend-lens.git
cd spend-lens
make setup   # virtual environment, dependencies and pre-commit hooks
make test
```

### Try the app on your laptop

1. Copy `.env.example` to `.env`. Add a Claude API key as `ANTHROPIC_API_KEY`, and one or more access keys as `SPENDLENS_ACCESS_KEYS=yourname:a-long-random-key`. To try signing in, also set `SPENDLENS_ALLOWED_EMAILS` and `SPENDLENS_SESSION_SECRET`; with `SPENDLENS_EMAIL_CONNECTION=console` the 6-digit codes are printed in the terminal.
2. Run `make api` and open http://127.0.0.1:8000.
3. Sign in, or enter your access key, then take or choose a photo of a receipt. SpendLens reads it, checks that it adds up, and shows it with your spend by month and by kind of spend, like shops, bills and food delivery. Set a monthly budget to see how much of it this month has used: the bar turns orange from 80% and red past the limit.

On an iPhone, open the page in Safari and choose **Share > Add to Home Screen** to use it like an app. The API itself is described at http://127.0.0.1:8000/docs once `SPENDLENS_DOCS=true` is in `.env`.

### The app on the web

The web app runs on Azure Container Apps in Central India, at https://ca-spendlens-web.redriver-dc81d23f.centralindia.azurecontainerapps.io, with Azure's own certificate; a plain http visit is sent on to https. It starts when someone opens it and stops when nobody does, so it costs close to nothing while idle, and the first visit after a quiet spell takes a few seconds. Receipts and photos are kept on an Azure Files share, the Claude key and access keys reach the app as secrets, and a daily cap on new receipts keeps the Claude bill in check. Its Terraform lives in `infra/web`, apart from the data platform's, so either can be removed without touching the other.

SpendLens is open to invited people. Their emails are on an allow-list, and they sign in with Google or with a 6-digit code sent to their email, so there are no passwords to store or leak. A code works once, for 10 minutes, and only a keyed hash of it is kept. A signed-in device keeps a signed session for 30 days, and it stops working as soon as the email leaves the list. Each person sees only their own receipts. Someone not on the list can ask to join from the sign-in page, and the owner gets their request by email.

### The iPhone app

`ios/SpendLens` is a SwiftUI app for iPhone that uses the same server as the web app, so each person sees the same receipts and budget on both. It signs in with the same 6-digit email code or an access key, and keeps the session in the iPhone's Keychain. It shows this month's spend and budget, spend by kind and by month, and the receipts, which can be deleted or shared as a CSV. A receipt can be added from the camera or from Photos, and each photo goes up as a JPEG of at most 2000 pixels. To try it, open `ios/SpendLens/SpendLens.xcodeproj` in Xcode and press Run.

## Status

Phases 1 and 2 run end to end: synthetic orders and market prices through batch and streaming pipelines on Azure Databricks, data quality checks, and receipts read by AI and checked before they count. Phase 3 has the upload API, the web app, which runs on Azure Container Apps, and an iPhone app on the same server.
