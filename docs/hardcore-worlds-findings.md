# Hardcore Worlds market since launch (first pass)

Data: hourly Wiki prices, Hardcore Worlds from 2026-11-09 15:00 UTC (the API's first
Hardcore data; the worlds opened 4 Nov) to 2026-11-29 00:00 UTC, about 1,200 items an
hour; main game over the same hours. Code: `research/hc_study.py`,
`research/export_hc_findings.py`. Interactive version: the "Hardcore Worlds market since
launch" dashboard on claude.ai. "First days" = 10-12 Nov; "now" = the last 7 days.

## Prices

- **Still rising.** An everyday-goods basket costs +22% more than in the first days; the
  main game's basket moved -0.5% over the same days. Ores and bars +58%, herbs and seeds
  +42%, ammo +35%; food -13% and teleports -19%.
- **About 1.4x the main game's prices in coins** (gold-weighted over the 400 most-traded
  items; the middle item is 1.33x). Coins enter both games the same way (drops, alching,
  shops), so coins are a fair yardstick for what a character's gold buys.
- **What new characters need costs most.** Farming inputs (seeds, saplings, compost) cost
  many times the main-game price; low-level logs, ores and raw fish 2-20x. Late-game
  supplies few Hardcore characters can use yet are cheaper: anglerfish 0.45x, dragon
  arrows 0.24x, manta rays 0.63x.
- **Bonds are the exception**: 1.5M gp on Hardcore against 10.6M in the main game. The
  Hardcore bond rose from about 470k (10 Nov) to about 1.8M (24 Nov), then fell back.

## Market

- Gold traded per day: 27.4B now, up 119% from the first days; about 0.6% of the main
  game's.
- Calming down but still jumpy: the typical basket item moved 6.3% a day in the latest
  week (8.1% in the first; main game about 1.1%). The buy-sell gap fell from 9.6% to
  6.5% of the price (main game 2.5%).

## Processing margins and XP (same hours on both worlds, 2% GE tax)

- Chains that trade in volume earn roughly half the main game's margin as a share of
  input cost, or less: BF steel 70% vs 145%, cannonballs 34% vs 92%, strung yew longbows
  39% vs 90%, BF adamantite 29% vs 75%. Wider on Hardcore: cooking anglerfish (28% vs
  14%), cutting magic longbows (20% vs 7%). Cooking karambwans loses money (raw
  karambwans cost 2.2x the main-game price).
- Many Hardcore inputs are thin (under 100 trades an hour): manta rays, ring of recoil,
  potions from unfinished, rune platebodies, black d'hide.
- XP price (gp lost per XP, last 7 days): Prayer dearer (dragon bones 20.9 vs 15.1).
  Herblore looks much dearer (herbs cost ~1.7x) but its markets are thin. Dragon darts
  (3.0 vs 11.5) and blue d'hide bodies (4.0 vs 5.9) are cheaper.
- If the GE tax doesn't apply on Hardcore Worlds (unconfirmed), margins rise by about 2-3
  points of input cost.

## Caveats

- No data for 4-9 Nov, so the opening rush isn't covered. One hour (24 Nov 10:00 UTC) is
  missing on both worlds.
- Three weeks of a young market: trends, not settled levels. The daily history job keeps
  collecting, so the study can be rerun as data builds up.
