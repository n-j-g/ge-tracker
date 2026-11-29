"""Reprice the Wiki's money making guides on Hardcore Worlds and in the main game.

Reads, from the price-history branch (see research/README.md):
    data/history/export/money_making_guides.json   the Wiki's guides (mmg_download.py)
    data/history/export/{hc,main}/                  daily prices (export_history.py)
Writes data/history/results/hc/mmg.csv and findings/mmg.json (+ mmg_summary.json).

    python3 -m research.mmg_hc

How a guide is priced (as the Wiki's Module:Money making guide does):
    profit/hr = (outputs per kill - inputs per kill) x kills per hour
                + outputs per hour - inputs per hour
using the guide's own quantities and default kills (or trips) per hour. Each item is
either a GE item ("gemw": repriced here at each world's average traded price over the
last 7 days, with the 2% GE tax taken off outputs) or a fixed value ("value": coins, or
an averaged drop table that the Wiki prices in main-game gp; kept as is on both worlds).

Hardcore profit is in Hardcore gp. "In main gp" converts it at the bond rate (main-game
bond price / Hardcore bond price, last 7 days). Guides whose GE items have no Hardcore
price, or whose hourly output would be a large share of the Hardcore market, are flagged.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from research.hc_study import EXPORT, OUT, read_world

TAX, TAX_CAP = 0.02, 5_000_000
TAX_FREE = {"old school bond"}
DAYS = 7
BOND = 13190
BIG_SHARE = 0.25          # caution: an item's hourly amount is over a quarter of its hourly market
WHOLE_MARKET = 1.0        # unreliable: more than everything that item trades in an hour
FEW_TRADES = 20           # caution: items traded fewer times than this over the 7 days...
FEW_TRADES_SHARE = 0.25   # ...making up over a quarter of the guide's gross value
MATERIAL = 0.05           # ...counting only items worth at least 5% of the guide's gross value


def clean(text: str) -> str:
    """Wiki markup to plain text: [[a|b]] -> b, [[a]] -> a, drop tags and files."""
    text = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", text or "")
    text = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def recent_prices(folder: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """Per item: average traded price and items traded per hour over the last 7 full days."""
    df, items, _ = read_world(folder)
    last_day = (df.time.max() + pd.Timedelta(hours=1)).floor("D")
    d = df[(df.time >= last_day - pd.Timedelta(days=DAYS)) & (df.time < last_day)]
    hi_ok, lo_ok = d.avg_high.notna(), d.avg_low.notna()
    gp = d.avg_high.fillna(0) * d.high_vol.where(hi_ok, 0) + d.avg_low.fillna(0) * d.low_vol.where(lo_ok, 0)
    n = d.high_vol.where(hi_ok, 0) + d.low_vol.where(lo_ok, 0)
    g = pd.DataFrame({"item_id": d.item_id, "gp": gp, "n": n}).groupby("item_id").sum()
    out = pd.DataFrame({"price": g.gp / g.n.replace(0, np.nan), "per_hour": g.n / (DAYS * 24)})
    names = {n.lower(): i for i, n in items.items() if n}
    return out, names


def sell_value(price: float, name: str) -> float:
    if name.lower() in TAX_FREE:
        return price
    return price - min(math.floor(price * TAX), TAX_CAP)


def price_guide(g: dict, world: pd.DataFrame, names: dict[str, int]) -> dict:
    """Profit per hour on one world, plus what couldn't be priced and how big the guide is
    against that world's market."""
    pr = g.get("prices") or {}
    kph = float(pr.get("default_kph") or 1) if g.get("isperkill") else 1.0
    total, missing, shares, trades, worth = 0.0, [], [], {}, {}
    for side, sign in (("inputs", -1), ("outputs", 1)):
        for it in g.get(side) or []:
            qty = float(it.get("qty") or 0)
            per_hour = qty if it.get("isph") or not g.get("isperkill") else qty * kph
            name = it.get("name") or ""
            if it.get("pricetype") != "gemw":
                total += sign * per_hour * float(it.get("value") or 0)
                continue
            iid = names.get(name.lower())
            row = world.loc[iid] if iid is not None and iid in world.index else None
            if row is None or not np.isfinite(row.price):
                missing.append(name)
                continue
            unit = sell_value(row.price, name) if sign > 0 else row.price
            total += sign * per_hour * unit
            shares.append((name, per_hour / row.per_hour if row.per_hour > 0 else np.inf, per_hour * row.price))
            trades[name] = row.per_hour * DAYS * 24
            worth[name] = worth.get(name, 0) + abs(per_hour * unit)
    return {"value": total, "missing": missing, "shares": shares, "trades": trades, "worth": worth}


