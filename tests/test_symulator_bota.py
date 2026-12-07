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


def test_przycisk_synchronizuj_kategorie():
    """v3.9: jeden klik na liście „Karty graficzne” = 25 stron OLX do chmury jako dział karty_graficzne,
    bez psucia zwykłych skanów (żadna nowa oferta nie ginie)."""
    w = _sym("klik_sync")
    assert [s["profil"] for s in w["sync"]] == ["karty_graficzne"] and w["sync"][0]["zrodlo"] == "Karty graficzne"
    assert w["sync"][0]["n"] >= 950                                       # ~1000 ofert = 25 stron po 40
    st = w["sync_stan"]
    assert st["koniec"] and st["strona"] == 25 and st["wynik"].startswith("wysłano")
    assert st["klucz"].startswith("strona:2184") and len(st["skan"]) >= 950       # skan listy dla „Pokaż tylko opłacalne”
    assert w["unikniete_bledy"] == [] and w["razem"]["pct_pominietych"] <= 1.0


def test_synchronizacja_ma_pierwszenstwo_przed_pelnym_skanem():
    """v3.29: klik „Synchronizuj tę kategorię” w trakcie pełnego skanu – trwający skan ustępuje (zapisuje postęp),
    synchronizacja rusza w kilka sekund, pełny skan wznawia się potem i kończy kompletem; nic nie ginie."""
    w = _sym("klik_w_pelnym")
    assert w["sync"] and w["sync"][0]["profil"] == "karty_graficzne" and w["sync_start_po_s"] <= 30
    dz = w["dziennik"][0]
    assert any("przerwa na synchronizację listy z wtyczki" in l for l in dz)
    assert any("wznawiam skan" in l for l in dz)
    assert sum("full komplet" in p for p in w["paczki"]) >= 5                      # wszystkie pełne skany dokończone
    assert w["unikniete_bledy"] == [] and w["razem"]["pct_pominietych"] <= 1.0


@pytest.mark.parametrize("scen", ["normalna", "zespol"])
def test_kontrola_znikniec_bez_falszywych(scen):
    """v3.30: „Tylko nowe” z kontrolą zniknięć – zniknięte oferty wypadają z bazy w ~1,5 h (nie po pełnym skanie co dobę),
    a żadna oferta, która dalej jest na OLX, nie zostaje usunięta (wyróżnione i przestawki w kolejności)."""
    k = _sym(scen)["kontrola"]
    assert k["usuniete"] >= 30 and k["falszywe"] == 0 and k["bezpiecznik"] == 0
    assert k["opoznienie_med_min"] <= 150
