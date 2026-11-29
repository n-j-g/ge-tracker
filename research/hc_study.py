"""Hardcore Worlds market since launch, next to the main game over the same dates.

Reads the daily files the history workflow publishes on the `price-history` branch
(research/export_history.py), fetched into data/history/export/{hc,main}/:

    git fetch --depth 1 origin price-history
    git worktree add data/history/export origin/price-history   # or: git archive | tar -x
    python3 -m research.hc_study

Writes data/history/results/hc/: summary.json and small CSVs for the findings page.

Conventions (as in history.py): hourly averages; an item's daily price = gold spent /
items traded (both sides); "executable" margins buy at the higher side and sell at the
lower. Gold on the two worlds isn't the same money, so cross-world price comparisons are
also shown "in bond terms": divided by how many gp a bond costs on each world.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.basket import BASKET_ROWS
from research.chains import CHAINS
from research.history import FFILL_HOURS, ROOT, chain_values

EXPORT = ROOT / "data" / "history" / "export"
OUT = ROOT / "data" / "history" / "results" / "hc"
BOND = 13190
TAX = 0.02
WORLDS = ("hc", "main")
MIN_COVERAGE = 0.8       # basket items need a daily price on 80% of days
TOP_ITEMS = 400          # cross-world table: the HC items with the most gold traded


# --------------------------------------------------------------------------- loading

def read_world(folder: Path) -> tuple[pd.DataFrame, dict[int, str], pd.DataFrame]:
    frames = [pd.read_csv(f) for f in sorted(folder.glob("*.csv.gz"))]
    df = pd.concat(frames, ignore_index=True)
    df["time"] = pd.to_datetime(df.ts, unit="s", utc=True)
    with open(folder / "items.csv", newline="") as f:
        items = {int(r["item_id"]): r["name"] for r in csv.DictReader(f)}
    hours = pd.read_csv(folder / "hours.csv")
    hours["time"] = pd.to_datetime(hours.ts, unit="s", utc=True)
    return df, items, hours


def hourly_panels(df: pd.DataFrame, items: dict[int, str], names: list[str],
                  index: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """{'high','low','mid','vol'} hourly, columns = item names as written in `names`."""
    canon = {n.lower(): n for n in names}
    ids = {i: canon[n.lower()] for i, n in items.items() if n and n.lower() in canon}
    d = df[df.item_id.isin(ids)].assign(item=lambda x: x.item_id.map(ids))

    def panel(col):
        return (d.pivot_table(index="time", columns="item", values=col, aggfunc="first")
                .reindex(index=index, columns=names).astype(float).ffill(limit=FFILL_HOURS))
    high, low = panel("avg_high"), panel("avg_low")
    vol = (d.assign(v=d.high_vol + d.low_vol).pivot_table(index="time", columns="item", values="v", aggfunc="sum")
           .reindex(index=index, columns=names).astype(float))
    mid = pd.concat([high, low]).groupby(level=0).mean().reindex(index)
    return {"high": high, "low": low, "mid": mid, "vol": vol}


def daily_prices(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily average traded price and items traded, columns = item ids."""
    d = df.assign(date=df.time.dt.floor("D"),
                  gp=df.avg_high.fillna(0) * df.high_vol.where(df.avg_high.notna(), 0)
                  + df.avg_low.fillna(0) * df.low_vol.where(df.avg_low.notna(), 0),
                  n=df.high_vol.where(df.avg_high.notna(), 0) + df.low_vol.where(df.avg_low.notna(), 0))
    g = d.groupby(["date", "item_id"])[["gp", "n"]].sum()
    gp, n = g.gp.unstack(), g.n.unstack()
    return gp, n


# --------------------------------------------------------------------------- market

