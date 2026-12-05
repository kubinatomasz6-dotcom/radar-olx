"""Etap 1 planu: symulator (tests/js/symulator_bota.js) uruchamia PRAWDZIWY skrypt bota na udawanym OLX/chmurze
i wirtualnym zegarze. Wymóg: bot nie gubi żadnej nowej oferty, którą dało się złapać (pomijamy tylko te, które zniknęły
z OLX przed następnym skanem albo w czasie, gdy komputer spał)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SYM = ROOT / "tests" / "js" / "symulator_bota.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="brak Node.js")


def _sym(scen):
    out = subprocess.run([NODE, str(SYM), scen, "--json"], capture_output=True, text=True, encoding="utf-8",
                         timeout=300, cwd=ROOT)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("scen", ["normalna", "noc", "odmowa_pelnego", "duzy_pelny", "stary_checkpoint", "zespol", "zawieszona_karta"])
def test_bot_nie_gubi_nowych_ofert(scen):
    w = _sym(scen)
    assert w["razem"]["nowe"] > 1000
    assert w["unikniete_bledy"] == [], w["unikniete_bledy"][:5]          # zero ofert zgubionych z winy bota
    assert w["razem"]["pct_pominietych"] <= 1.0
    if scen != "noc":                                                     # bez snu: nowa oferta w bazie najpóźniej po ~70 min
        assert max(d["opoznienie_max_min"] for d in w["dzialy"].values()) <= 80


def test_odmowa_olx_nie_dobija_sie_co_minute():
    w = _sym("odmowa_pelnego")
    assert 0 < w["odmowy"][0] <= 20                                       # v3.5: ~360 odmów (co minutę przez 6 h)
