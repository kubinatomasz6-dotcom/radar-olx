"""☁️ Automat w chmurze (src/chmura.py) na udawanym GitHubie: skrzynka -> import -> pełna baza, kopia, stan.json."""
import gzip
import json
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from src import chmura, db, github_dane
from test_aktualizacje import ad, conn, dump, run  # noqa: F401


class FakeGH:
    def __init__(self, tmp):
        self.tmp, self.n, self.szuflady, self.files = tmp, 0, {}, {}

    def install(self, mp):
        mp.setenv("GITHUB_TOKEN", "x")
        mp.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
        for name in ("pliki", "usun", "wyslij_do", "pobierz_baze", "czytaj_plik", "zapisz_plik", "wyslij_baze"):
            mp.setattr(github_dane, name, getattr(self, name))

    def dodaj(self, tag, name, obj=None, path=None, kiedy=None):
        self.n += 1
        p = self.tmp / f"a{self.n}"
        if path:
            shutil.copy(path, p)
        else:
            with gzip.open(p, "wt", encoding="utf-8") as f:
                json.dump(obj, f)
        a = {"id": self.n, "name": name, "size": p.stat().st_size, "p": p,
             "updated_at": (kiedy or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z")}
        self.szuflady.setdefault(tag, []).append(a)
        return a

    def pliki(self, tag):
        return [dict(a) for a in self.szuflady.get(tag, [])]

    def usun(self, asset_id):
        for t in self.szuflady:
            self.szuflady[t] = [a for a in self.szuflady[t] if a["id"] != asset_id]

    def wyslij_do(self, tag, name, path, ctype="application/gzip"):
        self.szuflady[tag] = [a for a in self.szuflady.get(tag, []) if a["name"] != name]
        return self.dodaj(tag, name, path=path)

    def wyslij_baze(self, path):
        return self.wyslij_do("baza", "olx_online.db.gz", path)

    def pobierz_baze(self, asset_id, dest):
        a = next(a for t in self.szuflady.values() for a in t if a["id"] == asset_id)
        shutil.copy(a["p"], dest)
        return dest

    def czytaj_plik(self, path):
        f = self.files.get(path)
        return (json.loads(f[0]), f[1]) if f else (None, None)

    def zapisz_plik(self, path, data, sha, opis):
        self.n += 1
        self.files[path] = (json.dumps(data, default=str), f"sha{self.n}")
        return f"sha{self.n}"


@pytest.fixture
def chm(conn, tmp_path, monkeypatch):
    """Chmura z pełną bazą: 2 oferty dysków (pełny skan 04.11)."""
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    conn.close()
    g = FakeGH(tmp_path)
    g.install(monkeypatch)
    src = tmp_path / "start.db"
    s = sqlite3.connect(db.DB_PATH)
    d = sqlite3.connect(src)
    s.backup(d)
    s.close()
    d.close()
    with src.open("rb") as f, gzip.open(tmp_path / "pelna.gz", "wb") as g2:
        shutil.copyfileobj(f, g2)
    g.dodaj("pelna", chmura.PELNA_ASSET, path=tmp_path / "pelna.gz")
    return g


def _baza(g, tmp_path):
    a = next(x for x in g.szuflady["pelna"] if x["name"] == chmura.PELNA_ASSET)
    out = tmp_path / "wynik.db"
    with gzip.open(a["p"], "rb") as f, out.open("wb") as o:
        shutil.copyfileobj(f, o)
    return sqlite3.connect(out)


def test_empty_inbox_does_nothing(chm, tmp_path):
    chm.dodaj("oceny", "oceny.json.gz", {"v": 1, "o": {}})          # plik ocen dla wtyczki już jest
    assert chmura.przetworz(tmp_path / "praca") == {"przetworzono": 0}
    assert "baza" not in chm.szuflady


def test_brak_pliku_ocen_robi_go_bez_nowych_paczek(chm, tmp_path):
    """v3.9: wtyczka na OLX potrzebuje pliku ocen – chmura robi go od razu, nie czeka na następną paczkę ofert."""
    assert chmura.przetworz(tmp_path / "praca")["przetworzono"] == 0
    assert any(a["name"] == "oceny.json.gz" for a in chm.szuflady["oceny"])


def test_quick_dump_and_finished_scan_are_imported(chm, tmp_path):
    chm.dodaj("skrzynka", "dump_dyski_quick_1795000000000_ab12cd.json.gz",
              dump([ad(3, 250)], "2026-11-04T11:00:00+00:00", complete=False, mode="quick"))
    sid = "dyski_1795000000001"
    chm.dodaj("skrzynka", f"skan_{sid}_cz1795000000002_aaaaaa.json.gz", {"ads": [ad(1, 280)]})
    chm.dodaj("skrzynka", f"skan_{sid}_cz1795000000003_bbbbbb.json.gz", {"ads": [ad(3, 250)]})
    chm.dodaj("skrzynka", f"skan_{sid}_koniec.json.gz",
              {"meta": {"profil": "dyski", "mode": "full", "complete": True, "finishedAt": "2026-11-04T12:00:00+00:00"}})
    trwa = "dyski_1795000000009"                                          # inny skan jeszcze trwa – zostaje
    chm.dodaj("skrzynka", f"skan_{trwa}_cz1795000000010_cccccc.json.gz", {"ads": [ad(5, 500)]})
    out = chmura.przetworz(tmp_path / "praca")
    assert out["przetworzono"] == 4 and out["importow"] == 2
    assert [a["name"] for a in chm.szuflady["skrzynka"]] == [f"skan_{trwa}_cz1795000000010_cccccc.json.gz"]
    c = _baza(chm, tmp_path)
    akt = dict(c.execute("SELECT id, price FROM offers WHERE active = 1"))
    assert akt == {1: 280.0, 3: 250.0}                                     # 2 zniknęła w pełnym skanie, 1 potaniała
    assert "baza" in chm.szuflady                                           # kopia dla strony podmieniona
    st = json.loads(chm.files["stan.json"][0])
    assert st["pelne"]["dyski"].startswith("2026-11-04T12") and st["baza"]["dyski"]["aktywne"] == 2


def test_stale_scan_pieces_go_in_as_incomplete(chm, tmp_path):
    stary = datetime.now(timezone.utc) - timedelta(hours=chmura.STARY_SKAN_H + 1)
    chm.dodaj("skrzynka", "skan_dyski_1795000000001_cz1795000000002_aaaaaa.json.gz", {"ads": [ad(7, 300)]}, kiedy=stary)
    out = chmura.przetworz(tmp_path / "praca")
    assert out["importow"] == 1 and not chm.szuflady["skrzynka"]
    c = _baza(chm, tmp_path)
    assert c.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0] == 3   # niepełny: nic nie znika


def test_team_script_is_filled_from_env(monkeypatch):
    monkeypatch.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
    monkeypatch.setenv("GITHUB_REPO_KOD", "ktos/radar-olx")
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    s = chmura.skrypt()
    assert "ktos/radar-dane" in s and "tok123" in s and "__TOKEN__" not in s and "@version      3.35.1" in s and "radarNakladka" in s and "/*__RADAR_NAKLADKA__*/" not in s
    assert "__PANEL_URL__" not in s and "radar-olx.streamlit.app" in s
    monkeypatch.setenv("GITHUB_REPO_KOD", "")
    assert chmura.skrypt() is None


def test_ostatnia_to_pokrycie_nie_czas_paczki(chm, tmp_path):
    """Etap 1 (v3.6): „od kiedy” dla „Tylko nowe” = najnowsze POKRYCIE z paczek, nie czas ostatniej paczki.
    Paczka z błędem/bez granicy (bez pokrycia) nie przesuwa daty – następny skan pobierze ten kawałek jeszcze raz."""
    ok = dump([ad(3, 250)], "2026-11-04T11:00:00.000Z", complete=False, mode="quick")
    ok.update(wersja="3.6", since="2026-11-04T09:50:00.000Z", pokrycie={"od": "2026-11-04T09:50:00.000Z", "do": "2026-11-04T10:58:00.000Z"},
              jobs=[{"name": "Dyski", "strony": 2, "pobrane": 80, "swieze": 41, "granica": True}])
    zly = dump([ad(4, 260)], "2026-11-04T13:00:00.000Z", complete=False, mode="quick")
    zly.update(wersja="3.6", since="2026-11-04T10:58:00.000Z", error="HTTP 403",
               jobs=[{"name": "Dyski", "strony": 1, "pobrane": 40, "swieze": 40, "granica": False}])
    chm.dodaj("skrzynka", "dump_dyski_quick_1795000000000_ab12cd.json.gz", ok)
    chm.dodaj("skrzynka", "dump_dyski_quick_1795000000005_ab12ce.json.gz", zly)
    chmura.przetworz(tmp_path / "praca")
    st = json.loads(chm.files["stan.json"][0])
    assert st["ostatnia"]["dyski"] == "2026-11-04T10:58:00.000Z"          # nie 13:00 (paczka z błędem)
    c = _baza(chm, tmp_path)
    w, diag = c.execute("SELECT wersja, diag FROM scrape_runs WHERE pokrycie_do IS NOT NULL").fetchone()
    assert w == "3.6" and json.loads(diag)["jobs"][0]["swieze"] == 41


def test_ostatnia_bez_pokrycia_ma_zapas(conn):
    """Przejście z v3.5: dział bez żadnej paczki z pokryciem – stara data minus zapas (v3.5 przesuwało ją po błędach)."""
    run(conn, dump([ad(1, 300)], "2026-11-04T10:00:00+00:00"), "a")
    o = chmura.ostatnia_pokrycie(conn)
    assert o["dyski"].startswith(f"2026-11-04T{10 - chmura.ZAPAS_BEZ_POKRYCIA_H:02d}:00")
