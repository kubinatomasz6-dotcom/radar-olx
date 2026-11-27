"""Raport tygodniowy działu na Discord (#📈-statystyki): co sprzedawało się najczęściej przez 7 dni, ceny topowych
modeli w czasie i ile ich wisi na OLX – te same dane co panel 📊 Statystyki (statystyki_dzienne + rejestr sprzedaży).
Raz na 7 dni na dział (stan w data/raport_tygodniowy.json), wysyłany po pełnej aktualizacji (powiadomienia).

    python -m src.raport karty_graficzne            # podgląd: data/raport_karty_graficzne.png
    python -m src.raport karty_graficzne --wyslij   # ...i wyślij na kanał statystyk działu

Wygląd jak statystyki.py / karta.py (ciemny motyw, skill dataviz): cienkie linie 2 px, znaczniki ≥ 8 px z różnymi
kształtami (drugie kodowanie obok koloru), legenda, kolor idzie za modelem.
"""
import argparse
import io
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .karta import FONTS, INK, INK2, MUTED, NAMES, PLANE, SURFACE

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "raport_tygodniowy.json"
EVERY_DAYS = 7
CAT = ["#3987e5", "#d95926", "#199e70", "#c98500"]       # kategorie (ciemny motyw), jak panel common.viz()
MARKERS = ["o", "s", "^", "D"]
GRID = "#2c2c2a"
TZ = "Europe/Warsaw"


def _name(k: str) -> str:
    from .statystyki import DISK_TYPES
    from .wycena import key_name
    parts = k.split("|")
    if len(parts) < 3:
        return "bez modelu"
    n = key_name(tuple(parts))
    if parts[0] == "dyski":
        for typ, label in DISK_TYPES.items():
            if n.startswith(typ + " "):
                return label + n[len(typ):]
    return n


