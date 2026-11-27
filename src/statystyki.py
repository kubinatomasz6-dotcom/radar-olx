"""Kompleksowe statystyki działu jako obrazek (PNG) na kanał #📈-statystyki kategorii podzespołu.
Wysyłane po każdej pełnej aktualizacji działu (powiadomienia.notify_sections).

    python -m src.statystyki dyski            # zapisz podgląd do data/statystyki_dyski.png
    python -m src.statystyki dyski --wyslij   # ...i wyślij na kanał statystyk działu

Zawartość: liczby (aktywne, właściwe, możliwie opłacalne, Przesyłka OLX, nowe i zniknięte 24 h), aktywne w czasie,
nowe i zniknięte dziennie, ocena ceny, rozkład cen, najczęstsze modele z medianą ceny, dla dysków mediana zł/TB
wg typu. Kolory i typografia jak karta.py (skill dataviz, ciemny motyw).
"""
import argparse
import io
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta, timezone

from .karta import ACCENT, BORDER, FONTS, INK, INK2, MUTED, NAMES, PLANE, SURFACE, _fmt

SECOND = "#d95926"                 # druga seria (kategoryczny slot 2, ciemny motyw)
GRID = "#2c2c2a"
BAD_FLAGS = ("uszkodzony", "podejrzana", "kilka_sztuk", "podrobka", "cena_za_komplet")
SCORE_ROWS = [("swietna", "świetna"), ("dobra", "dobra"), ("droga", "droga"), (None, "bez oceny")]
DISK_TYPES = {"nvme_gen5": "NVMe Gen5", "nvme_gen4": "NVMe Gen4", "nvme_gen3": "NVMe Gen3", "nvme": "NVMe (gen. ?)",
              "m2_sata": "M.2 SATA", "sata_25": "SATA 2,5\"", "ssd": "SSD (typ ?)", "zewnetrzny_ssd": "SSD zewnętrzny",
              "sas_ssd": "SSD SAS", "hdd_35": "HDD 3,5\"", "hdd_25": "HDD 2,5\"", "hdd": "HDD (typ ?)",
              "zewnetrzny_hdd": "HDD zewnętrzny", "sas_hdd": "HDD SAS"}


def _local(ts: str) -> datetime:
    d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    try:
        import pandas as pd
        return pd.Timestamp(d).tz_convert("Europe/Warsaw").to_pydatetime().replace(tzinfo=None)
    except Exception:          # noqa: BLE001
        return d.replace(tzinfo=None)


