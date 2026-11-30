"""Discord Radaru OLX = tablica informacyjna (07.11): jedna kategoria "📡 RADAR OLX", żadnych ofert.

Wymaga (w pliku .env):
    DISCORD_BOT_TOKEN=...   token bota z Discord Developer Portal (NIE wklejaj go nigdzie indziej)
    DISCORD_GUILD_ID=...    ID serwera

Uruchom (z folderu projektu):
    python -m src.discord_setup --plan              # co zostanie usunięte i założone (nic nie zmienia)
    python -m src.discord_setup --przebuduj --tak   # USUWA wszystkie kanały bota (zostają: Text/Voice Channels
                                                    # z #general), zakłada kanały informacyjne + webhooki do .env
    python -m src.discord_setup --start             # odśwież wiadomość na 📌-start (docs/discord_start.md)

Stary układ (kategorie działów, ranking, analizy, liczniki): backup/discord_2026-11-07/.
"""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
START = ROOT / "docs" / "discord_start.md"
API = "https://discord.com/api/v10"
KATEGORIA = "📡 RADAR OLX"
WEBHOOK_NAME = "Radar OLX"
ZOSTAW = {"Text Channels", "Voice Channels"}          # domyślne kategorie serwera (#general, głosowy) – nie ruszamy

# (klucz w .env -> DISCORD_WEBHOOK_<KLUCZ>, nazwa kanału, temat)
# 30.11 (decyzja użytkownika): serwer = tylko #💬-ogólny (dawny #general) i #📋-changelog – każda zmiana Radaru
# trafia do changelogu (docs/zmiany_na_stronie.md -> python -m src.discord_info --zmiany). Stary układ: git historia.
KANALY = [
    ("CHANGELOG", "📋-changelog", "Każda zmiana w Radarze OLX – nowe funkcje i poprawki. Tylko do czytania."),
]
OGOLNY = "💬-ogólny"                                  # nowa nazwa domyślnego #general


