"""Turn the Hardcore Worlds study's results into the small files its findings page reads.

    python3 -m research.export_hc_findings      # after research.hc_study

Writes data/history/results/hc/findings/*.json, each {rows, meta}; meta carries the
code that made the numbers, so readers of the page can check it.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.hc_study import OUT

FIND = OUT / "findings"
HERE = Path(__file__).resolve().parent
THIN = 100   # items traded per hour: below this, a chain's least-traded item is "thinly traded"


def _clean(v):
    if isinstance(v, (float, np.floating)):
        return None if not np.isfinite(v) else round(float(v), 6)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def save(name: str, df: pd.DataFrame, what: str) -> None:
    rows = [{k: _clean(v) for k, v in r.items()} for r in df.to_dict("records")]
    meta = [
        {"label": "What", "value": what},
        {"label": "Input", "value": "price-history branch of github.com/n-j-g/ge-tracker: hourly OSRS Wiki "
                                     "real-time prices (api/v2/osrs-hc for Hardcore Worlds, api/v1/osrs for the main game)"},
        {"label": "hc_study.py", "value": (HERE / "hc_study.py").read_text(), "type": "code", "lang": "python"},
        {"label": "export_hc_findings.py", "value": Path(__file__).read_text(), "type": "code", "lang": "python"},
    ]
    (FIND / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}, allow_nan=False))


def run() -> None:
    FIND.mkdir(parents=True, exist_ok=True)
    s = json.loads((OUT / "summary.json").read_text())
    daily = pd.read_csv(OUT / "daily_market.csv")
    daily["date"] = daily.date.str[:10]
    idx = pd.read_csv(OUT / "basket_index.csv")
    idx["date"] = idx.date.str[:10]
    rel = pd.read_csv(OUT / "relative_prices.csv")
    settle = pd.read_csv(OUT / "settling.csv")
    margins = pd.read_csv(OUT / "margins.csv")
    xp = pd.read_csv(OUT / "xp_price.csv")

    m, r = s["market"], s["relative_prices"]
    hc_idx_now = float(idx["hc:all"].iloc[-3:].mean())
    main_idx_now = float(idx["main:all"].iloc[-3:].mean())
    save("summary", pd.DataFrame([{
        "first_data": s["window"]["first_hc_data"][:16], "from": s["window"]["from"][:10],
        "to": s["window"]["to"][:16], "days": s["window"]["full_days"],
        "hc_hours": s["coverage"]["hc"]["hours_with_data"], "hc_items_per_hour": s["coverage"]["hc"]["median_items_per_hour"],
        "bond_hc_now": m["bond_now"]["hc"], "bond_hc_first": m["bond_first_days"]["hc"],
        "bond_main_now": m["bond_now"]["main"],
        "bond_hc_change": m["bond_now"]["hc"] / m["bond_first_days"]["hc"] - 1,
        "bond_main_over_hc": m["bond_now"]["main"] / m["bond_now"]["hc"],
        "gp_traded_hc_now": m["gp_traded_per_day_now"]["hc"], "gp_traded_hc_first": m["gp_traded_per_day_first_days"]["hc"],
        "gp_traded_hc_change": m["gp_traded_per_day_now"]["hc"] / m["gp_traded_per_day_first_days"]["hc"] - 1,
        "gp_traded_main_now": m["gp_traded_per_day_now"]["main"],
        "hc_share_of_main_gp": m["gp_traded_per_day_now"]["hc"] / m["gp_traded_per_day_now"]["main"],
        "items_traded_hc": m["items_traded_per_day_now"]["hc"], "items_traded_main": m["items_traded_per_day_now"]["main"],
        "basket_hc_change": hc_idx_now / 100 - 1, "basket_main_change": main_idx_now / 100 - 1,
        "basket_items_hc": s["basket_index"]["hc"]["items"],
        "price_level_hc_vs_main": r["price_level_hc_vs_main"], "median_item_ratio": r["median_item_ratio"],
        "items_compared": r["items_compared"],
    }]), "Headline numbers. 'Now' = the last 7 full days; 'first days' = the first 3 full days of Hardcore data "
         "(10-12 Nov). Basket change = the everyday-goods index's last 3 days against its first 3.")

    wide = daily.pivot(index="date", columns="world", values=["gp_traded", "bond_price", "items_traded"])
    wide.columns = [f"{a}_{b}" for a, b in wide.columns]
    save("daily", wide.reset_index(), "Per day: gold traded on each world's Grand Exchange (average price x items "
                                      "traded, both sides), number of items traded, and the average bond price.")

    save("index_daily", idx[["date", "hc:all", "main:all"]].rename(columns={"hc:all": "hc", "main:all": "main"}),
         "Price of a fixed basket of everyday goods (research/basket.py), 100 = its average over 10-12 Nov. "
         "Each world weights items by its own gold spent on them over the period.")

    cats = [c.split(":", 1)[1] for c in idx.columns if c.startswith("hc:") and c != "hc:all"]
    cat_rows = []
    for c in cats:
        cat_rows.append({"category": c,
                         "hc_change": float(idx[f"hc:{c}"].iloc[-3:].mean() / idx[f"hc:{c}"].iloc[:3].mean() - 1),
                         "main_change": float(idx[f"main:{c}"].iloc[-3:].mean() / idx[f"main:{c}"].iloc[:3].mean() - 1)
                         if f"main:{c}" in idx else None,
                         "hc_vs_main": r["by_category"].get(c)})
    save("categories", pd.DataFrame(cat_rows).sort_values("hc_change", ascending=False),
         "Per basket category: price change since 10-12 Nov on each world, and the last 7 days' Hardcore price "
         "as a multiple of the main game's (gold-weighted geometric mean over the category's items).")

    items = rel[["item_id", "name", "category", "price_hc", "price_main", "ratio", "units_per_day_hc",
                 "gp_per_day_hc"]].copy()
    items["category"] = items.category.fillna("")
    save("items", items, "The 400 items with the most gold traded on Hardcore Worlds over the last 7 days "
                         "(at least 50 a day traded on each world): average price on each world and the ratio.")

    save("settling", settle.assign(week_from=settle.week_from.astype(str)),
         "Week by week, as medians over the basket's items: the day-to-day price move, and the gap between "
         "instant-buy and instant-sell prices as a share of the price.")

    mt = margins[margins.tax == "tax"].pivot(index=["chain", "skill"], columns="world",
                                             values=["median_margin_pct", "hours_profitable",
                                                     "last_week_margin_gp", "median_min_volume_per_hour"])
    mt.columns = [f"{a}_{b}" for a, b in mt.columns]
    nt = margins[(margins.tax == "no_tax")].set_index("chain")[["median_margin_pct", "hours_profitable"]]
    mt = mt.reset_index().join(nt.add_suffix("_hc_no_tax"), on="chain")
    mt = mt.dropna(subset=["median_margin_pct_hc"])
    mt["thin"] = mt.median_min_volume_per_hour_hc < THIN
    save("margins", mt.sort_values("median_margin_pct_hc", ascending=False),
         "Processing chains, 10-28 Nov, same hours on both worlds. Margin = (outputs after 2% GE tax - inputs) / "
         "inputs, at mid prices, median over hours. Hours profitable: buying and selling instantly. "
         f"thin: the chain's least-traded item averaged under {THIN} trades an hour on Hardcore Worlds.")

    xt = xp[xp.tax == "tax"].pivot(index=["method", "skill"], columns="world",
                                   values=["gp_per_xp_last_week", "median_min_volume_per_hour"])
    xt.columns = [f"{a}_{b}" for a, b in xt.columns]
    xt = xt.reset_index().dropna(subset=["gp_per_xp_last_week_hc", "gp_per_xp_last_week_main"])
    xt["thin"] = xt.median_min_volume_per_hour_hc < THIN
    save("xp", xt.sort_values(["skill", "gp_per_xp_last_week_hc"]),
         "Gold lost per XP (negative = profit) for standard training methods, last 7 days, buying and "
         f"selling instantly, after 2% GE tax. thin: least-traded item under {THIN} trades an hour on Hardcore Worlds.")
    for f in sorted(FIND.iterdir()):
        print(f"{f.name}: {f.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    run()
