"""Automatyczne sprawdzanie możliwie opłacalnych przez AI (DeepSeek lub Claude – config.yaml ai.provider): każda nowa (lub tańsza) oferta z kanału 🔥
jest analizowana osobno (zdjęcia + opis, src/llm.py), a na kanał #🔥-mozliwie-oplacalne działu idzie osobna
wiadomość z werdyktem: 🟢 KUPUJ / 🟡 NEGOCJUJ / 🔴 ODPUŚĆ, uzasadnieniem, ryzykami i proponowaną ceną.

Włączanie (config.yaml):
    ai:
      enabled: true
      provider: deepseek         # + DEEPSEEK_API_KEY w .env (albo claude + ANTHROPIC_API_KEY)
      auto_sprawdzanie: true
      auto_max_na_aktualizacje: 10   # ile ofert na jedną aktualizację działu (reszta: zwykła lista)
      auto_limit_usd_dzien: 1.0      # po przekroczeniu dziennego kosztu – zwykła lista bez analizy

Analizy idą w osobnym wątku (jedna po drugiej), żeby aktualizacja nie czekała na AI.
Ta sama oferta nie jest analizowana drugi raz przez 7 dni – używamy zapisanej analizy.
"""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import db

VERDICT = {"KUPUJ": "🟢 **KUPUJ**", "NEGOCJUJ": "🟡 **NEGOCJUJ**", "ODPUŚĆ": "🔴 **ODPUŚĆ**"}
COLORS = {"KUPUJ": 0x0CA30C, "NEGOCJUJ": 0xFAB219, "ODPUŚĆ": 0xD03B3B}
NAMES = {"dyski": "Dyski", "karty_graficzne": "Karty graficzne", "procesory": "Procesory", "ram": "RAM",
         "komputery": "Komputery", "plyty_glowne": "Płyty główne"}
FACTS = [("marka", "marka"), ("model", "model"), ("pojemnosc_gb", "GB"), ("numer_czesci", "P/N"),
         ("interfejs", "interfejs"), ("kondycja_proc", "kondycja %"), ("godziny_pracy", "godziny"),
         ("zapisane_tb", "zapisane TB"), ("temperatura_c", "°C")]
REUSE_DAYS = 7
_lock = threading.Lock()                 # jedna kolejka analiz naraz (koszt i limity API)


def _cfg() -> dict:
    try:
        from .score import load_config
        return load_config().get("ai") or {}
    except Exception:          # noqa: BLE001
        return {}


def enabled() -> bool:
    """Włączone w config.yaml i jest klucz API."""
    c = _cfg()
    if not (c.get("enabled") and c.get("auto_sprawdzanie")):
        return False
    from . import llm
    return llm.available()[0]


def spent_today(conn) -> float:
    """Koszt analiz od północy (UTC) w USD – z zapisanych analiz."""
    since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    total = 0.0
    for (text,) in conn.execute("SELECT text FROM llm_analyses WHERE created_at >= ?", (since,)):
        try:
            total += float(((json.loads(text) or {}).get("_meta") or {}).get("koszt_usd") or 0)
        except (ValueError, TypeError):
            pass
    for table in ("ai_triage", "ai_kosztorys", "sprawozdania", "agent_czat"):   # selekcja, kosztorysy, …, czat
        try:
            total += conn.execute(f"SELECT COALESCE(SUM(koszt_usd), 0) FROM {table} WHERE created_at >= ?",
                                  (since,)).fetchone()[0]
        except sqlite3.OperationalError:
            pass
    return total


def _recent(conn, offer_id: int) -> dict | None:
    """Analiza sprzed < 7 dni – tylko jeśli dotyczyła obecnej ceny (po obniżce agent ocenia od nowa)."""
    since = (datetime.now(timezone.utc) - timedelta(days=REUSE_DAYS)).isoformat(timespec="seconds")
    r = conn.execute("SELECT l.text, o.price FROM llm_analyses l JOIN offers o ON o.id = l.offer_id "
                     "WHERE l.offer_id = ? AND l.created_at >= ? ORDER BY l.created_at DESC LIMIT 1",
                     (offer_id, since)).fetchone()
    if not r:
        return None
    a = json.loads(r[0])
    cena = (a.get("_meta") or {}).get("cena")
    return None if cena is not None and r[1] is not None and abs(cena - r[1]) > 0.5 else a


