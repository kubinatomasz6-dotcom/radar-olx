"""📡 Kanały stanu Radaru na Discordzie – zablokowane kanały głosowe na górze serwera, których NAZWY są tablicą
informacyjną (odświeża je automat w chmurze co godzinę, src/chmura.py):

    🟢 Dane: 12 min temu        świeżość danych (🟡 > 2 h, 🔴 > 12 h – trzeba włączyć bota)
    🧹 Pełny skan: 30.11 03:10   ostatni pełny skan (sprzedaże / zniknięcia aktualne)
    🔥 Okazje: 23 kupuj · 41 neg okazje do kupienia / negocjacji teraz
    💰 Top: +1 171 zł           najlepszy zarobek (ostrożny) wśród okazji
    🆕 Nowe 24 h: 1 498         nowe ogłoszenia z ostatniej doby
    📉 Sprzedane 24 h: 312      sprzedaże z ostatniej doby (tempo rynku)

Dane: stan.json z prywatnego repo (liczy go automat przy każdym imporcie, chmura.stan) – bez pobierania bazy.
Discord pozwala zmienić nazwę kanału ~2 razy na 10 min – zmieniamy tylko, gdy tekst się zmienił.

    python -m src.discord_stan --zaloz      # jednorazowo: kategoria + 7 kanałów (bot musi mieć „Zarządzanie kanałami”)
    python -m src.discord_stan --podglad    # jakie nazwy byłyby teraz (nic nie zmienia)
    python -m src.discord_stan --odswiez    # odśwież nazwy (to samo robi automat)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

KATEGORIA = "📡 STAN RADARU"
KLUCZE = ["dane", "skan", "okazje", "top", "nowe", "sprzedane"]
EMOJI = {"dane": ("🟢", "🟡", "🔴", "⚪"), "skan": ("🧹",), "okazje": ("🔥",), "top": ("💰",), "nowe": ("🆕",),
         "sprzedane": ("📉",)}
CONNECT = 1 << 20                                     # uprawnienie „Połącz” – kanały tylko do czytania nazwy


def _ts(x) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _wiek(minuty: float) -> str:
    if minuty < 60:
        return f"{max(1, round(minuty))} min temu"
    if minuty < 48 * 60:
        return f"{round(minuty / 60)} h temu"
    return f"{round(minuty / 1440)} dni temu"


def _liczba(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def _pl(dt: datetime) -> str:
    try:
        from zoneinfo import ZoneInfo
        dt = dt.astimezone(ZoneInfo("Europe/Warsaw"))
    except Exception:                                  # noqa: BLE001 – brak bazy stref
        pass
    return dt.strftime("%d.%m %H:%M")


def nazwy(stan: dict, zgloszen: int | None, now: datetime | None = None) -> dict:
    """stan.json (+ liczba otwartych zgłoszeń) -> {klucz: nazwa kanału}."""
    now = now or datetime.now(timezone.utc)
    out = {}
    ost = [t for t in (_ts(v) for v in (stan.get("ostatnia") or {}).values()) if t]
    if ost:
        m = (now - max(ost)).total_seconds() / 60
        kropka = "🟢" if m <= 120 else "🟡" if m <= 720 else "🔴"
        out["dane"] = f"{kropka} Dane: {_wiek(m)}"
    else:
        out["dane"] = "⚪ Dane: brak"
    pel = [t for t in (_ts(v) for v in (stan.get("pelne") or {}).values()) if t]
    out["skan"] = f"🧹 Pełny skan: {_pl(max(pel))}" if pel else "🧹 Pełny skan: brak"
    ok = stan.get("okazje") or {}
    out["okazje"] = (f"🔥 Okazje: {_liczba(ok.get('kupuj', 0))} kupuj · {_liczba(ok.get('negocjuj', 0))} neg"
                     if ok else "🔥 Okazje: –")
    top = ok.get("najlepszy")
    out["top"] = f"💰 Top: +{_liczba(top)} zł" if top else "💰 Top: –"
    baza = stan.get("baza") or {}
    nowe = sum(int(v.get("nowe_24h") or 0) for v in baza.values()) if baza else None
    out["nowe"] = f"🆕 Nowe 24 h: {_liczba(nowe)}" if nowe is not None else "🆕 Nowe 24 h: –"
    sp = stan.get("sprzedane_24h")
    out["sprzedane"] = f"📉 Sprzedane 24 h: {_liczba(sp)}" if sp is not None else "📉 Sprzedane 24 h: –"
    return out


def _api():
    from .discord_setup import Discord
    token, guild = os.getenv("DISCORD_BOT_TOKEN", "").strip(), os.getenv("DISCORD_GUILD_ID", "").strip()
    if not token or not guild:
        return None, None
    return Discord(token), guild


def _kanaly(api, guild) -> tuple[dict | None, list[dict]]:
    ch = api("GET", f"/guilds/{guild}/channels")
    kat = next((c for c in ch if c["type"] == 4 and c["name"] == KATEGORIA), None)
    return kat, [c for c in ch if kat and c.get("parent_id") == kat["id"]]


def _klucz(nazwa: str) -> str | None:
    for k, em in EMOJI.items():
        if any(nazwa.startswith(e) for e in em):
            return k
    return None


def zaloz(stan: dict | None = None, zgloszen: int | None = None) -> None:
    api, guild = _api()
    if api is None:
        raise SystemExit("Brakuje DISCORD_BOT_TOKEN albo DISCORD_GUILD_ID.")
    kat, jest = _kanaly(api, guild)
    if kat is None:
        kat = api("POST", f"/guilds/{guild}/channels", {"name": KATEGORIA, "type": 4, "position": 0})
    api("PATCH", f"/guilds/{guild}/channels", [{"id": kat["id"], "position": 0}])
    mam = {_klucz(c["name"]) for c in jest}
    n = nazwy(stan or {}, zgloszen)
    for i, k in enumerate(KLUCZE):
        if k in mam:
            continue
        api("POST", f"/guilds/{guild}/channels", {
            "name": n[k], "type": 2, "parent_id": kat["id"], "position": i,
            "permission_overwrites": [{"id": guild, "type": 0, "deny": str(CONNECT)}]})   # @everyone: bez wchodzenia
        print(f"  założono: {n[k]}")


def odswiez(stan: dict, zgloszen: int | None) -> int:
    """Zmień nazwy kanałów stanu, które się zmieniły. -> ile zmieniono (0 bez bota / bez kanałów)."""
    api, guild = _api()
    if api is None:
        return 0
    try:
        _, jest = _kanaly(api, guild)
    except SystemExit:
        return 0
    n, zm = nazwy(stan, zgloszen), 0
    for c in jest:
        k = _klucz(c["name"])
        if k and n.get(k) and n[k] != c["name"]:
            try:
                api("PATCH", f"/channels/{c['id']}", {"name": n[k]})
                zm += 1
            except SystemExit:                         # brak uprawnień / limit – spróbujemy za godzinę
                pass
    return zm


def z_chmury() -> tuple[dict, int | None]:
    """stan.json z prywatnego repo (drugie pole zostawione dla zgodności – zgłoszeń nie pokazujemy)."""
    from . import github_dane as gh
    return gh.czytaj_plik("stan.json")[0] or {}, None


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from pathlib import Path
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    a = set(argv if argv is not None else sys.argv[1:])
    stan, zg = z_chmury()
    if "--zaloz" in a:
        zaloz(stan, zg)
    if "--podglad" in a:
        for k, v in nazwy(stan, zg).items():
            print(f"{k:11s} {v}")
    if "--odswiez" in a or "--zaloz" in a:
        print(f"zmieniono nazw: {odswiez(stan, zg)}")


if __name__ == "__main__":
    main()
