"""Bot Allegro Lokalnie v1.0 (10.12): parser listy na prawdziwym fragmencie strony, automat na sztucznym serwisie,
skrypt z kluczem, import do bazy jako osobne źródło (id bez kolizji z OLX, dział z kategorii), cena AL w pliku ocen."""
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from src import chmura, importer
from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
SZABLON = "ALLEGRO_LOKALNIE_BOT_chmura_szablon.js"


def _node(plik: str, timeout: int = 300) -> str:
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / plik)], capture_output=True, text=True, encoding="utf-8",
                       timeout=timeout)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


@pytest.mark.skipif(not NODE, reason="brak Node.js")
def test_parser_karty_z_prawdziwej_strony():
    assert _node("test_allegro_lokalnie_parser.js").strip() == "ok"


@pytest.mark.skipif(not NODE, reason="brak Node.js")
def test_automat_wtyczki_allegro_lokalnie():
    assert _node("test_allegro_lokalnie_automat.js").strip() == "ok"


def test_skrypt_allegro_lokalnie_z_kluczem(monkeypatch):
    monkeypatch.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
    monkeypatch.setenv("GITHUB_REPO_KOD", "ktos/radar-olx")
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    s = chmura.skrypt(plik=SZABLON)
    assert "ktos/radar-dane" in s and "ktos/radar-olx" in s and "tok123" in s
    assert "__TOKEN__" not in s and "__REPO_DANE__" not in s and "__PANEL_URL__" not in s
    assert "@match        https://allegrolokalnie.pl/*" in s
    menu = (ROOT / "deploy" / "radar_menu.js").read_text(encoding="utf-8")
    assert menu in s and "/*__RADAR_MENU__*/" not in s                     # ten sam panel co bot OLX i Vinted
    assert "tabs: [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Chmura'], ['ust', 'Ustaw.'], ['log', 'Dziennik']]" in s
    # szablon w publicznym repo bez kluczy
    szablon = (ROOT / "deploy" / SZABLON).read_text(encoding="utf-8")
    assert "token: '__TOKEN__'" in szablon and "ghp_" not in szablon and "github_pat_" not in szablon


def test_skrypt_bez_chmury_none(monkeypatch):
    for k in ("GITHUB_REPO_DANE", "GITHUB_REPO_KOD", "GITHUB_TOKEN", "GITHUB_TOKEN_SKRYPT"):
        monkeypatch.setenv(k, "")
    assert chmura.skrypt(plik=SZABLON) is None


def test_panel_ma_wtyczke_allegro_lokalnie():
    src = (ROOT / "panel" / "update.py").read_text(encoding="utf-8")
    assert f'plik="{SZABLON}"' in src and "ALLEGRO_LOKALNIE_BOT_v1.0.user.js" in src


# ------------------------------------------------------------------------------------------------------ import
SWIEZE = "2026-12-09T10:00:00+01:00"          # świeże ogłoszenia OLX (stare ważą mniej w wycenie)


def alad(i, cena, tytul="Pamięć RAM DDR4 16GB Kingston Fury 3200", kat="257226", typ="kup_teraz", stan="uzywany", **kw):
    """Karta tak, jak wysyła ją wtyczka (parsujListe)."""
    return {"uuid": f"00000000-0000-4000-8000-{i:012d}", "allegro_id": None, "slug": f"oferta-{i}",
            "url": f"/oferta/oferta-{i}", "tytul": tytul, "cena": cena, "typ": typ, "stan": stan,
            "miasto": "Kraków, Krowodrza", "firma": False, "promowana": False, "smart": False, "darmowa_dostawa": False,
            "kategoria": kat, "parametry": {"Seria": "x"}, "licytacja": None, "foto": None, **kw}


def aldump(ads, ts, profil="ram", mode="quick", complete=False):
    return {"zrodlo": "allegro_lokalnie", "profil": profil, "mode": mode, "complete": complete, "finishedAt": ts,
            "ads": ads, "wersja": "v1.0", "jobs": [], "pokrycie": {"od": None, "do": ts} if complete else None}


