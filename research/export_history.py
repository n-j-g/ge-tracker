#!/usr/bin/env python3
"""Export an hourly price-history database as small daily files, easy to move around.

    python3 research/export_history.py data/history/hc_prices_1h.sqlite export/hc

Writes into the output folder:
    YYYY-MM-DD.csv.gz   one per UTC day: ts,item_id,avg_high,high_vol,avg_low,low_vol
                        (ts = start of the hour, Unix seconds; an empty price = no trades)
    hours.csv           every hour downloaded and how many items had trades in it
    items.csv           item_id,name,buy_limit,members,value,highalch

Standard library only. The daily history workflow publishes these on the
repository's `price-history` branch.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DAY = 86400


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def export(db: Path, out: Path) -> dict:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "items.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "name", "buy_limit", "members", "value", "highalch"])
        w.writerows(con.execute("SELECT item_id, name, buy_limit, members, value, highalch FROM items "
                                "ORDER BY item_id"))
    hours = con.execute("SELECT ts, n_items FROM fetched ORDER BY ts").fetchall()
    with open(out / "hours.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "utc", "n_items"])
        w.writerows((ts, datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:00"), n) for ts, n in hours)
    days = sorted({ts // DAY for ts, n in hours if n})
    rows = 0
    for d in days:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["ts", "item_id", "avg_high", "high_vol", "avg_low", "low_vol"])
        for r in con.execute("SELECT ts, item_id, avg_high, high_vol, avg_low, low_vol FROM prices "
                             "WHERE ts >= ? AND ts < ? ORDER BY ts, item_id", (d * DAY, (d + 1) * DAY)):
            w.writerow([_fmt(v) for v in r])
            rows += 1
        name = datetime.fromtimestamp(d * DAY, timezone.utc).strftime("%Y-%m-%d") + ".csv.gz"
        # mtime=0: the same data always gives the same file
        with gzip.GzipFile(out / name, "wb", mtime=0) as g:
            g.write(buf.getvalue().encode())
    return {"days": len(days), "hours": sum(1 for _, n in hours if n), "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args(argv)
    if not args.db.exists():
        print(f"no database at {args.db}", file=sys.stderr)
        return 1
    s = export(args.db, args.out)
    print(f"{args.db.name}: {s['hours']:,} hours with trades, {s['rows']:,} rows in {s['days']} daily files -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
