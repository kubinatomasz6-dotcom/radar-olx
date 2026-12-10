"""Discord notification after every update: how many offers are new vs. the previous update, what
disappeared, price drops, the best new deals with links, and changes of watched (⭐) offers.

Setup: in .env put  DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
(Discord: channel settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL).
Without the URL nothing is sent.
"""
import json
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

from . import lokalizacja, okazje
from .score import load_config

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROFILE_NAMES = {"dyski": "💽 Dyski", "karty_graficzne": "🎮 Karty graficzne", "procesory": "🧠 Procesory",
                 "ram": "🧩 RAM", "komputery": "🖥️ Komputery", "laptopy": "💻 Laptopy",
                 "plyty_glowne": "🔌 Płyty główne"}
SCORE_EMOJI = {"swietna": "🟢", "dobra": "🟡"}
MAX_DEALS = 6


def pref_city() -> str:
    try:
        return ((load_config().get("preferencje") or {}).get("miasto") or "Warszawa").strip()
    except Exception:          # noqa: BLE001
        return "Warszawa"


def show_deals() -> bool:
    """Lista najlepszych okazji w powiadomieniu (config.yaml -> powiadomienia.okazje, domyślnie wyłączona)."""
    try:
        return bool((load_config().get("powiadomienia") or {}).get("okazje", False))
    except Exception:          # noqa: BLE001
        return False


def hot_min_price() -> float:
    try:
        return float((load_config().get("swietne") or {}).get("min_cena_zl", 100))
    except Exception:          # noqa: BLE001
        return 100.0


def disk_min_price() -> float:
    try:
        return float((load_config().get("preferencje") or {}).get("dyski_od_zl", 70))
    except Exception:          # noqa: BLE001
        return 70.0


def _marks(delivery, city, home: str) -> str:
    m = (" 📦" if delivery else "") + (f" 📍{city}" if (city or "").strip().lower() == home.lower() else "")
    return m


def _new_counts(conn, run_ts: str, profile: str, home: str) -> tuple[int, int, int]:
    """New real items (not accessories etc.) in this run: total, with Przesyłka OLX, from my city."""
    r = conn.execute(
        """SELECT COUNT(*), SUM(o.olx_delivery = 1), SUM(LOWER(TRIM(o.city)) = LOWER(?))
           FROM offer_events e JOIN offers o ON o.id = e.offer_id JOIN classification c ON c.offer_id = o.id
           WHERE e.run_ts = ? AND o.profile = ? AND e.event = 'nowa' AND c.is_target = 1""",
        (home, run_ts, profile)).fetchone()
    return r[0] or 0, r[1] or 0, r[2] or 0


def webhook_url() -> str:
    return os.getenv("DISCORD_WEBHOOK_URL", "").strip()


# Kanały (src/discord_setup.py zakłada je i wpisuje adresy do .env). Bez osobnego adresu: główny webhook,
# ale tylko dla kanałów "spokojnych" – możliwie opłacalne i komputery nie zalewają głównego kanału.
KANALY = {"stan": True, "obserwowane": True, "swietne": False, "komputery": False, "status": True, "aktualnosc": True}


# Discord = tylko informacje (decyzja użytkownika 07.11, src/discord_info.py): żadnych ofert. Wysyłka WYŁĄCZNIE na te
# kanały – każdy inny klucz (stare kanały ofert, rankingu, analiz, działów) nic nie wysyła, nawet gdy w .env został adres.
INFO = {"ogloszenia", "zmiany", "aktualizacje", "tydzien", "status", "changelog"}


def webhook_for(kanal: str) -> str:
    """Adres webhooka kanału informacyjnego (DISCORD_WEBHOOK_<KLUCZ>); spoza INFO -> "" (nic nie idzie)."""
    return os.getenv(f"DISCORD_WEBHOOK_{kanal.upper()}", "").strip() if kanal in INFO else ""


def _prev_active(conn, profile: str, run_ts: str) -> int | None:
    r = conn.execute("SELECT n_active FROM run_stats WHERE profile = ? AND run_ts < ? ORDER BY run_ts DESC LIMIT 1",
                     (profile, run_ts)).fetchone()
    return r[0] if r else None