def market_overview(w: dict, days: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    rows = []
    for world in WORLDS:
        gp, n = w[world]["gp"].reindex(days), w[world]["n"].reindex(days)
        bond = (gp[BOND] / n[BOND]) if BOND in gp else pd.Series(np.nan, index=days)
        rows.append(pd.DataFrame({
            "world": world, "gp_traded": gp.sum(axis=1), "items_traded": (n > 0).sum(axis=1),
            "units_traded": n.sum(axis=1), "bond_price": bond}))
    daily = pd.concat(rows).rename_axis("date").reset_index()
    daily["bonds_worth_traded"] = daily.gp_traded / daily.bond_price
    wide = daily.pivot(index="date", columns="world")
    last7 = wide.iloc[-7:]
    first3 = wide.iloc[:3]
    summary = {
        "bond_now": {k: float(last7.bond_price[k].mean()) for k in WORLDS},
        "bond_first_days": {k: float(first3.bond_price[k].mean()) for k in WORLDS},
        "gp_traded_per_day_now": {k: float(last7.gp_traded[k].mean()) for k in WORLDS},
        "gp_traded_per_day_first_days": {k: float(first3.gp_traded[k].mean()) for k in WORLDS},
        "bonds_worth_traded_now": {k: float(last7.bonds_worth_traded[k].mean()) for k in WORLDS},
        "items_traded_per_day_now": {k: float(last7.items_traded[k].mean()) for k in WORLDS},
    }
    summary["hc_market_size_vs_main_bond_terms"] = (summary["bonds_worth_traded_now"]["hc"]
                                                     / summary["bonds_worth_traded_now"]["main"])
    summary["gold_exchange_rate_now"] = summary["bond_now"]["main"] / summary["bond_now"]["hc"]
    return daily, summary


def basket_index(w: dict, items_by_world: dict, days: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    """Price of a fixed basket of everyday goods on each world, 100 = the first three days.
    Weights: each world's own gold spent on each item over the whole period."""
    cats = {n.lower(): (n, c) for n, c, _ in BASKET_ROWS}
    out, info = {}, {}
    for world in WORLDS:
        name_to_id = {v.lower(): k for k, v in items_by_world[world].items()}
        ids = {name_to_id[k]: v for k, v in cats.items() if k in name_to_id}
        gp, n = w[world]["gp"].reindex(days), w[world]["n"].reindex(days)
        cols = [i for i in ids if i in gp]
        price = (gp[cols] / n[cols].replace(0, np.nan)).ffill(limit=2)
        ok = [i for i in cols if price[i].notna().mean() >= MIN_COVERAGE and price[i].iloc[:3].notna().any()]
        p0 = price[ok].iloc[:3].mean()
        share = gp[ok].sum() / gp[ok].sum().sum()
        rel = (price[ok] / p0).fillna(1.0)
        out[f"{world}:all"] = 100 * rel.mul(share).sum(axis=1)
        catmap = pd.Series({i: ids[i][1] for i in ok})
        for cat in sorted(catmap.unique()):
            members = catmap.index[catmap == cat]
            s = share[members] / share[members].sum()
            out[f"{world}:{cat}"] = 100 * rel[members].mul(s).sum(axis=1)
        info[world] = {"items": len(ok), "left_out": len(cols) - len(ok),
                       "top_weights": {ids[i][0]: round(float(share[i]), 4)
                                       for i in share.sort_values(ascending=False).index[:8]}}
    idx = pd.DataFrame(out, index=days)
    for world in WORLDS:
        info[world]["now"] = float(idx[f"{world}:all"].iloc[-3:].mean())
    return idx, info


def relative_prices(w: dict, items: dict[int, str], days: pd.DatetimeIndex, gold_rate: float) -> tuple[pd.DataFrame, dict]:
    """Last 7 days' average price on HC vs the main game, per item."""
    recent = days[-7:]
    res = {}
    for world in WORLDS:
        gp, n = w[world]["gp"].reindex(recent), w[world]["n"].reindex(recent)
        res[world] = pd.DataFrame({"price": gp.sum() / n.sum().replace(0, np.nan), "gp_per_day": gp.sum() / 7,
                                   "units_per_day": n.sum() / 7})
    t = res["hc"].join(res["main"], lsuffix="_hc", rsuffix="_main", how="inner")
    t = t[(t.units_per_day_hc >= 50) & (t.units_per_day_main >= 50)].dropna()
    t = t.sort_values("gp_per_day_hc", ascending=False).head(TOP_ITEMS)
    t["ratio"] = t.price_hc / t.price_main
    t["ratio_bond_terms"] = t.ratio * gold_rate   # >1: dearer on HC in real-money terms
    t.insert(0, "name", [items.get(int(i), str(i)) for i in t.index])
    cat = {n.lower(): c for n, c, _ in BASKET_ROWS}
    t.insert(1, "category", [cat.get(str(n).lower(), "") for n in t.name])
    wts = t.gp_per_day_hc / t.gp_per_day_hc.sum()
    level = float(np.exp((wts * np.log(t.ratio)).sum()))
    by_cat = (t[t.category != ""].groupby("category")
              .apply(lambda g: float(np.exp(np.average(np.log(g.ratio), weights=g.gp_per_day_hc))),
                     include_groups=False))
    summary = {"items_compared": int(len(t)), "price_level_hc_vs_main": level,
               "price_level_bond_terms": level * gold_rate,
               "median_item_ratio": float(t.ratio.median()),
               "by_category": {k: float(v) for k, v in by_cat.sort_values().items()},
               "by_category_bond_terms": {k: float(v * gold_rate) for k, v in by_cat.sort_values().items()}}
    return t, summary


def settling(w: dict, items_by_world: dict, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Week by week: how much basket prices move day to day, and the gap between
    instant-buy and instant-sell prices (both as medians across basket items)."""
    names = sorted({n for n, _, _ in BASKET_ROWS})
    rows = []
    for world in WORLDS:
        p = w[world]["panels_basket"]
        daily_mid = p["mid"].resample("D").mean()
        move = np.log(daily_mid).diff().abs()
        spread = ((p["high"] - p["low"]) / p["mid"]).where(p["vol"] > 0)
        for wk, g in move.groupby(pd.Grouper(freq="W-MON", label="left", closed="left")):
            sp = spread.loc[g.index.min(): g.index.max() + pd.Timedelta(hours=23)]
            rows.append({"week_from": wk.date(), "world": world, "days": int(len(g)),
                         "median_daily_move_pct": float(100 * g.stack().median()),
                         "median_spread_pct": float(100 * sp.median().median())})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- margins and XP

def chain_tables(panels: dict, index: pd.DatetimeIndex, gold_rate: float):
    last7 = index[-7 * 24:]
    first7 = index[:7 * 24]
    margin_rows, xp_rows, daily = [], [], {}
    for c in CHAINS:
        for world in WORLDS:
            p = panels[world]
            needed = [*c.inputs, *c.outputs]
            if p["mid"][needed].notna().all(axis=1).mean() < 0.5:
                continue
            taxes = [("tax", TAX), ("no_tax", 0.0)] if world == "hc" else [("tax", TAX)]
            minvol = p["vol"][needed].min(axis=1)
            for label, rate in taxes:
                mid = chain_values(c, p, "mid", tax=rate)
                ex = chain_values(c, p, "executable", tax=rate)
                if c.margin:
                    m = mid.margin
                    margin_rows.append({
                        "chain": c.name, "skill": c.skill, "world": world, "tax": label,
                        "median_margin_gp": float(m.median()),
                        "median_margin_pct": float(mid.margin_pct.median()),
                        "first_week_margin_pct": float(mid.margin_pct[first7].median()),
                        "last_week_margin_pct": float(mid.margin_pct[last7].median()),
                        "last_week_margin_gp": float(m[last7].median()),
                        "hours_profitable": float((ex.margin.dropna() > 0).mean()),
                        "hours_priced": float(ex.margin.notna().mean()),
                        "median_min_volume_per_hour": float(minvol.median()),
                    })
                    if label == "tax":
                        daily[f"{world}:{c.name}"] = mid.margin_pct.resample("D").median()
                if c.xp_method:
                    g = ex.gp_per_xp
                    scale = gold_rate if world == "hc" else 1.0  # HC gp -> main-game gp at bond prices
                    xp_rows.append({
                        "method": c.name, "skill": c.skill, "world": world, "tax": label,
                        "gp_per_xp": float(g.median()), "gp_per_xp_last_week": float(g[last7].median()),
                        "gp_per_xp_first_week": float(g[first7].median()),
                        "gp_per_xp_bond_terms": float(g[last7].median() * scale),
                        "median_min_volume_per_hour": float(minvol.median()),
                    })
    return pd.DataFrame(margin_rows), pd.DataFrame(xp_rows), pd.DataFrame(daily)


# --------------------------------------------------------------------------- main

def run(export: Path = EXPORT, out: Path = OUT) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    w, items_by_world = {}, {}
    for world in WORLDS:
        df, items, hours = read_world(export / world)
        w[world] = {"df": df, "hours": hours}
        items_by_world[world] = items
    hc_hours = w["hc"]["hours"]
    first_data = hc_hours.loc[hc_hours.n_items > 0, "time"].min()
    last = min(w[k]["hours"].loc[w[k]["hours"].n_items > 0, "time"].max() for k in WORLDS)
    start = first_data.ceil("D")                       # first full day of Hardcore data
    last_day = (last + pd.Timedelta(hours=1)).floor("D") - pd.Timedelta(days=1)  # last full day
    index = pd.date_range(start, last, freq="h")
    days = pd.date_range(start, last_day, freq="D")
    for world in WORLDS:
        df = w[world]["df"]
        df = df[(df.time >= start) & (df.time <= last)]
        w[world]["gp"], w[world]["n"] = daily_prices(df)
        w[world]["df"] = df

    coverage = {k: {"hours_with_data": int(((w[k]["hours"].time >= start) & (w[k]["hours"].n_items > 0)).sum()),
                    "hours_in_window": len(index),
                    "median_items_per_hour": float(w[k]["hours"].loc[w[k]["hours"].time >= start, "n_items"].median())}
                for k in WORLDS}

    daily_market, market = market_overview(w, days)
    # main-game gp per HC gp, valuing both through the bond (same real-money price on each world)
    gold_rate = market["gold_exchange_rate_now"]

    idx, idx_info = basket_index(w, items_by_world, days)
    rel, rel_summary = relative_prices(w, items_by_world["hc"], days, gold_rate)

    chain_names = sorted({n for c in CHAINS for n in [*c.inputs, *c.outputs]})
    basket_names = sorted({n for n, _, _ in BASKET_ROWS})
    panels = {}
    for world in WORLDS:
        panels[world] = hourly_panels(w[world]["df"], items_by_world[world], chain_names, index)
        w[world]["panels_basket"] = hourly_panels(w[world]["df"], items_by_world[world], basket_names, index)
    settle = settling(w, items_by_world, index)
    margins, xp, margin_daily = chain_tables(panels, index, gold_rate)

    # skills: cheapest listed method, last week
    skills = {}
    for world in WORLDS:
        sub = xp[(xp.world == world) & (xp.tax == "tax")]
        for skill, g in sub.groupby("skill"):
            best = g.loc[g.gp_per_xp_last_week.idxmin()]
            skills.setdefault(skill, {})[world] = {"method": best.method, "gp_per_xp": float(best.gp_per_xp_last_week),
                                                   "bond_terms": float(best.gp_per_xp_bond_terms)}

    summary = {
        "window": {"from": str(start), "to": str(last), "first_hc_data": str(first_data),
                   "full_days": len(days)},
        "coverage": coverage, "market": market, "basket_index": idx_info, "relative_prices": rel_summary,
        "skills_cheapest_xp_last_week": skills,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    daily_market.to_csv(out / "daily_market.csv", index=False)
    idx.round(2).to_csv(out / "basket_index.csv", index_label="date")
    rel.round(4).to_csv(out / "relative_prices.csv", index_label="item_id")
    settle.round(3).to_csv(out / "settling.csv", index=False)
    margins.round(4).to_csv(out / "margins.csv", index=False)
    xp.round(3).to_csv(out / "xp_price.csv", index=False)
    margin_daily.round(4).to_csv(out / "margin_daily_pct.csv", index_label="date")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=EXPORT, help="folder holding hc/ and main/ daily files")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    print(json.dumps(run(args.dir, args.out), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
