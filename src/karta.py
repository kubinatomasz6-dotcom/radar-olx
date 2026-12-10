"""Stan ogłoszeń jako obrazek (PNG) do powiadomienia Discord: kafelki z liczbami, strzałki zmian
względem poprzedniej aktualizacji i małe linie trendu z run_stats.

    png = render(conn, runs)        # bytes albo None, gdy matplotlib nie działa

Kolory i typografia wg skilla dataviz (ciemny motyw – Discord jest zwykle ciemny).
"""
import io
import sqlite3

SURFACE, PLANE, BORDER = "#1a1a19", "#0d0d0d", "#2c2c2a"
INK, INK2, MUTED = "#f0efec", "#c3c2b7", "#898781"
ACCENT, SPARK_BG = "#3987e5", "#383835"
GOOD, BAD = "#0ca30c", "#d03b3b"
FONTS = ["Segoe UI", "DejaVu Sans"]          # DejaVu: strzałki ▲▼ i awaryjnie wszystko

NAMES = {"dyski": "Dyski", "karty_graficzne": "Karty graficzne", "procesory": "Procesory",
         "ram": "RAM", "komputery": "Komputery", "laptopy": "Laptopy",
         "plyty_glowne": "Płyty główne"}
TREND_N = 12                                  # ile ostatnich aktualizacji na linii trendu

W = 11.0                                      # szerokość obrazka [cale], 150 dpi -> 1650 px
HEAD_H, SEC_HEAD, TILE_H, MED_H, GAP = 0.75, 0.62, 1.05, 1.05, 0.28


def _fmt(n) -> str:
    return "–" if n is None else f"{n:,.0f}".replace(",", " ")


def _delta(now, prev, up_good: bool | None, unit: str = ""):
    """(tekst, kolor) zmiany vs poprzednia aktualizacja; None gdy brak danych albo zero.
    up_good=None -> zmiana neutralna (szary), True/False -> zielony/czerwony wg kierunku."""
    if now is None or prev is None or round(now - prev) == 0:
        return None
    d = round(now - prev)
    arrow = "▲" if d > 0 else "▼"
    color = INK2 if up_good is None else (GOOD if (d > 0) == up_good else BAD)
    return f"{arrow} {d:+,d}{unit}".replace(",", " "), color


def _history(conn, profile: str, run_ts: str, col: str) -> list[float]:
    rows = conn.execute(f"SELECT {col} FROM run_stats WHERE profile = ? AND run_ts <= ? AND {col} IS NOT NULL "
                        "ORDER BY run_ts DESC LIMIT ?", (profile, run_ts, TREND_N)).fetchall()
    return [r[0] for r in reversed(rows)]


def _prev(conn, profile: str, run_ts: str):
    return conn.execute("SELECT n_active, n_swietna, median_ssd_tb, median_hdd_tb FROM run_stats "
                        "WHERE profile = ? AND run_ts < ? ORDER BY run_ts DESC LIMIT 1", (profile, run_ts)).fetchone()


def _box(fig, x, y, w, h):
    from matplotlib.patches import FancyBboxPatch
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.008",
                                      transform=fig.transFigure, facecolor=SURFACE, edgecolor=BORDER, lw=1))


def _spark(fig, rect, values: list[float]):
    """Linia trendu: historia szarym, ostatni odcinek i punkt w kolorze akcentu."""
    if len(values) < 2:
        return
    ax = fig.add_axes(rect)
    ax.set_zorder(3)                              # nad kafelkiem (patch figury)
    ax.patch.set_alpha(0)
    ax.set_axis_off()
    xs = range(len(values))
    ax.plot(xs, values, color=SPARK_BG, lw=2, solid_capstyle="round")
    ax.plot(xs[-2:], values[-2:], color=ACCENT, lw=2, solid_capstyle="round")
    ax.scatter([xs[-1]], [values[-1]], s=28, color=ACCENT, zorder=3, edgecolors=SURFACE, linewidths=1.5)
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.15 or 1
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlim(-0.3, len(values) - 0.7)


def _tile(fig, x, y, w, h, label, value, sub=None, delta=None, H=1.0):
    """Kafelek: etykieta, duża liczba, opcjonalnie zmiana i dopisek pod spodem."""
    _box(fig, x, y, w, h)
    px = x + 0.012
    fig.text(px, y + h - 0.20 / H, label, color=INK2, fontsize=10.5, va="top")
    fig.text(px, y + h - 0.44 / H, value, color=INK, fontsize=21, weight="semibold", va="top")
    if delta:
        fig.text(px, y + 0.13 / H, delta[0], color=delta[1], fontsize=10, weight="semibold", va="bottom")
    elif sub:
        fig.text(px, y + 0.13 / H, sub, color=MUTED, fontsize=9, va="bottom")


def _section_height(profile: str) -> float:
    return SEC_HEAD + TILE_H + (GAP / 2 + MED_H if profile == "dyski" else 0)