def _new_deals(conn, run_ts: str, profile: str, home: str = "Warszawa") -> list[tuple]:
    """New offers (or price drops) in this run that the bot scored as great/good: great first, then
    the welcome ones (Przesyłka OLX, my city), then the cheapest vs. the market."""
    rows = conn.execute(
        """SELECT e.event, o.title, o.url, o.price, e.old_price, f.pln_per_tb, f.score, f.vs_market_pct,
                  o.olx_delivery, o.city, o.description,
                  json_extract(o.raw_json, '$.map.lat'), json_extract(o.raw_json, '$.map.lon')
           FROM offer_events e JOIN offers o ON o.id = e.offer_id
           JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
           WHERE e.run_ts = ? AND o.profile = ? AND e.event IN ('nowa', 'obnizka') AND f.score IN ('swietna', 'dobra')
             AND c.flags NOT LIKE '%uszkodzony%' AND c.flags NOT LIKE '%podrobka%'
             AND f.flags NOT LIKE '%podejrzana%' AND f.flags NOT LIKE '%zuzyty%'
             AND f.flags NOT LIKE '%slaba_karta%' AND f.flags NOT LIKE '%stary_tani%'
             AND c.flags NOT LIKE '%karta_koparkowa%' AND c.flags NOT LIKE '%karta_laptopowa%' AND c.flags NOT LIKE '%podejrzana%'
             AND COALESCE(o.price, 0) >= ?
           ORDER BY (o.profile = 'dyski' AND COALESCE(o.price, 0) < ?),
                    (o.olx_delivery = 1 OR LOWER(TRIM(o.city)) = LOWER(?)) DESC,
                    f.score = 'swietna' DESC,
                    (o.olx_delivery = 1) + (LOWER(TRIM(o.city)) = LOWER(?)) DESC,
                    COALESCE(f.vs_market_pct, 0), f.pln_per_tb LIMIT ?""", (run_ts, profile, hot_min_price(), disk_min_price(), home, home, MAX_DEALS * 4)).fetchall()
    # "tylko odbiór osobisty" daleko od domu -> na koniec (stabilnie, reszta kolejności bez zmian)
    loc = lokalizacja.settings()
    out = []
    for r in rows:
        km = lokalizacja.distance_km(r[11], r[12], loc["home"])
        far = lokalizacja.far_pickup(lokalizacja.pickup_only(r[1], r[10]), km, r[9], loc, f"{r[1]} {r[10] or ''}")
        out.append((*r[:10], far, km))
    return [x for x in out if not x[10]][:MAX_DEALS]          # "tylko odbiór" z daleka – w ogóle nie polecamy


def watched_events(conn, run_tss: list[str]) -> list[tuple]:
    """Price changes / removals of offers on the watchlist (panel ⭐) in these runs."""
    if not run_tss:
        return []
    try:
        return conn.execute(
            f"""SELECT e.event, o.title, o.url, e.new_price, e.old_price
                FROM offer_events e JOIN watchlist w ON w.offer_id = e.offer_id JOIN offers o ON o.id = e.offer_id
                WHERE e.run_ts IN ({",".join("?" * len(run_tss))})
                  AND e.event IN ('obnizka', 'podwyzka', 'zniknela', 'wrocila')
                  AND w.status NOT IN ('kupione', 'odpuszczone')
                ORDER BY e.event = 'obnizka' DESC, e.run_ts""", run_tss).fetchall()
    except sqlite3.OperationalError:          # stara baza bez tabeli watchlist
        return []


def _prev_stats(conn, profile: str, run_ts: str):
    return conn.execute("SELECT n_active, n_disks, n_swietna, median_ssd_tb, median_hdd_tb FROM run_stats "
                        "WHERE profile = ? AND run_ts < ? ORDER BY run_ts DESC LIMIT 1", (profile, run_ts)).fetchone()


def _d(now, prev, fmt="{:+d}") -> str:
    """ (+12) – change vs. the previous update, empty when unknown or zero."""
    if now is None or prev is None:
        return ""
    diff = now - prev
    return f" ({fmt.format(round(diff) if isinstance(diff, float) else diff)})" if round(diff) else ""


