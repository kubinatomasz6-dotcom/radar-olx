"""Receiver: takes downloads from the browser userscript (pobieranie/pobierz_olx.js in Tampermonkey)
and runs the whole update pipeline. Listens only on this computer (127.0.0.1).

Run:  python -m src.odbiornik      (or odbiornik.bat)
    GET  /status        -> {"ok": true, ...}
    POST /import        -> body: one download (JSON) -> pipeline -> summary JSON
    GET  /check-queue   -> ogłoszenia do sprawdzenia aktualności (src/aktualnosc.py)
    POST /check-results -> wyniki sprawdzenia {"results": [{"id", "status", "price"}]}
    POST /scan-chunk    -> paczka ofert z TRWAJĄCEGO pełnego skanu, dopisywana od razu na dysk
                           (data/raw/w_toku/<scan_id>.jsonl) – po F5 / zawieszeniu skan rusza od miejsca, gdzie stanął
    POST /scan-finish   -> koniec skanu: złóż paczki z dysku i uruchom import
    GET  /scan-info?id= -> ile ofert danego skanu jest już zapisanych
"""
import json
import os
import re
import sys
import time
import threading
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import aktualnosc, db
from .importer import RAW_DIR, run_pipeline
from .score import load_config

LOCK = threading.Lock()       # jedna aktualizacja naraz
LAST = {"at": None, "summary": None}
KONTAKT = {"at": None, "co": None, "sciezki": {}}   # zapytania skryptu: ostatnie + licznik na ścieżkę (panel pyta z ?panel=1 – nie liczy się)
STARTED = db.now_iso()
PARTS: dict[str, dict] = {}       # wysyłki w częściach (/import-part): id -> {"meta", "ads", "got", "parts"}
PARTS_LOCK = threading.Lock()

# Import w tle (skrypt v2.4 wysyła "async": true): odbiornik zapisuje paczkę na dysk i od razu odpowiada „przyjęte”,
# a przelicza bazę osobny wątek. Wcześniej skrypt czekał do 25 min na wynik i połączenie się zrywało (WinError 10053).
import queue as _queue

KOLEJKA: "_queue.Queue" = _queue.Queue()
W_TLE = {"teraz": None, "od": None, "zrobione": 0, "ostatni_blad": None}


def _worker() -> None:
    while True:
        dump, cleanup = KOLEJKA.get()
        W_TLE.update(teraz=f"{dump.get('profil')} ({len(dump.get('ads') or [])} ofert)", od=db.now_iso())
        try:
            handle_dump(dump)
            if cleanup:
                Path(cleanup).unlink(missing_ok=True)
            W_TLE["zrobione"] += 1
        except Exception as e:                       # noqa: BLE001 – wątek nie może umrzeć
            traceback.print_exc()
            W_TLE["ostatni_blad"] = f"{e.__class__.__name__}: {e}"
            from . import dziennik
            dziennik.blad(f"import w tle {dump.get('profil')}", e)
            try:
                from .powiadomienia import notify_status
                notify_status(f"Serwer: błąd importu {dump.get('profil')} ({e.__class__.__name__}: {e}). Paczka "
                              f"została na dysku (data/raw).", "🛑")
            except Exception:                        # noqa: BLE001
                pass
        finally:
            W_TLE.update(teraz=None, od=None)
            KOLEJKA.task_done()


_WORKER: dict = {"t": None}


def przyjmij(dump: dict, cleanup: str | None = None) -> dict:
    """Zapisz surową paczkę i dołóż do kolejki importu – odpowiedź od razu."""
    if _WORKER["t"] is None or not _WORKER["t"].is_alive():
        _WORKER["t"] = threading.Thread(target=_worker, daemon=True, name="import-w-tle")
        _WORKER["t"].start()
    KOLEJKA.put((dump, cleanup))
    return {"ok": True, "przyjeto": True, "profil": dump.get("profil"), "ofert_w_pliku": len(dump.get("ads") or []),
            "w_kolejce": KOLEJKA.qsize()}