def collect(conn: sqlite3.Connection, profile: str, days: int = 7, top: int = 4) -> dict | None:
    now = pd.Timestamp.now(tz=TZ)
    s = pd.read_sql("""SELECT klucz, price, sold_at, COALESCE(do_ceny, 1) AS do_ceny FROM sprzedaze
                       WHERE profile = ? AND COALESCE(rodzaj, 'sprzedana') = 'sprzedana'""", conn, params=(profile,))
    if s.empty:
        return None
    s["d"] = pd.to_datetime(s.sold_at, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(TZ)
    week = s[(s.d >= now - pd.Timedelta(days=days)) & ~s.klucz.str.endswith("|nierozpoznane")]
    if week.empty:
        return None
    cnt = week.groupby("klucz").size().sort_values(ascending=False)
    med = week[week.do_ceny == 1].groupby("klucz").price.median()
    best = list(cnt.index[:10])
    d = pd.read_sql("""SELECT dzien, klucz, n_aktywnych, med_sprzedazy FROM statystyki_dzienne
                       WHERE profile = ? AND dzien >= ?""", conn,
                    params=(profile, (now - pd.Timedelta(days=30)).date().isoformat()))
    d["d"] = pd.to_datetime(d.dzien)
    lines = d[d.klucz.isin(best[:top])]
    return {"top": [(_name(k), int(cnt[k]), med.get(k)) for k in best], "keys": best, "models": best[:top],
            "names": {k: _name(k) for k in best[:top]}, "lines": lines, "n_week": int(len(week)),
            "when": now.strftime("%d.%m.%Y")}


def render(conn: sqlite3.Connection, profile: str) -> bytes | None:
    """PNG z raportem tygodniowym. Nigdy nie rzuca wyjątku (None = brak sprzedaży albo matplotlib)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.dates as mdates
        import matplotlib.pyplot as plt
    except Exception:          # noqa: BLE001
        return None
    try:
        r = collect(conn, profile)
        if not r:
            return None
        plt.rcParams["font.family"] = FONTS
        fig = plt.figure(figsize=(11, 13), dpi=150, facecolor=PLANE)
        fig.text(0.023, 0.985, f"Raport tygodniowy · {NAMES.get(profile, profile)}", color=INK, fontsize=19,
                 weight="semibold", va="top")
        fig.text(0.977, 0.983, f"{r['n_week']} sprzedaży w 7 dni · {r['when']}", color=INK2, fontsize=11.5,
                 ha="right", va="top")
        gs = fig.add_gridspec(3, 1, left=0.25, right=0.96, top=0.93, bottom=0.05, hspace=0.45,
                              height_ratios=[1.25, 1, 1])

        def style(ax, title):
            ax.set_facecolor(SURFACE)
            for sp in ax.spines.values():
                sp.set_visible(False)
            ax.tick_params(colors=MUTED, labelsize=9, length=0)
            ax.set_title(title, color=INK, fontsize=12.5, weight="semibold", loc="left", pad=12)

        ax = fig.add_subplot(gs[0])
        style(ax, "Najczęściej sprzedawane – ostatnie 7 dni")
        labels = [f"{n}  ·  {'—' if m is None or pd.isna(m) else f'{m:,.0f} zł'.replace(',', ' ')}" for n, _, m in r["top"]]
        vals = [c for _, c, _ in r["top"]]
        y = list(range(len(vals)))[::-1]
        col = [CAT[r["models"].index(k)] if k in r["models"] else MUTED for k in r["keys"]]   # kolor za modelem
        ax.barh(y, vals, height=0.55, color=col)
        ax.set_yticks(y, labels, color=INK2, fontsize=10)
        ax.set_xticks([])
        hi = max(vals)
        for yy, v in zip(y, vals):
            ax.text(v + hi * 0.015, yy, f"{v} szt.", va="center", color=INK2, fontsize=9.5)
        ax.set_xlim(0, hi * 1.25)

        for i, (col_name, title, fmt) in enumerate([("med_sprzedazy", "Cena sprzedaży – mediana dzienna", "zł"),
                                                     ("n_aktywnych", "Ile ogłoszeń wisi na OLX", "")]):
            ax = fig.add_subplot(gs[i + 1])
            style(ax, title)
            ax.grid(axis="y", color=GRID, linewidth=0.8)
            ax.set_axisbelow(True)
            for j, k in enumerate(r["models"]):
                part = r["lines"][(r["lines"].klucz == k) & r["lines"][col_name].notna()].sort_values("d")
                if len(part):
                    ax.plot(part.d, part[col_name], color=CAT[j], linewidth=2, marker=MARKERS[j], markersize=6,
                            markeredgecolor=SURFACE, markeredgewidth=1.5, label=r["names"][k])
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
            ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                lambda v, _p, f=fmt: f"{v:,.0f}".replace(",", " ") + (f" {f}" if f else "")))
            ax.tick_params(axis="x", colors=MUTED)
            if i == 0:
                leg = ax.legend(loc="upper left", bbox_to_anchor=(0, 1.0), ncol=4, frameon=False, fontsize=9.5)
                for t in leg.get_texts():
                    t.set_color(INK2)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=PLANE)
        plt.close(fig)
        return buf.getvalue()
    except Exception as e:     # noqa: BLE001
        print(f"  raport tygodniowy {profile}: pominięty ({e.__class__.__name__}: {e})")
        return None


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def due(profile: str, now: datetime | None = None) -> bool:
    last = _state().get(profile)
    now = now or datetime.now(timezone.utc)
    return not last or now - datetime.fromisoformat(last) >= timedelta(days=EVERY_DAYS)


def maybe_send(conn: sqlite3.Connection, profile: str, send) -> bool:
    """Raz na EVERY_DAYS dni: render + send(png) -> True, gdy wysłano (stan zapisany tylko po udanej wysyłce)."""
    if not due(profile):
        return False
    png = render(conn, profile)
    if not png or not send(png):
        return False
    st = _state()
    st[profile] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return True


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from . import db
    ap = argparse.ArgumentParser(description="Raport tygodniowy działu (PNG).")
    ap.add_argument("profil")
    ap.add_argument("--wyslij", action="store_true")
    a = ap.parse_args(argv)
    conn = db.connect()
    png = render(conn, a.profil)
    if not png:
        print("brak danych do raportu")
        return
    out = ROOT / "data" / f"raport_{a.profil}.png"
    out.write_bytes(png)
    print(f"zapisano {out}")
    if a.wyslij:
        from .powiadomienia import send_discord_image
        print("wysłano" if send_discord_image("", png, f"dzial_{a.profil}_statystyki", f"raport_{a.profil}.png")
              else "nie wysłano (brak webhooka?)")


if __name__ == "__main__":
    main()
