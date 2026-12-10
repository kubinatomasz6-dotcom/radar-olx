"""Sprawozdanie rynkowe działu (panel 📰 Sprawozdanie rynkowe, skrót co tydzień na Discord przy raporcie z wykresami).

FAKTY liczy kod – te same dane co 📊 Statystyki (statystyki_dzienne, rejestr sprzedaży, cennik, zdarzenia). TEKST pisze
AI i wolno mu tylko opisać fakty: bez hipotez o przyczynach i bez rekomendacji (decyzja użytkownika 06.11). Każda liczba
w tekście musi występować w faktach – inaczej jedna prośba o poprawkę, a potem status "odrzucone" (panel go nie pokazuje
jako sprawozdania). Wynik w tabeli sprawozdania (archiwum tygodni), koszt wliczany do sprawdzanie.spent_today.

    python -m src.sprawozdanie karty_graficzne     # wygeneruj i zapisz (płatne zapytanie AI, ok. 0,004 $)
"""
import argparse
import json
import re
import sqlite3
import sys
import threading
import urllib.error

import pandas as pd

TZ = "Europe/Warsaw"
SECTIONS = [("sprzedaz", "Co się sprzedaje"), ("ceny", "Ceny"), ("podaz", "Podaż i popyt"), ("obnizki", "Obniżki"),
            ("nasze", "Nasze wyniki"), ("jakosc", "Jakość danych")]
SCHEMA = {
    "type": "object",
    "properties": {"najwazniejsze": {"type": "array", "items": {"type": "string"}},
                   **{k: {"type": "string"} for k, _ in SECTIONS}},
    "required": ["najwazniejsze", *[k for k, _ in SECTIONS]], "additionalProperties": False,
}
SYSTEM = """Piszesz cotygodniowe sprawozdanie z rynku używanych podzespołów komputerowych na OLX dla zespołu, który na tym
rynku kupuje i sprzedaje. Dostajesz FAKTY policzone przez program (JSON). Zasady są bezwzględne:
- opisujesz WYŁĄCZNIE to, co jest w faktach: co się sprzedawało, jak zmieniły się ceny, podaż, obniżki, nasze wyniki,
  jakość danych;
- NIE piszesz hipotez ani przyczyn (żadnych "prawdopodobnie", "może wynikać z", "przez premierę", "sugeruje");
- NIE dajesz rekomendacji ani rad (żadnych "warto", "kupuj", "unikaj", "należy", "opłaca się");
- każda liczba w tekście musi być DOKŁADNIE liczbą z faktów (tak zaokrągloną jak w faktach); nie licz nowych liczb
  (różnic, sum, średnich, udziałów) – czego nie ma w faktach, tego nie podajesz;
- nazwy modeli przepisuj dokładnie jak w faktach;
- gdy danych brakuje (np. pole null albo pusta lista), napisz to wprost jednym zdaniem w sekcji, której to dotyczy;
- najwazniejsze: dokładnie 3 krótkie zdania z najważniejszymi faktami tygodnia; pozostałe sekcje: 2–4 zdania;
- po polsku, rzeczowo, bez ozdobników i bez nagłówków w tekście."""
LEVEL = {"karty_graficzne": "model", "procesory": "model", "ram": "typ+pojemność", "dyski": "typ+pojemność",
         "komputery": "klasa", "plyty_glowne": "chipset"}


def _name(k: str) -> str:
    from .statystyki import DISK_TYPES
    from .wycena import key_name
    parts = (k or "").split("|")
    if len(parts) < 3 or parts[1] == "nierozpoznane":
        return "bez rozpoznanego modelu"
    n = key_name(tuple(parts))
    if parts[0] == "dyski":
        for typ, label in DISK_TYPES.items():
            if n.startswith(typ + " "):
                return label + n[len(typ):]
    return n


def _r(x, nd: int = 0):
    if x is None or pd.isna(x):
        return None
    return int(round(float(x))) if nd == 0 else round(float(x), nd)


