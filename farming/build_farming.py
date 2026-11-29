#!/usr/bin/env python3
"""Build the data for the farming runs page: every farmable crop with a Grand
Exchange price, the numbers needed to work out its average harvest, and current
prices for its seed, the crop and compost.

    python3 farming/build_farming.py --offline --out site/farming/farming.json
    python3 farming/build_farming.py --game hc --offline --out site/hc/farming/farming.json

Reads data/wiki_farming.json (farming/wiki_farming.py) and the prices the main build
saved (data/last_*.json, or data/hc/ for Hardcore Worlds). Prices are conservative,
like the profit table: seeds and compost at the instant-buy price, crops at the
instant-sell price less GE tax. The page itself works out yields for the reader's
Farming level, compost and boosts (see the yield models below and farming/index.html).

Yield models (from the Wiki's Module:Farming yield calculator):
  cts        harvest lives (3, +1 per compost tier) / (1 - chance to save a life);
             the chance comes from the crop's low/high constants and Farming level
  limpwurt   3 + a level-based random amount
  nightshade 6 + a level-based random amount
  fixed      a set number (fruit trees, mushrooms, flowers)
  min        the Wiki gives only a minimum ("6+"); shown as that minimum
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ge_profit as g  # noqa: E402

WIKI_FARMING = ROOT / "data" / "wiki_farming.json"
COMPOSTS = {"compost": "Compost", "super": "Supercompost", "ultra": "Ultracompost"}

# The Wiki names patch types in several ways; group them for the page.
PATCH_TYPES = [
    (r"^herb", "Herb"), (r"^allotment", "Allotment"), (r"^flower", "Flower"), (r"^hops", "Hops"),
    (r"^bush", "Bush"), (r"^fruit tree", "Fruit tree"), (r"^cactus", "Cactus"), (r"^seaweed", "Seaweed"),
    (r"^coral", "Coral"), (r"^calquat", "Calquat"), (r"^mushroom", "Mushroom"), (r"^belladonna", "Belladonna"),
    (r"^celastrus", "Celastrus"), (r"^vine$", "Vine"), (r"^crystal tree", "Crystal tree"),
]
# Patch types without a normal repeatable harvest to sell (trees are chopped, not
# harvested; minigame and quest patches) are left out.


def patch_type(patch: str) -> str | None:
    p = patch.strip().lower()
    for pattern, name in PATCH_TYPES:
        if re.search(pattern, p):
            return name
    return None


def growth_minutes(text: str) -> float | None:
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*(min|minute|hour|hr)", text or "", re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return n * 60 if m.group(2).lower().startswith(("hour", "hr")) else n


def yield_model(crop: dict, calc: dict | None) -> dict | None:
    """How the page should work out this crop's average harvest."""
    if calc:
        if calc["name"].lower() == "limpwurt root":
            return {"model": "limpwurt"}
        if calc["name"].lower() == "nightshade":
            return {"model": "nightshade"}
        try:
            low, high = float(calc["low"]), float(calc["high"])
        except ValueError:
            low = high = None
        if low is not None:
            return {"model": "cts", "low": low, "high": high,
                    "secateurs": calc.get("secateurs", "").lower() not in ("no", "false", "n")}
    y = (crop.get("yield") or "").strip()
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", y)
    if m:
        return {"model": "fixed", "yield": (int(m.group(1)) + int(m.group(2))) / 2}
    if re.fullmatch(r"\d+", y):
        return {"model": "fixed", "yield": int(y)}
    m = re.match(r"(\d+)\s*\+", y)
    if m:
        return {"model": "min", "yield": int(m.group(1))}
    return None


def _price(name: str, side: str, ids, prices) -> float | None:
    try:
        return g.unit_price(name, side, "conservative", ids, prices)
    except g.PricingError:
        return None