def wiki_gross(g: dict) -> dict[str, float]:
    """Each item's hourly value at the Wiki's own prices (to weigh what's missing)."""
    pr = g.get("prices") or {}
    kph = float(pr.get("default_kph") or 1) if g.get("isperkill") else 1.0
    out = {}
    for side in ("inputs", "outputs"):
        for it in g.get(side) or []:
            qty = float(it.get("qty") or 0)
            per_hour = qty if it.get("isph") or not g.get("isperkill") else qty * kph
            out[it.get("name") or ""] = out.get(it.get("name") or "", 0) + abs(per_hour * float(it.get("value") or 0))
    return out


def bond_rate(hc: pd.DataFrame, main: pd.DataFrame) -> float:
    return float(main.loc[BOND, "price"] / hc.loc[BOND, "price"])


def run(export: Path = EXPORT, out: Path = OUT) -> dict:
    guides = json.loads((export / "money_making_guides.json").read_text())
    hc, hc_names = recent_prices(export / "hc")
    main, main_names = recent_prices(export / "main")
    rate = bond_rate(hc, main)
    rows = []
    for r in guides:
        g = json.loads(r["json"])
        cat = g.get("category") or ""
        gross = wiki_gross(g)
        total_gross = sum(gross.values()) or 1.0
        p_main = price_guide(g, main, main_names)
        p_hc = price_guide(g, hc, hc_names)
        fixed = sum(v for k, v in gross.items()
                    if k.lower() != "coins" and any(it.get("name") == k and it.get("pricetype") != "gemw"
                                                    for it in (g.get("outputs") or []) + (g.get("inputs") or [])))
        missing_share = sum(gross.get(n, 0) for n in set(p_hc["missing"])) / total_gross

        def worst(p):  # biggest share of an item's hourly market, among items that matter
            s = [sh for name, sh, val in p["shares"] if gross.get(name, 0) >= MATERIAL * total_gross]
            return float(max(s)) if s else 0.0

        hc_worst = worst(p_hc)
        flags, cautions = [], []
        if missing_share > 0.10:
            flags.append("missing Hardcore prices")
        if hc_worst > WHOLE_MARKET:
            flags.append("more than the whole Hardcore market")
        elif hc_worst > BIG_SHARE:
            cautions.append("large share of the Hardcore market")
        hc_worth = sum(p_hc["worth"].values()) or 1.0   # weigh by Hardcore value: rare drops can be dear there
        few = sum(p_hc["worth"][n] for n, t in p_hc["trades"].items() if t < FEW_TRADES) / hc_worth
        if fixed / total_gross > 0.5:
            flags.append("mostly priced at main-game values")
        if few > FEW_TRADES_SHARE:
            cautions.append("priced from few Hardcore trades")
        if fixed / total_gross > 0.25:
            cautions.append("drop tables at main values")
        if cat.startswith("Recurring") or g.get("recurrence"):
            cautions.append("recurring")
        rows.append({
            "guide": r["page_name"].split("/", 1)[-1],
            "activity": clean(g.get("activity") or r["page_name"]),
            "category": cat.split(" (")[0],
            "intensity": g.get("intensity") or "",
            "members": bool(g.get("members")),
            "wiki_gp_hr": float(r.get("value") or 0),
            "main_gp_hr": p_main["value"],
            "hc_gp_hr": p_hc["value"],
            "hc_in_main_gp_hr": p_hc["value"] * rate,
            "hc_vs_main_coins": p_hc["value"] / p_main["value"] if p_main["value"] > 0 else None,
            "missing_hc_share": missing_share,
            "missing_hc_items": ", ".join(sorted(set(p_hc["missing"]))),
            "hc_market_share_max": hc_worst if np.isfinite(hc_worst) else None,
            "main_market_share_max": worst(p_main) if np.isfinite(worst(p_main)) else None,
            "few_trades_share": few,
            "flags": "; ".join(flags),
            "cautions": "; ".join(cautions),
            "reliable_on_hc": not flags,
        })
    df = pd.DataFrame(rows)
    df["main_rank"] = df.main_gp_hr.rank(ascending=False, method="min")
    ok = df[df.reliable_on_hc]
    df["hc_rank"] = np.nan
    df.loc[ok.index, "hc_rank"] = ok.hc_gp_hr.rank(ascending=False, method="min")
    out.mkdir(parents=True, exist_ok=True)
    df.sort_values("hc_gp_hr", ascending=False).to_csv(out / "mmg.csv", index=False)

    v = df[(df.main_gp_hr.abs() > 0) & (df.wiki_gp_hr.abs() > 0)]
    agree = (v.main_gp_hr / v.wiki_gp_hr)
    profitable_both = ok[(ok.main_gp_hr > 0)]
    summary = {
        "guides": int(len(df)), "bond_rate": rate,
        "reliable_on_hc": int(df.reliable_on_hc.sum()),
        "flag_counts": df["flags"].str.split("; ").explode().value_counts().drop("", errors="ignore").to_dict(),
        "caution_counts": df["cautions"].str.split("; ").explode().value_counts().drop("", errors="ignore").to_dict(),
        "market_share_median": {"hc": float(df.hc_market_share_max.median()),
                                "main": float(df.main_market_share_max.median())},
        "main_recompute_vs_wiki_median": float(agree.median()),
        "main_recompute_within_10pct": float(((agree > 0.9) & (agree < 1.1)).mean()),
        "hc_vs_main_coins_median": float((profitable_both.hc_gp_hr / profitable_both.main_gp_hr).median()),
        "hc_vs_main_bond_median": float((profitable_both.hc_in_main_gp_hr / profitable_both.main_gp_hr).median()),
        "by_category": {c: {"n": int(len(s)),
                            "hc_vs_main_coins": float((s.hc_gp_hr / s.main_gp_hr).median()),
                            "hc_vs_main_bond": float((s.hc_in_main_gp_hr / s.main_gp_hr).median())}
                        for c, s in profitable_both.groupby("category") if len(s) >= 5},
    }
    (out / "mmg_summary.json").write_text(json.dumps(summary, indent=1))
    export_findings(df, summary, out / "findings")
    return summary