def watched_message(conn, run_tss: list[str]) -> str | None:
    watched = watched_events(conn, run_tss)
    if not watched:
        return None
    lines = ["⭐ **Obserwowane – zmiany**"]
    for event, title, url, price, old in watched:
        what = (f"taniej: ~~{old:.0f}~~ → **{price:.0f} zł**" if event == "obnizka" else
                f"drożej: {old:.0f} → {price:.0f} zł" if event == "podwyzka" else
                f"❌ zniknęło z {okazje.serwis(url)} (sprzedane albo usunięte)" if event == "zniknela" else f"↩️ wróciło na {okazje.serwis(url)}")
        lines.append(f"  [{title[:70]}]({url}) – {what}")
    return "\n".join(lines)


def _rows_new(conn, run_tss: list[str], profile_sql: str = "") -> list:
    q = f"""SELECT e.event, o.id, o.title, o.url, o.price, e.old_price, o.profile, o.city, o.olx_delivery,
                   o.description, json_extract(o.raw_json, '$.map.lat'), json_extract(o.raw_json, '$.map.lon'),
                   f.score, COALESCE(f.flags, '[]'), COALESCE(c.flags, '[]'), f.pln_per_tb, f.vs_market_pct,
                   f.capacity_gb, f.model, f.extra
            FROM offer_events e JOIN offers o ON o.id = e.offer_id
            JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
            WHERE e.run_ts IN ({",".join("?" * len(run_tss))}) AND e.event IN ('nowa', 'obnizka') AND o.active = 1
            {profile_sql}"""
    return conn.execute(q, run_tss).fetchall()


def hot_offers(conn, run_tss: list[str]) -> list[dict]:
    """Nowe (lub tańsze) możliwie opłacalne oferty, w kolejności kanału 🔥 (karty 6 GB+ i świetne pierwsze)."""
    from . import jakosc
    if not run_tss:
        return []
    home, loc, min_zl = pref_city(), lokalizacja.settings(), hot_min_price()
    out = []
    for (event, oid, title, url, price, old, prof, city, deliv, desc, lat, lon, score, ff, cf,
         per_tb, vs, cap, model, extra) in _rows_new(conn, run_tss):
        fl = set(json.loads(ff)) | set(json.loads(cf))
        local = (city or "").strip().lower() == home.lower()
        if score not in ("swietna", "dobra") or not (deliv or local) or (price or 0) < min_zl or fl & jakosc.HOT_BAD:
            continue
        km = lokalizacja.distance_km(lat, lon, loc["home"])
        if lokalizacja.far_pickup(lokalizacja.pickup_only(title, desc), km, city, loc, f"{title} {desc or ''}"):
            continue
        out.append({"id": oid, "event": event, "title": title, "url": url, "price": price, "old": old,
                    "per_tb": per_tb, "vs": vs, "deliv": deliv, "city": city, "local": local, "prof": prof,
                    "_key": (prof == "karty_graficzne" and not jakosc.vram6(model, cap), score != "swietna",
                             vs if vs is not None else 0)})
    return sorted(out, key=lambda o: o["_key"])


def hot_message(conn, run_tss: list[str]) -> str | None:
    """Kanał #mozliwie-oplacalne: nowe (lub tańsze) oferty spełniające warunki zakładki Możliwie opłacalne."""
    out = hot_offers(conn, run_tss)
    if not out:
        return None
    names = {"dyski": "💽", "karty_graficzne": "🎮", "procesory": "🧠", "ram": "🧩", "komputery": "🖥️", "plyty_glowne": "🔌"}
    lines = [f"🔥 **Możliwie opłacalne – {len(out)} nowych**"]
    for o in out[:15]:
        what = (f"~~{o['old']:.0f}~~ → **{o['price']:.0f} zł**" if o["event"] == "obnizka" and o["old"]
                else f"**{o['price']:.0f} zł**")
        extra_ = (f" · {o['per_tb']:.0f} zł/TB" if o["per_tb"] else
                  f" · {o['vs']:+.0f}% vs rynek" if o["vs"] is not None else "")
        lines.append(f"{names.get(o['prof'], '')} [{o['title'][:70]}]({o['url']}) – {what}{extra_}"
                     + (" 📦" if o["deliv"] else "") + (f" 📍{o['city']}" if o["local"] else ""))
    if len(out) > 15:
        lines.append(f"…i {len(out) - 15} więcej – zakładka 🔥 Możliwie opłacalne w panelu")
    return "\n".join(lines)