def test_id_osobna_przestrzen_bez_kolizji_z_olx():
    a = importer.al_id({"uuid": "f3fc1d53-a298-4e27-8c7b-58990ae89e6c", "slug": "asus-radeon-rx-9060-8gb-ddr6"})
    assert a == importer.al_id({"uuid": "F3FC1D53-A298-4E27-8C7B-58990AE89E6C", "slug": "inny-slug"})   # stabilny (UUID)
    assert importer.AL_HASH_BAZA <= a < importer.AL_HASH_BAZA + importer.AL_HASH_ZAKRES < 2 ** 53
    assert importer.al_id({"slug": "tylko-slug"}) != importer.al_id({"slug": "inny-slug"})
    # numeryczne id Allegro (gdy kiedyś będzie na liście) – przesunięte, nigdy równe id OLX
    assert importer.al_id({"allegro_id": "1095735062", "uuid": "x"}) == 9_001_095_735_062
    with pytest.raises(ValueError):
        importer.al_id({})


def test_oferta_al_trafia_do_bazy_jako_osobne_zrodlo(conn):
    run(conn, dump([ad(1095735062, 150, "Pamięć RAM DDR4 16GB Kingston", cat=2187)], "2026-12-10T10:00:00+00:00",
                   profil="ram"), "olx")
    r = run(conn, aldump([alad(1, 140)], "2026-12-10T11:00:00.000Z"), "al1")
    assert r["zrodlo"] == "allegro_lokalnie" and r["events"]["nowa"] == 1
    oid = importer.al_id(alad(1, 140))
    o = conn.execute("SELECT zrodlo, profile, price, condition, url, city, category_id, is_business, description "
                     "FROM offers WHERE id = ?", (oid,)).fetchone()
    assert tuple(o) == ("allegro_lokalnie", "ram", 140.0, "Używane", "https://allegrolokalnie.pl/oferta/oferta-1",
                        "Kraków", 257226, 0, "")
    assert conn.execute("SELECT zrodlo FROM offers WHERE id = 1095735062").fetchone()[0] == "olx"   # OLX nietknięty
    assert conn.execute("SELECT is_target FROM classification WHERE offer_id = ?", (oid,)).fetchone()[0] == 1
    raw = json.loads(conn.execute("SELECT raw_json FROM offers WHERE id = ?", (oid,)).fetchone()[0])
    assert raw["typ"] == "kup_teraz" and raw["uuid"] and raw["kategoria_olx"] == 2187
    assert conn.execute("SELECT profile FROM run_stats WHERE profile LIKE 'allegro%'").fetchone()[0] == "allegro_lokalnie:ram"


def test_dzial_z_kategorii_al(conn):
    ads = [alad(1, 300, "Płyta główna MSI B450 Tomahawk AM4", kat="4228"),
           alad(2, 200, "Samsung 870 EVO 1TB", kat="257335"),
           alad(3, 900, "Gigabyte RTX 3060 12GB", kat="260019")]
    run(conn, aldump(ads, "2026-12-10T11:00:00.000Z", profil="karty_graficzne"), "al1")
    prof = {i: conn.execute("SELECT profile FROM offers WHERE id = ?", (importer.al_id(a),)).fetchone()[0]
            for i, a in enumerate(ads)}
    assert prof == {0: "plyty_glowne", 1: "dyski", 2: "karty_graficzne"}
    # dysk z kategorii „Dyski SSD” = SSD bez słowa „SSD” w tytule (jak parametr OLX)
    kind = conn.execute("SELECT kind FROM classification WHERE offer_id = ?", (importer.al_id(ads[1]),)).fetchone()[0]
    assert kind == "ssd"


def test_stan_i_data_dodania(conn):
    run(conn, aldump([alad(1, 140), alad(2, 150, stan="nowy", nowa=True)], "2026-12-10T11:00:00.000Z"), "al1")
    i1, i2 = importer.al_id(alad(1, 0)), importer.al_id(alad(2, 0))
    st = dict(conn.execute("SELECT id, condition FROM offers"))
    assert st == {i1: "Używane", i2: "Nowe"}
    # „nowa” z „Tylko nowe” = data dodania ~ teraz; znana oferta bez znacznika – data zostaje, nieznany stan nie kasuje
    assert conn.execute("SELECT created_at FROM offers WHERE id = ?", (i2,)).fetchone()[0] == "2026-12-10T11:00:00.000Z"
    assert conn.execute("SELECT created_at FROM offers WHERE id = ?", (i1,)).fetchone()[0] is None
    run(conn, aldump([alad(2, 145, stan=None)], "2026-12-10T12:00:00.000Z"), "al2")
    assert tuple(conn.execute("SELECT price, condition, created_at FROM offers WHERE id = ?", (i2,)).fetchone()) == \
        (145.0, "Nowe", "2026-12-10T11:00:00.000Z")
    # pełny skan nie robi starych ofert nowymi
    run(conn, aldump([alad(3, 100, nowa=True)], "2026-12-10T13:00:00.000Z", mode="full"), "al3")
    assert conn.execute("SELECT created_at FROM offers WHERE id = ?", (importer.al_id(alad(3, 0)),)).fetchone()[0] is None


