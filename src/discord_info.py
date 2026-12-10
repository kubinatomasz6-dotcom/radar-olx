"""Discord = tablica informacyjna (decyzja użytkownika 07.11): ŻADNYCH ofert ani linków do ogłoszeń. Kanały:

    📌-start                  jak korzystać (wiadomość z docs/discord_start.md, zakłada discord_setup --przebuduj)
    📢-ogloszenia             ogłoszenia zespołu:  python -m src.discord_info --ogloszenie "tekst"
    🆕-zmiany-na-stronie      nowe funkcje panelu: wpisy z docs/zmiany_na_stronie.md (python -m src.discord_info --zmiany)
    🔄-aktualizacje           co godzinę same liczby: nowe / zniknęły / taniej / ile WYŁAPANO opłacalnych
    📊-tydzien-w-liczbach     raz w tygodniu na dział: wykres (raport.py) + podpis z liczbami (kod, bez AI)
    🛠-status-systemu         tylko awarie (powiadomienia.notify_status)

Wysyłka tylko przez powiadomienia.send_* z kluczem z powiadomienia.INFO – inne klucze nic nie wyślą.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIGEST_STATE = ROOT / "data" / "discord_aktualizacje.json"
ZMIANY = ROOT / "docs" / "zmiany_na_stronie.md"
ZMIANY_STATE = ROOT / "data" / "discord_zmiany.json"
EVERY_MIN = 60
ORDER = ["dyski", "karty_graficzne", "procesory", "ram", "komputery", "plyty_glowne"]


def _pl(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------- 🔄 aktualizacje (co godzinę, same liczby) ----------------
def digest(conn, since: str) -> tuple[str, dict]:
    """Tekst podsumowania od `since` (ISO UTC) + liczby. Pusty tekst, gdy nic się nie zmieniło."""
    from . import ranking
    from .powiadomienia import PROFILE_NAMES
    ev = {(p, e): n for p, e, n in conn.execute(
        """SELECT o.profile, e.event, COUNT(*) FROM offer_events e JOIN offers o ON o.id = e.offer_id
           JOIN classification c ON c.offer_id = o.id
           WHERE e.run_ts > ? AND c.is_target = 1 AND e.event IN ('nowa', 'zniknela', 'obnizka')
           GROUP BY o.profile, e.event""", (since,))}
    rows, tot = [], {"nowe": 0, "zniknely": 0, "taniej": 0, "oplacalne": 0}
    for p in ORDER:
        cand = ranking.candidates(conn, p)
        ids = [c["id"] for c in cand]
        fresh = 0
        if ids:
            q = ",".join("?" * len(ids))
            fresh = conn.execute(f"SELECT COUNT(*) FROM offers WHERE id IN ({q}) AND first_seen > ?",
                                 (*ids, since)).fetchone()[0]
        n = {"nowe": ev.get((p, "nowa"), 0), "zniknely": ev.get((p, "zniknela"), 0),
             "taniej": ev.get((p, "obnizka"), 0), "oplacalne": fresh}
        for k in tot:
            tot[k] += n[k]
        if any(n.values()):
            rows.append(f"{PROFILE_NAMES.get(p, p)}: **+{_pl(n['nowe'])}** nowych · {_pl(n['zniknely'])} zniknęło · "
                        f"{_pl(n['taniej'])} taniej · 🔥 **{n['oplacalne']}** nowych opłacalnych (w rankingu {len(cand)})")
    if not rows:
        return "", tot
    now = datetime.now().astimezone()
    od = datetime.fromisoformat(since).astimezone()
    head = f"🔄 **Aktualizacja danych · {now:%d.%m %H:%M}** (od {od:%H:%M})"
    foot = (f"Razem: +{_pl(tot['nowe'])} nowych ogłoszeń · 🔥 **wyłapano {tot['oplacalne']} nowych opłacalnych** – "
            f"szczegóły w panelu (🔎 Wszystkie oferty → zestaw „Możliwie opłacalne”)")
    return "\n".join([head, *rows, foot])[:1990], tot


def maybe_digest(conn, now: datetime | None = None) -> bool:
    """Po imporcie: jeśli minęła godzina od ostatniego podsumowania – wyślij. Bez kanału nic nie robi."""
    from .powiadomienia import send_discord, webhook_for
    if not webhook_for("aktualizacje"):
        return False
    now = now or datetime.now(timezone.utc)
    st = _load(DIGEST_STATE)
    last = st.get("last")
    if last and now - datetime.fromisoformat(last) < timedelta(minutes=EVERY_MIN):
        return False
    since = last or (now - timedelta(minutes=EVERY_MIN)).isoformat(timespec="seconds")
    text, _ = digest(conn, since)
    if text and not send_discord(text, "aktualizacje"):
        return False                                    # nie wysłano – spróbujemy po następnym imporcie
    _save(DIGEST_STATE, {"last": now.isoformat(timespec="seconds")})
    return bool(text)


# ---------------- 📊 tydzień w liczbach (wykres + podpis z kodu) ----------------
def weekly_caption(conn, profile: str) -> str:
    from .sprawozdanie import facts
    f = facts(conn, profile)
    t = f["ten_tydzien"]
    md = t.get("mediana_dni_do_sprzedazy")
    top = ", ".join(f"{x['model']} ({x['sprzedanych']})" for x in f["najczesciej_sprzedawane"][:3])
    parts = [f"sprzedanych **{_pl(t['sprzedane'])}**", f"nowych {_pl(t['nowe_ogloszenia'])}",
             f"obniżek {_pl(t['obnizki'])}"]
    if t.get("aktywne_ogloszenia_teraz") is not None:
        parts.append(f"aktywnych {_pl(t['aktywne_ogloszenia_teraz'])}")
    if md is not None:
        parts.append(f"mediana czasu sprzedaży {str(md).replace('.', ',')} dnia")
    return (f"📊 **Tydzień w liczbach · {f['dzial']}** ({f['okres']['od'][:5]}–{f['okres']['do'][:5]})\n"
            + " · ".join(parts) + (f"\nNajczęściej sprzedawane: {top}" if top else ""))[:1900]


def maybe_weekly(conn, profile: str) -> bool:
    from . import raport
    from .powiadomienia import send_discord_image, webhook_for
    if not webhook_for("tydzien") or not raport.due(profile):
        return False
    try:
        cap = weekly_caption(conn, profile)
    except Exception as e:              # noqa: BLE001 – sam wykres też jest coś wart
        print(f"  tydzień w liczbach {profile}: bez podpisu ({e})")
        cap = ""
    return raport.maybe_send(conn, profile, lambda png: send_discord_image(cap, png, "tydzien", f"tydzien_{profile}.png"))


# ---------------- 🆕 zmiany na stronie / 📢 ogłoszenia ----------------
def changelog() -> list[tuple[str, str]]:
    """docs/zmiany_na_stronie.md: wpisy '## <data> – <tytuł>' + treść. Od najstarszego."""
    try:
        txt = ZMIANY.read_text(encoding="utf-8")
    except OSError:
        return []
    parts = re.split(r"^## +", txt, flags=re.M)[1:]
    out = [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1].strip() if "\n" in p else "") for p in parts]
    return out[::-1]                                    # w pliku najnowsze na górze


def post_changes() -> int:
    """Wyślij wpisy, których jeszcze nie było na kanale (stan: data/discord_zmiany.json)."""
    from .powiadomienia import send_discord, webhook_for
    kanal = "changelog" if webhook_for("changelog") else "zmiany"   # 30.11: każda zmiana -> #📋-changelog
    if not webhook_for(kanal):
        print("Brak kanału #📋-changelog (DISCORD_WEBHOOK_CHANGELOG) – uruchom: python -m src.discord_setup --przebuduj --tak")
        return 0
    st = _load(ZMIANY_STATE)
    done, n = set(st.get("wyslane", [])), 0
    for title, body in changelog():
        if title in done:
            continue
        if not send_discord(f"🆕 **{title}**\n{body}"[:1990], kanal):
            break
        done.add(title)
        n += 1
        _save(ZMIANY_STATE, {"wyslane": sorted(done)})
    return n


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Discord – kanały informacyjne Radaru OLX.")
    ap.add_argument("--zmiany", action="store_true", help="wyślij nowe wpisy z docs/zmiany_na_stronie.md")
    ap.add_argument("--ogloszenie", help="tekst ogłoszenia na 📢-ogloszenia")
    ap.add_argument("--aktualizacje", action="store_true", help="podgląd podsumowania z ostatniej godziny (bez wysyłki)")
    a = ap.parse_args(argv)
    from . import db
    from .powiadomienia import send_discord
    if a.zmiany:
        print(f"wysłano wpisów: {post_changes()}")
    if a.ogloszenie:
        print("wysłano" if send_discord("📢 " + a.ogloszenie, "ogloszenia") else "nie wysłano (brak kanału?)")
    if a.aktualizacje:
        since = (datetime.now(timezone.utc) - timedelta(minutes=EVERY_MIN)).isoformat(timespec="seconds")
        print(digest(db.connect(), since)[0] or "(nic się nie zmieniło)")


if __name__ == "__main__":
    main()