def pc_message(conn, run_tss: list[str]) -> str | None:
    """Kanał #oplacalne-komputery: nowe komputery z oceną "opłacalny", bez handlarzy i złomu."""
    if not run_tss:
        return None
    out = []
    for (event, oid, title, url, price, old, prof, city, deliv, desc, lat, lon, score, ff, cf,
         per_tb, vs, cap, model, extra) in _rows_new(conn, run_tss, "AND o.profile = 'komputery'"):
        fl = set(json.loads(ff)) | set(json.loads(cf))
        ex = json.loads(extra or "{}")
        if ex.get("ocena_rent") != "oplacalny" or fl & {"handlarz", "stary_tani", "uszkodzony", "uszkodzony_opis",
                                                        "podejrzana", "kilka_sztuk"}:
            continue
        out.append((-(ex.get("rentownosc_pct") or 0), title, url, price, ex, deliv, city))
    if not out:
        return None
    out.sort(key=lambda x: x[0])
    lines = [f"🖥️ **Opłacalne komputery – {len(out)} nowych**"]
    for _, title, url, price, ex, deliv, city in out[:12]:
        parts = " + ".join(f"{k} {v}" for k, v in (ex.get("czesci") or {}).items())
        lines.append(f"[{title[:70]}]({url}) – **{price:.0f} zł** → części {ex.get('wartosc_czesci')} zł, "
                     f"**zysk +{ex.get('zysk_zl')} zł ({ex.get('rentownosc_pct'):+.0f}%)**" + (" 📦" if deliv else "")
                     + f" · {city or ''}" + (f"\n    ({parts})" if parts else ""))
    if len(out) > 12:
        lines.append(f"…i {len(out) - 12} więcej – zakładka 🖥️ Komputery w panelu")
    return "\n".join(lines)


def _deal_lines(deals: list[tuple], home: str) -> list[str]:
    out = []
    for event, title, url, price, old, per_tb, score, vs, delivery, city, far, km in deals:
        what = f"~~{old:.0f}~~ → {price:.0f} zł" if event == "obnizka" and old else f"{price:.0f} zł"
        tb = f" · {per_tb:.0f} zł/TB" if per_tb else f" · {vs:+.0f}% vs rynek" if vs is not None else ""
        out.append(f"  {SCORE_EMOJI.get(score, '')} [{title[:70]}]({url}) – {what}{tb}{_marks(delivery, city, home)}"
                   + (f" 🚗 tylko odbiór, {km:.0f} km" if far and km else " 🚗 tylko odbiór" if far else ""))
    return out


