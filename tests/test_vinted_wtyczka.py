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
