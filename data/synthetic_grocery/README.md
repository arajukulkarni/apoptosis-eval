# Synthetic Grocery Dataset (`fresh_bread_fulfillment`)

Deterministic generator for 120 fresh-bread SKUs across 6 bakery categories,
including censored POS sales (stockout capping), uncensored true demand,
forecast runs, and Store Manager Co-Pilot pairwise evaluation logs.

## Usage

```bash
python -m data.synthetic_grocery.generate --output-dir data/synthetic_grocery/out
```