def build_message(conn: sqlite3.Connection, runs: list[dict], with_watched: bool = True, numbers: bool = True) -> str:
    """Stan ogłoszeń po aktualizacji: ile aktywnych, co przybyło, zniknęło, wróciło, potaniało, podrożało.
    numbers=False: liczby są na obrazku (karta.py) – w tekście zostają tylko nagłówek i linki."""
    full = any(r["complete"] for r in runs)
    try:
        import pandas as pd
        when = pd.Timestamp(runs[-1]["run_ts"]).tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M")
    except Exception:          # noqa: BLE001
        when = runs[-1]["run_ts"][11:16] + " UTC"
    lines = [f"🔄 **Stan ogłoszeń OLX** · {'pełna aktualizacja' if full else 'szybka aktualizacja'} · {when}"]
    home = pref_city()
    tot_now = tot_prev = 0
    for r in runs:
        ev, st = r["events"], r.get("stats") or {}
        pv = _prev_stats(conn, r["profile"], r["run_ts"])
        n_act = st.get("n_active")
        if n_act is not None:
            tot_now += n_act
            tot_prev += pv[0] if pv else n_act
        deals = _new_deals(conn, r["run_ts"], r["profile"], home) if show_deals() else []
        if not numbers:
            if deals:
                lines.append(PROFILE_NAMES.get(r["profile"], r["profile"]))
            lines += _deal_lines(deals, home)
            continue
        lines.append(f"{PROFILE_NAMES.get(r['profile'], r['profile'])} · aktywnych **{n_act if n_act is not None else '?'}**"
                     + _d(n_act, pv[0] if pv else None))
        n_real, n_del, n_home = _new_counts(conn, r["run_ts"], r["profile"], home)
        new = f"🆕 **+{ev.get('nowa', 0)} nowych** względem poprzedniej aktualizacji"
        if n_real:
            new += f" (właściwych {n_real}: 📦 {n_del} z Przesyłką OLX, 📍 {n_home} – {home})"
        lines.append("  " + new)
        moves = [f"❌ {ev.get('zniknela', 0)} zniknęło" if r["complete"] else "❌ zniknięcia sprawdza pełny skan (co 12 h)"]
        moves += [f"↩️ {ev.get('wrocila', 0)} wróciło", f"📉 {ev.get('obnizka', 0)} taniej", f"📈 {ev.get('podwyzka', 0)} drożej"]
        lines.append("  " + " · ".join(moves))
        info = []
        if st.get("n_disks") is not None:
            info.append(f"✅ właściwych ofert {st['n_disks']}" + _d(st["n_disks"], pv[1] if pv else None))
        if st.get("n_swietna") is not None:
            info.append(f"🟢 świetnych {st['n_swietna']}" + _d(st["n_swietna"], pv[2] if pv else None))
        if st.get("median_ssd_tb"):
            info.append(f"mediana SSD {st['median_ssd_tb']:.0f} zł/TB" + _d(st["median_ssd_tb"], pv[3] if pv else None, "{:+d} zł"))
        if st.get("median_hdd_tb"):
            info.append(f"HDD {st['median_hdd_tb']:.0f} zł/TB" + _d(st["median_hdd_tb"], pv[4] if pv else None, "{:+d} zł"))
        if info:
            lines.append("  " + " · ".join(info))
        lines += _deal_lines(deals, home)
    if len(runs) > 1 and numbers:
        lines.append(f"📊 Razem aktywnych: **{tot_now}**" + _d(tot_now, tot_prev))
    watched = watched_events(conn, [r["run_ts"] for r in runs]) if with_watched else []
    if watched:
        lines.append("⭐ **Obserwowane:**")
        for event, title, url, price, old in watched:
            what = (f"taniej: ~~{old:.0f}~~ → **{price:.0f} zł**" if event == "obnizka" else
                    f"drożej: {old:.0f} → {price:.0f} zł" if event == "podwyzka" else
                    f"❌ zniknęło z {okazje.serwis(url)} (sprzedane albo usunięte)" if event == "zniknela" else f"↩️ wróciło na {okazje.serwis(url)}")
            lines.append(f"  [{title[:70]}]({url}) – {what}")
    text = "\n".join(lines)
    return text if len(text) <= 1990 else text[:1980] + "\n…"


LOG_KEEP = 300                                   # dziennik wysłanych (panel ⚙️ Administracja → 📣 Discord)


def log_path() -> Path:
    from . import db
    return Path(db.DB_PATH).parent / "discord_wyslane.jsonl"     # obok bazy – testy mają własną


def _log_sent(kanal: str, content: str, ok: bool, obrazek: bool = False) -> None:
    from datetime import datetime, timezone
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kanal": kanal,
                                "ok": ok, "obrazek": obrazek, "tekst": content[:400]}, ensure_ascii=False) + "\n")
        if p.stat().st_size > 400_000:
            lines = p.read_text(encoding="utf-8").splitlines()[-LOG_KEEP:]
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def sent_log(n: int = 50) -> list[dict]:
    """Ostatnie wysyłki (najnowsze pierwsze)."""
    try:
        lines = log_path().read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for l in reversed(lines):
        try:
            out.append(json.loads(l))
        except ValueError:
            pass
    return out


def send_discord(content: str, kanal: str = "stan") -> bool:
    """Wyślij tekst na webhook kanału (patrz KANALY). Nigdy nie rzuca wyjątku."""
    url = webhook_for(kanal)
    if not url or not content:
        return False
    body = json.dumps({"content": content[:1990], "flags": 4, "username": "Radar OLX"}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "olx-ssd-bot"})
    try:
        with urllib.request.urlopen(req, timeout=15):
            _log_sent(kanal, content, True)
            return True
    except (urllib.error.URLError, OSError) as e:
        print(f"  Discord: nie wysłano powiadomienia ({e})")
        _log_sent(kanal, content, False)
        return False