# ---------------- fakty (liczy kod) ----------------
def facts(conn: sqlite3.Connection, profile: str, now: pd.Timestamp | None = None) -> dict:
    from .karta import NAMES
    now = (now or pd.Timestamp.now(tz=TZ)).tz_convert(TZ)
    start = now.normalize() - pd.Timedelta(days=6)                      # ostatnie 7 dni (z dzisiejszym)
    pstart = start - pd.Timedelta(days=7)
    loc = lambda s: pd.to_datetime(s, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(TZ)
    reg = pd.read_sql("""SELECT klucz, price, sold_at, zrodlo, COALESCE(do_ceny, 1) AS do_ceny, dni_na_olx, obnizki
                         FROM sprzedaze WHERE profile = ? AND COALESCE(rodzaj, 'sprzedana') = 'sprzedana'""",
                      conn, params=(profile,))
    reg["d"] = loc(reg.sold_at)
    dd = pd.read_sql("SELECT * FROM statystyki_dzienne WHERE profile = ?", conn, params=(profile,))
    dd["d"] = pd.to_datetime(dd.dzien).dt.tz_localize(TZ)
    cur, prev = reg[reg.d >= start], reg[(reg.d >= pstart) & (reg.d < start)]
    has_prev = len(dd) and dd.d.min() < start

    def kpi(s: pd.DataFrame, a, b) -> dict:
        w = dd[(dd.d >= a) & (dd.d < b)]
        return {"sprzedane": int(len(s)), "nowe_ogloszenia": int(w.n_nowych.sum()), "obnizki": int(w.n_obnizek.sum()),
                "mediana_dni_do_sprzedazy": _r(s.dni_na_olx.median(), 1) if len(s) else None,
                "proc_sprzedanych_po_obnizce": _r((s.obnizki.fillna(0) > 0).mean() * 100) if len(s) else None}

    last = dd[dd.d == dd.d.max()] if len(dd) else dd
    week_ago = dd[dd.d == start - pd.Timedelta(days=1)]
    akt = last.groupby("klucz").n_aktywnych.sum() if len(last) else pd.Series(dtype=int)
    known = cur[~cur.klucz.str.endswith("|nierozpoznane")]
    clean_cur, clean_prev = cur[cur.do_ceny == 1], prev[prev.do_ceny == 1]

    top = known.groupby("klucz").size().sort_values(ascending=False).head(10)
    top_list = [{"model": _name(k), "sprzedanych": int(n), "mediana_ceny": _r(clean_cur[clean_cur.klucz == k].price.median()),
                 "sprzedanych_poprzedni_tydzien": int((prev.klucz == k).sum()) if has_prev else None}
                for k, n in top.items()]

    zmiany = []
    if has_prev:
        mc, mp = clean_cur.groupby("klucz").price, clean_prev.groupby("klucz").price
        both = [k for k in set(mc.groups) & set(mp.groups) if len(mc.get_group(k)) >= 2 and len(mp.get_group(k)) >= 2
                and not k.endswith("|nierozpoznane")]
        for k in both:
            a, b = mc.get_group(k).median(), mp.get_group(k).median()
            zmiany.append({"model": _name(k), "mediana_teraz": _r(a), "mediana_poprzedni_tydzien": _r(b),
                           "zmiana_proc": _r((a / b - 1) * 100)})
        zmiany = sorted(zmiany, key=lambda z: -abs(z["zmiana_proc"]))[:8]

    pod = []
    for k, n in known.groupby("klucz").size().items():
        if n >= 3:
            per_day = n / 7
            pod.append({"model": _name(k), "aktywnych": int(akt.get(k, 0)), "sprzedanych": int(n),
                        "dni_zapasu": _r(akt.get(k, 0) / per_day, 1)})
    pod = sorted(pod, key=lambda p: p["dni_zapasu"])

    cn = pd.read_sql("""SELECT klucz, n_sprzedazy, med_sprzedazy, med_ofert, poziom FROM cennik_dzienny
                        WHERE dzien = (SELECT MAX(dzien) FROM cennik_dzienny) AND profile = ?""", conn, params=(profile,))
    cn = cn[(cn.poziom == LEVEL.get(profile, "model")) & (cn.n_sprzedazy >= 5) & cn.med_ofert.notna()
            & cn.med_sprzedazy.notna()].sort_values("n_sprzedazy", ascending=False).head(5)
    gap = [{"model": _name(k), "mediana_sprzedazy": _r(s_), "mediana_wystawionych": _r(o_),
            "wystawione_drozej_proc": _r((o_ / s_ - 1) * 100)} for k, s_, o_ in zip(cn.klucz, cn.med_sprzedazy, cn.med_ofert)]

    ev = pd.read_sql("""SELECT e.run_ts, e.old_price, e.new_price, o.first_seen FROM offer_events e
                        JOIN offers o ON o.id = e.offer_id JOIN classification c ON c.offer_id = o.id
                        WHERE e.event = 'obnizka' AND o.profile = ? AND c.is_target = 1 AND e.old_price > 0""",
                     conn, params=(profile,))
    ev["d"] = loc(ev.run_ts)
    ev = ev[ev.d >= start]
    proc = (1 - ev.new_price / ev.old_price) * 100
    dni = (pd.to_datetime(ev.run_ts, utc=True, format="ISO8601")
           - pd.to_datetime(ev.first_seen, utc=True, format="ISO8601")).dt.total_seconds() / 86400

    from . import ranking
    own = cur[cur.zrodlo.isin(["nasz_zakup", "nasza_sprzedaz"])]
    buy, sell = own[own.zrodlo == "nasz_zakup"], own[own.zrodlo == "nasza_sprzedaz"]
    all_act = conn.execute("""SELECT COUNT(*) FROM offers o JOIN classification c ON c.offer_id = o.id
                              WHERE o.profile = ? AND o.active = 1 AND c.is_target = 1""", (profile,)).fetchone()[0]
    bez = max(0, all_act - (int(last.n_aktywnych.sum()) if len(last) else 0))   # bez pozycji cennika albo pominięte
    return {
        "dzial": NAMES.get(profile, profile),
        "okres": {"od": start.strftime("%d.%m.%Y"), "do": now.strftime("%d.%m.%Y"), "dni": 7},
        "dni_historii_w_bazie": int(dd.d.dt.date.nunique()) if len(dd) else 0,
        "ten_tydzien": {"aktywne_ogloszenia_teraz": int(last.n_aktywnych.sum()) if len(last) else None,
                        **kpi(cur, start, now + pd.Timedelta(days=1))},
        "poprzedni_tydzien": ({"aktywne_ogloszenia_na_koniec": int(week_ago.n_aktywnych.sum()) if len(week_ago) else None,
                               **kpi(prev, pstart, start)} if has_prev else None),
        "najczesciej_sprzedawane": top_list,
        "zmiany_cen_tydzien_do_tygodnia": zmiany,
        "podaz_najszybciej_schodzi": pod[:5],
        "podaz_najwiecej_zapasu": pod[::-1][:5] if len(pod) > 5 else [],
        "wystawione_vs_sprzedane": gap,
        "obnizki": {"mediana_obnizki_proc": _r(proc.median()) if len(ev) else None,
                    "mediana_dni_do_obnizki": _r(dni.median(), 1) if len(ev) else None},
        "okazje_w_rankingu_teraz": len(ranking.candidates(conn, profile)),
        "nasze_transakcje": {"zakupy": int(len(buy)), "sprzedaze": int(len(sell)),
                             "suma_zakupow_zl": _r(buy.price.sum()) if len(buy) else 0,
                             "suma_sprzedazy_zl": _r(sell.price.sum()) if len(sell) else 0},
        "jakosc_danych": {"aktywne_ogloszenia_poza_statystykami": int(bez),
                          "sprzedaze_bez_modelu_w_tygodniu": int(cur.klucz.str.endswith("|nierozpoznane").sum())},
    }


# ---------------- kontrola liczb ----------------
def _numbers_in(obj, out: set) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, list):
        out.add(float(len(obj)))
        for v in obj:
            _numbers_in(v, out)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        out.add(float(obj))
        out.add(abs(float(obj)))
    elif isinstance(obj, str):
        for d in re.findall(r"\d+(?:[.,]\d+)?", obj):
            out.add(float(d.replace(",", ".")))