def short_line(o: dict, a: dict) -> str:
    """Odrzucona przez agenta – jedna linijka: werdykt, link, cena, powód (i cena, przy której byłoby opłacalne)."""
    v = a.get("werdykt")
    why = " ".join((a.get("uzasadnienie") or "").split()[:14])
    extra = f" → opłacalne dopiero za ≤ {a['proponowana_cena_zl']} zł" if v == "NEGOCJUJ" and a.get("proponowana_cena_zl") else ""
    return f"{'🟡' if v == 'NEGOCJUJ' else '🔴'} [{o['title'][:60]}]({o['url']}) – {o['price']:.0f} zł{extra} · {why}"


def format_offer(o: dict, a: dict | None, err: str | None = None) -> str:
    """Jedna wiadomość na ofertę. o: event, title, url, price, old, per_tb, vs, deliv, city, local, prof."""
    price = (f"~~{o['old']:.0f}~~ → **{o['price']:.0f} zł**" if o["event"] == "obnizka" and o.get("old")
             else f"**{o['price']:.0f} zł**")
    extra = (f" · {o['per_tb']:.0f} zł/TB" if o.get("per_tb") else
             f" · {o['vs']:+.0f}% vs rynek" if o.get("vs") is not None else "")
    marks = (" 📦" if o.get("deliv") else "") + (f" 📍{o['city']}" if o.get("local") else "")
    head = f"[{o['title'][:80]}]({o['url']}) – {price}{extra}{marks}"
    if a is None:
        return f"{head}\n🤖 bez analizy AI" + (f" ({err})" if err else "")
    k = a.get("_kosztorys")
    if k:                                                       # komputer: rachunek w jednej linii
        lines = [f"{VERDICT.get(a.get('werdykt'), '⚪ ?')} · {head}",
                 f"🧾 części {k['suma']} zł → zysk **{k['zysk']:+d} zł ({k['zysk_pct']:+.0f}%)**"]
        if a.get("wady"):
            lines.append("⚠️ " + " · ".join(a["wady"]))
        return "\n".join(lines)[:1990]
    lines = [f"{VERDICT.get(a.get('werdykt'), '⚪ ?')} · {head}", f"🤖 {a.get('uzasadnienie', '').strip()}"]
    if a.get("werdykt") == "NEGOCJUJ" and a.get("proponowana_cena_zl"):
        lines.append(f"💬 proponuj **{a['proponowana_cena_zl']} zł**")
    ryz = [r.strip() for r in (a.get("ryzyka") or []) if r and r.strip()][:2]
    if ryz:
        lines.append("⚠️ " + " · ".join(ryz))
    z = a.get("ze_zdjec") or {}
    if z.get("zdjecia_wlasne") == "nie":
        lines.append("📷 zdjęcia katalogowe, nie tego egzemplarza")
    return "\n".join(lines)[:1990]


def offer_info(conn, offer_id: int) -> dict:
    """Dane oferty do karty analizy (też dla analiz z panelu, gdzie nie ma gotowego słownika)."""
    r = conn.execute("""SELECT o.title, o.url, o.price, o.city, o.olx_delivery, o.profile, o.raw_json,
                               f.pln_per_tb, f.vs_market_pct, f.market_median
                        FROM offers o LEFT JOIN features f ON f.offer_id = o.id WHERE o.id = ?""", (offer_id,)).fetchone()
    raw = json.loads(r[6] or "{}")
    try:
        from .llm import photo_urls
        photo = (photo_urls(raw, 1) or [None])[0]
    except Exception:          # noqa: BLE001
        photo = None
    return {"id": offer_id, "title": r[0], "url": r[1], "price": r[2], "city": r[3], "deliv": r[4], "prof": r[5],
            "per_tb": r[7], "vs": r[8], "median": r[9], "photo": photo}


