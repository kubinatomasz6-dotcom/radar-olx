"""Ranking najbardziej opłacalnych ofert działu: kanał #🏆-ranking (jedna wiadomość edytowana po każdej aktualizacji)
i kolejka głębokiej analizy AI – czołówka rankingu ma pierwszeństwo.

Dwa poziomy sprawdzania:
  1. powierzchownie (za darmo, każda oferta): reguły, wycena (src/wycena.py), flagi wykluczające (jakosc.HOT_BAD,
     w tym "maly_zysk" – tani sprzęt z małym zyskiem). Co przejdzie = kandydat (te same zasady co kanał 🔥 i liczniki);
  2. głęboko (AI: zdjęcia, kosztorys komputerów) – tylko czołówka rankingu bez werdyktu przy obecnej cenie.

Kolejność rankingu: zysk w zł (komputery: zysk ze sprzedaży części, reszta: wartość rynkowa - koszt z dostawą),
potem rabat w %.
"""
import json
import os
from pathlib import Path

from . import db

NAMES = {"dyski": "💽 Dyski", "karty_graficzne": "🎮 Karty graficzne", "procesory": "🧠 Procesory", "ram": "🧩 RAM",
         "komputery": "🖥️ Komputery", "plyty_glowne": "🔌 Płyty główne"}
STATE = Path(__file__).resolve().parent.parent / "data" / "discord_ranking.json"   # id wiadomości rankingu per dział
TOP_N = 10


def candidates(conn, profile: str | None = None) -> list[dict]:
    """Aktywni kandydaci (powierzchownie sprawdzeni): ocena dobra/świetna, od min. ceny, z Przesyłką OLX albo z mojego
    miasta, bez flag z jakosc.HOT_BAD, bez dalekiego "tylko odbiór". Posortowani wg zysku."""
    from . import jakosc, lokalizacja
    from .powiadomienia import hot_min_price, pref_city
    home, loc = pref_city().lower(), lokalizacja.settings()
    q = """SELECT o.id, o.profile, o.title, o.url, o.price, o.city, o.olx_delivery, o.description,
                  json_extract(o.raw_json, '$.map.lat'), json_extract(o.raw_json, '$.map.lon'),
                  COALESCE(f.flags, '[]'), COALESCE(c.flags, '[]'), f.score, f.vs_market_pct, f.pln_per_tb,
                  f.extra, f.wycena, f.total_cost
           FROM offers o JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
           WHERE o.active = 1 AND f.score IN ('swietna', 'dobra') AND COALESCE(o.price, 0) >= ?
             AND COALESCE(o.zrodlo, 'olx') != 'allegro_lokalnie'"""
    args = [hot_min_price()]
    if profile:
        q += " AND o.profile = ?"
        args.append(profile)
    out = []
    for (oid, prof, title, url, price, city, deliv, desc, lat, lon, ff, cf, score, vs, per_tb,
         extra, info, cost) in conn.execute(q, args):
        fl = set(json.loads(ff)) | set(json.loads(cf))
        local = (city or "").strip().lower() == home
        if fl & jakosc.HOT_BAD or not (deliv or local):
            continue
        km = lokalizacja.distance_km(lat, lon, loc["home"])
        if lokalizacja.far_pickup(lokalizacja.pickup_only(title, desc), km, city, loc, f"{title} {desc or ''}"):
            continue
        ex = json.loads(extra or "{}") or {}
        w = json.loads(info or "{}") or {}
        gain = ex.get("zysk_zl") if prof == "komputery" else w.get("zysk_zl")
        status = "KUPUJ" if "ai_kupuj" in fl else "TAK" if "ai_wstepnie_tak" in fl else None
        out.append({"id": oid, "prof": prof, "title": title, "url": url, "price": price, "city": city, "deliv": deliv,
                    "local": local, "score": score, "vs": vs, "per_tb": per_tb, "event": "ranking", "old": None,
                    "zysk": gain, "ai": status, "cost": cost})
    out.sort(key=lambda o: (-(o["zysk"] or 0), o["vs"] if o["vs"] is not None else 0))
    return out


def hot_counts(conn) -> "collections.Counter":
    """Aktywne możliwie opłacalne w każdym dziale (dawniej w liczniki.py, przeniesione 27.11)."""
    import collections
    return collections.Counter(o["prof"] for o in candidates(conn))


def top(conn, profile: str, n: int = TOP_N) -> list[dict]:
    return candidates(conn, profile)[:n]