def load_market(offline: bool):
    if offline:
        data = g.LAST_FETCH_DIR
        mapping = json.loads((data / "last_mapping.json").read_text())
        prices = g.fill_missing(g.parse_prices(json.loads((data / "last_1h.json").read_text())),
                                g.parse_prices(json.loads((data / "last_latest.json").read_text())))
        stamp = int((data / "last_1h.json").stat().st_mtime)
    else:
        mapping = g.fetch_mapping_raw()
        prices = g.fill_missing(g.fetch_prices("1h"), g.fetch_prices("latest"))
        stamp = int(time.time())
    return mapping, prices, stamp


def build(wiki: dict, mapping: list[dict], prices: dict, stamp: int, game: str, tax: bool = True) -> dict:
    ids = g.parse_mapping(mapping)
    by_name = {m["name"].lower(): m for m in mapping}
    calcs = {c["name"].lower(): c for c in wiki.get("calcs", [])}
    out, skipped = [], []
    for c in wiki.get("crops", []):
        ptype = patch_type(c.get("patch", ""))
        crop, seed = c.get("crop", ""), c.get("seed", "")
        if not ptype or not crop or not seed:
            continue
        calc = calcs.get(crop.lower()) or calcs.get(re.sub(r"^grimy ", "", crop.lower()))
        model = yield_model(c, calc)
        seed_price = _price(seed, "buy", ids, prices)
        sell = _price(crop, "sell", ids, prices)
        if model is None or seed_price is None or sell is None:
            skipped.append(c.get("name"))
            continue
        net = sell - (g.ge_tax(sell) if tax else 0)
        p = prices.get(ids.get(crop.lower()))
        vol = ((p.high_volume or 0) + (p.low_volume or 0)) if p and p.high_volume is not None else None
        m = by_name.get(crop.lower(), {})
        try:
            level = int(float(c.get("level") or 1))
        except ValueError:
            level = 1
        try:
            seeds = float(c.get("seedsper") or 1)
        except ValueError:
            seeds = 1.0
        out.append({
            "name": c.get("name"), "patch": ptype, "level": level, "seed": seed, "seeds": seeds,
            "seed_price": round(seed_price, 2), "crop": crop, "crop_price": round(sell, 2),
            "crop_net": round(net, 2), "crop_vol": vol, "crop_icon": m.get("icon"),
            "minutes": growth_minutes(c.get("time", "")), "herb": ptype == "Herb",
            "unique": c.get("uniquepatch", "").lower() in ("y", "yes"),
            "harvest_xp": _num(c.get("harvestxp")), "plant_xp": _num(c.get("plantxp")),
            **model,
        })
    compost = {k: _price(v, "buy", ids, prices) for k, v in COMPOSTS.items()}
    return {"game": game, "generated": int(time.time()), "prices_at": stamp, "tax": tax,
            "compost": {k: (round(v, 2) if v is not None else None) for k, v in compost.items()},
            "crops": sorted(out, key=lambda r: (r["patch"], r["level"])), "skipped": sorted(set(skipped) - {None})}


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("farming.json"))
    ap.add_argument("--offline", action="store_true", help="use saved data/last_*.json instead of the API")
    ap.add_argument("--game", choices=sorted(g.GAMES), default=g.DEFAULT_GAME)
    ap.add_argument("--no-tax", action="store_true", help="ignore the GE sale tax")
    ap.add_argument("--wiki", type=Path, default=WIKI_FARMING, help="crop data from farming/wiki_farming.py")
    args = ap.parse_args(argv)
    if not args.wiki.exists():
        print(f"No crop data at {args.wiki}: run python3 farming/wiki_farming.py first", file=sys.stderr)
        return 1
    g.use_game(args.game)
    mapping, prices, stamp = load_market(args.offline)
    data = build(json.loads(args.wiki.read_text()), mapping, prices, stamp, args.game, tax=not args.no_tax)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{len(data['crops'])} crops priced ({len(data['skipped'])} without a price or yield) -> {args.out}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