def _cut(text: str, n: int = 1000) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def kosztorys_table(a: dict) -> str | None:
    """Tabelka kosztorysu komputera (blok kodu – równe kolumny na Discordzie)."""
    k, rows = a.get("_kosztorys"), a.get("kosztorys") or []
    if not k or not rows:
        return None
    lines = [f"{'Część':<9}{'Model':<22}{'Wartość':>9}"]
    for r in rows:
        lines.append(f"{r['czesc'][:8]:<9}{r['model'][:21]:<22}{r['wartosc_zl']:>6} zł")
    lines += ["─" * 40,
              f"{'Suma części':<31}{k['suma']:>6} zł",
              f"{'- koszty sprzedaży ' + str(k['oplata_pct']) + '%':<31}{-round(k['suma'] * k['oplata_pct'] / 100):>6} zł",
              f"{'- koszt zakupu z dostawą':<31}{-k['koszt']:>6} zł",
              f"{'= ZYSK':<31}{k['zysk']:>+6} zł  ({k['zysk_pct']:+.0f}%)"]
    return "```\n" + "\n".join(lines) + "\n```"


def pc_embed(o: dict, a: dict, footer: str) -> dict:
    """Komputer: maksymalnie zwięźle – kosztorys, wady, werdykt."""
    verdict = a.get("werdykt", "?")
    fields = [{"name": "💰 Cena", "value": f"**{o['price']:.0f} zł**" + (" · 📦" if o.get("deliv") else ""), "inline": True},
              {"name": "📍", "value": o.get("city") or "?", "inline": True},
              {"name": "🧾 Kosztorys", "value": kosztorys_table(a) or "brak"}]
    if a.get("wady"):
        fields.append({"name": "⚠️ Wady", "value": _cut(" · ".join(a["wady"]), 300)})
    v = _cut(a.get("uzasadnienie"), 300) or "–"
    if verdict == "NEGOCJUJ" and a.get("proponowana_cena_zl"):
        v += f"\n💬 opłacalne za ≤ **{a['proponowana_cena_zl']} zł**"
    fields.append({"name": VERDICT.get(verdict, "⚪ ?").replace("**", ""), "value": v})
    e = {"title": _cut(o.get("title") or "Komputer", 250), "url": o.get("url"), "color": COLORS.get(verdict, 0x898781),
         "fields": fields, "footer": {"text": footer}}
    if o.get("photo"):
        e["thumbnail"] = {"url": o["photo"]}
    return e


def analysis_embed(o: dict, a: dict, model: str = "", cost: float | None = None) -> dict:
    """Pełna karta analizy agenta (embed Discord): ogólne przedstawienie ogłoszenia + wszystko z analizy."""
    if o.get("prof") == "komputery" and a.get("_kosztorys"):
        return pc_embed(o, a, " · ".join(x for x in ("Komputery", model, f"koszt {cost:.4f} $" if cost is not None else "")
                                         if x))
    z = a.get("ze_zdjec") or {}
    price = f"**{o['price']:.0f} zł**" if o.get("price") else "–"
    if o.get("per_tb"):
        price += f"\n{o['per_tb']:.0f} zł/TB"
    if o.get("vs") is not None:
        price += f"\n{o['vs']:+.0f}% vs mediana" + (f" ({o['median']:.0f} zł)" if o.get("median") else "")
    facts = [f"{label} **{z[k]}**" if label not in ("marka", "model") else f"**{z[k]}**"
             for k, label in FACTS if z.get(k) not in (None, "", [])]
    bullets = lambda xs: _cut("\n".join(f"• {x}" for x in xs if x)) or "–"
    fields = [
        {"name": "💰 Cena", "value": price, "inline": True},
        {"name": "📍 Odbiór", "value": (o.get("city") or "?") + ("\n📦 Przesyłka OLX" if o.get("deliv") else ""),
         "inline": True},
        {"name": "📷 Zdjęcia", "value": {"tak": "własne", "nie": "katalogowe ⚠️"}.get(z.get("zdjecia_wlasne"), "nie wiadomo"),
         "inline": True},
        {"name": "🔎 Ze zdjęć", "value": _cut(" · ".join(facts)) or "brak danych"},
    ]
    if z.get("stan_fizyczny"):
        fields.append({"name": "🧾 Stan fizyczny", "value": _cut(z["stan_fizyczny"])})
    if z.get("oznaki_podrobki"):
        fields.append({"name": "🚩 Oznaki podróbki", "value": bullets(z["oznaki_podrobki"])})
    fields += [
        {"name": "✅ Zgodność z ogłoszeniem", "value": _cut(a.get("zgodnosc_z_ogloszeniem")) or "–"},
        {"name": "📊 Ocena ceny", "value": _cut(a.get("ocena_ceny")) or "–"},
        {"name": "⚠️ Ryzyka", "value": bullets(a.get("ryzyka") or [])},
        {"name": "❓ Pytania do sprzedawcy", "value": bullets(a.get("pytania_do_sprzedawcy") or [])},
    ]
    verdict = a.get("werdykt", "?")
    v = _cut(a.get("uzasadnienie")) or "–"
    if verdict == "NEGOCJUJ" and a.get("proponowana_cena_zl"):
        v += f"\n💬 proponuj **{a['proponowana_cena_zl']} zł**"
    fields.append({"name": f"{VERDICT.get(verdict, '⚪ ?').replace('**', '')}", "value": v})
    footer = " · ".join(x for x in (NAMES.get(o.get("prof"), o.get("prof") or ""), model,
                                   f"koszt {cost:.4f} $" if cost is not None else "") if x)
    e = {"title": _cut(o.get("title") or "Ogłoszenie", 250), "url": o.get("url"), "color": COLORS.get(verdict, 0x898781),
         "fields": fields, "footer": {"text": footer}}
    if o.get("photo"):
        e["thumbnail"] = {"url": o["photo"]}
    return e