def collect(conn: sqlite3.Connection, profile: str) -> dict:
    """Wszystkie liczby do obrazka – osobno, żeby dało się je testować bez matplotlib."""
    q = lambda sql, *a: conn.execute(sql, (profile, *a)).fetchall()
    target = q("""SELECT o.price, o.olx_delivery, f.score, f.model_key, f.disk_type, f.pln_per_tb,
                         COALESCE(c.flags, '') || COALESCE(f.flags, '')
                  FROM offers o JOIN classification c ON c.offer_id = o.id LEFT JOIN features f ON f.offer_id = o.id
                  WHERE o.profile = ? AND o.active = 1 AND c.is_target = 1""")
    n_active = q("SELECT COUNT(*) FROM offers WHERE profile = ? AND active = 1")[0][0]
    try:
        from .ranking import hot_counts
        hot = hot_counts(conn).get(profile, 0)
    except Exception:          # noqa: BLE001
        hot = None
    # zdarzenia bez pierwszego skanu działu (wtedy wszystko jest "nowe")
    first = q("SELECT MIN(run_ts) FROM run_stats WHERE profile = ?")[0][0] or ""
    ev = q("""SELECT e.run_ts, e.event FROM offer_events e JOIN offers o ON o.id = e.offer_id
              WHERE o.profile = ? AND e.event IN ('nowa', 'zniknela') AND e.run_ts > ?""", first)
    last = q("SELECT MAX(run_ts) FROM run_stats WHERE profile = ?")[0][0]
    now = datetime.fromisoformat(last.replace("Z", "+00:00")) if last else datetime.now(timezone.utc)
    day_ago = (now - timedelta(hours=24)).isoformat()
    per_day: dict[str, list[int]] = {}
    for ts, e in ev:
        day = _local(ts).strftime("%d.%m")
        per_day.setdefault(day, [0, 0])[0 if e == "nowa" else 1] += 1
    days = sorted(per_day, key=lambda d: (d[3:], d[:2]))[-7:]
    clean = [r for r in target if not any(b in (r[6] or "") for b in BAD_FLAGS)]
    prices = sorted(r[0] for r in clean if r[0])
    models: dict[str, list[float]] = {}
    for r in clean:
        if r[3] and r[0]:
            models.setdefault(r[3], []).append(r[0])
    top = sorted(models.items(), key=lambda kv: -len(kv[1]))[:10]
    by_type: dict[str, list[float]] = {}
    for r in clean:
        if r[4] and r[5]:
            by_type.setdefault(r[4], []).append(r[5])
    return {
        "profile": profile, "when": _local(last).strftime("%d.%m.%Y, %H:%M") if last else "", "n_active": n_active, "n_target": len(target), "hot": hot,
        "delivery_pct": 100 * sum(1 for r in target if r[1]) / len(target) if target else None,
        "new_24h": sum(1 for ts, e in ev if e == "nowa" and _iso(ts) >= day_ago),
        "gone_24h": sum(1 for ts, e in ev if e == "zniknela" and _iso(ts) >= day_ago),
        "trend": [(_local(ts), n) for ts, n in q("SELECT run_ts, n_active FROM run_stats WHERE profile = ? ORDER BY run_ts")],
        "days": [(d, *per_day[d]) for d in days],
        "scores": [(label, sum(1 for r in target if r[2] == key)) for key, label in SCORE_ROWS],
        "prices": prices,
        "models": [(m, len(p), statistics.median(p)) for m, p in top],
        "per_tb": sorted(((DISK_TYPES.get(t, t), statistics.median(v), len(v)) for t, v in by_type.items() if len(v) >= 10),
                         key=lambda x: x[1]) if profile == "dyski" else [],
    }


