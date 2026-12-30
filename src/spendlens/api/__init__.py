"""The SpendLens web API: upload a receipt, see what you spent.

The API reads each receipt with the same code as `spendlens receipts`, so a photo sent from
a phone becomes the same checked event as every other purchase. Reports come straight from
the landed events, so a new receipt shows up in the monthly totals at once, without waiting
for a Databricks run.
"""