def summary_message(conn, prof: str, results: list[tuple]) -> str:
    """Podsumowanie porcji analiz działu: werdykty, najlepsze oferty, koszt, a do tego bilans od północy."""
    cnt = {k: sum(1 for _, a, _ in results if a.get("werdykt") == k) for k in VERDICT}
    cost = sum(c or 0 for _, _, c in results)
    lines = [f"📋 **Podsumowanie analiz – {NAMES.get(prof, prof)}** · {len(results)} ofert · "
             f"🟢 {cnt['KUPUJ']} · 🟡 {cnt['NEGOCJUJ']} · 🔴 {cnt['ODPUŚĆ']} · koszt {cost:.4f} $"]
    order = {"KUPUJ": 0, "NEGOCJUJ": 1, "ODPUŚĆ": 2}
    best = sorted((r for r in results if r[1].get("werdykt") != "ODPUŚĆ"),
                  key=lambda r: (order.get(r[1].get("werdykt"), 3), r[0].get("vs") if r[0].get("vs") is not None else 0))
    for o, a, _ in best[:5]:
        extra = f" → proponuj {a['proponowana_cena_zl']} zł" if a.get("proponowana_cena_zl") else ""
        lines.append(f"{VERDICT[a['werdykt']].split()[0]} [{o['title'][:70]}]({o['url']}) – {o['price']:.0f} zł{extra}")
    since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    day = conn.execute("""SELECT COUNT(*), SUM(json_extract(l.text, '$.werdykt') = 'KUPUJ'),
                                 SUM(COALESCE(json_extract(l.text, '$._meta.koszt_usd'), 0))
                          FROM llm_analyses l JOIN offers o ON o.id = l.offer_id
                          WHERE o.profile = ? AND l.created_at >= ?""", (prof, since)).fetchone()
    lines.append(f"Od północy w dziale: {day[0] or 0} analiz, 🟢 KUPUJ {day[1] or 0}, koszt {day[2] or 0:.4f} $")
    return "\n".join(lines)[:1990]


def post_analysis(conn, offer_id: int, res: dict) -> bool:
    """Analiza uruchomiona w panelu -> karta na #🤖-analizy-agenta działu. Nigdy nie rzuca wyjątku."""
    try:
        from .powiadomienia import send_discord_embed
        o = offer_info(conn, offer_id)
        a = res["data"]
        if a.get("werdykt") != "KUPUJ":                       # nieopłacalne – bardzo krótko
            from .powiadomienia import send_discord
            return send_discord("🖐️ analiza z panelu: " + short_line(o, a), f"dzial_{o['prof']}_analizy")
        return send_discord_embed([analysis_embed(o, a, res.get("model", ""), res.get("cost_usd"))],
                                  f"dzial_{o['prof']}_analizy", "🖐️ analiza z panelu")
    except Exception as e:     # noqa: BLE001
        print(f"  Discord: karta analizy pominięta ({e})")
        return False