def to_triage(conn, profile: str, n: int) -> list[dict]:
    """Do szybkiej selekcji: czołówka rankingu (n) bez decyzji przy obecnej cenie i bez pełnej analizy."""
    from .wycena import ai_verdicts, triage_decisions
    done = set(ai_verdicts(conn)) | set(triage_decisions(conn))
    return [o for o in candidates(conn, profile)[:n] if o["id"] not in done]


def to_check(conn, profile: str, n: int) -> list[dict]:
    """Do pełnej analizy agenta: zatwierdzone w selekcji, bez werdyktu, od najbardziej opłacalnych."""
    return [o for o in candidates(conn, profile) if o["ai"] == "TAK"][:n]


def pipeline(profile: str) -> None:
    """Ranking -> szybka selekcja czołówki (1 zapytanie) -> ranking ze statusami -> pełne analizy po kolei
    (sprawdzanie.check_and_post: KUPUJ na 🔥, odrzucone krótko na 🤖) -> ranking końcowy. Nigdy nie rzuca wyjątku."""
    from . import llm, sprawdzanie, wycena
    c = sprawdzanie._cfg()
    n_tri, n_deep = int(c.get("selekcja_top", 20)), int(c.get("auto_max_na_aktualizacje", 10))
    queue = []
    with sprawdzanie._lock:
        conn = None
        try:
            conn = db.connect()
            post(conn, profile)
            tri = to_triage(conn, profile, n_tri)
            if tri and sprawdzanie.spent_today(conn) < float(c.get("auto_limit_usd_dzien", 1.0)):
                try:
                    llm.triage(conn, tri)
                    wycena.apply_ai(conn)
                    conn.commit()
                    post(conn, profile)
                except RuntimeError as e:
                    print(f"  AI: selekcja {profile} pominięta ({e})")
                    from . import dziennik
                    dziennik.blad(f"AI selekcja {profile}", e)
            queue = to_check(conn, profile, n_deep)
        except Exception as e:     # noqa: BLE001
            print(f"  AI: ranking {profile} przerwany ({e})")
            from . import dziennik
            dziennik.blad(f"ranking + AI {profile}", e)
        finally:
            if conn is not None:
                conn.close()
    if queue:
        sprawdzanie.check_and_post(queue, f"dzial_{profile}_swietne")
        conn = db.connect()
        try:
            post(conn, profile)
        finally:
            conn.close()


def pipeline_async(profile: str):
    import threading
    t = threading.Thread(target=pipeline, args=(profile,), daemon=False)
    t.start()
    return t


def message(conn, profile: str, when: str = "") -> str:
    rows = top(conn, profile)
    total = len(candidates(conn, profile))
    head = (f"🏆 **Ranking – {NAMES.get(profile, profile)}**" + (f" · {when}" if when else "")
            + f"\nTop {len(rows)} z {total} możliwie opłacalnych · 🟢 potwierdzone przez agenta · ✅ zatwierdzone wstępnie"
              " · ⏳ czeka")
    if not rows:
        return head + "\n_Brak ofert, które przeszły sprawdzenie._"
    lines = [head]
    for i, o in enumerate(rows, 1):
        mark = {"KUPUJ": "🟢", "TAK": "✅"}.get(o["ai"], "⏳")
        gain = f"zysk **{o['zysk']:+.0f} zł**" if o["zysk"] is not None else "zysk ?"
        pct = f" ({o['vs']:+.0f}%)" if o["vs"] is not None and o["prof"] != "komputery" else ""
        lines.append(f"{i}. {mark} [{o['title'][:55]}]({o['url']}) – {o['price']:.0f} zł · {gain}{pct}"
                     + (" 📦" if o["deliv"] else "") + (f" 📍{o['city']}" if o["local"] else ""))
    text = "\n".join(lines)
    while len(text) > 1990 and len(lines) > 2:                 # limit Discorda – skróć od końca
        lines.pop()
        text = "\n".join(lines)
    return text


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def post(conn, profile: str, when: str = "") -> bool:
    """Wyślij albo podmień (edycja tej samej wiadomości) ranking działu na #🏆-ranking. Nigdy nie rzuca wyjątku."""
    from .powiadomienia import edit_discord, send_discord_get_id, webhook_for
    kanal = f"dzial_{profile}_ranking"
    if not webhook_for(kanal):
        return False
    try:
        text = message(conn, profile, when)
        st = _state()
        mid = st.get(profile)
        if mid and edit_discord(mid, text, kanal):
            return True
        mid = send_discord_get_id(text, kanal)
        if mid:
            st[profile] = mid
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps(st), encoding="utf-8")
        return bool(mid)
    except Exception as e:     # noqa: BLE001
        print(f"  Discord: ranking {profile} pominięty ({e})")
        return False