def send_discord_get_id(content: str, kanal: str) -> str | None:
    """Wyślij i zwróć id wiadomości (do późniejszej edycji, np. ranking)."""
    url = webhook_for(kanal)
    if not url or not content:
        return None
    body = json.dumps({"content": content[:1990], "flags": 4, "username": "Radar OLX"}).encode()
    req = urllib.request.Request(url + "?wait=true", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "olx-ssd-bot"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return str(json.loads(r.read() or b"{}").get("id") or "") or None
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"  Discord: nie wysłano ({e})")
        return None


def edit_discord(message_id: str, content: str, kanal: str) -> bool:
    """Podmień treść wiadomości webhooka (False, gdy jej już nie ma – wtedy wyślij nową)."""
    url = webhook_for(kanal)
    if not url or not message_id:
        return False
    body = json.dumps({"content": content[:1990], "flags": 4}).encode()
    req = urllib.request.Request(f"{url}/messages/{message_id}", data=body, method="PATCH",
                                 headers={"Content-Type": "application/json", "User-Agent": "olx-ssd-bot"})
    try:
        with urllib.request.urlopen(req, timeout=15):
            return True
    except (urllib.error.URLError, OSError):
        return False


def send_discord_embed(embeds: list[dict], kanal: str, content: str = "") -> bool:
    """Karty (embedy) na webhook kanału – bez flagi wyciszającej podglądy. Nigdy nie rzuca wyjątku."""
    url = webhook_for(kanal)
    if not url or not embeds:
        return False
    body = json.dumps({"content": content[:1990], "embeds": embeds[:10], "username": "Radar OLX"}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "olx-ssd-bot"})
    try:
        with urllib.request.urlopen(req, timeout=15):
            return True
    except (urllib.error.URLError, OSError) as e:
        print(f"  Discord: nie wysłano karty ({e})")
        return False


def send_discord_image(content: str, png: bytes, kanal: str = "stan", filename: str = "stan.png") -> bool:
    """Tekst + obrazek (multipart) na webhook kanału. Nigdy nie rzuca wyjątku."""
    url = webhook_for(kanal)
    if not url or not png:
        return False
    boundary = "olxbot" + os.urandom(8).hex()
    payload = json.dumps({"content": content[:1990], "flags": 4, "username": "Radar OLX",
                          "attachments": [{"id": 0, "filename": filename}]})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{filename}\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() + png + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "olx-ssd-bot"})
    try:
        with urllib.request.urlopen(req, timeout=30):
            _log_sent(kanal, content, True, obrazek=True)
            return True
    except (urllib.error.URLError, OSError) as e:
        print(f"  Discord: nie wysłano obrazka ({e})")
        _log_sent(kanal, content, False, obrazek=True)
        return False


def notify_runs(conn: sqlite3.Connection, runs: list[dict]) -> bool:
    """Po imporcie. Discord dostaje tylko informacje (src/discord_info.py): co godzinę podsumowanie liczbami, raz w
    tygodniu wykres działu. Agent AI (ranking -> selekcja -> analizy) liczy się dalej w tle – wyniki tylko w panelu.
    Nigdy nie rzuca wyjątku."""
    if not runs:
        return False
    from . import discord_info, ranking, sprawdzanie
    for prof in dict.fromkeys(r["profile"] for r in runs):
        try:
            if sprawdzanie.enabled():
                ranking.pipeline_async(prof)
        except Exception as e:                   # noqa: BLE001
            print(f"  agent AI {prof}: pominięty ({e})")
        if any(r["complete"] for r in runs if r["profile"] == prof):
            try:
                discord_info.maybe_weekly(conn, prof)
            except Exception as e:               # noqa: BLE001
                print(f"  Discord: tydzień w liczbach {prof} pominięty ({e})")
    try:
        return discord_info.maybe_digest(conn)
    except Exception as e:                       # noqa: BLE001 – powiadomienie nie może zepsuć aktualizacji
        print(f"  Discord: podsumowanie aktualizacji pominięte ({e})")
        return False


def notify_status(text: str, level: str = "⚠️") -> bool:
    """Kanał 🛠-status-systemu: tylko awarie (odbiornik, odmowa OLX, nieudany import)."""
    return send_discord(f"{level} {text}", "status")
