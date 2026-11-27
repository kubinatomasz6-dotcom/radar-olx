"""Gotowy skrypt Tampermonkey v2.4 dla serwera: wpisuje adres odbiornika i klucz do szablonu.

    python deploy/zrob_skrypt.py https://1-2-3-4.sslip.io <RADAR_TOKEN>
-> pobieranie/OLX_BOT_v2.4_WKLEJ_DO_TAMPERMONKEY.js (zawiera klucz – tylko dla zespołu, poza gitem).
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(host: str, token: str) -> Path:
    host = host.rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9.-]+", host):
        raise SystemExit("adres w formie https://nazwa-serwera (bez ścieżki)")
    if not re.fullmatch(r"[0-9a-f]{32,}", token):
        raise SystemExit("klucz wygląda źle (RADAR_TOKEN z .env na serwerze)")
    s = (ROOT / "deploy" / "OLX_BOT_v2.4_szablon.js").read_text(encoding="utf-8")
    s = s.replace("__SERWER__", host + "/odbiornik").replace("__TOKEN__", token)
    out = ROOT / "pobieranie" / "OLX_BOT_v2.4_WKLEJ_DO_TAMPERMONKEY.js"
    out.write_text(s, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(main(*sys.argv[1:3]))