def _models_in(obj, out: list) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            (out.append(v) if k == "model" and isinstance(v, str) else _models_in(v, out))
    elif isinstance(obj, list):
        for v in obj:
            _models_in(v, out)


def bad_numbers(text: dict, f: dict) -> list[str]:
    """Liczby z tekstu sprawozdania, których nie ma w faktach (po usunięciu nazw modeli i dat okresu)."""
    allowed: set = set()
    _numbers_in(f, allowed)
    models: list = []
    _models_in(f, models)
    body = " ".join([*text.get("najwazniejsze", []), *[str(text.get(k, "")) for k, _ in SECTIONS]])
    for m in sorted(set(models), key=len, reverse=True):
        body = body.replace(m, " ")
    body = re.sub(r"\b\d{1,2}\.\d{1,2}(\.\d{4})?\b", " ", body)                     # daty okresu
    bad = []
    for tok in re.findall(r"\d{1,3}(?:[  ]\d{3})+(?:[,.]\d+)?|\d+(?:[,.]\d+)?", body):
        x = float(re.sub(r"[  ]", "", tok).replace(",", "."))
        tol = 0.051 if x != int(x) else 0.51
        if not any(abs(x - a) <= tol for a in allowed):
            bad.append(tok)
    return bad


# ---------------- AI ----------------
def _ask(messages: list[dict], timeout: float = 240) -> tuple[dict, str, dict]:
    """messages: [{"role": "user"|"assistant", "content": str}] (system osobno). -> (json, model, usage)."""
    from . import llm
    s = llm.settings()
    usage = {"input_tokens": 0, "output_tokens": 0}
    data, model, bad = None, s["model"], ""
    for _ in range(2):                                              # pusty / niepoprawny JSON -> jeszcze raz
        try:
            if s["provider"] == "deepseek":
                resp = llm._post_deepseek({"model": s["model"], "max_tokens": 8000,
                                           "response_format": {"type": "json_object"},
                                           "messages": [{"role": "system", "content": SYSTEM}, *messages]}, timeout)
                text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                u = resp.get("usage") or {}
                usage["input_tokens"] += u.get("prompt_tokens", 0)
                usage["output_tokens"] += u.get("completion_tokens", 0)
            else:
                resp = llm._post({"model": s["model"], "max_tokens": 8000, "fallbacks": "default", "system": SYSTEM,
                                  "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                                  "messages": messages}, timeout)
                text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
                u = resp.get("usage") or {}
                usage["input_tokens"] += u.get("input_tokens", 0)
                usage["output_tokens"] += u.get("output_tokens", 0)
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"Brak połączenia z API: {e}") from e
        model = resp.get("model") or model
        try:
            data = json.loads(text)
            break
        except ValueError:
            bad = text[:200]
    if not isinstance(data, dict):
        raise RuntimeError(f"Sprawozdanie: niepoprawny JSON: {bad}")
    out = {"najwazniejsze": [str(x) for x in (data.get("najwazniejsze") or []) if x][:3]}
    out.update({k: " ".join(str(data.get(k) or "").split()) for k, _ in SECTIONS})
    return out, model, usage


def generate(conn: sqlite3.Connection, profile: str, now: pd.Timestamp | None = None) -> dict:
    """Fakty -> tekst AI -> kontrola liczb (1 poprawka) -> zapis. Rzuca RuntimeError (brak klucza / API)."""
    from . import db, llm
    ok, msg = llm.available()
    if not ok:
        raise RuntimeError(msg)
    f = facts(conn, profile, now)
    task = ("FAKTY (JSON):\n" + json.dumps(f, ensure_ascii=False) + "\n\nNapisz sprawozdanie. Odpowiedz jednym obiektem "
            "JSON (json) według wzoru: " + json.dumps(llm._example(SCHEMA), ensure_ascii=False))
    messages = [{"role": "user", "content": task}]
    text, model, usage = _ask(messages)
    bad = bad_numbers(text, f)
    if bad:                                                         # jedna poprawka: wskaż liczby spoza faktów
        messages += [{"role": "assistant", "content": json.dumps(text, ensure_ascii=False)},
                     {"role": "user", "content": "Te liczby nie występują w faktach: " + ", ".join(bad)
                      + ". Popraw sprawozdanie: używaj WYŁĄCZNIE liczb z faktów, nic nie licz sam. Ten sam wzór JSON."}]
        text2, model, u2 = _ask(messages)
        usage = {k: usage[k] + u2[k] for k in usage}
        bad2 = bad_numbers(text2, f)
        if len(bad2) < len(bad):
            text, bad = text2, bad2
    pin, pout = llm.PRICES.get(model, llm.PRICES.get(llm.settings()["model"], llm.PRICES["claude-opus-5-5"]))
    cost = round((usage["input_tokens"] * pin + usage["output_tokens"] * pout) / 1e6, 5)
    status = "ok" if not bad else "odrzucone"
    cur = conn.execute("""INSERT INTO sprawozdania (created_at, profile, okres_od, okres_do, fakty, tekst, status, bledne,
                                                    model, koszt_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (db.now_iso(), profile, f["okres"]["od"], f["okres"]["do"], json.dumps(f, ensure_ascii=False),
                        json.dumps(text, ensure_ascii=False), status, json.dumps(bad, ensure_ascii=False), model, cost))
    conn.commit()
    return {"id": cur.lastrowid, "status": status, "bledne": bad, "koszt_usd": cost, "tekst": text, "fakty": f}


def short(rep: dict) -> str:
    """Wersja na Discord: nagłówek + 3 najważniejsze zdania."""
    f = rep["fakty"]
    head = f"📰 **Sprawozdanie rynkowe · {f['dzial']}** ({f['okres']['od'][:5]}–{f['okres']['do'][:5]})"
    return (head + "\n" + "\n".join(f"• {x}" for x in rep["tekst"].get("najwazniejsze", [])))[:1900]


_RUNNING: set = set()
_LOCK = threading.Lock()


def latest(conn: sqlite3.Connection, profile: str, max_age_days: float | None = None) -> dict | None:
    """Ostatnie udane sprawozdanie działu (opcjonalnie nie starsze niż max_age_days)."""
    q, args = "SELECT * FROM sprawozdania WHERE profile = ? AND status = 'ok'", [profile]
    if max_age_days is not None:
        since = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=max_age_days)).isoformat(timespec="seconds")
        q, args = q + " AND created_at >= ?", args + [since]
    r = conn.execute(q + " ORDER BY id DESC LIMIT 1", args).fetchone()
    return None if r is None else {"id": r["id"], "status": r["status"], "koszt_usd": r["koszt_usd"],
                                   "tekst": json.loads(r["tekst"] or "{}"), "fakty": json.loads(r["fakty"])}


def weekly(profile: str, send_image) -> None:
    """Raz w tygodniu (gdy raport z wykresami jest należny): skrót sprawozdania AI + obrazek. Nie generuje drugi raz,
    gdy w ostatnich 6 dniach jest już udane sprawozdanie (np. z panelu albo po nieudanej wysyłce). Nie rzuca wyjątku."""
    from . import db, llm, raport, sprawdzanie
    with _LOCK:
        if profile in _RUNNING:
            return
        _RUNNING.add(profile)
    conn = None
    try:
        if not raport.due(profile):
            return
        conn = db.connect()
        txt = ""
        try:
            rep = latest(conn, profile, max_age_days=6)
            limit = float(sprawdzanie._cfg().get("auto_limit_usd_dzien", 1.0))
            if rep is None and llm.available()[0] and sprawdzanie.spent_today(conn) < limit:
                rep = generate(conn, profile)
            if rep and rep["status"] == "ok":
                txt = short(rep)
        except Exception as e:          # noqa: BLE001 – bez tekstu, wykresy i tak idą
            print(f"  sprawozdanie {profile}: pominięte ({e.__class__.__name__}: {e})")
        raport.maybe_send(conn, profile, lambda png: send_image(txt, png))
    except Exception as e:              # noqa: BLE001
        print(f"  raport tygodniowy {profile}: pominięty ({e.__class__.__name__}: {e})")
    finally:
        if conn is not None:
            conn.close()
        with _LOCK:
            _RUNNING.discard(profile)


def weekly_async(profile: str, send_image) -> None:
    threading.Thread(target=weekly, args=(profile, send_image), daemon=True, name=f"sprawozdanie-{profile}").start()


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from . import db
    ap = argparse.ArgumentParser(description="Sprawozdanie rynkowe działu (AI, płatne).")
    ap.add_argument("profil")
    a = ap.parse_args(argv)
    rep = generate(db.connect(), a.profil)
    print(f"status: {rep['status']} · koszt {rep['koszt_usd']} $ · błędne liczby: {rep['bledne']}")
    print(short(rep))


if __name__ == "__main__":
    main()
