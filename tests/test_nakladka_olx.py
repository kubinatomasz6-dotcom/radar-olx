"""Bot OLX v3.9: nakładka Radaru na stronach OLX (deploy/radar_nakladka.js) i cała wtyczka w palecie OLX."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="brak Node.js")
def test_nakladka_na_sztucznym_olx():
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / "test_nakladka.js")], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "ok", (r.stdout + r.stderr)[-2000:]


def test_bot_olx_w_palecie_olx_vinted_bez_zmian(monkeypatch):
    from src import chmura
    for k, v in {"GITHUB_REPO_DANE": "ktos/radar-dane", "GITHUB_REPO_KOD": "ktos/radar-olx", "GITHUB_TOKEN": "tok"}.items():
        monkeypatch.setenv(k, v)
    olx, vt = chmura.skrypt(), chmura.skrypt(plik="VINTED_BOT_chmura_szablon.js")
    assert olx.index("const RADAR_MOTYW = 'olx'") < olx.index("const MOTYWY = {")      # motyw ustawiony przed menu
    assert "radarNakladka({ sync: { start: syncStrona" in olx and "@connect      githubusercontent.com" in olx
    assert "act === 'rnadblock'" in olx and "rnAdblock(v)" in olx and "get('rn_adblock', true)" in olx   # v3.36: przełącznik reklam w Ustaw.
    assert "const RADAR_MOTYW = 'olx';" not in vt and "radarNakladka" not in vt                     # Vinted: na razie bez zmian
    menu = (ROOT / "deploy" / "radar_menu.js").read_text(encoding="utf-8")
    assert menu in olx and menu in vt                                                   # ten sam układ panelu
