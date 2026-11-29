import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from farming import build_farming as bf
from farming import wiki_farming as wf
from ge_profit import Price

# Wikitext as it appears on the Wiki's crop pages (trimmed).
SEAWEED = """{{Farming info
|name = Seaweed
|level = 23
|patch = [[Seaweed patch|Seaweed]]
|seed = {{plink|Seaweed spore}}
|seedsper = 1
|payment = 200 {{plink|Numulite}}s
|time = 40 min (4x10 min)
|plant = [[Seaweed (Farming)|Seaweed]]
|crop = {{plink|Giant seaweed}}
|yield = 3+ ([[Variable crop yield|varies]])
|harvestxp = 21
|uniquepatch=y}}
Text. {{Farming yield calculator|name=Giant seaweed|lvlreq=23|low=150|high=210|secateurs=no}}"""
RANARR = """{{Farming info
|name = Ranarr weed
|level = 32
|patch = [[Herb patch]]
|seed = {{plink|Ranarr seed}}
|seedsper = 1
|time = 80 min (4x20 min)
|crop = {{plink|Grimy ranarr weed}}
|yield = 3+ ([[Variable crop yield|varies]])
|harvestxp = 30.5
}}
{{Farming yield calculator|name=Ranarr weed|lvlreq=32|low=39|high=80}}"""
ORANGE = """{{Farming info
|name = Orange tree
|level = 39
|patch = Fruit tree patch
|seed = {{plink|Orange tree seed}}
|seedsper = 1
|time = 960 minutes (6x160 min = 16 hours)
|crop = {{plink|Orange}}
|yield = 6
}}"""
CACTUS = """{{Farming info
|name = Potato cactus
|level = 64
|patch = [[Special patches#Cactus patches|Cactus]]
|seed = {{plink|Potato cactus seed}}
|seedsper = 1
|time = 70 min (7x10 min)
|crop = {{plink|Potato cactus}}
|yield = 6+ ([[Variable crop yield|varies]])
}}"""
YEW = """{{Farming info
|name = Yew tree
|level = 60
|patch = Tree
|seed = {{plink|Yew seed}}
|seedsper = 1
|time = 365 minutes
|crop = Yew logs, Yew roots
}}"""

ITEMS = ["Seaweed spore", "Giant seaweed", "Ranarr seed", "Grimy ranarr weed", "Orange tree seed", "Orange",
         "Potato cactus seed", "Potato cactus", "Yew seed", "Compost", "Supercompost", "Ultracompost"]
PRICES = [(1800, 1700), (1200, 1150), (44000, 43000), (9000, 8800), (300, 290), (40, 38), (400, 390),
          (1300, 1280), (30000, 29000), (25, 24), (560, 550), (1220, 1210)]


class TestWikiParsing(unittest.TestCase):
    def test_parses_info_and_calculator(self):
        data = wf.parse({"Seaweed (Farming)": SEAWEED, "Ranarr weed (plant)": RANARR})
        sea = next(c for c in data["crops"] if c["name"] == "Seaweed")
        self.assertEqual((sea["patch"], sea["seed"], sea["crop"], sea["seedsper"]),
                         ("Seaweed", "Seaweed spore", "Giant seaweed", "1"))
        self.assertEqual(sea["yield"], "3+ (varies)")
        calc = next(c for c in data["calcs"] if c["name"] == "Giant seaweed")
        self.assertEqual((calc["low"], calc["high"], calc["secateurs"]), ("150", "210", "no"))

    def test_nested_templates_stay_whole(self):
        params = wf.template_params(wf.template_blocks("{{Farming info|a = {{plink|X|txt=y}}|b = [[c|d]]}}",
                                                       "Farming info")[0])
        self.assertEqual(wf.clean(params["a"]), "X")
        self.assertEqual(wf.clean(params["b"]), "d")


class TestBuild(unittest.TestCase):
    def build(self):
        wiki = wf.parse({"a": SEAWEED, "b": RANARR, "c": ORANGE, "d": CACTUS, "e": YEW})
        mapping = [{"id": i, "name": n} for i, n in enumerate(ITEMS)]
        prices = {i: Price(high=h, low=l, high_volume=100, low_volume=100) for i, (h, l) in enumerate(PRICES)}
        return bf.build(wiki, mapping, prices, 0, "hc")

    def test_models_and_prices(self):
        d = self.build()
        by = {c["name"]: c for c in d["crops"]}
        self.assertNotIn("Yew tree", by)                       # trees aren't harvested for sale
        self.assertEqual(by["Seaweed"]["model"], "cts")
        self.assertFalse(by["Seaweed"]["secateurs"])
        self.assertTrue(by["Ranarr weed"]["herb"])
        self.assertEqual(by["Orange tree"]["model"], "fixed")
        self.assertEqual(by["Orange tree"]["minutes"], 960)
        self.assertEqual(by["Potato cactus"]["model"], "min")
        self.assertEqual(by["Seaweed"]["seed_price"], 1800)     # seeds at instant-buy
        self.assertEqual(by["Seaweed"]["crop_net"], 1150 - 23)  # crops at instant-sell, after tax
        self.assertEqual(d["compost"]["ultra"], 1220)


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class TestPage(unittest.TestCase):
    PAGE = Path(__file__).with_name("farming") / "index.html"

    def script(self):
        return re.search(r"<script>(.*)</script>", self.PAGE.read_text(), re.S).group(1)

    def test_script_is_valid_javascript(self):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(self.script())
        result = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_yields_match_the_wiki(self):
        s = self.script()
        funcs = "\n".join(re.search(r"(  const LIVES[^\n]*\n)", s).groups()) + \
            re.search(r"(function chanceToSave[\s\S]*?\n  }\n  function avgYield[\s\S]*?\n  }\n)", s).group(1)
        js = funcs + """
const sea = {model: "cts", low: 150, high: 210, secateurs: false, herb: false};
const ranarr = {model: "cts", low: 39, high: 80, secateurs: true, herb: true};
const out = {
  sea50: avgYield(sea, {level: 50, compost: "ultra", secateurs: true}),
  sea99: avgYield(sea, {level: 99, compost: "ultra"}),
  ranarr99: avgYield(ranarr, {level: 99, compost: "ultra", secateurs: true, cape: true}),
  limp99: avgYield({model: "limpwurt"}, {level: 99}),
  limp99s: avgYield({model: "limpwurt"}, {level: 99, secateurs: true}),
};
console.log(JSON.stringify(out));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertAlmostEqual(out["sea50"], 6 / (1 - 181 / 256), places=6)   # 59%-82.4% save chance
        self.assertAlmostEqual(out["sea99"], 6 / (1 - 211 / 256), places=6)
        self.assertAlmostEqual(out["ranarr99"], 9.42, places=2)               # Wiki: ~9 herbs at 99
        self.assertAlmostEqual(out["limp99"], 441 / 99 + 3, places=6)          # Wiki module, no boosts
        self.assertAlmostEqual(out["limp99s"], 530 / 108 + 3, places=6)        # with magic secateurs


if __name__ == "__main__":
    unittest.main()