def render(conn: sqlite3.Connection, runs: list[dict], home: str = "Warszawa",
           new_counts=None) -> bytes | None:
    """PNG ze stanem ogłoszeń po aktualizacji (jedna sekcja na profil). Nigdy nie rzuca wyjątku."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import pandas as pd
    except Exception:          # noqa: BLE001 – bez obrazka zostaje powiadomienie tekstowe
        return None
    try:
        plt.rcParams["font.family"] = FONTS
        H = HEAD_H + sum(_section_height(r["profile"]) + GAP for r in runs) + 0.1
        fig = plt.figure(figsize=(W, H), dpi=150, facecolor=PLANE)
        fy = lambda inches: 1 - inches / H                     # cale od góry -> współrzędne figury
        mx = 0.25 / W                                          # margines boczny

        full = any(r["complete"] for r in runs)
        try:
            when = pd.Timestamp(runs[-1]["run_ts"]).tz_convert("Europe/Warsaw").strftime("%d.%m.%Y, %H:%M")
        except Exception:      # noqa: BLE001
            when = runs[-1]["run_ts"][:16].replace("T", " ") + " UTC"
        fig.text(mx, fy(0.22), "Stan ogłoszeń OLX", color=INK, fontsize=19, weight="semibold", va="top")
        fig.text(1 - mx, fy(0.26), f"{'Pełna' if full else 'Szybka'} aktualizacja · {when}",
                 color=INK2, fontsize=11.5, ha="right", va="top")

        try:                                                   # te same liczby co kanały-liczniki
            from .ranking import hot_counts
            hot = hot_counts(conn)
        except Exception:      # noqa: BLE001
            hot = None
        top = HEAD_H
        for r in runs:
            prof, ev, st = r["profile"], r["events"], r.get("stats") or {}
            pv = _prev(conn, prof, r["run_ts"])
            sec_h = _section_height(prof)

            # nagłówek sekcji: nazwa, aktywnych + zmiana, linia trendu
            n_act = st.get("n_active")
            fig.text(mx, fy(top + 0.12), NAMES.get(prof, prof), color=INK, fontsize=15, weight="semibold", va="top")
            d = _delta(n_act, pv[0] if pv else None, None)
            act = f"aktywnych {_fmt(n_act)}"
            fig.text(1 - mx - 2.0 / W, fy(top + 0.15), act, color=INK2, fontsize=12, ha="right", va="top")
            if d:
                fig.text(1 - mx - 2.0 / W, fy(top + 0.40), d[0] + " od poprzedniej", color=d[1], fontsize=9.5,
                         ha="right", va="top")
            _spark(fig, [1 - mx - 1.8 / W, fy(top + 0.52), 1.8 / W, 0.40 / H],
                   _history(conn, prof, r["run_ts"], "n_active"))

            # kafelki: nowe, zniknęło, wróciło, taniej, drożej, możliwie opłacalne
            ty = top + SEC_HEAD
            n_real, n_del, n_home = new_counts(r) if new_counts else (0, 0, 0)
            tiles = [
                ("Nowe", f"+{ev.get('nowa', 0)}",
                 f"właściwe {n_real} · Przesyłka {n_del} · {home} {n_home}" if n_real else None, None),
                ("Zniknęło", _fmt(ev.get("zniknela", 0)) if r["complete"] else "–",
                 None if r["complete"] else "tylko pełny skan", None),
                ("Wróciło", _fmt(ev.get("wrocila", 0)), None, None),
                ("Taniej", _fmt(ev.get("obnizka", 0)), "obniżki cen", None),
                ("Drożej", _fmt(ev.get("podwyzka", 0)), "podwyżki cen", None),
                ("Możliwie opłacalne", _fmt(hot.get(prof, 0)) if hot is not None else "–",
                 "aktywne teraz", None),
            ]
            widths = [2.3, 1, 1, 1, 1, 1.6]                   # "Nowe" ma najdłuższy dopisek
            gap = 0.12 / W
            unit = (1 - 2 * mx - gap * (len(tiles) - 1)) / sum(widths)
            x = mx
            for (label, value, sub, delta), wgt in zip(tiles, widths):
                _tile(fig, x, fy(ty + TILE_H), unit * wgt, TILE_H / H, label, value, sub, delta, H)
                x += unit * wgt + gap

            # dyski: mediany zł/TB z trendem (spadek = taniej = dobrze dla kupującego)
            if prof == "dyski":
                my = ty + TILE_H + GAP / 2
                half = (1 - 2 * mx - gap) / 2
                for i, (label, col, prev) in enumerate((("Mediana SSD, zł/TB", "median_ssd_tb", pv[2] if pv else None),
                                                        ("Mediana HDD, zł/TB", "median_hdd_tb", pv[3] if pv else None))):
                    x0 = mx + i * (half + gap)
                    val = st.get(col)
                    _tile(fig, x0, fy(my + MED_H), half, MED_H / H, label, _fmt(val),
                          "bez uszkodzonych i podejrzanych", _delta(val, prev, False, " zł"), H)
                    _spark(fig, [x0 + half - 3.2 / W, fy(my + MED_H - 0.2), 3.0 / W, (MED_H - 0.4) / H],
                           _history(conn, prof, r["run_ts"], col))
            top += sec_h + GAP

        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=PLANE)
        plt.close(fig)
        return buf.getvalue()
    except Exception as e:     # noqa: BLE001
        print(f"  Discord: obrazek stanu pominięty ({e})")
        return None