class Discord:
    def __init__(self, token: str):
        self.token = token

    def __call__(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        for _ in range(8):
            req = urllib.request.Request(API + path, data=data, method=method, headers={
                "Authorization": f"Bot {self.token}", "Content-Type": "application/json",
                "User-Agent": "DiscordBot (https://github.com/olx-radar, 1.0)"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 429:                                    # limit zapytań – czekamy, ile każe Discord
                    time.sleep(float(json.loads(e.read() or b"{}").get("retry_after", 2)) + 0.3)
                    continue
                msg = e.read().decode("utf-8", "replace")[:300]
                hint = {401: "zły token bota (DISCORD_BOT_TOKEN)", 403: "bot nie ma uprawnień na tym serwerze",
                        404: "nie ma takiego serwera/kanału – sprawdź DISCORD_GUILD_ID"}.get(e.code, "")
                raise SystemExit(f"Discord odpowiedział {e.code} na {method} {path}: {msg}\n→ {hint}")
        raise SystemExit("Discord ciągle odpowiada 'za dużo zapytań' – spróbuj za minutę.")


def set_env(values: dict, drop_prefixes: tuple = ()) -> None:
    """Ustaw klucze w .env; usuń klucze zaczynające się od drop_prefixes (poza ustawianymi)."""
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    out, done = [], set()
    for l in lines:
        k = l.split("=", 1)[0].strip()
        if k in values:
            out.append(f"{k}={values[k]}")
            done.add(k)
        elif not (drop_prefixes and k.startswith(drop_prefixes)):
            out.append(l)
    out += [f"{k}={v}" for k, v in values.items() if k not in done]
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")


def webhook_post(url: str, content: str) -> None:
    req = urllib.request.Request(url + "?wait=true", data=json.dumps({"content": content, "username": WEBHOOK_NAME,
                                                                      "flags": 4}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "olx-ssd-bot"})
    with urllib.request.urlopen(req, timeout=20):
        pass


def start_sections() -> list[str]:
    parts = [p.strip() for p in START.read_text(encoding="utf-8").split("\n=====\n") if p.strip()]
    for p in parts:
        if len(p) > 1990:
            raise SystemExit(f"Sekcja {START.name} ma {len(p)} znaków (maks. 1990): {p[:60]}…")
    return parts


def plan(api: Discord, guild: str) -> tuple[list[dict], list[dict]]:
    """-> (do usunięcia: kanały, potem kategorie; zostają)."""
    ch = api("GET", f"/guilds/{guild}/channels")
    keep_cats = {c["id"] for c in ch if c["type"] == 4 and c["name"] in ZOSTAW}
    keep = [c for c in ch if c["id"] in keep_cats or c.get("parent_id") in keep_cats]
    drop = [c for c in ch if c not in keep]
    drop.sort(key=lambda c: c["type"] == 4)                         # najpierw kanały, na końcu kategorie
    return drop, keep


def rebuild(api: Discord, guild: str) -> None:
    drop, keep = plan(api, guild)
    if ENV.exists():                                                # kopia .env (sekrety – tylko lokalnie)
        shutil.copy2(ENV, ROOT / f".env.bak_{date.today():%Y-%m-%d}")
    failed = []
    for c in drop:
        try:
            api("DELETE", f"/channels/{c['id']}")
            print(f"  usunięto: {c['name']}")
        except SystemExit as e:                                     # np. liczniki z blokadą dostępu dla bota
            failed.append(c["name"])
            print(f"  NIE usunięto: {c['name']} ({str(e).splitlines()[0][:80]})")
    # changelog obok ogólnego – w domyślnej kategorii tekstowej (bez osobnej kategorii bota)
    text_cat = next((c["id"] for c in keep if c["type"] == 4 and c["name"] == "Text Channels"), None)
    for c in keep:                                                  # #general -> #💬-ogólny
        if c["type"] == 0 and c["name"].lower() == "general":
            api("PATCH", f"/channels/{c['id']}", {"name": OGOLNY})
            print(f"  zmieniono nazwę: #{c['name']} -> #{OGOLNY}")
    hooks = {}
    for key, name, topic in KANALY:
        body = {"name": name, "type": 0, "topic": topic, **({"parent_id": text_cat} if text_cat else {})}
        c = api("POST", f"/guilds/{guild}/channels", body)
        hooks[key] = api("POST", f"/channels/{c['id']}/webhooks", {"name": WEBHOOK_NAME})["url"]
        print(f"  założono: #{name}")
    set_env({f"DISCORD_WEBHOOK_{k}": v for k, v in hooks.items()},
            drop_prefixes=("DISCORD_WEBHOOK_", "DISCORD_LICZNIK_"))
    print(f"Usunięto {len(drop) - len(failed)} kanałów, zostały: {', '.join(c['name'] for c in keep)}. "
          f"Założono {len(KANALY)} kanałów.")
    if failed:
        print("Bot nie ma dostępu do tych kanałów – usuń je ręcznie w Discordzie: " + ", ".join(failed))


def refresh_start() -> None:
    url = os.getenv("DISCORD_WEBHOOK_START", "").strip()
    if not url:
        raise SystemExit("Brak DISCORD_WEBHOOK_START – najpierw --przebuduj.")
    for part in start_sections():
        webhook_post(url, part)


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Kanały informacyjne Radaru OLX na Discordzie.")
    ap.add_argument("--plan", action="store_true", help="pokaż, co zostanie usunięte (nic nie zmienia)")
    ap.add_argument("--przebuduj", action="store_true", help="usuń kanały bota i załóż kanały informacyjne")
    ap.add_argument("--tak", action="store_true", help="potwierdzenie usunięcia (bez tego --przebuduj tylko pokazuje plan)")
    ap.add_argument("--start", action="store_true", help="wyślij ponownie wiadomość na 📌-start")
    a = ap.parse_args(argv)
    load_dotenv(ENV, override=True)
    if a.start:
        return refresh_start()
    token, guild = os.getenv("DISCORD_BOT_TOKEN", "").strip(), os.getenv("DISCORD_GUILD_ID", "").strip()
    if not token or not guild:
        raise SystemExit("Brakuje DISCORD_BOT_TOKEN albo DISCORD_GUILD_ID w pliku .env.")
    api = Discord(token)
    if a.przebuduj and a.tak:
        rebuild(api, guild)
        print("Gotowe. Uruchom ponownie odbiornik.bat, żeby pisał na nowe kanały.")
        return
    drop, keep = plan(api, guild)
    print(f"Do usunięcia ({len(drop)}): " + ", ".join(c["name"] for c in drop))
    print(f"Zostaje ({len(keep)}): " + ", ".join(c["name"] for c in keep))
    print("Nowe: " + ", ".join(f"#{n}" for _, n, _ in KANALY) + f" + #general -> #{OGOLNY}")
    if a.przebuduj:
        print("Dodaj --tak, żeby wykonać.")


if __name__ == "__main__":
    main()