def import_part(body: dict) -> dict:
    """Część większej wysyłki. Ostatnia brakująca część składa całość i uruchamia import."""
    pid, part, parts = str(body["id"]), int(body["part"]), int(body["parts"])
    with PARTS_LOCK:
        for k in [k for k, v in PARTS.items() if v["t"] < datetime.now().timestamp() - 3600]:
            del PARTS[k]                                     # porzucone wysyłki sprzed godziny
        st = PARTS.setdefault(pid, {"meta": None, "ads": {}, "parts": parts, "t": datetime.now().timestamp()})
        if body.get("meta"):
            st["meta"] = body["meta"]
        st["ads"][part] = body.get("ads") or []
        complete = len(st["ads"]) == st["parts"] and st["meta"] is not None
        if not complete:
            return {"ok": True, "czesc": part + 1, "z": parts}
        PARTS.pop(pid)
    dump = {**st["meta"], "ads": [ad for i in range(parts) for ad in st["ads"][i]]}
    return przyjmij(dump) if body.get("async") else handle_dump(dump)
SCAN_LOCK = threading.Lock()


def _scan_path(scan_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{3,80}", str(scan_id or "")):
        raise ValueError("zły identyfikator skanu")
    d = RAW_DIR / "w_toku"
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.jsonl"):                            # porzucone skany sprzed 2 dni
        if old.stat().st_mtime < time.time() - 2 * 86400:
            old.unlink(missing_ok=True)
    return d / f"{scan_id}.jsonl"


def _scan_count(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def scan_chunk(body: dict) -> dict:
    """Paczka ofert z trwającego skanu – dopisz na dysk od razu (nic nie ginie przy F5)."""
    path = _scan_path(body.get("scan_id"))
    ads = body.get("ads") or []
    with SCAN_LOCK:
        with path.open("a", encoding="utf-8") as f:
            for ad in ads:
                f.write(json.dumps(ad, ensure_ascii=False) + "\n")
        return {"ok": True, "dopisano": len(ads), "zapisane": _scan_count(path)}


def scan_info(scan_id: str) -> dict:
    path = _scan_path(scan_id)
    with SCAN_LOCK:
        return {"ok": True, "zapisane": _scan_count(path)}


def scan_finish(body: dict) -> dict:
    """Koniec skanu: wczytaj paczki z dysku (bez duplikatów, źródła scalone) i uruchom zwykły import."""
    path = _scan_path(body.get("scan_id"))
    meta = body.get("meta") or {}
    with SCAN_LOCK:
        ads: dict = {}
        if path.exists():
            with path.open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        ad = json.loads(line)
                    except json.JSONDecodeError:                 # urwana ostatnia linia – pomiń
                        continue
                    prev = ads.get(ad.get("id"))
                    if prev:
                        ad["_zrodla"] = sorted(set(prev.get("_zrodla") or []) | set(ad.get("_zrodla") or []))
                    ads[ad.get("id")] = ad
    if not ads:
        return {"error": "brak zapisanych ofert dla tego skanu"}
    if body.get("async"):                                    # v2.4: odpowiedz od razu, plik skanu usunie wątek importu
        return przyjmij({**meta, "ads": list(ads.values()), "nAds": len(ads)}, cleanup=str(path))
    out = handle_dump({**meta, "ads": list(ads.values()), "nAds": len(ads)})
    path.unlink(missing_ok=True)
    return out


def scans_in_progress() -> list:
    d = RAW_DIR / "w_toku"
    if not d.exists():
        return []
    return [{"scan_id": p.stem, "zapisane": _scan_count(p),
             "zmieniony": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
            for p in sorted(d.glob("*.jsonl"))]


def db_stats() -> dict:
    """Do menu bota: ile ofert w bazie na dział (aktywne, nowe w 24 h)."""
    try:
        conn = db.connect()
        try:
            return {p: {"aktywne": a, "nowe_24h": n} for p, a, n in conn.execute(
                """SELECT profile, SUM(active), SUM(first_seen >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day'))
                   FROM offers GROUP BY profile""")}
        finally:
            conn.close()
    except Exception:          # noqa: BLE001
        return {}


CHECK = {"started": None, "source": None, "totals": {}}      # bieżące sprawdzenie aktualności (sumy partii)


def check_queue(n: int = 50) -> dict:
    with LOCK:
        conn = db.connect()
        try:
            return aktualnosc.next_batch(conn, n)
        finally:
            conn.close()


def check_results(body: dict) -> dict:
    """Zapisz partię wyników; gdy kolejka się opróżni – podsumowanie + Discord."""
    from .powiadomienia import send_discord, watched_events
    with LOCK:
        conn = db.connect()
        try:
            if CHECK["started"] is None:
                CHECK.update(started=db.now_iso(), source=body.get("source"), totals={})
            got = aktualnosc.apply_results(conn, body.get("results") or [])
            for k, v in got.items():
                CHECK["totals"][k] = CHECK["totals"].get(k, 0) + v
            left = conn.execute("SELECT COUNT(*) FROM check_queue").fetchone()[0]
            out = {"ok": True, **got, "w_kolejce": left}
            if left == 0:
                summary = aktualnosc.finish(conn, CHECK["totals"], CHECK["source"])
                ts = [r[0] for r in conn.execute("SELECT DISTINCT run_ts FROM offer_events WHERE run_ts >= ?",
                                                 (CHECK["started"],))]
                text = aktualnosc.message(summary)
                watched = watched_events(conn, ts)
                if watched and os.getenv("DISCORD_WEBHOOK_OBSERWOWANE", "").strip():
                    from .powiadomienia import watched_message
                    send_discord(watched_message(conn, ts), "obserwowane")
                    watched = []
                if watched:
                    text += "\n⭐ **Obserwowane:**"
                    for event, title, url, price, old in watched:
                        what = (f"taniej: ~~{old:.0f}~~ → **{price:.0f} zł**" if event == "obnizka" else
                                f"drożej: {old:.0f} → {price:.0f} zł" if event == "podwyzka" else
                                "❌ zniknęło z OLX" if event == "zniknela" else "↩️ wróciło na OLX")
                        text += f"\n  [{title[:70]}]({url}) – {what}"
                if summary["checked"] and (summary["gone"] or summary["cheaper"] or summary["pricier"] or watched
                                           or not str(summary.get("source") or "").startswith("obserwowane")):
                    send_discord(text, "aktualnosc")
                print(f"[{datetime.now():%H:%M}] sprawdzenie aktualności ({summary['source']}): sprawdzono "
                      f"{summary['checked']}, aktywnych {summary['active']}, zniknęło {summary['gone']}, "
                      f"taniej {summary['cheaper']}, drożej {summary['pricier']}")
                out["podsumowanie"] = summary
                CHECK.update(started=None, source=None, totals={})
            return out
        finally:
            conn.close()


TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,20}")


def offer_by_token(token: str) -> dict:
    """Ogłoszenie z bazy po numerze z adresu OLX (…-ID<token>.html; unikalny, wielkość liter ma znaczenie)."""
    if not aktualnosc.wlaczone():                   # OLX odmawia pojedynczych sprawdzeń (403) – skrypt nic nie sprawdzi
        return {"id": None, "wylaczone": True}
    if not TOKEN_RE.fullmatch(token or ""):
        return {"id": None}
    conn = db.connect()
    try:
        r = conn.execute("SELECT id, active FROM offers WHERE url GLOB ?", (f"*-ID{token}.html",)).fetchone()
    finally:
        conn.close()
    return {"id": r[0], "active": bool(r[1])} if r else {"id": None}


def visit_results(body: dict) -> dict:
    """Wynik sprawdzenia ogłoszenia, na które użytkownik właśnie wszedł (skrypt na stronie oferty). Zapis jak przy
    sprawdzaniu aktualności (zniknęło -> nieaktywne + zdarzenie, zmiana ceny -> zdarzenie), ale bez podsumowań na Discord."""
    results = [r for r in (body.get("results") or []) if r.get("status") in ("active", "gone")][:5]
    with LOCK:
        conn = db.connect()
        try:
            before = {r["id"]: conn.execute("SELECT active, price, title FROM offers WHERE id = ?",
                                            (int(r["id"]),)).fetchone() for r in results}
            aktualnosc.apply_results(conn, results)
            changes = []
            for r in results:
                b = before.get(r["id"])
                if b is None:
                    continue
                was_active, old, title = b
                if r["status"] == "gone" and was_active:
                    changes.append(f"zniknęło z OLX – oznaczone jako nieaktywne: {title[:60]}")
                elif r["status"] == "active" and not was_active:
                    changes.append(f"wróciło na OLX: {title[:60]}")
                elif (r["status"] == "active" and r.get("price") is not None and old is not None
                      and abs(float(r["price"]) - old) >= 0.5):
                    changes.append(f"cena {old:.0f} → {float(r['price']):.0f} zł: {title[:60]}")
        finally:
            conn.close()
    for c in changes:
        print(f"[{datetime.now():%H:%M}] wejście na ogłoszenie: {c}")
    return {"ok": True, "zmiana": "; ".join(changes)}


def _cfg() -> dict:
    return load_config().get("receiver") or {}


def save_raw(dump: dict) -> Path:
    """Keep the download as a file (history/debug), only the newest N per profile."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = RAW_DIR / f"olx_{dump.get('profil', 'x')}_{dump.get('mode', 'full')}_{stamp}.json"
    path.write_text(json.dumps(dump, ensure_ascii=False), encoding="utf-8")
    keep = int(_cfg().get("raw_keep", 12))
    old = sorted(RAW_DIR.glob(f"olx_{dump.get('profil', 'x')}_*.json"), key=lambda p: p.stat().st_mtime)
    for p in old[:-keep]:
        p.unlink(missing_ok=True)
    return path


def handle_dump(dump: dict) -> dict:
    with LOCK:
        path = save_raw(dump)
        conn = db.connect()
        try:
            run = run_pipeline(conn, [(dump, path.name)], quiet=True)[0]
        finally:
            conn.close()
    ev, st = run["events"], run.get("stats") or {}
    out = {"ok": True, "profil": run["profile"], "pelna": run["complete"], "ofert_w_pliku": run["n_ads"],
           "nowe": ev.get("nowa", 0), "zniknely": ev.get("zniknela", 0), "wrocily": ev.get("wrocila", 0),
           "obnizki": ev.get("obnizka", 0), "podwyzki": ev.get("podwyzka", 0), "aktywnych": st.get("n_active")}
    LAST.update(at=db.now_iso(), summary=out)
    try:                                              # strona online: kopia bazy do prywatnego repo (co 30 min, w tle)
        from . import publikacja
        publikacja.wyslij_jesli_pora()
    except Exception:                                 # noqa: BLE001
        pass
    print(f"[{datetime.now():%H:%M}] {out['profil']} ({'pełna' if out['pelna'] else 'szybka'}): "
          f"+{out['nowe']} nowych, -{out['zniknely']} zniknęło, ↓{out['obnizki']} taniej, aktywnych {out['aktywnych']}")
    return out


def integrations() -> dict:
    """For the bot menu (gear): is the Discord webhook set, is publishing to the website on."""
    try:
        from .powiadomienia import INFO, webhook_for
        from .score import load_config
        return {"discord": any(webhook_for(k) for k in INFO), "publish": bool((load_config().get("publish") or {}).get("enabled"))}
    except Exception:          # noqa: BLE001
        return {}


def check_status() -> dict:
    try:
        conn = db.connect()
        try:
            return aktualnosc.status(conn)
        finally:
            conn.close()
    except Exception:          # noqa: BLE001
        return {}


def last_full_runs() -> dict:
    """Profile -> time of its last complete (full) download. The userscript uses it to resume a full
    scan that was interrupted (closed tab) instead of starting over."""
    try:
        conn = db.connect()
        try:
            return {p: ts for p, ts in conn.execute(
                "SELECT profile, MAX(started_at) FROM scrape_runs WHERE complete = 1 GROUP BY profile")}
        finally:
            conn.close()
    except Exception:          # noqa: BLE001 – status ma działać zawsze
        return {}


def _err(path: str, e: Exception) -> None:
    """Błąd obsługi żądania: do okna odbiornika i do dziennika (panel ⚙️ Administracja → 📜 Dziennik)."""
    traceback.print_exc()
    from . import dziennik
    dziennik.blad(f"odbiornik {path.split('?')[0]}", e)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth_ok(self) -> bool:
        """Na serwerze (zmienna RADAR_TOKEN w .env) żądania z internetu – przez Caddy, z nagłówkiem X-Forwarded-For –
        muszą mieć nagłówek X-Radar-Token. Panel na tym samym serwerze pyta bezpośrednio (bez XFF) – bez klucza."""
        token = os.getenv("RADAR_TOKEN", "").strip()
        if not token or not self.headers.get("X-Forwarded-For"):
            return True
        import hmac
        return hmac.compare_digest(self.headers.get("X-Radar-Token", ""), token)

    def _deny(self) -> bool:
        if self._auth_ok():
            return False
        self._send(401, {"error": "brak albo zły klucz odbiornika (X-Radar-Token)"})
        return True

    def _seen(self):
        if "panel=1" not in self.path:
            co, at = self.path.split("?", 1)[0], db.now_iso()
            KONTAKT.update(at=at, co=co)
            n, _ = KONTAKT["sciezki"].get(co, (0, None))
            KONTAKT["sciezki"][co] = (n + 1, at)            # ile razy i kiedy ostatnio (np. czy skrypt bierze /check-queue)

    def do_GET(self):  # noqa: N802
        if self._deny():
            return
        self._seen()
        if self.path.startswith("/status"):
            return self._send(200, {"ok": True, "od": STARTED, "kontakt": KONTAKT, "ostatnia": LAST,
                                    "pelne": last_full_runs(), **integrations(),
                                    "aktualnosc": check_status(), "baza": db_stats(), "w_toku": scans_in_progress(),
                                    "w_tle": {**W_TLE, "w_kolejce": KOLEJKA.qsize()}})
        if self.path.startswith("/scan-info"):
            from urllib.parse import parse_qs, urlparse
            try:
                return self._send(200, scan_info((parse_qs(urlparse(self.path).query).get("id") or [""])[0]))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if self.path.startswith("/check-queue"):
            return self._send(200, check_queue())
        if self.path.startswith("/oferta"):
            from urllib.parse import parse_qs, urlparse
            return self._send(200, offer_by_token((parse_qs(urlparse(self.path).query).get("token") or [""])[0]))
        self._send(404, {"error": "nie ma takiej ścieżki"})

    def do_POST(self):
        if self._deny():
            return
        self._seen()
        if self.path.startswith("/odwiedzone"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                return self._send(200, visit_results(body))
            except Exception as e:                           # noqa: BLE001
                _err(self.path, e)
                return self._send(500, {"error": f"{e.__class__.__name__}: {e}"})
        if self.path.startswith("/check-results"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                return self._send(200, check_results(body))
            except Exception as e:                           # noqa: BLE001
                _err(self.path, e)
                return self._send(500, {"error": f"{e.__class__.__name__}: {e}"})
        if self.path.startswith("/scan-chunk") or self.path.startswith("/scan-finish"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                return self._send(200, scan_chunk(body) if self.path.startswith("/scan-chunk") else scan_finish(body))
            except Exception as e:                           # noqa: BLE001
                _err(self.path, e)
                if self.path.startswith("/scan-finish"):
                    try:
                        from .powiadomienia import notify_status
                        notify_status(f"Odbiornik: błąd przy imporcie skanu ({e.__class__.__name__}: {e}). Paczki zostały na dysku (data/raw/w_toku).", "🛑")
                    except Exception:                        # noqa: BLE001
                        pass
                return self._send(500, {"error": f"{e.__class__.__name__}: {e}"})
        if self.path.startswith("/import-part"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                return self._send(200, import_part(body))
            except Exception as e:                           # noqa: BLE001
                _err(self.path, e)
                try:
                    from .powiadomienia import notify_status
                    notify_status(f"Odbiornik: błąd przy imporcie części ({e.__class__.__name__}: {e})", "🛑")
                except Exception:                            # noqa: BLE001
                    pass
                return self._send(500, {"error": f"{e.__class__.__name__}: {e}"})
        if self.path.startswith("/zdarzenie"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                from .powiadomienia import notify_status
                notify_status(str(body.get("tekst", ""))[:1800], body.get("poziom", "⚠️"))
                return self._send(200, {"ok": True})
            except Exception as e:                           # noqa: BLE001
                return self._send(500, {"error": str(e)})
        if not self.path.startswith("/import"):
            return self._send(404, {"error": "nie ma takiej ścieżki"})
        try:
            dump = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
            if not isinstance(dump, dict) or "ads" not in dump:
                return self._send(400, {"error": "to nie jest plik z pobierania OLX"})
            self._send(200, handle_dump(dump))
        except Exception as e:                               # odbiornik ma działać dalej
            _err(self.path, e)
            try:
                from .powiadomienia import notify_status
                notify_status(f"Odbiornik: błąd przy imporcie ({e.__class__.__name__}: {e}). Plik został zapisany w data/raw.", "🛑")
            except Exception:                                # noqa: BLE001
                pass
            self._send(500, {"error": f"{e.__class__.__name__}: {e}"})


def make_server(port: int | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port if port is not None else int(_cfg().get("port", 8765))), Handler)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    srv = make_server()
    print(f"Odbiornik OLX bota działa na http://127.0.0.1:{srv.server_port} – zostaw to okno otwarte.")
    print("Czekam na dane z przeglądarki (Tampermonkey, karta olx.pl)...")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Zatrzymano.")


if __name__ == "__main__":
    main()
