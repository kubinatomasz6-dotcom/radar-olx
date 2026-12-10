"""Strona online bez serwera: kopia bazy przez prywatne repo GitHub (udawane), magazyn w magazyn.json."""
import gzip
import json
import shutil
import sqlite3
from datetime import date

import pandas as pd
import pytest

from src import db, github_dane, magazyn as M, online, publikacja
from test_aktualizacje import ad, conn, dump, run  # noqa: F401


class FakeGH:
    """Prywatne repo w pamięci: release z plikiem bazy + pliki z sha."""

    def __init__(self, tmp):
        self.tmp, self.files, self.asset, self.n = tmp, {}, None, 0

    def install(self, mp):
        mp.setenv("GITHUB_TOKEN", "x")
        mp.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
        mp.setattr(github_dane, "czytaj_plik", self.czytaj)
        mp.setattr(github_dane, "zapisz_plik", self.zapisz)
        mp.setattr(github_dane, "wyslij_baze", self.wyslij_baze)
        mp.setattr(github_dane, "baza_info", lambda: self.asset)
        mp.setattr(github_dane, "pobierz_baze", self.pobierz)

    def czytaj(self, path):
        f = self.files.get(path)
        return (json.loads(f[0]), f[1]) if f else (None, None)

    def zapisz(self, path, data, sha, opis):
        cur = self.files.get(path)
        if (cur[1] if cur else None) != sha:
            raise github_dane.Konflikt(path)
        self.n += 1
        self.files[path] = (json.dumps(data, default=str), f"sha{self.n}")
        return f"sha{self.n}"

    def wyslij_baze(self, path):
        self.n += 1
        dst = self.tmp / f"asset{self.n}.gz"
        shutil.copy(path, dst)
        self.asset = {"id": self.n, "updated_at": f"2026-11-27T10:0{self.n}:00Z", "size": dst.stat().st_size, "p": dst}
        return self.asset

    def pobierz(self, asset_id, dest):
        shutil.copy(self.asset["p"], dest)
        return dest


@pytest.fixture
def gh(tmp_path, monkeypatch):
    g = FakeGH(tmp_path)
    g.install(monkeypatch)
    return g


def _poz(nazwa, cena):
    return pd.DataFrame([{"id": None, "nazwa": nazwa, "cena_zakupu": cena, "data_zakupu": date(2026, 11, 1),
                          **{p: None for p in M.POLA if p not in ("nazwa", "cena_zakupu", "data_zakupu")}}])


def test_warehouse_lives_in_repo_and_two_panels_see_the_same(conn, gh, tmp_path):
    sha = M.pobierz(conn)                                   # pusty repo: wysyła lokalny (pusty) magazyn
    M.zapisz(conn, _poz("RTX 3060", 900), [])
    sha = M.wyslij(conn, sha, "test")
    drugi = db.connect(tmp_path / "online_magazyn.db")      # „strona online” – osobna baza magazynu
    M.pobierz(drugi)
    assert M.load(drugi).nazwa.tolist() == ["RTX 3060"]
    M.zapisz(drugi, _poz("Ryzen 5600", 300), [])
    M.wyslij(drugi, sha, "z telefonu")
    with pytest.raises(github_dane.Konflikt):               # pierwszy panel ma starą wersję
        M.wyslij(conn, sha, "stara wersja")
    M.pobierz(conn)
    assert sorted(M.load(conn).nazwa) == ["RTX 3060", "Ryzen 5600"]
    assert len(M.historia(conn)) == 2                        # historia też w repo


def test_online_site_downloads_slim_read_only_copy(conn, gh, tmp_path, monkeypatch):
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    k = publikacja.zrob(tmp_path / "pub")
    small = sqlite3.connect(tmp_path / "pub" / "olx_online.db")
    raw = json.loads(small.execute("SELECT raw_json FROM offers WHERE id = 1").fetchone()[0])
    assert set(raw) == {"photos", "map", "valid_to_time", "photo", "typ"} and k["mb_gz"] >= 0   # photo: Vinted, typ: AL
    small.close()
    gh.wyslij_baze(tmp_path / "pub" / "olx_online.db.gz")
    monkeypatch.setenv("RADAR_ONLINE_DIR", str(tmp_path / "site"))
    online.STAN.update(sprawdzone=0.0, wersja=None, blad=None)
    online.przygotuj()
    assert online.baza().exists() and online.STAN["wersja"] == gh.asset["updated_at"]
    c = sqlite3.connect(f"file:{online.baza()}?mode=ro", uri=True)
    assert c.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0] == 2
    c.close()
    with pytest.raises(sqlite3.OperationalError):           # kopia na stronie: tylko do odczytu
        w = sqlite3.connect(online.baza())
        w.execute("CREATE TABLE x (a)")


def test_publish_is_throttled_and_needs_github(monkeypatch):
    monkeypatch.setenv("GITHUB_REPO_KOD", "")
    monkeypatch.setenv("GITHUB_TOKEN", "")
    assert publikacja.wyslij_jesli_pora() is False           # bez GitHuba nic nie robi
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPO_DANE", "a/b")
    calls = []
    monkeypatch.setattr(publikacja, "wyslij", lambda: calls.append(1) or {"mb_gz": 1})
    publikacja._STAN.update(ostatnio=0.0, trwa=False)
    assert publikacja.wyslij_jesli_pora(now=10_000.0)
    while publikacja._STAN["trwa"]:
        pass
    assert publikacja.wyslij_jesli_pora(now=10_060.0) is False   # minutę później – za wcześnie
    assert calls == [1]
    monkeypatch.setenv("GITHUB_REPO_KOD", "a/kod")                 # tryb chmury: kopię robi automat, nie ten komputer
    assert publikacja.wyslij_jesli_pora(now=99_999.0) is False and calls == [1]
