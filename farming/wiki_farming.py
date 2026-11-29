#!/usr/bin/env python3
"""Download what the OSRS Wiki knows about every farmable crop.

    python3 farming/wiki_farming.py            # -> data/wiki_farming.json

Two kinds of template on the Wiki's crop pages carry the data:
  {{Farming info|...}}             level, patch, seed, seeds per patch, growth time,
                                   crop, yield ("3+ (varies)", "6", ...), XP
  {{Farming yield calculator|...}} the crop's chance-to-save constants (low/high)
                                   used to work out average yields
This reads every page that uses either one and saves both, cleaned to plain text.
Standard library only; the hourly site build runs it at most once a day.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

WIKI_API = "https://oldschool.runescape.wiki/api.php"
USER_AGENT = os.environ.get("GE_PROFIT_USER_AGENT",
                            "osrs-ge-profit farming data (+https://github.com/n-j-g/ge-tracker)")
CACHE = Path(__file__).resolve().parent.parent / "data" / "wiki_farming.json"
SOURCES = ["Template:Farming info", "Module:Farming yield calculator"]
INFO_FIELDS = ["name", "level", "patch", "seed", "seedsper", "time", "crop", "yield", "harvestxp", "plantxp",
               "uniquepatch"]


def _api(params: dict) -> dict:
    url = f"{WIKI_API}?{urllib.parse.urlencode({**params, 'format': 'json'})}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def embedded_in(title: str) -> list[str]:
    """Article titles that use a template or module."""
    out, cont = [], {}
    while True:
        data = _api({"action": "query", "list": "embeddedin", "eititle": title, "eilimit": 500,
                     "einamespace": 0, **cont})
        out += [p["title"] for p in data["query"]["embeddedin"]]
        if "continue" not in data:
            return out
        cont = {"eicontinue": data["continue"]["eicontinue"]}


def page_texts(titles: list[str]) -> dict[str, str]:
    texts = {}
    for i in range(0, len(titles), 50):
        data = _api({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                     "titles": "|".join(titles[i:i + 50])})
        for page in data["query"]["pages"].values():
            if page.get("revisions"):
                texts[page["title"]] = page["revisions"][0]["slots"]["main"]["*"]
    return texts


# --------------------------------------------------------------------------- parsing

def template_blocks(text: str, name: str) -> list[str]:
    """The inside of every {{name ...}} in text (nested templates kept whole)."""
    out, pattern = [], re.compile(r"\{\{\s*" + re.escape(name) + r"\s*[|}]", re.I)
    pos = 0
    while True:
        m = pattern.search(text, pos)
        if not m:
            return out
        depth, j = 0, m.start()
        while j < len(text):
            if text.startswith("{{", j):
                depth += 1
                j += 2
            elif text.startswith("}}", j):
                depth -= 1
                j += 2
                if depth == 0:
                    break
            else:
                j += 1
        out.append(text[m.start() + 2:j - 2])
        pos = j


def template_params(block: str) -> dict[str, str]:
    """Named parameters of a template's inside, splitting only on top-level |."""
    parts, depth, cur, i = [], 0, "", 0
    while i < len(block):
        two = block[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            cur += two
            i += 2
            continue
        if two in ("}}", "]]"):
            depth -= 1
            cur += two
            i += 2
            continue
        if block[i] == "|" and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += block[i]
        i += 1
    parts.append(cur)
    params = {}
    for p in parts[1:]:
        if "=" in p:
            key, value = p.split("=", 1)
            params[key.strip().lower()] = value.strip()
    return params


def clean(value: str | None) -> str:
    """Wiki markup to plain text: {{plink|Item}} -> Item, [[a|b]] -> b, [[a]] -> a."""
    v = re.sub(r"<!--.*?-->", "", value or "", flags=re.S)
    v = re.sub(r"\{\{\s*plink\s*\|([^|}]+)[^}]*\}\}", r"\1", v, flags=re.I)
    v = re.sub(r"\[\[[^|\]]*\|([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"\[\[([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"\{\{[^}]*\}\}", "", v)
    return re.sub(r"\s+", " ", v).strip()


def parse(texts: dict[str, str]) -> dict:
    crops, calcs, seen_c, seen_k = [], [], set(), set()
    for title in sorted(texts):
        text = texts[title]
        for block in template_blocks(text, "Farming info"):
            p = template_params(block)
            row = {k: clean(p.get(k)) for k in INFO_FIELDS}
            row["page"] = title
            key = (row["name"], row["crop"], row["seed"])
            if key not in seen_c:
                seen_c.add(key)
                crops.append(row)
        for block in template_blocks(text, "Farming yield calculator"):
            p = template_params(block)
            row = {"name": clean(p.get("name")), "lvlreq": clean(p.get("lvlreq")), "low": clean(p.get("low")),
                   "high": clean(p.get("high")), "secateurs": clean(p.get("secateurs")), "page": title}
            key = (row["name"], row["low"], row["high"], row["secateurs"])
            if key not in seen_k:
                seen_k.add(key)
                calcs.append(row)
    return {"crops": crops, "calcs": calcs}


def download() -> dict:
    titles = sorted({t for src in SOURCES for t in embedded_in(src)})
    return parse(page_texts(titles))


def main(argv=None) -> int:
    out = Path(sys.argv[1]) if (argv is None and len(sys.argv) > 1) else CACHE
    data = download()
    if not data["crops"]:
        print("no crops found on the Wiki; not saving", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data), encoding="utf-8")
    print(f"{len(data['crops'])} crops, {len(data['calcs'])} yield calculators -> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