def _iso(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()


def _style(ax, title: str):
    ax.set_facecolor(SURFACE)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.set_title(title, color=INK, fontsize=12.5, weight="semibold", loc="left", pad=12)


def _hbars(ax, labels, values, texts, color=ACCENT):
    y = range(len(labels))[::-1]
    ax.barh(list(y), values, height=0.55, color=color)
    ax.set_yticks(list(y), labels, color=INK2, fontsize=10)
    ax.set_xticks([])
    hi = max(values) if values else 1
    for yy, v, t in zip(y, values, texts):
        ax.text(v + hi * 0.015, yy, t, va="center", color=INK2, fontsize=9.5)
    ax.set_xlim(0, hi * 1.45)


def render(conn: sqlite3.Connection, profile: str) -> bytes | None:
    """PNG ze statystykami działu. Nigdy nie rzuca wyjątku (None = brak obrazka)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.dates as mdates
        import matplotlib.pyplot as plt
        from matplotlib.patches import FancyBboxPatch
    except Exception:          # noqa: BLE001
        return None
    try:
        s = collect(conn, profile)
        plt.rcParams["font.family"] = FONTS
        disks = bool(s["per_tb"])
        H = 15.0 + (5.0 if disks else 0)
        fig = plt.figure(figsize=(11, H), dpi=150, facecolor=PLANE)
        fy = lambda inches: 1 - inches / H
        mx = 0.25 / 11

        fig.text(mx, fy(0.22), f"Statystyki · {NAMES.get(profile, profile)}", color=INK, fontsize=19,
                 weight="semibold", va="top")
        fig.text(1 - mx, fy(0.26), f"stan po aktualizacji {s['when']}", color=INK2, fontsize=11.5,
                 ha="right", va="top")

        # liczby
        tiles = [("Aktywne ogłoszenia", _fmt(s["n_active"]), "wszystko w dziale"),
                 ("Właściwe", _fmt(s["n_target"]), "bez akcesoriów i innych"),
                 ("Możliwie opłacalne", _fmt(s["hot"]), "aktywne teraz"),
                 ("Z Przesyłką OLX", f"{s['delivery_pct']:.0f}%" if s["delivery_pct"] is not None else "–", "właściwych"),
                 ("Nowe · 24 h", _fmt(s["new_24h"]), "ostatnie 24 godziny"),
                 ("Zniknęło · 24 h", _fmt(s["gone_24h"]), "sprzedane lub usunięte")]
        gap, th = 0.12 / 11, 1.05
        w = (1 - 2 * mx - gap * (len(tiles) - 1)) / len(tiles)
        for i, (label, value, sub) in enumerate(tiles):
            x, y = mx + i * (w + gap), fy(0.75 + th)
            fig.patches.append(FancyBboxPatch((x, y), w, th / H, boxstyle="round,pad=0,rounding_size=0.006",
                                              transform=fig.transFigure, facecolor=SURFACE, edgecolor=BORDER, lw=1))
            fig.text(x + 0.012, y + (th - 0.2) / H, label, color=INK2, fontsize=10, va="top")
            fig.text(x + 0.012, y + (th - 0.44) / H, value, color=INK, fontsize=20, weight="semibold", va="top")
            fig.text(x + 0.012, y + 0.13 / H, sub, color=MUTED, fontsize=8.5, va="bottom")

        def panel(top, height, left, width):
            return fig.add_axes([left, fy(top + height), width, (height - 0.55) / H])

        half = (1 - 2 * mx - 0.5 / 11) / 2
        L, R = mx + 0.35 / 11, mx + half + 0.75 / 11
        pw = half - 0.4 / 11

        # aktywne w czasie
        ax = panel(2.3, 3.2, L, pw)
        _style(ax, "Aktywne ogłoszenia w czasie")
        if len(s["trend"]) >= 2:
            xs, ys = zip(*s["trend"])
            ax.plot(xs, ys, color=ACCENT, lw=2)
            ax.scatter([xs[-1]], [ys[-1]], s=30, color=ACCENT, zorder=3, edgecolors=SURFACE, linewidths=1.5)
            ax.annotate(_fmt(ys[-1]), (xs[-1], ys[-1]), xytext=(-6, 10), textcoords="offset points", ha="right",
                        color=INK, fontsize=10, weight="semibold")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m\n%H:%M"))
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=5))
            ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: _fmt(v)))
            ax.grid(axis="y", color=GRID, lw=0.8)
        else:
            ax.text(0.5, 0.5, "za mało aktualizacji", ha="center", va="center", color=MUTED, transform=ax.transAxes)
            ax.set_xticks([]); ax.set_yticks([])

        # nowe i zniknięte dziennie
        ax = panel(2.3, 3.2, R, pw)
        _style(ax, "Nowe i zniknięte – dziennie")
        if s["days"]:
            x = range(len(s["days"]))
            labels, new, gone = zip(*s["days"])
            ax.bar([i - 0.19 for i in x], new, width=0.36, color=ACCENT, label="nowe")
            ax.bar([i + 0.19 for i in x], gone, width=0.36, color=SECOND, label="zniknęło")
            for i, (a, b) in enumerate(zip(new, gone)):
                ax.text(i - 0.19, a, _fmt(a), ha="center", va="bottom", color=INK2, fontsize=8.5)
                ax.text(i + 0.19, b, _fmt(b), ha="center", va="bottom", color=INK2, fontsize=8.5)
            ax.set_xticks(list(x), labels)
            ax.set_yticks([])
            ax.legend(frameon=False, labelcolor=INK2, fontsize=9.5, loc="upper left", ncol=2, bbox_to_anchor=(0, 1.02))
            ax.set_ylim(0, max(max(new), max(gone)) * 1.3 or 1)
        else:
            ax.text(0.5, 0.5, "dane po kolejnych aktualizacjach", ha="center", va="center", color=MUTED, transform=ax.transAxes)
            ax.set_xticks([]); ax.set_yticks([])

        # ocena ceny
        ax = panel(6.0, 3.0, L + 0.6 / 11, pw - 0.6 / 11)
        _style(ax, "Ocena ceny (właściwe oferty)")
        tot = sum(v for _, v in s["scores"]) or 1
        _hbars(ax, [l for l, _ in s["scores"]], [v for _, v in s["scores"]],
               [f"{_fmt(v)} · {100 * v / tot:.0f}%" for _, v in s["scores"]])

        # rozkład cen
        ax = panel(6.0, 3.0, R, pw)
        _style(ax, "Rozkład cen (95% ofert, bez uszkodzonych)")
        if len(s["prices"]) >= 5:
            p = s["prices"]
            lo, hi = p[int(len(p) * 0.02)], p[int(len(p) * 0.95) - 1]
            ax.hist([v for v in p if lo <= v <= hi], bins=30, color=ACCENT, rwidth=0.85)
            med = statistics.median(p)
            ax.axvline(med, color=INK2, lw=1, ls="--")
            ax.text(med, ax.get_ylim()[1] * 0.95, f"  mediana {_fmt(med)} zł", color=INK, fontsize=9.5, va="top")
            ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{_fmt(v)} zł"))
            ax.set_yticks([])
        else:
            ax.set_xticks([]); ax.set_yticks([])

        # najczęstsze modele
        ax = panel(9.6, 5.2, L + 2.2 / 11, 1 - 2 * mx - 2.6 / 11 - 0.35 / 11)
        _style(ax, "Najczęstsze modele – liczba ofert i mediana ceny")
        if s["models"]:
            _hbars(ax, [m[:38] for m, _, _ in s["models"]], [n for _, n, _ in s["models"]],
                   [f"{n} ofert · mediana {_fmt(med)} zł" for _, n, med in s["models"]])

        # dyski: zł/TB wg typu
        if disks:
            ax = panel(15.0, 4.8, L + 2.2 / 11, 1 - 2 * mx - 2.6 / 11 - 0.35 / 11)
            _style(ax, "Mediana zł/TB wg typu dysku (min. 10 ofert)")
            rows = s["per_tb"]
            _hbars(ax, [t for t, _, _ in rows], [v for _, v, _ in rows],
                   [f"{_fmt(v)} zł/TB · {n} ofert" for _, v, n in rows])

        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=PLANE)
        plt.close(fig)
        return buf.getvalue()
    except Exception as e:     # noqa: BLE001
        print(f"  Discord: statystyki {profile} pominięte ({e})")
        return None


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from . import db
    ap = argparse.ArgumentParser(description="Statystyki działu jako obrazek.")
    ap.add_argument("profil", nargs="?", default="dyski")
    ap.add_argument("--wyslij", action="store_true", help="wyślij na kanał #📈-statystyki działu")
    a = ap.parse_args(argv)
    conn = db.connect()
    png = render(conn, a.profil)
    if not png:
        raise SystemExit("Nie udało się zrobić obrazka.")
    out = db.DB_PATH.parent / f"statystyki_{a.profil}.png"
    out.write_bytes(png)
    print(f"Zapisano {out}")
    if a.wyslij:
        from .powiadomienia import send_discord_image
        ok = send_discord_image("", png, f"dzial_{a.profil}_statystyki", f"statystyki_{a.profil}.png")
        print("Wysłano." if ok else "Nie wysłano (brak DISCORD_WEBHOOK_DZIAL_..._STATYSTYKI w .env?)")


if __name__ == "__main__":
    main()