def test_pelne_skany_wylaczaja_tylko_swoje_zrodlo(conn):
    run(conn, aldump([alad(1, 140), alad(2, 150)], "2026-12-10T10:00:00.000Z"), "al1")
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB", cat=2187)], "2026-12-10T10:30:00+00:00", profil="ram"), "olx")
    i1, i2 = importer.al_id(alad(1, 0)), importer.al_id(alad(2, 0))
    assert dict(conn.execute("SELECT id, active FROM offers")) == {i1: 1, i2: 1, 1: 1}
    run(conn, aldump([alad(1, 140)], "2026-12-10T11:00:00.000Z", mode="full", complete=True), "alf")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {i1: 1, i2: 0, 1: 1}
    run(conn, dump([ad(5, 150, "Pamięć RAM DDR4 8GB", cat=2187)], "2026-12-10T12:00:00+00:00", profil="ram"), "olx2")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {i1: 1, i2: 0, 1: 0, 5: 1}
    pelne = dict(conn.execute("SELECT profile, complete FROM scrape_runs WHERE complete = 1 AND profile LIKE 'allegro%'"))
    assert pelne == {"allegro_lokalnie:ram": 1}


def test_al_wygasa_bez_pelnego_skanu(conn):
    run(conn, aldump([alad(1, 140)], "2026-11-20T10:00:00.000Z"), "al1")
    run(conn, aldump([alad(2, 140)], "2026-12-10T10:00:00.000Z"), "al2")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {importer.al_id(alad(1, 0)): 0, importer.al_id(alad(2, 0)): 1}


def test_stan_json_ma_pelne_i_baze_al(conn, tmp_path):
    run(conn, aldump([alad(1, 140)], "2026-12-10T11:00:00.000Z", mode="full", complete=True), "alf")
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB", cat=2187)], "2026-12-10T10:30:00+00:00", profil="ram"), "olx")
    conn.commit()
    plik = tmp_path / "b.db"
    c = sqlite3.connect(plik)
    conn.backup(c)
    c.close()
    s = chmura.stan(plik)
    assert s["pelne_al"] == {"ram": "2026-12-10T11:00:00.000Z"} and s["baza_al"]["ram"]["aktywne"] == 1
    assert "allegro_lokalnie:ram" not in s["pelne"] and s["baza"]["ram"]["aktywne"] == 1 and s["pelne_vinted"] == {}


def test_al_nie_jest_rynkiem_olx_ani_okazja(conn):
    """Oferty AL nie wchodzą do cennika OLX (wycena), na stronę (ramka ofert) ani do okazji; link = „Allegro Lokalnie”."""
    from src import okazje, wycena
    run(conn, dump([ad(i, 150, f"Pamięć RAM DDR4 16GB Kingston Fury 3200 nr {i}", cat=2187) for i in range(1, 6)],
                   "2026-12-10T10:00:00+00:00", profil="ram"), "olx")
    run(conn, aldump([alad(i, 20) for i in range(1, 9)], "2026-12-10T11:00:00.000Z"), "al1")
    offers = wycena.load(conn)
    eng = wycena.Engine(offers, wycena.settings())
    assert all(item[2] < 1_000_000 for v in eng.ask.values() for item in v)          # same id OLX
    assert all(o["zrodlo"] != "allegro_lokalnie" for o in okazje.lista(conn, None, None)["oferty"])
    assert okazje.serwis("https://allegrolokalnie.pl/oferta/x") == "Allegro Lokalnie"
    assert okazje.serwis("https://www.olx.pl/d/oferta/x.html") == "OLX"


