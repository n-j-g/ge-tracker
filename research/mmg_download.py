#!/usr/bin/env python3
"""Download the OSRS Wiki's money making guides as structured data.

    python3 research/mmg_download.py OUT.json

The Wiki stores every guide's inputs, outputs, kills/trips per hour and category in
its "money_making_guide" bucket (one row per guide, the details as JSON). This saves
the rows as they come: [{page_name, value, recurring, json}, ...].

Standard library only. The daily "Price history" workflow runs it and publishes the
file on the price-history branch, since sandboxed environments can't reach the Wiki.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

WIKI_API = "https://oldschool.runescape.wiki/api.php"
USER_AGENT = os.environ.get("GE_PROFIT_USER_AGENT",
                            "ge-tracker money making guide download (+https://github.com/n-j-g/ge-tracker)")
QUERY = "bucket('money_making_guide').select('page_name','value','recurring','json').limit(5000).run()"


def download() -> list[dict]:
    url = f"{WIKI_API}?action=bucket&format=json&query={urllib.parse.quote(QUERY)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.load(resp)
    if "bucket" not in data:
        raise SystemExit(f"unexpected answer from the Wiki: {str(data)[:300]}")
    return data["bucket"]


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    rows = download()
    out = Path(args[0])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows), encoding="utf-8")
    print(f"{len(rows)} money making guides -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