def _clean_value(v):
    if isinstance(v, (float, np.floating)):
        return None if not np.isfinite(v) else round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def export_findings(df: pd.DataFrame, summary: dict, find: Path) -> None:
    """Small {rows, meta} files for the findings page; meta carries this script."""
    find.mkdir(parents=True, exist_ok=True)
    code = Path(__file__).read_text()

    def save(name, frame, what):
        rows = [{k: _clean_value(v) for k, v in r.items()} for r in frame.to_dict("records")]
        meta = [{"label": "What", "value": what},
                {"label": "Input", "value": "price-history branch of github.com/n-j-g/ge-tracker: the Wiki's "
                                             "money_making_guide bucket and 7 days of hourly prices on each world"},
                {"label": "mmg_hc.py", "value": code, "type": "code", "lang": "python"}]
        (find / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}, allow_nan=False))

    cols = ["guide", "activity", "category", "intensity", "members", "wiki_gp_hr", "main_gp_hr", "hc_gp_hr",
            "hc_in_main_gp_hr", "hc_vs_main_coins", "hc_market_share_max", "missing_hc_items", "flags",
            "cautions", "reliable_on_hc"]
    g = df[cols].copy()
    g["flags"], g["cautions"], g["missing_hc_items"] = g["flags"].fillna(""), g["cautions"].fillna(""), \
        g["missing_hc_items"].fillna("")
    save("mmg", g.sort_values("hc_gp_hr", ascending=False),
         "Every Wiki money making guide repriced with each world's last-7-day prices (GE tax on outputs). "
         "hc_in_main_gp_hr converts Hardcore gp at the bond rate.")
    s = summary
    save("mmg_summary", pd.DataFrame([{
        "guides": s["guides"], "reliable_on_hc": s["reliable_on_hc"], "bond_rate": s["bond_rate"],
        "too_big": s["flag_counts"].get("more than the whole Hardcore market", 0),
        "missing": s["flag_counts"].get("missing Hardcore prices", 0),
        "share_median_hc": s["market_share_median"]["hc"], "share_median_main": s["market_share_median"]["main"],
        "main_vs_wiki_median": s["main_recompute_vs_wiki_median"],
        "main_within_10pct": s["main_recompute_within_10pct"],
        "hc_vs_main_coins_median": s["hc_vs_main_coins_median"],
        "hc_vs_main_bond_median": s["hc_vs_main_bond_median"]}]),
        "Headline numbers. Ratios are medians over guides that are reliable on Hardcore and profitable in the "
        "main game.")
    save("mmg_categories", pd.DataFrame([{"category": c, "guides": v["n"], "hc_vs_main_coins": v["hc_vs_main_coins"],
                                          "hc_vs_main_bond": v["hc_vs_main_bond"]}
                                         for c, v in s["by_category"].items()]).sort_values("hc_vs_main_coins"),
         "Median Hardcore profit as a multiple of main-game profit, by guide category (categories with 5+ "
         "reliable guides).")


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