def check_and_post(offers: list[dict], kanal: str) -> None:
    """Analizuj oferty po kolei i wysyłaj każdą osobno na kanał. Nigdy nie rzuca wyjątku."""
    from . import llm
    from .powiadomienia import send_discord, send_discord_embed
    c = _cfg()
    max_n = int(c.get("auto_max_na_aktualizacje", 10))
    limit = float(c.get("auto_limit_usd_dzien", 3.0))
    with _lock:
        conn = None
        try:
            conn = db.connect()
            rest, done, rejected, refreshed = [], [], [], False
            for i, o in enumerate(offers):
                a, err = _recent(conn, o["id"]), None
                if a is None:
                    if i >= max_n:
                        rest.append(o)
                        continue
                    if spent_today(conn) >= limit:
                        err = f"dzienny limit {limit:.2f} $ wyczerpany"
                    else:
                        try:
                            res = llm.analyze(conn, o["id"])
                            a = res["data"]
                            if a.get("werdykt") == "KUPUJ":          # pełna karta tylko dla opłacalnych
                                try:
                                    send_discord_embed([analysis_embed(offer_info(conn, o["id"]), a, res.get("model", ""),
                                                                       res.get("cost_usd"))], f"dzial_{o['prof']}_analizy")
                                except Exception:  # noqa: BLE001
                                    pass
                            done.append((o, a, res.get("cost_usd")))
                            try:
                                from .extract import refresh_offer
                                refresh_offer(conn, o["id"], market=False)   # dane ze zdjęć -> cechy oferty
                                refreshed = True
                            except Exception:  # noqa: BLE001
                                pass
                        except Exception as e:  # noqa: BLE001
                            err = str(e)[:120]
                if a is not None and a.get("werdykt") != "KUPUJ":
                    rejected.append((o, a))                          # nieopłacalne: tylko krótka linijka
                    continue
                send_discord(format_offer(o, a, err), kanal)         # 🔥: KUPUJ (albo bez analizy)
            if refreshed:                                             # korekta opłacalności raz, po całej serii
                from .extract import market_pass
                from .score import load_config
                market_pass(conn, load_config())
                conn.commit()
            if rejected:                                              # odrzucone – bardzo krótko, na kanale agenta
                prof = rejected[0][0]["prof"]
                lines = [f"🔻 **Odrzucone przez agenta ({len(rejected)})** – nieopłacalne przy obecnej cenie:"]
                lines += [short_line(o, a) for o, a in rejected]
                text = "\n".join(lines)
                for i in range(0, len(text), 1900):                   # limit Discorda 2000 znaków
                    send_discord(text[i:i + 1900], f"dzial_{prof}_analizy")
            if done:                                                  # podsumowanie porcji na kanale agenta
                send_discord(summary_message(conn, done[0][0]["prof"], done), f"dzial_{done[0][0]['prof']}_analizy")
            if rest:                                                  # ponad limit na aktualizację – krótka lista
                send_discord(f"…i {len(rest)} więcej bez analizy (limit {max_n} na aktualizację):\n"
                             + "\n".join(f"[{o['title'][:70]}]({o['url']}) – {o['price']:.0f} zł" for o in rest[:15]),
                             kanal)
        except Exception as e:     # noqa: BLE001
            print(f"  AI: automatyczne sprawdzanie przerwane ({e})")
            from . import dziennik
            dziennik.blad("AI automatyczne analizy", e)
        finally:
            if conn is not None:
                conn.close()


def check_async(offers: list[dict], kanal: str) -> threading.Thread | None:
    """W tle (wątek nie-daemon: importer z linii poleceń poczeka, aż analizy się skończą)."""
    if not offers:
        return None
    t = threading.Thread(target=check_and_post, args=(offers, kanal), daemon=False)
    t.start()
    return t