# ------------------------------------------------------------------------------------------------------ oceny
@pytest.fixture
def baza_al(conn):
    run(conn, dump([ad(i, 150 + i, f"Pamięć RAM DDR4 16GB Kingston Fury 3200 nr {i}", cat=2187, created=SWIEZE)
                    for i in range(1, 7)],
                   "2026-12-10T10:00:00+00:00", profil="ram"), "olx")
    ads = [alad(1, 140), alad(2, 160, typ="ogloszenie", smart=True), alad(3, 180), alad(4, 20),      # 20 zł = przynęta
           alad(5, 230, stan="nowy"),                                                               # nowy: 230 / mnożnik
           alad(6, 50, typ="licytacja"),                                                            # licytacja – poza ceną
           alad(7, 60, stan="uszkodzony"),                                                          # uszkodzony – poza
           alad(8, 400, "Karta graficzna Gigabyte RTX 3060 12GB", kat="260019")]                    # inny dział
    run(conn, aldump(ads, "2026-12-10T11:00:00.000Z"), "al1")
    conn.commit()
    return conn


def test_oceny_maja_cene_allegro_lokalnie(baza_al):
    from src import oceny, wycena
    d = oceny.zbuduj(baza_al)
    assert d["o"] and all(o["s"] == "o" for o in d["o"].values())                   # oferty AL nie trafiają do „o”
    assert not any(int(i) >= importer.AL_ID_BAZA for i in d["o"])
    klucze = {o["k"] for o in d["o"].values() if o.get("k")}
    assert klucze and klucze <= set(d["al"])
    nx = wycena.settings()["new_default"]
    ceny = sorted([140, 160, 180, 230 / nx])                         # przynęta 20 zł odpada (2,5× od mediany)
    med = (ceny[1] + ceny[2]) / 2
    for k in klucze:
        al_med, al_min, url, n = d["al"][k]
        assert n == 4 and al_med == round(med)
        assert al_min == 140                                          # najtańsza sensowna (≥ 0,6 × max(mediana, OLX))
        assert url.startswith("https://allegrolokalnie.pl/oferta/oferta-")
        assert url in {f"https://allegrolokalnie.pl/oferta/oferta-{i}" for i in (2, 3)}   # najbliżej mediany
    assert d["al_t"] == "2026-12-10T11:00:00.000Z"


def test_oceny_al_najbardziej_szczegolowy_poziom_z_3_ofertami(conn):
    """Łańcuch poziomów: model z < 3 ofertami AL -> poziom ogólniejszy (układ) z ≥ 3; n mówi, ile ofert."""
    from src import oceny
    run(conn, dump([ad(i, 1000, f"Karta graficzna Gigabyte RTX 3060 12GB nr {i}", cat=2184) for i in range(1, 6)],
                   "2026-12-10T10:00:00+00:00", profil="karty_graficzne"), "olx")
    ads = [alad(1, 950, "MSI RTX 3060 12GB", kat="260019"), alad(2, 700, "Asus RTX 3060 8GB", kat="260019"),
           alad(3, 720, "Palit RTX 3060 8GB", kat="260019"), alad(4, 740, "Zotac RTX 3060 8GB", kat="260019")]
    run(conn, aldump(ads, "2026-12-10T11:00:00.000Z", profil="karty_graficzne"), "al1")
    k_model = "karty_graficzne|model|RTX 3060 12GB"
    k_chip = "karty_graficzne|chip|RTX 3060"
    al, _ = oceny.ceny_al(conn, {k_model: 1000.0, k_chip: 1000.0, "karty_graficzne|model|RTX 4090 24GB": None})
    assert al[k_chip][3] == 4 and al[k_chip][0] == 730               # układ: 4 oferty, mediana (720+740)/2
    assert al[k_model] == al[k_chip]                                  # model ma 1 ofertę AL -> układ z ≥ 3
    assert al[k_model][1] == 700                                      # najtańsza ≥ 0,6 × max(730, OLX 1000) = 600
    assert "karty_graficzne|model|RTX 4090 24GB" not in al            # brak ofert AL – brak wpisu


def test_oceny_bez_al(conn):
    from src import oceny
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB Kingston Fury 3200", cat=2187)], "2026-12-10T10:00:00+00:00",
                   profil="ram"), "olx")
    d = oceny.zbuduj(conn)
    assert d["al"] == {} and "al_t" not in d


def test_al_najtaniej_nie_wyzej_niz_mediana():
    import inspect
    from src import oceny
    src = inspect.getsource(oceny.ceny_al)
    assert "najt > med" in src          # „najtaniej” (cena nowej sztuki) nie może wyjść powyżej mediany sprowadzonej do używanych
