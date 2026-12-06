"""Etap 2: czyste funkcje wtyczki Vinted (parser strony ogłoszenia, „Dodane …”, tokeny, nowe = niewidziane)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="brak Node.js")
def test_parser_wtyczki_vinted():
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / "test_vinted_parser.js")], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-2000:]


def test_skrypt_vinted_z_kluczem(monkeypatch):
    from src import chmura
    monkeypatch.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
    monkeypatch.setenv("GITHUB_REPO_KOD", "ktos/radar-olx")
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    s = chmura.skrypt(plik="VINTED_BOT_chmura_szablon.js")
    assert "ktos/radar-dane" in s and "tok123" in s and "__TOKEN__" not in s and "@match        https://www.vinted.pl/*" in s


@pytest.mark.skipif(not NODE, reason="brak Node.js")
def test_automat_wtyczki_vinted():
    """v1.1: „Tylko nowe” → pełny skan z podziałem ceną (limit 960) → paczki; bez filtra ceny – NIE komplet; panel."""
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / "test_vinted_automat.js")], capture_output=True, text=True,
                       encoding="utf-8", timeout=300)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-2000:]


def test_obie_wtyczki_maja_ten_sam_panel(monkeypatch):
    """Bot OLX i Vinted: identyczne menu (deploy/radar_menu.js wklejone w miejsce znacznika), te same zakładki/przyciski."""
    from src import chmura
    monkeypatch.setenv("GITHUB_REPO_DANE", "ktos/radar-dane")
    monkeypatch.setenv("GITHUB_REPO_KOD", "ktos/radar-olx")
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    menu = (ROOT / "deploy" / "radar_menu.js").read_text(encoding="utf-8")
    zakladki = "tabs: [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Chmura'], ['ust', 'Ustaw.'], ['log', 'Dziennik']]"
    for plik in ("OLX_BOT_chmura_szablon.js", "VINTED_BOT_chmura_szablon.js"):
        s = chmura.skrypt(plik=plik)
        assert menu in s and "/*__RADAR_MENU__*/" not in s, plik
        assert zakladki in s and "['quick', 'Tylko nowe', 'primary', 'refresh'], ['full', 'Pełny skan']" in s, plik
        assert "document.createElement('div')" not in s.split("function radarMenu")[1].split("\n    }\n")[0], plik
