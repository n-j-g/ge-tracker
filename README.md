# Price history (generated)

Hourly Grand Exchange prices from the OSRS Wiki real-time price API, written by
`.github/workflows/history.yml` on `main`. This branch is replaced on every run.

- `hc/`: Hardcore Worlds, every hour since launch (data from 9 Nov 2026)
- `main/`: the main game over the same dates, for comparison
- `money_making_guides.json`: the Wiki's money making guides (bucket rows)

In each folder: one `YYYY-MM-DD.csv.gz` per UTC day
(`ts,item_id,avg_high,high_vol,avg_low,low_vol`), `hours.csv` and `items.csv`.
See `research/export_history.py`.
