"""Wspólne elementy panelu: dane z bazy, wygląd (motyw jasny/ciemny, gęste tabele), karta oferty (jedna dla wszystkich
stron), obserwowane, eksport.

Zasada: panel pokazuje to samo co Discord i ranking – te same zasady (src/ranking.py, src/jakosc.py, src/wycena.py),
żadnych osobnych, równoległych reguł w panelu.
Motyw: kolory w .streamlit/config.toml ([theme.light] / [theme.dark]); własne HTML-e w panelu używają tylko zmiennych
CSS liczonych od koloru tekstu (currentColor), więc same pasują do obu motywów.
"""
import json
import os
import re
import sqlite3
import threading
import time
from html import escape as esc
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from src import lokalizacja
from src import db as dbmod
from src import llm
from src import jakosc, okazje
from src.score import CONFIG_PATH, load_config

ROOT = Path(__file__).resolve().parent.parent
DB = Path(os.getenv("OLX_DB") or ROOT / "data" / "olx.db")

# Z-3.5 (GL-09): JEDNA nazwa działu wszędzie (menu, chipy, nagłówki, Ekwipunek, Update, Discord): name == short
PROFILE_UI = {
    "dyski": {"name": "Dyski", "short": "Dyski", "icon": "💽", "typ": "Typ dysku", "cap": "Pojemność [GB]"},
    "karty_graficzne": {"name": "Karty graficzne", "short": "Karty graficzne", "icon": "🎮", "typ": "Producent układu",
                        "cap": "VRAM [GB]"},
    "procesory": {"name": "Procesory", "short": "Procesory", "icon": "🧠", "typ": "Socket", "cap": None},
    "ram": {"name": "RAM", "short": "RAM", "icon": "🧩", "typ": "Typ pamięci", "cap": "Pojemność [GB]"},
    "komputery": {"name": "Komputery", "short": "Komputery", "icon": "🖥️", "typ": "Typ", "cap": "RAM [GB]"},
}
TYPE_LABELS = {
    "nvme_gen5": "NVMe Gen5", "nvme_gen4": "NVMe Gen4", "nvme_gen3": "NVMe Gen3", "nvme": "NVMe – gen. nieznana",
    "m2_sata": "M.2 SATA", "sata_25": "SATA 2,5\"", "zewnetrzny_ssd": "SSD zewnętrzny", "sas_ssd": "SSD SAS",
    "ssd": "SSD – typ nieznany", "hdd_35": "HDD 3,5\"", "hdd_25": "HDD 2,5\"", "zewnetrzny_hdd": "HDD zewnętrzny",
    "sas_hdd": "HDD SAS", "hdd": "HDD – typ nieznany",
}
SCORE_LABELS = {"swietna": "🟢 świetna", "dobra": "🟡 dobra", "droga": "⚪ droga"}
VERDICT_LABELS = {"KUPUJ": "🟢 KUPUJ", "NEGOCJUJ": "🟡 NEGOCJUJ", "ODPUŚĆ": "🔴 ODPUŚĆ"}
# status oferty w procesie agenta (flagi z src/wycena.apply_ai)
AI_STATUS = {"ai_kupuj": "🟢 potwierdzona", "ai_negocjuj": "🟡 tylko po negocjacji", "ai_odpusc": "🔴 odrzucona",
             "ai_wstepnie_tak": "✅ wstępnie OK", "ai_wstepnie_nie": "❌ odrzucona wstępnie"}
FLAG_LABELS = {
    "sa_tansze": "są tańsze (ten sam model)",
    "uszkodzony": "uszkodzony", "uszkodzony_opis": "uszkodzony (wg opisu)", "podejrzana": "podejrzanie tanio",
    "podrobka": "podróbka/zamiennik", "podrobka_wg_zdjec": "podróbka wg zdjęć (AI)", "zuzyty": "zużyty (<80%)",
    "kilka_sztuk": "kilka sztuk", "cena_za_komplet": "cena za komplet", "typ_niepewny": "typ niepewny",
    "zewnetrzny": "zewnętrzny", "z_dodatkami": "z dodatkami", "brak_pojemnosci": "brak pojemności",
    "zdjecia_stockowe": "zdjęcia katalogowe (AI)", "dane_ze_zdjec": "dane ze zdjęć (AI)",
    "niezgodnosc_pojemnosci": "⚠️ pojemność na zdjęciu ≠ w tytule", "niezgodnosc_typu": "⚠️ typ na zdjęciu ≠ w tytule",
    "niezgodnosc_kondycji": "⚠️ kondycja na zdjęciu ≠ w opisie", "niezgodnosc_godzin": "⚠️ godziny na zdjęciu ≠ w opisie",
    "slaba_karta": "karta słabsza niż GTX 1060", "stary_tani": "stary i bardzo tani", "karta_koparkowa": "karta koparkowa",
    "karta_laptopowa": "moduł z laptopa (MXM)", "cyrylica_w_tytule": "cyrylica w tytule", "handlarz": "handlarz / gotowiec",
    "niekompletny": "niekompletny", "maly_zysk": "mały zysk w zł", "za_drogi": "powyżej limitu ceny",
    "podejrzana_recznie": "podejrzana (oznaczona ręcznie)",
    **{k: v for k, v in AI_STATUS.items()},
}
COND_SHORT = {"Nowe": "nowy", "Używane": "używany", "Uszkodzone": "uszkodzony"}
ROW_H = 30                                   # wysokość wiersza w tabelach (gęsto, ale czytelnie)


_CFG: dict = {"mt": None, "v": None}


def cfg() -> dict:
    """config.yaml – parsowany ponownie tylko po zmianie pliku (Z-5.2: YAML przy każdym `pref_city()` to ~40 ms,
    kilka razy na przebieg). Kopia, żeby nikt nie zmienił wspólnej wersji."""
    import copy
    try:
        mt = CONFIG_PATH.stat().st_mtime_ns
    except OSError:
        return load_config()
    if _CFG["mt"] != mt:
        _CFG.update(mt=mt, v=load_config())
    return copy.deepcopy(_CFG["v"])


def pref_city() -> str:
    return ((cfg().get("preferencje") or {}).get("miasto") or "Warszawa").strip()


def dzial(p: str) -> str:
    u = PROFILE_UI.get(p)
    return f"{u['icon']} {u['name']}" if u else p


NBSP = "\u00a0"                                # spacja niełamiąca: „1 799 zł” nie łamie się na „1 799 / zł”


def zl(v) -> str:
    """1799 -> „1 799 zł” (spacje niełamiące – tysiące i przed „zł”), brak -> „—”."""
    return f"{v:,.0f} zł".replace(",", NBSP).replace(" ", NBSP) if v is not None and pd.notna(v) else "—"


def zl_signed(v) -> str:
    """Zarobek: „+1 495 zł” / „−24 zł” (prawdziwy minus, spacje niełamiące)."""
    return "—" if v is None or pd.isna(v) else (f"{v:+,.0f} zł".replace(",", NBSP).replace(" ", NBSP)
                                                .replace("-", "−"))


def liczba(v) -> str:
    """43908 -> „43 908” (spacja niełamiąca), brak -> „—”."""
    return "—" if v is None or pd.isna(v) else f"{v:,.0f}".replace(",", NBSP)


def pct(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:+.0f}%".replace("-", "−")


def days(v) -> str:
    if v is None or pd.isna(v):
        return "—"
    return (f"{v:.0f} d" if float(v).is_integer() or v >= 10 else f"{v:.1f} d").replace(".", ",")


def photo_url(link, size="640x480") -> str | None:
    if not isinstance(link, str):
        return None
    w, h = size.split("x")
    return link.replace("{width}", w).replace("{height}", h)


# ---------------- wygląd ----------------
def dark() -> bool:
    """Ciemny motyw u tej osoby (Streamlit zgaduje z tła; tuż po zmianie motywu bywa nieaktualne przez 1 przebieg)."""
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def colors() -> dict:
    """Kolory dla tabel (pandas Styler nie zna zmiennych CSS) – te same co w config.toml."""
    if dark():
        return {"good": "#34D399", "warn": "#FF9A52", "bad": "#FF6B6B", "blue": "#7DB4FF", "muted": "#A9B2C1", "vinted": "#5FD4C9"}
    return {"good": "#047857", "warn": "#B4470B", "bad": "#B42318", "blue": "#1D4ED8", "muted": "#4B5363", "vinted": "#08746E"}


# ---------------- MOTYW (jeden dla całej strony, projekt Claude Design „Radar OLX – nowe menu”, 28.11) ----------------
# Czcionki: Inter (tekst), Space Grotesk (nagłówki, duże liczby), JetBrains Mono (ceny, kody) – ładowane przez
# .streamlit/config.toml. Kolory: tokeny niżej (jasny/ciemny z TOKENY) + semantyczne liczone od currentColor.
TOKENY = {
    # acc #2A58D6 (było #3B6BF5): biały na akcencie 6,1:1, akcent na białym/jasnym tle ≥ 5,4:1 (wybrane chipy, zakładki)
    "light": {"acc": "#2A58D6", "acc2": "#1D3FAF", "card": "#FFFFFF", "soft": "#F1F3F6", "line": "#E4E7EC",
              # muted: ≥ 6,7:1 na kartach i torach przełączników (Z-3.3, było #5B6472 – stany „niewybrane” 4,3:1)
              "line2": "#D3D8E0", "ink": "#111827", "muted": "#4B5363", "shadow": "0 1px 2px rgba(16,24,40,.06)",
              "on-acc": "#FFFFFF", "sel": "#FFFFFF", "tab": "#1D3FAF"},
    "dark": {"acc": "#6E9BFF", "acc2": "#C9D8FF", "card": "#12161D", "soft": "#161B22", "line": "#262C37",
             "line2": "#343B48", "ink": "#EEF1F5", "muted": "#A9B2C1", "shadow": "0 1px 2px rgba(0,0,0,.4)",
             # ciemny: tekst na akcencie = tło strony (7,2:1 zamiast białego 2,7:1), wybrane okno wyraźnie jaśniejsze
             # od toru (#434E64 na #161B22 ≈ 2,1:1; było #2A3140 ≈ 1,35:1), tekst na nim 7,4:1
             "on-acc": "#0B0E13", "sel": "#434E64", "tab": "#6E9BFF"},
}


def _tokeny_css() -> str:
    t = TOKENY["dark" if dark() else "light"]
    return ("<style>:root{" + ";".join(f"--{k}:{v}" for k, v in t.items())
            + ";--acc-soft:color-mix(in srgb,var(--acc) 14%,transparent)}</style>")


CSS = """<style>
:root{--good:color-mix(in srgb,#1E9E57 74%,currentColor);
--warn:color-mix(in srgb,#D9620F 76%,currentColor);--bad:color-mix(in srgb,#D63B3B 76%,currentColor);
--blue:color-mix(in srgb,#3B7BEA 76%,currentColor);--mono:'JetBrains Mono',ui-monospace,Consolas,monospace;
--body:Inter,'Segoe UI',system-ui,sans-serif;--head:'Space Grotesk',Inter,'Segoe UI',system-ui,sans-serif;
--r-s:10px;--r-m:12px;--r-l:16px}

/* typografia */
html,body,[data-testid="stApp"],[data-testid="stSidebar"],button,input,textarea,select{font-family:var(--body);
  -webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale;font-feature-settings:"cv11","ss03"}
h1,h2,h3,h4,h5,h6,[data-testid="stHeading"] *,[data-testid="stMarkdownContainer"] :is(h1,h2,h3,h4){font-family:var(--head) !important;
  letter-spacing:-.015em;font-weight:700 !important;line-height:1.2}
[data-testid="stMarkdownContainer"] h2{font-size:1.45rem}
[data-testid="stMarkdownContainer"] h3{font-size:1.15rem}
[data-testid="stMarkdownContainer"] :is(p,li){line-height:1.55}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{color:var(--muted) !important;font-size:12.5px;line-height:1.5}
code,pre,kbd,[data-testid="stCode"] *{font-family:var(--mono) !important}
:not(pre)>code{font-size:.86em;padding:1px 6px;border-radius:6px;background:var(--soft);color:inherit;border:1px solid var(--line)}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline;text-underline-offset:3px}
::selection{background:var(--acc-soft)}
hr,[data-testid="stDivider"] hr{border-color:var(--line) !important;margin:.9rem 0}
*{scrollbar-width:thin;scrollbar-color:var(--line2) transparent}

/* układ */
[data-testid="stMainBlockContainer"]{padding:3.4rem 1.6rem 2.4rem;max-width:none}
[data-testid="stVerticalBlock"]{gap:.65rem}

/* przyciski */
[data-testid^="stBaseButton-"]:not([data-testid="stBaseButton-tertiary"]):not([data-testid*="Nav"]):not([data-testid*="Header"]){
  border-radius:var(--r-m) !important;font-weight:600 !important;min-height:40px;box-shadow:none !important;transition:background .15s,border-color .15s}
[data-testid^="stBaseButton-"] p{font-weight:600 !important}
[data-testid="stBaseButton-secondary"],[data-testid="stBaseButton-secondaryFormSubmit"]{border-color:var(--line2) !important}
[data-testid="stBaseButton-secondary"]:hover,[data-testid="stBaseButton-secondaryFormSubmit"]:hover{border-color:var(--acc) !important;color:var(--acc) !important}
[data-testid="stLinkButton"] a,[data-testid="stDownloadButton"] button{border-radius:var(--r-m) !important;font-weight:600}
[data-testid="stButtonGroup"] button{border-radius:var(--r-s) !important;font-weight:600 !important}

/* pola */
[data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="textarea"],[data-baseweb="select"]>div,
[data-testid="stNumberInputContainer"],[data-testid="stDateInputField"]{border-radius:var(--r-m) !important}
[data-baseweb="input"]:focus-within,[data-baseweb="select"]>div:focus-within,[data-baseweb="textarea"]:focus-within{
  border-color:var(--acc) !important;box-shadow:0 0 0 3px var(--acc-soft) !important}
[data-testid="stWidgetLabel"] p{font-weight:600;font-size:13px}
[data-baseweb="tag"]{border-radius:8px !important;font-weight:600}
[data-baseweb="popover"] ul,[data-baseweb="menu"]{border-radius:var(--r-m) !important}

/* zakładki */
[data-testid="stTabs"] [role="tablist"]{gap:2px;border-bottom:1px solid var(--line)}
/* Streamlit 1.66: zakładka to div role=tab data-testid=stTab (react-aria), nie button – poprawka po weryfikacji 4.
   UWAGA: w CSS dla st.html bez nawiasów kątowych (DOMPurify wycina wtedy cały blok style). */
/* poprawka po weryfikacji 5: padding 12 -> 8 px, żeby 9 zakładek Strefy testowej mieściło się na PC 1440 */
[data-testid="stTab"]{font-weight:600;padding:0 8px !important;border-radius:var(--r-s) var(--r-s) 0 0}
[data-testid="stTab"] p{font-weight:600;font-size:14px}
[data-testid="stTab"]:hover{background:var(--soft)}

/* rozwijane, ramki, popover */
[data-testid="stExpander"] details{border-radius:var(--r-l) !important;border-color:var(--line) !important;background:var(--card)}
[data-testid="stExpander"] summary{font-weight:600;padding:12px 14px}
[data-testid="stExpander"] summary:hover{color:var(--acc)}
[data-testid="stForm"]{border-radius:var(--r-l);border-color:var(--line)}
[data-testid="stPopoverBody"]{border-radius:var(--r-l) !important}

/* kafelki liczb */
[data-testid="stMetric"]{background:var(--card);border:1px solid var(--line);border-radius:var(--r-l);padding:12px 14px;box-shadow:var(--shadow)}
[data-testid="stMetricLabel"] p{font-size:12.5px;font-weight:500;color:var(--muted)}
[data-testid="stMetricValue"]{font-family:var(--head);font-weight:700;font-size:1.45rem;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
[data-testid="stMetricDelta"]{font-family:var(--mono);font-size:12px}

/* komunikaty, tabele, wykresy, kod */
[data-testid="stAlertContainer"],[data-testid="stAlert"]>div{border-radius:var(--r-l) !important}
[data-testid="stToast"]{border-radius:var(--r-l) !important}
[data-testid="stDataFrame"],[data-testid="stDataFrameResizable"],[data-testid="stTable"]{border-radius:var(--r-m);overflow:hidden}
[data-testid="stCode"] pre{border-radius:var(--r-m) !important;border:1px solid var(--line)}
[data-testid="stMarkdownContainer"] table{border-collapse:collapse;font-size:13px;width:100%}
[data-testid="stMarkdownContainer"] th{font-weight:600;font-size:12px;color:var(--muted);text-align:left;border:0;border-bottom:1px solid var(--line);padding:6px 10px 6px 0;background:none}
[data-testid="stMarkdownContainer"] td{border:0;border-bottom:1px solid var(--line);padding:6px 10px 6px 0;vertical-align:top}

/* stany „niewybrane” (chipy, przełączniki, zakładki) i komentarze w kodzie: --muted ≥ 4,5:1 (Z-3.3, GL-06, UP-02) */
[data-testid="stButtonGroup"] button:not([data-selected]) p{color:var(--muted)}
[data-testid="stTab"]:not([data-selected]) p{color:var(--muted)}
/* stany „wybrane” w akcencie (weryfikacja etapu 3): tekst wybranego chipu/przełącznika ciemniejszym (jasny) albo
   jaśniejszym (ciemny) odcieniem akcentu – ≥ 7:1 na jego podświetleniu; wypełnione akcentem mają własne reguły niżej */
[data-testid="stButtonGroup"] button[data-selected] p{color:var(--acc2)}
/* wybrana zakładka: --tab (jasny #1D3FAF ≥ 9:1, ciemny #6E9BFF ≈ 7:1 – jak pigułka „Wszystkie”); Streamlit barwi ją
   primaryColor (ciemny #2F5FE0 = 3,4:1), więc nadpisujemy tekst, hover i podkreślenie */
[data-testid="stTab"]:is([data-selected],[data-hovered],[data-focus-visible]),[data-testid="stTab"]:is([data-selected],[data-hovered]) p{color:var(--tab) !important}
[data-testid="stTab"][data-selected] .react-aria-SelectionIndicator{background-color:var(--tab) !important}
[data-testid="stCode"] :is(.comment,.token.comment,.hljs-comment,.prolog,.doctype,.cdata){color:var(--muted) !important;
  font-style:italic}

/* własne elementy panelu */
/* nagłówek-karta (hero) + pasek okna i działów – projekt „Swieze-Naglowek” */
.hx{position:relative;overflow:hidden;display:flex;flex-wrap:wrap;align-items:center;gap:16px 28px;padding:18px 22px;
  border:1px solid var(--line);border-radius:var(--r-l);box-shadow:var(--shadow);
  background:linear-gradient(120deg,var(--card) 0%,var(--card) 52%,color-mix(in srgb,var(--acc) 10%,var(--card)) 100%)}
.hx-t{display:flex;flex-direction:column;gap:5px;min-width:240px;flex:1}
.hx-e{display:inline-flex;align-items:center;gap:8px;font-size:11.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--good)}
.hx-e.old{color:var(--warn)}.hx-e.bad{color:var(--bad)}
.hx-dot{width:8px;height:8px;border-radius:50%;background:currentColor;box-shadow:0 0 0 4px color-mix(in srgb,currentColor 18%,transparent)}
.hx-h{font-family:var(--head);font-size:29px;font-weight:700;letter-spacing:-.025em;line-height:1.15}
.hx-s{font-size:13px;color:var(--muted)}.hx-s b{color:var(--ink)}
.hx-kp{display:grid;grid-template-columns:repeat(4,minmax(112px,1fr));gap:10px}
.hx-k{border-radius:var(--r-m);padding:10px 14px;display:flex;flex-direction:column;gap:2px;background:var(--soft)}
.hx-k b{font-family:var(--body);font-variant-numeric:tabular-nums;font-size:21px;font-weight:600;letter-spacing:-.02em;white-space:nowrap}
.hx-k span{font-size:11.5px;color:var(--muted);font-weight:500}
.hx-k.zy{background:color-mix(in srgb,#1E9E57 12%,var(--card))}.hx-k.zy b{color:var(--good)}
.hx-k.top{background:color-mix(in srgb,#F59E0B 14%,var(--card))}.hx-k.top b{color:var(--warn)}
.hx-k.ak{background:var(--acc-soft)}.hx-k.ak b{color:var(--acc)}
a.hx-k{color:inherit !important;text-decoration:none !important;outline:1px solid transparent;transition:outline-color .15s}
a.hx-k:hover{outline-color:var(--acc)}
.st-key-hx_bar0,.st-key-hx_bar,.st-key-hx_bar2{gap:10px 14px !important;align-items:center;flex-wrap:wrap}
.hx-l{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
/* okno czasu: tor jak w iOS */
:is(.st-key-sw_okno,.st-key-of_okno) [data-testid="stButtonGroup"]>div{background:var(--soft);border:1px solid var(--line);
  padding:3px;border-radius:12px;gap:2px !important;flex-wrap:nowrap !important}
:is(.st-key-sw_okno,.st-key-of_okno) button{border:0 !important;background:transparent !important;border-radius:9px !important;
  min-height:30px !important;padding:0 14px !important;box-shadow:none !important}
:is(.st-key-sw_okno,.st-key-of_okno) button p{color:var(--muted) !important;font-weight:600 !important;font-size:12.5px !important}
:is(.st-key-sw_okno,.st-key-of_okno) button[data-selected]{background:var(--sel) !important;
  box-shadow:0 1px 3px rgba(16,24,40,.14) !important}
:is(.st-key-sw_okno,.st-key-of_okno) button[data-selected] p{color:var(--ink) !important}
/* działy: chipy z licznikiem w plakietce */
.st-key-profil_bar [data-testid="stButtonGroup"]>div{gap:6px !important}
.st-key-profil_bar button{border-radius:99px !important;border:1px solid var(--line) !important;background:var(--card) !important;
  min-height:34px !important;padding:0 6px 0 12px !important;box-shadow:none !important}
.st-key-profil_bar button:hover{border-color:var(--acc) !important}
.st-key-profil_bar button p{font-weight:600 !important;font-size:12.5px !important;color:var(--ink) !important}
.st-key-profil_bar button code{font:600 11.5px var(--mono) !important;padding:2px 7px !important;margin-left:4px;border-radius:99px !important;
  border:0 !important;background:var(--soft) !important;color:var(--muted) !important}
.st-key-profil_bar button[data-selected]{background:var(--acc) !important;border-color:var(--acc) !important;
  box-shadow:0 2px 8px color-mix(in srgb,var(--acc) 35%,transparent) !important}
.st-key-profil_bar button[data-selected] p{color:var(--on-acc) !important}
.st-key-profil_bar button[data-selected] code{background:color-mix(in srgb,var(--on-acc) 22%,transparent) !important;color:var(--on-acc) !important}
/* grupy w dziale i widok Grupami/Lista: wybrany = wypełnienie akcentem (Streamlit 1.66: data-selected) */
:is([class*="st-key-sw_grp_"],[class*="st-key-of_grp_"],.st-key-sw_widok,.st-key-of_widok) button[data-selected]{
  background:var(--acc) !important;border-color:var(--acc) !important}
:is([class*="st-key-sw_grp_"],[class*="st-key-of_grp_"],.st-key-sw_widok,.st-key-of_widok) button[data-selected] p{color:var(--on-acc) !important}
.rh{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 14px;margin-bottom:2px}
.rh .t{font-family:var(--head);font-size:22px;font-weight:700;letter-spacing:-.02em}
.rh .s{font-size:13px;color:var(--muted)}
.rh .u{margin-left:auto;font-size:12.5px;color:var(--muted);display:inline-flex;align-items:center;gap:6px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--good);display:inline-block}
.dot.old{background:var(--bad)}
.sec{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
.meta{font-size:12.5px;color:var(--muted)}
.ttl{font-family:var(--head);font-size:16px;font-weight:600;line-height:1.35;margin:2px 0 4px;letter-spacing:-.01em}
.pr{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 12px}
.pr .p{font-family:var(--mono);font-size:21px;font-weight:600}
.mono{font-family:var(--mono);font-variant-numeric:tabular-nums}
.g{color:var(--good)}.w{color:var(--warn)}.b{color:var(--bad)}.m{color:var(--muted)}.bl{color:var(--blue)}
.kv{display:grid;grid-template-columns:max-content minmax(0,1fr) max-content minmax(0,1fr);gap:3px 12px;margin:0;font-size:13px}
.kv.one{grid-template-columns:max-content minmax(0,1fr)}
.kv dt{color:var(--muted);white-space:nowrap}.kv dd{margin:0;min-width:0;overflow-wrap:anywhere}
.tb{width:100%;border-collapse:collapse;font-size:13px;margin:0}
.tb th{font-weight:600;font-size:12px;color:var(--muted);text-align:left;padding:2px 8px 4px 0;border:0;background:none}
.tb td{padding:4px 8px 4px 0;border:0;border-top:1px solid var(--line);vertical-align:top;background:none}
.tb .n{text-align:right;font-family:var(--mono);white-space:nowrap;padding-right:0}
.tb tr.sum td{font-weight:600}
.ls{margin:2px 0 6px;padding-left:18px;font-size:13px;line-height:1.5}
.vd{font-family:var(--head);font-weight:700;letter-spacing:.01em}
.note{font-size:12.5px;margin:4px 0 0}
</style>"""


def connect():
    return sqlite3.connect(f"file:{DB}?mode=ro", uri=True)


@st.cache_resource
def _ensure_schema() -> None:
    """Brakujące tabele/kolumny (nowsza wersja bota) – raz na uruchomienie panelu."""
    try:
        dbmod.connect(DB).close()
    except sqlite3.Error:
        pass                                        # baza tylko do odczytu (wersja www) – ma już schemat


def _ua_telefon() -> bool:
    try:
        ua = (st.context.headers.get("user-agent") or "").lower()
    except Exception:                                # noqa: BLE001
        return False
    return any(x in ua for x in ("iphone", "android", "mobile", "ipod")) and "ipad" not in ua


def telefon() -> bool:
    """Wąski ekran (telefon): nagłówek przeglądarki albo szerokość okna < 700 px (sprawdzana raz na sesję skryptem,
    który dokleja ?tel=1 do adresu). Na telefonie oferty są listą zamiast tabeli, filtry pod jednym przyciskiem."""
    return bool(st.session_state.get("_tel")) or _ua_telefon()


def _sprawdz_szerokosc() -> None:
    qp = st.query_params
    if qp.get("tel") is not None:
        st.session_state["_tel"] = qp.get("tel") == "1"
        qp.pop("tel", None)
    if "_tel" in st.session_state or _ua_telefon() or st.session_state.get("_tel_js"):
        return
    st.session_state["_tel_js"] = True
    rk = st.session_state.get("_rk") or ""
    js = ("var w=window.parent;try{if(w.innerWidth<700){var u=new URL(w.location.href);if(!u.searchParams.has('tel')){"
          "u.searchParams.set('tel','1');%s w.location.replace(u.toString());}}}catch(e){}"
          % (f"u.searchParams.set('rk','{rk}');" if rk else ""))
    kod = f"<script>(function(){{{js}}})();</script>"
    if hasattr(st, "iframe"):
        st.iframe(kod, height=1)


def _grupy_duplikatow(p: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """(id grupy, sprzedawca) dla każdego wiersza: ten sam sprzedawca + tytuł z ceną ±2% (229 i 230 zł to jedna oferta)
    albo długi, szczegółowy tytuł (≥ 30 znaków) + ta sama cena z dowolnego konta (sieci kont z jedną ofertą)."""
    kto = p["seller_id"].astype("string") if "seller_id" in p else pd.Series(pd.NA, index=p.index, dtype="string")
    if "seller_name" in p:
        kto = kto.fillna(p["seller_name"].astype("string"))
    kto = kto.fillna("#" + p.index.to_series().astype("string"))     # bez sprzedawcy: nie łączymy po sprzedawcy
    if "zrodlo" in p:                                # konto Vinted 77 to nie konto OLX 77 (osobne numeracje)
        kto = kto.where(p["zrodlo"].ne("vinted"), "v:" + kto)
    tyt = p.title.fillna("").str.lower().str.replace(r"[^0-9a-ząćęłńóśźż]+", " ", regex=True).str.strip()
    cena = pd.to_numeric(p.price, errors="coerce").fillna(-1.0)
    o = pd.DataFrame({"kto": kto, "tyt": tyt, "c": cena}).sort_values(["kto", "tyt", "c"])
    nowa = (o.kto != o.kto.shift()) | (o.tyt != o.tyt.shift()) | (o.c > o.c.shift() * 1.02 + 0.5)
    c1 = nowa.cumsum().reindex(p.index)
    g = c1.copy()
    # poprawka po weryfikacji 4 (prawie-duplikaty): ten sam sprzedawca, cena ±2%, a tytuł jeden zawiera drugi albo
    # jest bardzo podobny (≥ 0,9) – np. 849 i 850 zł z dopiskiem w tytule. Porównujemy tylko sąsiadów w kolejności
    # (sprzedawca, cena), krótkie tytuły (< 20 znaków) nigdy – „Dysk 512GB” i „Dysk 512GB Samsung” to różne rzeczy.
    o2 = o.sort_values(["kto", "c"])
    t2, k2_, c2 = o2.tyt.tolist(), o2.kto.tolist(), o2.c.tolist()
    lacz = [False] + [k2_[i] == k2_[i - 1] and c2[i - 1] > 0 and c2[i] <= c2[i - 1] * 1.02 + 0.5
                      and t2[i] != t2[i - 1] and _podobne(t2[i], t2[i - 1]) for i in range(1, len(t2))]
    if any(lacz):
        c3 = (~pd.Series(lacz, index=o2.index)).cumsum().reindex(p.index)
        for _ in range(2):
            g = g.groupby(c3).transform("min")
            g = g.groupby(c1).transform("min")
    dlugi = tyt.str.len() >= 30
    if dlugi.any():                                  # łączenie kont: dwa przejścia wystarczą (grupy są małe)
        k2 = tyt[dlugi] + "|" + cena[dlugi].round().astype("string")
        c0 = g.copy()
        for _ in range(2):
            g.loc[dlugi] = g[dlugi].groupby(k2).transform("min")
            g = g.groupby(c0).transform("min")
    return g, kto


_LICZBY = re.compile(r"\d+")


_GRUPY: dict = {}


def _grupy_pamiec(p: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """_grupy_duplikatow z pamięcią (Z-5.2): klucz = skrót treści (indeks, sprzedawca, tytuł, cena) – ta sama pula przy
    kolejnym kliknięciu (np. „Wszystkie”, ~20 tys. ofert) nie jest grupowana od nowa (~0,7 s -> ~0,05 s)."""
    kol = [c for c in ("seller_id", "seller_name", "title", "price", "zrodlo") if c in p]
    try:
        klucz = (len(p), int(pd.util.hash_pandas_object(p[kol], index=True).sum()))
    except TypeError:
        return _grupy_duplikatow(p)
    if klucz not in _GRUPY:
        if len(_GRUPY) >= 4:                             # pamięć serwera: najwyżej 4 ostatnie pule (było 16)
            _GRUPY.pop(next(iter(_GRUPY)))
        _GRUPY[klucz] = _grupy_duplikatow(p)
    g, kto = _GRUPY[klucz]                           # skrót nie zależy od kolejności wierszy -> ułożenie jak w `p`
    return g.reindex(p.index), kto.reindex(p.index)


def _podobne(a: str, b: str) -> bool:
    """Prawie ten sam tytuł (po normalizacji): krótszy ≥ 20 znaków zawarty w dłuższym i te same liczby w obu
    („sprzedam kartę graficzną” / „witam sprzedam kartę graficzną” – tak; „…hynix” / „…hynix #47”, „GTX750 2GB” /
    „4GB”, „Samsung” / „Micron” – nie: samo podobieństwo liter łączyło różne sztuki)."""
    if min(len(a), len(b)) < 20 or not (a in b or b in a):
        return False
    return set(_LICZBY.findall(a)) == set(_LICZBY.findall(b))


def bez_duplikatow(d: pd.DataFrame, pula: pd.DataFrame | None = None, ukryj: bool = False) -> pd.DataFrame:
    """Ta sama oferta wystawiona wiele razy -> jeden wiersz: pierwszy w kolejności ramki (sortowanie z priorytetem
    Warszawa / Przesyłka OLX). Z-4.5 (DA-12): flagi WSZYSTKICH kopii (także ukrytych z `pula`) – najgorsza wygrywa
    (werdykt AI, ryzyka), etykieta „ta sama oferta z N kont” (różni sprzedawcy) albo „×N u sprzedawcy” w kolumnach
    `dup` (krótko: „👥N” / „×N”) i `dup_opis` – tytuł bez zmian.
    ukryj=True: grupa, która po połączeniu flag jest „ukryta” (C.ukryte), znika. Kolumna kopii = ile ogłoszeń."""
    if d is None or d.empty or "title" not in d or "price" not in d:
        return d
    pula = d if pula is None else pd.concat([d, pula[~pula.index.isin(d.index)]])
    g, kto = _grupy_pamiec(pula)
    rozm = g.map(g.value_counts())
    out = d.assign(_g=g.reindex(d.index).values).drop_duplicates("_g", keep="first")
    out = out.assign(kopii=rozm.reindex(out.index).values, dup="", dup_opis="")
    wiele = out.kopii > 1
    if wiele.any():
        out = out.copy()
        gw = out.loc[wiele, "_g"]
        w_puli = pula[g.isin(set(gw))]
        gp = g[w_puli.index]
        kont = kto[w_puli.index].groupby(gp).nunique()
        if "fl" in out:
            fl = w_puli.fl.groupby(gp).agg(lambda xs: sorted(set().union(*map(set, xs))))
            out.loc[wiele, "fl"] = gw.map(fl).values
            try:                                     # werdykt od nowa z połączonymi flagami
                out.loc[wiele, "werdykt_ui"] = werdykt_ui(out.loc[wiele]).values
            except (AttributeError, KeyError):
                pass
        n_k = gw.map(kont)
        # poprawka po weryfikacji 4: dopisek osobno (nie na końcu tytułu, który tabela ucina) – „dup” = krótka ikona
        # w kolumnie „Kopie” (komputer), „dup_opis” = linia meta karty na telefonie i dymek
        kk_, nn_ = n_k.astype(int).tolist(), out.loc[wiele, "kopii"].astype(int).tolist()
        out.loc[wiele, "dup"] = [f"👥{k}" if k > 1 else f"×{n}" for k, n in zip(kk_, nn_)]
        out.loc[wiele, "dup_opis"] = [f"ta sama oferta z {k} kont" if k > 1 else f"×{n} u sprzedawcy"
                                      for k, n in zip(kk_, nn_)]
    out = out.drop(columns="_g")
    if ukryj and "fl" in out:
        out = out[~ukryte(out)]
    return out


ZRODLA = ["Mix", "OLX", "Vinted"]


def zrodlo_bar(key: str, gdzie=None) -> str:
    """Etap 3: przełącznik źródła ogłoszeń – Mix (oba) / tylko OLX / tylko Vinted. Wybór wspólny dla stron ofert
    (Świeże, Wszystkie, Szukaj): pamiętany w sesji pod „zrodlo_wybor”."""
    ss = st.session_state
    if ss.get(key) is None:
        ss[key] = ss.get("zrodlo_wybor", "Mix")
    (gdzie or st).segmented_control("Źródło", ZRODLA, key=key, label_visibility="collapsed", width="content",
                                    on_change=lambda: ss.__setitem__("zrodlo_wybor", ss.get(key) or "Mix"),
                                    help="Mix = OLX i Vinted razem (Vinted: znak V i tytuł w kolorze Vinted)")
    return ss.get(key) or "Mix"


def filtr_zrodla(df: pd.DataFrame, wybor: str) -> pd.DataFrame:
    if wybor == "Mix" or "zrodlo" not in df:
        return df
    return df[df.zrodlo == wybor.lower()]


def znak_zrodla(d: pd.DataFrame) -> pd.Series:
    """Kolumna „zr” tabel w trybie Mix: „V” przy ofertach z Vinted, pusto przy OLX."""
    return pd.Series(np.where(d.zrodlo.eq("vinted"), "V", ""), index=d.index) if "zrodlo" in d else pd.Series("", index=d.index)


def znaczek_vinted() -> str:
    """Mały napis „Vinted” (karty, lista na telefonie) – subtelnie, w kolorze Vinted."""
    return (f'<span style="color:{colors()["vinted"]};font-weight:700;font-size:.85em;letter-spacing:.02em;'
            f'margin-right:6px">Vinted</span>')


def dost_ikona(d: pd.DataFrame) -> pd.Series:
    """Dostawa w tabelach samą ikoną (Z-3.7, SZ-05): 📦 Przesyłka OLX · 📍 moje miasto · odbiór (miasto obok).
    Liczone przy rysowaniu – wspólna ramka ofert w pamięci serwera zostaje bez zmian."""
    return pd.Series(np.where(d.przesylka, "📦", np.where(d.lokalnie, "📍", "odbiór")), index=d.index)


def kolumny(pelne: list, telefon_: list) -> list:
    """Zestaw kolumn tabeli: na telefonie skrócony (tylko te z pełnej listy)."""
    return [c for c in telefon_ if c in pelne] if telefon() else pelne


# Wszystkie tabele (44 miejsca): puste pola „—” zamiast „None”/„nan” – Styler globalnie, zwykłe tabele przez nakładkę
pd.set_option("styler.format.na_rep", "—")


def _bez_none(data):
    if not isinstance(data, pd.DataFrame) or data.empty:
        return data
    obj = [c for c in data.columns if data[c].dtype == object and data[c].isna().any()]
    if not obj:
        return data
    data = data.copy()
    for c in obj:
        v = data[c].dropna().astype(str)
        if len(v) and v.str.match(r"^(https?:|/|data:)").any():     # linki i obrazki: pusto zamiast „None”
            data[c] = data[c].where(data[c].notna(), "")
            continue
        data[c] = data[c].where(data[c].notna(), "—")
    return data


def _nakladka_tabel() -> None:
    from streamlit.delta_generator import DeltaGenerator
    if getattr(DeltaGenerator.dataframe, "_radar", False):
        return
    org = DeltaGenerator.dataframe

    def dataframe(self, data=None, *a, **k):
        k.setdefault("placeholder", "—")            # puste komórki liczbowe: „—” zamiast „None” (GL-01, Z-3.1)
        return org(self, _bez_none(data), *a, **k)
    dataframe._radar = True
    DeltaGenerator.dataframe = dataframe
    st.dataframe = lambda *a, **k: dataframe(st._main, *a, **k)


_nakladka_tabel()

MOBILE_CSS = """<style>
@media (max-width: 640px){
  /* układ: mniej marginesów, niższy pasek u góry */
  /* góra: miejsce na pasek Streamlit (Fork/GitHub), dół: na pływające ikonki Streamlit Cloud */
  [data-testid="stMainBlockContainer"]{padding:4.2rem .75rem 7rem !important}
  [data-testid="stVerticalBlock"]{gap:.5rem !important}
  .hx{padding:14px;gap:12px}.hx-h{font-size:23px}.hx-t{min-width:0}.hx-e{font-size:10.5px;letter-spacing:.02em}
  .hx-kp{grid-template-columns:repeat(2,1fr);width:100%;gap:8px}.hx-k{padding:8px 12px}.hx-k b{font-size:17px}
  .hx-l{display:none}
  .rh{gap:0 10px}.rh .t{font-size:20px}.rh .s{font-size:12px;width:100%;line-height:1.4}.rh .u{margin-left:0;font-size:11.5px}
  h2,[data-testid="stMarkdownContainer"] h2{font-size:1.15rem !important}
  h3,[data-testid="stMarkdownContainer"] h3{font-size:1rem !important}
  [data-testid="stMarkdownContainer"] p{font-size:14px}
  [data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{font-size:12px}
  /* chipy (działy, okno czasu, grupy, zakładki statusów): jeden rząd przewijany w bok */
  [data-testid="stButtonGroup"]>div{flex-wrap:nowrap !important;overflow-x:auto;scrollbar-width:none;
    -webkit-overflow-scrolling:touch;padding-bottom:2px}
  [data-testid="stButtonGroup"]>div::-webkit-scrollbar{display:none}
  /* pasek działów przewijany w bok: wygaszony prawy koniec = „jest więcej” (SW-16) */
  .st-key-profil_bar [data-testid="stButtonGroup"]>div{-webkit-mask-image:linear-gradient(to right,#000 82%,transparent);
    mask-image:linear-gradient(to right,#000 82%,transparent);padding-right:40px}
  /* nagłówek-karta: kafle jako jedna linia tekstu (Z-3.6, SW-15) */
  .hx-kl{font-size:13px;color:var(--muted);line-height:1.5;width:100%}
  .hx-kl b{font-family:var(--body);font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;color:var(--ink)}.hx-kl .zy{color:var(--good)}.hx-kl .top{color:var(--warn)}
  .hx-kl a{color:inherit !important;text-decoration:underline;text-underline-offset:3px}
  [data-testid="stButtonGroup"] button{flex:0 0 auto !important;min-height:44px !important;padding:0 12px !important;
    white-space:nowrap;max-width:78vw}
  [data-testid="stButtonGroup"] button p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  [data-testid="stButtonGroup"] button p{font-size:13px !important}
  /* pola: cel dotykowy ≥ 44 px (Z-3.4, GL-07), bez −/+ przy liczbach */
  [data-baseweb="select"]>div,[data-baseweb="input"],[data-testid="stNumberInputContainer"]{min-height:44px !important}
  [data-baseweb="select"]>div{align-items:center}
  /* poprawka po weryfikacji etapu 3: wysokość mają same elementy (input, przycisk, summary, zakładka), nie tylko ramki */
  [data-baseweb="input"] input,[data-baseweb="base-input"] input,[data-testid="stNumberInputContainer"] input,
    [data-baseweb="select"] input{min-height:44px !important;box-sizing:border-box}
  [data-baseweb="input"] input,[data-baseweb="base-input"] input{height:44px !important}
  [data-baseweb="select"]>div{height:auto !important}
  :is(.stButton,[data-testid="stPopover"],[data-testid="stFormSubmitButton"],[data-testid="stDownloadButton"]) button,
    [data-testid="stLinkButton"] a{min-height:44px !important}
  [data-testid="stExpander"] summary{min-height:44px !important;box-sizing:border-box;display:flex;align-items:center}
  [data-testid="stTab"]{height:auto !important;min-height:44px !important}
  /* poprawka po weryfikacji 4: w 1.66 pole tekstowe i select mają stałe `height` na ramce (overflow:hidden),
     więc min-height na samym polu input nic nie daje – podnosimy samą ramkę */
  [data-testid="stTextInputRootElement"],[data-testid="stSelectbox"] [role="group"],
    [data-testid="stMultiSelect"] [role="group"]{height:auto !important;min-height:44px !important}
  /* poprawka po weryfikacji 5: pomiar łapie samo pole (select 42, Szukaj 31) – ramka 46 px (44 + 2 px obramowania),
     pole wewnątrz wypełnia ramkę i nie ma limitu wysokości */
  [data-baseweb="select"]>div,[data-testid="stTextInputRootElement"]{min-height:46px !important;box-sizing:border-box}
  [data-testid="stTextInputRootElement"] :is([data-baseweb="input"],[data-baseweb="base-input"]){height:auto !important;
    min-height:44px !important}
  [data-baseweb="select"] input,[data-testid="stTextInputRootElement"] input{height:44px !important;max-height:none !important}
  [data-baseweb="select"] svg{min-width:24px}
  /* przełączniki i pola wyboru: cała linia z etykietą klikalna, ≥ 44 px */
  [data-testid="stCheckbox"] label,[data-testid="stToggle"] label{min-height:44px;align-items:center}
  /* okno czasu i działy: wyższe przyciski (tor okna ma 3 px marginesu -> 50 px) */
  :is(.st-key-sw_okno,.st-key-of_okno) button{min-height:44px !important}
  .st-key-profil_bar button{min-height:44px !important}
  /* menu „>>”, „<<” i „⋮” 44×44 */
  :is([data-testid="stExpandSidebarButton"],[data-testid="stSidebarCollapsedControl"] button,
    [data-testid="stSidebarCollapseButton"] button,[data-testid="stMainMenu"] button){min-width:44px !important;
    min-height:44px !important;display:inline-flex;align-items:center;justify-content:center}
  [data-baseweb="select"] div,[data-baseweb="input"] input{font-size:14px !important}
  [data-testid="stNumberInputStepDown"],[data-testid="stNumberInputStepUp"]{display:none !important}
  [data-testid="stWidgetLabel"] p{font-size:12.5px}
  [data-testid="stHorizontalBlock"]{gap:.5rem !important}
  /* kafelki z liczbami po dwa w rzędzie */
  [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]){flex-wrap:wrap !important}
  [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"])>[data-testid="stColumn"]{flex:1 1 calc(50% - .5rem) !important;
    min-width:calc(50% - .5rem) !important;width:calc(50% - .5rem) !important}
  /* Statystyki: kafle 3×2 (Z-3.6) */
  .st-key-st_kafle [data-testid="stHorizontalBlock"]>[data-testid="stColumn"]{flex:1 1 calc(33.3% - .5rem) !important;
    min-width:calc(33.3% - .5rem) !important;width:calc(33.3% - .5rem) !important}
  .st-key-st_kafle [data-testid="stMetric"]{padding:7px 8px}
  .st-key-st_kafle [data-testid="stMetricValue"]{font-size:1rem}
  .st-key-st_kafle [data-testid="stMetricLabel"] p{font-size:11px}
  [data-testid="stMetric"]{padding:8px 10px}
  [data-testid="stMetricLabel"] p{font-size:11.5px}
  [data-testid="stMetricValue"]{font-size:1.1rem}
  /* zakładki, rozwijane, tabele, przyciski */
  [data-testid="stTabs"] [role="tablist"]{overflow-x:auto;flex-wrap:nowrap;scrollbar-width:none}
  [data-testid="stTab"]{padding:0 9px !important;white-space:nowrap}
  [data-testid="stTab"] p{font-size:13px}
  [data-testid="stExpander"] summary{padding:9px 10px;gap:6px}
  [data-testid="stExpander"] summary p{font-size:13.5px;line-height:1.35}
  [data-testid="stExpanderDetails"]{padding:.4rem .4rem .6rem !important}
  [data-testid="stExpanderDetails"] .mb-l{border-radius:10px}
  [data-testid="stExpander"]+[data-testid="stExpander"]{margin-top:2px}
  /* lista ofert: cena i zarobek nigdy nie wchodzą na tytuł */
  .mb-r{gap:8px !important;padding:9px 10px !important}
  .mb-p{min-width:72px}
  .mb-p .c{font-size:13.5px !important}.mb-p .z{font-size:12px !important}
  /* nagłówek strony: nie chowa się pod paskiem, długi opis zawija się */
  .rh{margin-top:.2rem;row-gap:4px}
  .rh .s{overflow-wrap:anywhere}
  /* toggle / checkbox z etykietą: bez nachodzenia na ikonę pomocy */
  [data-testid="stCheckbox"] label,[data-testid="stToggle"] label{gap:8px;flex-wrap:wrap}
  /* podgląd oferty: rachunek i kafelki ciaśniej */
  .pg-wh{flex-wrap:wrap;padding:12px 14px}.pg-r .a{font-size:11px}.pg-r .b{font-size:10.5px}
  .pg-sec{padding:14px}.pg-leg{gap:4px 12px;font-size:12px}
  [data-testid="stDataFrame"],[data-testid="stDataFrameResizable"]{border-radius:10px}
  [data-testid^="stBaseButton-"]:not([data-testid="stBaseButton-tertiary"]){min-height:44px}
  [data-testid="stPopoverBody"]{max-width:calc(100vw - 24px)}
  .ek-strip{gap:4px 12px;padding:9px 11px}.ek-strip span{font-size:11.5px}.ek-strip b{font-size:14px}
  .sz-prod{grid-template-columns:1fr}
  .st-key-sz_q input{font-size:16px !important;min-height:46px}
}
</style>"""


def setup() -> None:
    st.html(CSS + _tokeny_css() + MOBILE_CSS)       # same style -> bez miejsca na stronie
    _sprawdz_szerokosc()
    if not DB.exists():
        st.error("Brak bazy danych. Online: poczekaj na pierwszą kopię z chmury (zakładka Update). Lokalnie: data/olx.db.")
        st.stop()
    _ensure_schema()


# ---------------- menu boczne: imię + motyw ----------------
THEMES = {"☀️ Jasny": "Light", "🌙 Ciemny": "Dark"}


def _theme_script(mode: str, pages) -> str:
    """Ustawia motyw tak samo jak menu ⋮ Streamlit (localStorage, klucz zależny od adresu strony) i przeładowuje.
    Zapisujemy dla wszystkich podstron, bo Streamlit pamięta motyw osobno dla adresu, pod którym otwarto panel."""
    base = (st.get_option("server.baseUrlPath") or "").strip("/")
    paths = set()
    for p in pages:
        path = "/" + "/".join(x for x in (base, getattr(p, "url_path", "")) if x)
        paths |= {path, path.rstrip("/") + "/"}
    return ("<script>(function(){var v=JSON.stringify(%s),ps=%s;ps.push(window.location.pathname);"
            "try{ps.forEach(function(p){window.localStorage.setItem('stActiveTheme-'+p+'-v2',v);});}catch(e){}"
            "window.location.reload();})();</script>") % (json.dumps(mode), json.dumps(sorted(paths)))


def _on_theme() -> None:
    v = st.session_state.get("motyw")
    if v in THEMES:
        st.session_state["_motyw_zmien"] = THEMES[v]


@st.cache_data(ttl=60)
def ai_spent_today() -> float | None:
    from src import sprawdzanie
    try:
        with connect() as c:
            return sprawdzanie.spent_today(c)
    except sqlite3.Error:
        return None


_RADAR_SVG = ('<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
              'stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" '
              'opacity="0.55"/><path d="M12 12 L18.5 5.5"/><circle cx="16" cy="9" r="1.4" fill="currentColor" stroke="none"/></svg>')

_LOGO_J, _LOGO_D = 'url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22%233B6BF5%22%20stroke-width%3D%221.8%22%20stroke-linecap%3D%22round%22%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%229%22/%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%225%22%20opacity%3D%220.55%22/%3E%3Cpath%20d%3D%22M12%2012%20L18.5%205.5%22/%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%229%22%20r%3D%221.4%22%20fill%3D%22%233B6BF5%22%20stroke%3D%22none%22/%3E%3C/svg%3E")', 'url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22%236E9BFF%22%20stroke-width%3D%221.8%22%20stroke-linecap%3D%22round%22%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%229%22/%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%225%22%20opacity%3D%220.55%22/%3E%3Cpath%20d%3D%22M12%2012%20L18.5%205.5%22/%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%229%22%20r%3D%221.4%22%20fill%3D%22%236E9BFF%22%20stroke%3D%22none%22/%3E%3C/svg%3E")'


# Menu boczne wg projektu „Radar OLX – nowe menu” (Claude Design, 28.11): logo, kafelek świeżości danych, sekcje z ikonami,
# na dole motyw, koszt AI i wyloguj. Kolory z motywu Streamlit (config.toml) + zmienne poniżej (jasny/ciemny).
SIDEBAR_CSS = """<style>
[data-testid="stSidebarNav"]{display:none}
[data-testid="stSidebarUserContent"]{padding-top:1.1rem}
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"]{gap:.15rem}
.sb-brand{display:flex;align-items:center;gap:12px;padding:0 6px 14px}
.sb-brand .lg{width:40px;height:40px;border-radius:12px;display:flex;align-items:center;justify-content:center;flex:none;
  background:color-mix(in srgb,var(--sb-acc) 14%,transparent);color:var(--sb-acc)}
.sb-brand .nm{font-family:'Space Grotesk',Inter,sans-serif;font-weight:700;font-size:18px;letter-spacing:-.01em;line-height:1.2}
.sb-brand .sub{font-size:12px;color:var(--muted)}
a.sb-card{display:flex;align-items:center;gap:10px;text-decoration:none !important;color:inherit !important;
  border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin:0 0 14px;
  background:color-mix(in srgb,currentColor 3%,transparent)}
a.sb-card:hover{border-color:color-mix(in srgb,currentColor 28%,transparent)}
.sb-card .d{width:9px;height:9px;border-radius:50%;flex:none}
.sb-card .t1{display:block;font-size:13px;font-weight:600;line-height:1.3}
.sb-card .t2{display:block;font-size:11.5px;color:var(--muted);line-height:1.35}
.sb-sec{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding:12px 10px 4px}
.sb-on{display:flex;align-items:center;gap:12px;min-height:40px;padding:0 10px;border-radius:12px;font-size:14px;font-weight:650;
  background:color-mix(in srgb,var(--sb-acc) 13%,transparent);color:var(--sb-on)}
.sb-on .mi{font-family:'Material Symbols Rounded';font-size:20px;font-weight:400;line-height:1;font-style:normal;
  font-feature-settings:'liga';-webkit-font-feature-settings:'liga';-webkit-font-smoothing:antialiased}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]{min-height:40px;padding:0 10px;border-radius:12px}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] p{font-size:14px;font-weight:500}
.sb-foot{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:var(--muted);padding:2px 6px 0}
.sb-foot b{font-family:var(--mono);color:inherit}
</style>"""


@st.cache_data(ttl=60, show_spinner=False)
def stan_danych() -> dict | None:
    """Świeżość danych z jednego źródła (src/admin.stan_danych) – menu, nagłówki stron, pusty stan list."""
    from src import admin
    try:
        with connect() as c:
            s = admin.stan_danych(c)
    except sqlite3.Error:
        return None
    return s if s["wiek_h"] is not None else None


KOLOR_STANU = {"🟢": "#10B981", "🟡": "#F59E0B", "🔴": "#EF4444"}


@st.cache_resource
def _ai_licznik() -> dict:
    """Koszt asystenta na serwerze od północy {dzień: $} – online baza jest tylko do odczytu (koszt nie trafia do
    tabeli agent_czat), więc dzienny limit AI liczymy też tutaj."""
    return {}


ASYSTENT_CSS = """<style>
.st-key-ai_fab button{font-weight:700 !important}
.ai-zg{color:var(--muted);font-size:.78rem;line-height:1.35;margin:14px 2px 6px}
[data-testid="stPopoverBody"]:has(.st-key-ai_okno){width:min(760px,96vw) !important;max-width:96vw !important;
  max-height:86vh !important;overflow-y:auto !important;border-radius:18px !important;padding:18px 20px !important}
.st-key-ai_okno .ai-h{display:flex;align-items:center;gap:8px;font-weight:800;font-size:1.05rem}
.st-key-ai_okno .ai-s{color:var(--muted);font-size:.8rem;margin-top:2px}
.st-key-ai_okno [data-testid="stChatMessage"]{padding:6px 2px !important;gap:10px !important}
.st-key-ai_okno [data-testid="stChatMessageContent"] p,.st-key-ai_okno [data-testid="stChatMessageContent"] li{
  font-size:.92rem !important;line-height:1.5 !important}
.st-key-ai_okno table{font-size:.82rem !important;width:100% !important;border-collapse:collapse !important}
.st-key-ai_okno th,.st-key-ai_okno td{padding:5px 8px !important;vertical-align:top !important}
.st-key-ai_okno th{white-space:nowrap !important;color:var(--muted) !important;font-weight:600 !important}
.st-key-ai_okno td:not(:first-child){white-space:nowrap !important;font-variant-numeric:tabular-nums}
.st-key-ai_okno td:first-child{min-width:180px}
</style>"""

PODPOWIEDZI_AI = ["Po ile realnie sprzedaje się RTX 3060 12GB?", "Ile jest teraz aktywnych ofert w każdym dziale?",
                  "Najlepsze okazje do 1000 zł z Przesyłką OLX", "Które dyski NVMe 1 TB schodzą najszybciej?"]


def asystent(strona: str = "") -> None:
    """🤖 Asystent bazy – przycisk w menu bocznym (pod motywem), nad nim zwykły tekst o zgłaszaniu błędów
    (src/agent_czat.py, cel="asystent"). Pytania o naszą bazę (oferty, ceny sprzedaży, historia, okazje) + zgłoszenia
    problemów. Fragment – pytanie przelicza samo okienko, nie całą stronę."""
    sb = st.sidebar
    sb.html(ASYSTENT_CSS)
    sb.html('<div class="ai-zg">Widzisz błąd na stronie? Napisz go asystentowi – zapisze do naprawy.</div>')
    with sb.container(key="ai_fab"):
        with st.popover("Asystent AI", icon=":material/smart_toy:", type="primary", key="ai_pop", width="stretch"):
            st.session_state["ai_strona"] = strona or ""
            _asystent_okno()


def _odswiez_okno() -> None:
    """Przelicz samo okienko; gdy okienko liczy się w pełnym przebiegu strony – całą stronę."""
    try:
        st.rerun(scope="fragment")
    except st.errors.StreamlitAPIException:
        st.rerun()


@st.fragment
def _asystent_okno() -> None:
    from src import agent_czat, llm, sprawdzanie
    with st.container(key="ai_okno"):
        hist = st.session_state.setdefault("ai_hist", [])
        st.html('<div class="ai-h">🤖 Asystent bazy</div><div class="ai-s">Pyta naszą bazę: oferty, realne ceny '
                'sprzedaży, historię i okazje. Jedno pytanie ≈ 0,01–0,05 $ i do minuty.</div>')
        ok_ai, why = llm.available()
        dzien = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")
        licz = _ai_licznik()
        spent = (ai_spent_today() or 0.0) + licz.get(dzien, 0.0)
        try:
            limit = float(sprawdzanie._cfg().get("auto_limit_usd_dzien", 1.0))
        except Exception:                                # noqa: BLE001
            limit = 1.0
        box = st.container(height=(340 if telefon() else 520) if hist else "content", border=False)
        with box:
            for m in hist[-12:]:
                with st.chat_message(m["role"], avatar="🧑" if m["role"] == "user" else "🤖"):
                    st.markdown(m["content"])
                    if m.get("koszt") is not None:
                        st.caption(f"{m['koszt']:.4f} $".replace(".", ","))
        def _pill() -> None:                         # podpowiedź = jednorazowe pytanie, pole od razu czyste
            st.session_state["ai_pending"] = st.session_state.get("ai_pill")
            st.session_state["ai_pill"] = None

        if not hist:
            st.pills("Przykłady", PODPOWIEDZI_AI, label_visibility="collapsed", key="ai_pill", on_change=_pill)
        pick = st.session_state.pop("ai_pending", None)
        q = st.chat_input("Zapytaj o naszą bazę…", key="ai_q", disabled=not ok_ai or spent >= limit)
        if not ok_ai:
            st.caption(f"AI niedostępne: {why}")
        elif spent >= limit:
            st.caption(f"Dzienny limit AI ({limit:.2f} $) wykorzystany – wróci jutro.".replace(".", ","))
        pytanie = q or pick
        if hist and st.button("Nowa rozmowa", icon=":material/delete:", type="tertiary", key="ai_nowa"):
            st.session_state["ai_hist"] = []
            _odswiez_okno()
        if pytanie and ok_ai and spent < limit:
            with box:
                with st.chat_message("user", avatar="🧑"):
                    st.markdown(pytanie)
                with st.chat_message("assistant", avatar="🤖"):
                    with st.spinner("Sprawdzam w bazie…"):
                        try:
                            with connect() as c:
                                res = agent_czat.answer(c, load_offers(),
                                                        [{"role": m["role"], "content": m["content"]} for m in hist],
                                                        pytanie, kto=st.session_state.get("_osoba") or "",
                                                        cel="asystent", timeout=120,
                                                        strona=st.session_state.get("ai_strona", ""))
                        except RuntimeError as e:
                            st.error(str(e))
                            return
            licz[dzien] = licz.get(dzien, 0.0) + float(res.get("koszt_usd") or 0)
            hist += [{"role": "user", "content": pytanie},
                     {"role": "assistant", "content": res["odpowiedz"], "koszt": res["koszt_usd"]}]
            ai_spent_today.clear()
            _odswiez_okno()


@st.cache_data(ttl=30, show_spinner=False)
def obserwowane_lista() -> dict:
    """⭐ Obserwowane zespołu (src/obserwowane.py) – wspólny odczyt dla strony Obserwowane i Podglądu (30 s).
    Po zapisie: obserwowane_lista.clear()."""
    from src import obserwowane as OB
    try:
        return OB.wczytaj()[0].get("oferty", {})
    except Exception:                                    # noqa: BLE001 – brak sieci / GitHuba
        return {}


def sidebar_tools(groups: dict, nav, logout: bool = False) -> None:
    """Menu boczne: logo, świeżość danych, strony w sekcjach (aktywna podświetlona), motyw, koszt AI, wyloguj."""
    sb = st.sidebar
    st.session_state.setdefault("ja", "")          # pole „👤 Twoje imię” usunięte 16.11 (z Obserwowanymi)
    ciemny = dark()
    sb.html(SIDEBAR_CSS + _tokeny_css() + "<style>:root{--sb-acc:%s;--sb-on:%s}</style>" % (
        ("#6E9BFF", "#C9D8FF") if ciemny else ("#3B6BF5", "#1D3FAF")))
    sb.html('<style>.sb-brand .lg{background:%s center / 24px no-repeat,color-mix(in srgb,var(--sb-acc) 14%%,transparent)'
            ' !important}</style>' % (_LOGO_D if ciemny else _LOGO_J))
    sb.html(f'<div class="sb-brand"><div class="lg" role="img" aria-label="Logo"></div><div><div class="nm">Radar OLX</div>'
            '<div class="sub">panel zespołu</div></div></div>')

    sw = stan_danych()                               # to samo źródło co nagłówek, Update i Zdrowie (Z-2.5)
    if sw is not None:
        kolor = KOLOR_STANU[sw["kolor"]]
        t2 = ("nieaktualne → zrób update" if sw["poziom"] == "nieaktualne" else sw["akcja"])
        rk = st.session_state.get("_rk")
        sb.html(f'<a class="sb-card" href="update{"?rk=" + rk if rk else ""}" target="_self"><span class="d" style="background:{kolor};'
                f'box-shadow:0 0 0 3px {kolor}2e"></span><span style="flex:1;min-width:0"><span class="t1">'
                f'{esc(sw["tekst"].split(" – ")[0])}</span><span class="t2">{esc(t2)}</span></span></a>')

    teraz = getattr(nav, "url_path", None)
    for gname, pages in groups.items():
        widoczne = [p for p in pages if getattr(p, "_visibility", "visible") != "hidden" and p.title not in UKRYTE]
        if not widoczne:
            continue
        sb.html(f'<div class="sb-sec">{esc(gname)}</div>')
        for p in widoczne:
            if p.url_path == teraz:
                ik = (p.icon or "")
                ik = (f'<span class="mi">{ik[10:-1]}</span>' if ik.startswith(":material/") else esc(ik))
                sb.html(f'<div class="sb-on" aria-current="page">{ik}<span>{esc(p.title)}</span></div>')
            else:
                sb.page_link(p, label=p.title, icon=p.icon)

    sb.html('<div style="height:18px"></div>')
    if "motyw" not in st.session_state:
        st.session_state.motyw = "🌙 Ciemny" if ciemny else "☀️ Jasny"
    sb.segmented_control("Motyw", list(THEMES), key="motyw", on_change=_on_theme, width="stretch",
                         label_visibility="collapsed", help="Zapamiętany w tej przeglądarce.")
    if st.session_state.get("_osoba"):               # osobisty PIN (src/osoby.py) – profil w Obserwowanych
        sb.html(f'<div class="sb-foot"><span>👤 <b>{esc(st.session_state["_osoba"])}</b></span></div>')
    spent = ai_spent_today()
    l, r = sb.columns([3, 2], vertical_alignment="center")
    l.html('<div class="sb-foot"><span>AI dziś <b>%s</b></span></div>'
           % ("–" if spent is None else f"{spent:.2f} $".replace(".", ",")))
    if logout and r.button("Wyloguj", icon=":material/logout:", type="tertiary", key="btn_wyloguj"):
        st.session_state["_wyloguj"] = True
        st.session_state.pop("_rk", None)
        st.session_state.pop("_osoba", None)
        st.session_state["_zalogowany"] = False
        st.rerun()
    mode = st.session_state.pop("_motyw_zmien", None)
    if mode:
        pages = [p for g in groups.values() for p in g]
        sb.html(_theme_script(mode, pages), unsafe_allow_javascript=True)


UKRYTE = {"Architektura", "Podgląd oferty", "Profil produktu", "Dziś – okazje", "Nowe na rynku (48 h)",
          "Zapytaj agenta"}


# ---------------- nagłówek i wybór działu ----------------
@st.cache_data(ttl=60)
def last_update() -> pd.Timestamp | None:
    with connect() as c:
        r = c.execute("SELECT MAX(run_ts) FROM run_stats").fetchone()
    return pd.Timestamp(r[0]).tz_convert("Europe/Warsaw") if r and r[0] else None


def header(title: str, subtitle: str = "") -> None:
    """Jedna linia: tytuł strony, liczby, czas ostatniej aktualizacji."""
    last = last_update()
    age_h = (pd.Timestamp.now(tz="Europe/Warsaw") - last).total_seconds() / 3600 if last is not None else None
    upd = (f'<span class="u"><span class="dot{" old" if age_h is None or age_h > 2 else ""}"></span>'
           f'aktualizacja {last:%d.%m %H:%M}</span>' if last is not None else "")
    st.html(f'<div class="rh"><span class="t">{esc(title)}</span><span class="s">{esc(subtitle)}</span>{upd}</div>')


def hero(title: str, sub: str, kpis: list[tuple]) -> None:
    """Nagłówek-karta (projekt „Swieze-Naglowek”, 28.11): stan danych, tytuł, opis (HTML) i kafelki (wartość, opis, ton)."""
    sd = stan_danych()                               # jedno źródło świeżości (menu, Update, Zdrowie – Z-2.5)
    if sd is not None:
        last = pd.Timestamp(sd["ostatnia"]).tz_convert("Europe/Warsaw")
        from src import admin
        co = {"ok": "Na żywo", "stare": "Dane starsze", "nieaktualne": "Dane nieaktualne"}[sd["poziom"]]
        stan = (f'<span class="hx-e{"" if sd["poziom"] == "ok" else " old" if sd["poziom"] == "stare" else " bad"}">'
                f'<span class="hx-dot"></span>{co} · aktualizacja {last:%d.%m %H:%M} · '
                f'{admin.wiek_tekst(sd["wiek_h"])} temu</span>')
    else:
        stan = ""
    # poprawka po weryfikacji 5: separator tysięcy w kaflach = wąska spacja niełamiąca (U+202F), nie szeroka
    kpis = [(re.sub("(?<=\\d)[ \u00a0](?=\\d)", "\u202f", str(k[0])), *k[1:]) for k in kpis]
    if telefon():                        # Z-3.6 (SW-15): telefon – kafle jako jedna linia tekstu, oferty wyżej
        linia = " · ".join(
            (f'<a href="{esc(k[3])}" target="_self"><b class="{k[2]}">{esc(k[0])}</b> {esc(k[1])}</a>'
             if len(k) > 3 and k[3] else f'<b class="{k[2]}">{esc(k[0])}</b> {esc(k[1])}') for k in kpis)
        st.html(f'<div class="hx"><div class="hx-t">{stan}<span class="hx-h">{esc(title)}</span>'
                f'<span class="hx-s">{sub}</span></div><div class="hx-kl">{linia}</div></div>')
        return
    cel = 'target="_blank" rel="noopener"'   # PC: oferta z kafla w nowej karcie (telefon – wyżej, ta sama karta, D-8)
    kafle = "".join(                     # (wartość, opis, ton[, link]) – kafel z linkiem otwiera ofertę (PC: nowa karta)
        f'<a class="hx-k {k[2]}" href="{esc(k[3])}" {cel}><b>{esc(k[0])}</b>'
        f'<span>{esc(k[1])} ↗</span></a>' if len(k) > 3 and k[3]
        else f'<div class="hx-k {k[2]}"><b>{esc(k[0])}</b><span>{esc(k[1])}</span></div>' for k in kpis)
    st.html(f'<div class="hx"><div class="hx-t">{stan}<span class="hx-h">{esc(title)}</span>'
            f'<span class="hx-s">{sub}</span></div><div class="hx-kp">{kafle}</div></div>')


def pick_profile(allow_all: bool = True, where=st.sidebar) -> str | None:
    """Wybór działu z listy (strony Rynek, Administracja). None = wszystkie działy."""
    opts = (["wszystkie"] if allow_all else []) + list(PROFILE_UI)
    # stały klucz widżetu (zmienny index tworzył nowy widżet przy każdej zmianie -> co drugi wybór "nie łapał")
    key = "profil_sel_all" if allow_all else "profil_sel"
    q = st.query_params.get("dzial")                              # link do działu: ?dzial=karty_graficzne
    if q in opts and not st.session_state.get("_dzial_z_linku"):
        st.session_state.profil, st.session_state._dzial_z_linku = q, True
    cur = st.session_state.get("profil", "wszystkie" if allow_all else "komputery")
    if cur in opts:
        if st.session_state.get(key) != cur:
            st.session_state[key] = cur                           # dział wybrany na innej stronie
    elif st.session_state.get(key) not in opts:
        st.session_state[key] = opts[0]

    def _sync():
        st.session_state.profil = st.session_state[key]

    p = where.selectbox("Dział", opts, key=key, on_change=_sync,
                        format_func=lambda x: "🌐 Wszystkie działy" if x == "wszystkie" else dzial(x))
    st.session_state.profil = p
    return None if p == "wszystkie" else p


def profile_bar(counts: dict | None = None, key: str = "profil_bar") -> str | None:
    """Zakładki działów z liczbami (Ranking, Oferty). Wybór wspólny dla stron (session_state.profil)."""
    opts = ["wszystkie", *PROFILE_UI]
    if st.session_state.get(key) not in opts:
        cur = st.session_state.get("profil", "wszystkie")
        st.session_state[key] = cur if cur in opts else "wszystkie"

    def fmt(x):
        name = "Wszystkie" if x == "wszystkie" else f"{PROFILE_UI[x]['icon']} {PROFILE_UI[x]['short']}"
        return f"{name} `{liczba(counts.get(x, 0))}`" if counts is not None else name

    v = st.segmented_control("Dział", opts, key=key, format_func=fmt, label_visibility="collapsed")
    v = v or st.session_state.get("profil", "wszystkie")
    st.session_state.profil = v
    return None if v == "wszystkie" else v


# ---------------- dane ----------------
# Oferty (ok. 30 tys. wierszy) są w pamięci serwera RAZ dla wszystkich sesji (cache_resource – bez kopiowania przy każdym
# kliknięciu) i odświeżają się W TLE, gdy plik bazy się zmienił (najwyżej co REFRESH_S). Kliknięcia nie czekają na
# przeliczenie; czeka tylko pierwsze wejście po starcie panelu. Ramki są WSPÓLNE – strony ich nie zmieniają w miejscu
# (tylko df[...] / .copy()).
REFRESH_S = 60


class _Store:
    def __init__(self):
        self.load_lock, self.flag_lock = threading.Lock(), threading.Lock()
        self.df = self.rank = self.ver = None
        self.at, self.busy, self.dirty, self.gen = 0.0, False, False, 0
        self.geo: dict = {}                                  # id -> (lat, lon); położenie oferty się nie zmienia


@st.cache_resource
def _store() -> _Store:
    return _Store()


def _db_version():
    try:
        s = DB.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def oddaj_pamiec() -> None:
    """Po podmianie dużych ramek: sprzątanie + oddanie wolnej pamięci systemowi (Linux / Streamlit Cloud – glibc trzyma
    zwolnione bloki i licznik pamięci aplikacji rośnie aż do „over its resource limits”)."""
    import gc
    gc.collect()
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):                       # Windows / brak glibc – nic
        pass


def _reload(s: _Store, ver, background: bool = True) -> None:
    gen = s.gen
    try:
        df, rank = _build_offers(s.geo), _build_ranking()
        s.df, s.rank, s.ver = df, rank, ver
        del df, rank
        oddaj_pamiec()                                       # stara kopia ofert (~250 MB) – z powrotem do systemu
        if s.gen != gen:                                     # w trakcie ktoś zapisał zmianę z panelu → jeszcze raz
            s.dirty = True
    except Exception:
        if not background:
            raise
        s.dirty = False                                      # baza chwilowo zajęta itp. – spróbujemy po REFRESH_S
    finally:
        s.at, s.busy = time.monotonic(), False


def _data() -> _Store:
    s = _store()
    ver = _db_version()
    if s.df is None:
        with s.load_lock:
            if s.df is None:
                with st.spinner("Wczytuję oferty z bazy (tylko przy pierwszym wejściu po starcie panelu)…"):
                    _reload(s, ver, background=False)
        return s
    if s.dirty or (ver != s.ver and time.monotonic() - s.at > REFRESH_S):
        with s.flag_lock:
            go = not s.busy
            if go:
                s.busy, s.dirty = True, False
        if go:
            threading.Thread(target=_reload, args=(s, ver), daemon=True, name="panel-reload").start()
    return s


def invalidate() -> None:
    """Po zapisie z panelu: odśwież dane w tle przy najbliższym kliknięciu (bez czekania na REFRESH_S)."""
    s = _store()
    s.dirty, s.gen = True, s.gen + 1


def load_offers() -> pd.DataFrame:
    """Wszystkie właściwe oferty (aktywne i zniknięte) z cechami, wyceną, werdyktem AI i obserwowaniem.
    Ramka wspólna dla wszystkich sesji – nie zmieniać w miejscu."""
    return _data().df


def load_ranking(profile: str | None) -> pd.DataFrame:
    """Kandydaci rankingu – dokładnie ta sama lista co #🏆-ranking na Discordzie (src/ranking.py)."""
    rk = _data().rank
    return rk if profile is None or rk.empty else rk[rk.prof == profile]


def _patch_kosztorys(wyniki: dict) -> None:
    """Wynik kosztorysu widoczny od razu w tabelach (podmiana kopii ramki); pełne odświeżenie idzie w tle."""
    s = _store()
    if s.df is None or not wyniki:
        return
    df = s.df.copy()
    for oid, d in wyniki.items():
        k = d.get("_kosztorys") or {}
        m = df.id == oid
        df.loc[m, "ai_wartosc"] = k.get("suma", np.nan)
        df.loc[m, "ai_zysk"] = k.get("zysk", np.nan)
    s.df = df


def _build_offers(geo: dict) -> pd.DataFrame:
    with connect() as c:
        has_kz = c.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ai_kosztorys'").fetchone()
        kz_sql = ("(SELECT k.data FROM ai_kosztorys k WHERE k.offer_id = o.id ORDER BY k.created_at DESC LIMIT 1) AS kz"
                  if has_kz else "NULL AS kz")
        # Etap 3: OLX i Vinted razem (kolumna zrodlo; przełącznik źródła na stronach ofert – zrodlo_bar)
        has_zr = any(r[1] == "zrodlo" for r in c.execute("PRAGMA table_info(offers)"))
        zr_sql = "COALESCE(o.zrodlo, 'olx') AS zrodlo" if has_zr else "'olx' AS zrodlo"
        df = pd.read_sql(
            f"""SELECT o.id, o.profile, o.title, o.url, o.price, o.city, o.region, o.condition, o.created_at,
                      o.refreshed_at, o.first_seen, o.last_seen, o.active, o.olx_delivery, o.seller_id, o.seller_name,
                      o.is_business, o.seller_since, {zr_sql},
                      c.kind, c.reason, c.flags AS cflags,
                      f.capacity_gb, f.disk_type, f.brand, f.model, f.health_pct, f.hours, f.tbw, f.pln_per_tb,
                      f.score, f.flags AS fflags, f.model_key, f.market_n, f.market_median, f.vs_market_pct, f.extra,
                      f.total_cost, f.target_price, f.fair_conf, json_extract(f.wycena, '$.zysk_zl') AS wy_zysk,
                      json_extract(f.wycena, '$.obnizki') AS wy_obnizki,
                      json_extract(f.wycena, '$.plynnosc.dni_do_sprzedazy') AS wy_schodzi,
                      w.status AS obs_status, w.note AS obs_note, w.kto AS obs_kto, w.price_when_added,
                      w.added_at AS obs_added, {kz_sql},
                      (SELECT json_extract(a.text, '$.werdykt') FROM llm_analyses a WHERE a.offer_id = o.id
                       ORDER BY a.created_at DESC LIMIT 1) AS werdykt
               FROM offers o JOIN classification c ON c.offer_id = o.id JOIN features f ON f.offer_id = o.id
               LEFT JOIN watchlist w ON w.offer_id = o.id
               WHERE c.is_target = 1""", c)
        # miniatura zdjęcia (28.11) – wszystkie oferty, też nieaktywne (sprzedane – widać je w profilach i podglądzie)
        foto = dict(c.execute("SELECT id, COALESCE(json_extract(raw_json, '$.photos[0].link'), "      # OLX
                              "json_extract(raw_json, '$.photo.url')) FROM offers"))                  # Vinted
        klucz = "CASE WHEN o.zrodlo = 'vinted' THEN 'vinted:' || o.profile ELSE o.profile END" if has_zr else "o.profile"
        new_ids = {r[0] for r in c.execute(                 # przebiegi Vinted w run_stats jako „vinted:<dział>”
            f"""SELECT e.offer_id FROM offer_events e JOIN offers o ON o.id = e.offer_id WHERE e.event = 'nowa'
               AND e.run_ts = (SELECT MAX(s.run_ts) FROM run_stats s WHERE s.profile = {klucz})""")}
        # współrzędne siedzą w surowym JSON-ie z OLX (czytanie go to większość czasu) – tylko dla nowych ofert
        miss = list(set(df.id) - geo.keys())
        q = "SELECT id, json_extract(raw_json, '$.map.lat'), json_extract(raw_json, '$.map.lon') FROM offers"
        if len(miss) > 3000:
            geo.update((i, (a, b)) for i, a, b in c.execute(q))
        else:
            for k in range(0, len(miss), 500):
                part = miss[k:k + 500]
                geo.update((i, (a, b)) for i, a, b in c.execute(f"{q} WHERE id IN ({','.join('?' * len(part))})", part))
    home, loc = pref_city().lower(), lokalizacja.settings()
    df["fl"] = [sorted(set(json.loads(a or "[]") + json.loads(b or "[]"))) for a, b in zip(df.cflags, df.fflags)]
    ex = [json.loads(x) if x else {} for x in df.extra]
    # pamięć (Streamlit Cloud): pc / wy trzymamy jako TEKST JSON prosto z bazy, nie 57 tys. słowników Pythona
    # (słowniki = ~230 MB z ~310 MB całej ramki). Rozpakowuje jd() – tylko przy jednej ofercie (karta / szczegóły).
    df["pc"] = [x if p == "komputery" and x else None for x, p in zip(df.extra, df.profile)]
    # wy (opis wyceny, ~1,7 KB JSON na ofertę = ~100 MB) NIE trafia do ramki – karta oferty czyta go z bazy
    # (wycena_oferty), bo tylko ona go potrzebuje
    num = lambda xs: pd.to_numeric(pd.Series(xs, index=df.index, dtype="object"), errors="coerce")
    # kosztorys AI na żądanie: rachunek od DZISIEJSZEJ ceny z dostawą (cena mogła spaść od kosztorysu)
    conf = cfg()
    kz = [llm.pc_kosztorys(json.loads(x), cost, conf) if isinstance(x, str) else None
          for x, cost in zip(df.kz, df.total_cost.fillna(df.price))]
    df["ai_wartosc"] = num([k["suma"] if k else None for k in kz])
    df["ai_zysk"] = num([k["zysk"] if k else None for k in kz])
    # z opisu wyceny tylko 3 pola – SQLite wyciąga je sam (json_extract), bez rozpakowywania ~100 MB JSON-a w Pythonie
    brutto = num([e.get("zysk_zl") if p == "komputery" else w for e, w, p in zip(ex, df.wy_zysk, df.profile)])
    # wartość pokazywana obok zysku: komputery – suma części (z niej jest zysk), reszta – wartość rynkowa
    df["wartosc"] = num([e.get("wartosc_czesci") if p == "komputery" and e.get("wartosc_czesci") is not None else m
                         for e, p, m in zip(ex, df.profile, df.market_median)])
    # jeden „Zarobek” w całym panelu (D-1 = A): ostrożny, po rabacie i prowizji (src/okazje.zarobek); komputery – zysk
    # z części. Tylko tam, gdzie bot ma wycenę (brutto) – baza, Discord i ranking bez zmian.
    df["zysk"] = okazje.zarobek(pd.to_numeric(df.market_median, errors="coerce"),
                                pd.to_numeric(df.total_cost, errors="coerce").fillna(df.price), df.profile,
                                brutto).where(brutto.notna())
    # Z-4.4 (DA-11): wycena < 10 zł to nie „Sprzedamy za” (np. dysk 2 GB za 4 zł) – w widoku bez wartości i zarobku
    grosze = (df.profile != "komputery") & (pd.to_numeric(df.market_median, errors="coerce") < 10)
    df.loc[grosze, ["wartosc", "zysk"]] = np.nan
    df["werdykt_ui"] = werdykt_ui(df)
    df["obnizki"] = pd.to_numeric(df.wy_obnizki, errors="coerce")
    df["schodzi"] = pd.to_numeric(df.wy_schodzi, errors="coerce")
    df["typ"] = df.disk_type.map(TYPE_LABELS).fillna(df.disk_type)
    df["ocena"] = df.score.map(SCORE_LABELS)
    df["ai"] = df.werdykt.map(VERDICT_LABELS)
    df["status_ai"] = [next((AI_STATUS[k] for k in AI_STATUS if k in fl), "") for fl in df.fl]
    df["flagi"] = [", ".join(FLAG_LABELS.get(x, x) for x in fl if not x.startswith("ai_")) for fl in df.fl]
    df["dzial"] = df.profile.map(dzial)
    df["dzial_short"] = df.profile.map(lambda p: PROFILE_UI.get(p, {}).get("short", p))
    df["przesylka"] = df.olx_delivery.fillna(0).astype(bool)
    df["lokalnie"] = df.city.fillna("").str.strip().str.lower() == home
    df["km"] = [lokalizacja.distance_km(*geo.get(i, (None, None)), loc["home"]) for i in df.id]
    df["pref"] = (df.przesylka.map({True: "📦", False: ""}) + df.lokalnie.map({True: "📍", False: ""}))
    df["vinted"] = df.zrodlo.eq("vinted")
    df["dost"] = np.where(df.przesylka, np.where(df.vinted, "📦 Vinted", "📦 OLX"),
                          np.where(df.lokalnie, "📍 " + pref_city(), "odbiór"))
    df["foto"] = [photo_url(foto.get(i), "200x150") for i in df.id]
    df["stan"] = df.condition.map(COND_SHORT).fillna(df.condition)
    ts = lambda s: pd.to_datetime(s, errors="coerce", utc=True, format="ISO8601")
    df["na_olx_ts"] = ts(df.refreshed_at).fillna(ts(df.created_at))
    df["na_olx"] = df.na_olx_ts.dt.tz_convert("Europe/Warsaw").dt.strftime("%Y-%m-%d %H:%M")
    df["dni_olx"] = ((pd.Timestamp.now(tz="UTC") - df.na_olx_ts).dt.total_seconds() // 86400).clip(lower=0)
    df["w_bocie_ts"] = ts(df.first_seen)
    df["sprzedawca"] = df.is_business.map({1: "🏢 firma", 0: "👤 prywatny"})
    df["obs"] = df.obs_status.notna().map({True: "⭐", False: ""})
    df["nowa"] = df.id.isin(new_ids)
    df["nowosc"] = df.nowa.map({True: "🆕", False: ""})
    df["znaki"] = df.obs + df.nowosc
    # pozycja cennika oferty – ta sama co w rejestrze sprzedaży i statystykach (wycena.levels) – oraz grupa i sekcja
    # katalogu (Wszystkie oferty, 📊 Statystyki)
    from src import katalog, wycena
    pos = []
    for prof, mk, cap, dt, e, fl, title, cond in zip(df.profile, df.model_key, df.capacity_gb, df.disk_type, ex, df.fl,
                                                     df.title, df.condition):
        o = {"profile": prof, "model_key": mk if isinstance(mk, str) and mk else None,
             "capacity_gb": None if pd.isna(cap) else cap, "disk_type": dt if isinstance(dt, str) else None,
             "is_ssd": None, "extra_d": e or {}, "flags": set(fl), "title": title or "", "condition": cond}
        lv = [x for x in wycena.levels(o) if x[3] is None and x[1][1] in wycena.PRICED_KINDS]
        pos.append(wycena.key_str(lv[-1][1]) if lv else f"{prof}|nierozpoznane")
    lay = {k: katalog.layout(k) for k in set(pos)}
    df["pozycja_klucz"] = pos
    df["grupa"], df["sekcja"] = [lay[k][0] for k in pos], [lay[k][1] for k in pos]
    dys = df.profile == "dyski"
    df.loc[dys, "sekcja"] = df.loc[dys, "sekcja"].map(TYPE_LABELS).fillna(df.loc[dys, "sekcja"])
    # pamięć (Streamlit Cloud „over its resource limits”): bez pozostałości starych Obserwowanych (watchlist)
    df = df.drop(columns=["extra", "wy_zysk", "wy_obnizki", "wy_schodzi", "cflags", "fflags", "kz",       # już rozpakowane do pc / wy / fl / ai_*
                          "obs_status", "obs_note", "obs_kto", "price_when_added", "obs_added"], errors="ignore")
    return wspolne_napisy(df)


BEZ_DRUGIEJ = "— bez drugiej cechy —"
KIERUNKI = ["malejąco", "rosnąco"]


def sortowanie(cechy: dict, klucz: str, gdzie=None, domyslna: str | None = None) -> tuple[list, list]:
    """Sortowanie po 1 albo 2 cechach z kierunkiem (malejąco / rosnąco) – przycisk „Sortuj: Zarobek ↓” z okienkiem.
    cechy: {etykieta: kolumna}. -> (kolumny, ascending) do DataFrame.sort_values."""
    ss = st.session_state
    k1, d1, k2, d2 = klucz + "_s1", klucz + "_d1", klucz + "_s2", klucz + "_d2"
    opts = list(cechy)
    if ss.get(k1) not in opts:
        ss[k1] = domyslna if domyslna in opts else opts[0]
    if ss.get(k2) not in [BEZ_DRUGIEJ, *opts]:
        ss[k2] = BEZ_DRUGIEJ
    for k in (d1, d2):
        if ss.get(k) not in KIERUNKI:
            ss[k] = KIERUNKI[0]                           # domyślnie malejąco
    strz = {"malejąco": "↓", "rosnąco": "↑"}
    etykieta = f"Sortuj: {ss[k1]} {strz[ss[d1]]}" + (f", {ss[k2]} {strz[ss[d2]]}" if ss[k2] != BEZ_DRUGIEJ else "")
    with (gdzie or st).popover(etykieta, icon=":material/swap_vert:", width="stretch"):
        a, b = st.columns([1.6, 1], vertical_alignment="bottom")
        a.selectbox("Sortuj według", opts, key=k1)
        b.segmented_control("Kierunek", KIERUNKI, key=d1, width="stretch")
        c, d = st.columns([1.6, 1], vertical_alignment="bottom")
        c.selectbox("Potem według (gdy pierwsza cecha równa)", [BEZ_DRUGIEJ, *opts], key=k2)
        d.segmented_control("Kierunek ", KIERUNKI, key=d2, width="stretch", disabled=ss.get(k2) == BEZ_DRUGIEJ)
        st.caption("Data wystawienia malejąco = od najnowszych, rosnąco = od najstarszych.")
    by, asc = [cechy[ss[k1]]], [(ss.get(d1) or KIERUNKI[0]) == "rosnąco"]
    if ss[k2] != BEZ_DRUGIEJ and ss[k2] != ss[k1]:
        by.append(cechy[ss[k2]])
        asc.append((ss.get(d2) or KIERUNKI[0]) == "rosnąco")
    return by, asc


def wycena_oferty(oid: int) -> dict:
    """Opis wyceny jednej oferty (features.wycena) – do karty szczegółów; ramka ofert go nie trzyma (pamięć)."""
    try:
        with connect() as c:
            row = c.execute("SELECT wycena FROM features WHERE offer_id = ?", (int(oid),)).fetchone()
        return jd(row[0]) if row else {}
    except sqlite3.Error:
        return {}


def jd(x) -> dict:
    """Kolumny pc / wy ramki ofert: tekst JSON (pamięć) -> słownik; słownik zostaje słownikiem, brak -> {}."""
    if isinstance(x, dict):
        return x
    if isinstance(x, str) and x:
        try:
            v = json.loads(x)
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}
    return {}


def wspolne_napisy(df: pd.DataFrame, max_udzial: float = 0.6) -> pd.DataFrame:
    """Pamięć: w kolumnach tekstowych z powtórkami (dział, stan, dostawa, region, data skanu…) każdy wiersz trzymał
    WŁASNĄ kopię tego samego napisu (z SQLite / json). Tu wszystkie równe napisy wskazują na jeden obiekt – dane, typy
    i działanie bez zmian (dalej zwykłe kolumny object, nie category), a pamięć spada o dziesiątki MB."""
    for c in df.columns:
        s = df[c]
        if s.dtype != object or len(s) == 0:
            continue
        try:
            nu = s.nunique(dropna=True)
        except TypeError:                                  # listy / słowniki
            continue
        if nu == 0 or nu > max_udzial * len(s):
            continue
        wspolne: dict = {}
        df[c] = [wspolne.setdefault(v, v) if isinstance(v, str) else v for v in s]
    return df


def _build_ranking() -> pd.DataFrame:
    """candidates(dział) = candidates(None) przefiltrowane po dziale (te same warunki i kolejność) – liczymy raz."""
    from src import ranking
    with connect() as c:
        rows = ranking.candidates(c, None)
    return pd.DataFrame(rows, columns=None if rows else ["id", "prof", "zysk", "ai"])


def save_skip(offer_id: int, price) -> bool:
    try:
        c = dbmod.connect(DB)
        with c:
            c.execute("INSERT OR REPLACE INTO skipped (offer_id, skipped_at, price) VALUES (?, ?, ?)",
                      (offer_id, dbmod.now_iso(), price))
        c.close()
        return True
    except sqlite3.Error:
        return False


def selected(frame: pd.DataFrame, event, key: str):
    """Tabela z wieloma zaznaczeniami -> (zaznaczone wiersze, wiersz do karty = ostatnio dodany do zaznaczenia)."""
    rows = event.selection.rows if event and event.selection else []
    sel = frame.iloc[[i for i in rows if i < len(frame)]]
    ids = [int(i) for i in sel.id]
    prev = st.session_state.get(key, [])
    new = [i for i in ids if i not in prev]
    cur = new[-1] if new else st.session_state.get(key + "_cur")
    if cur not in ids:
        cur = ids[-1] if ids else None
    st.session_state[key], st.session_state[key + "_cur"] = ids, cur
    return sel, (sel[sel.id == cur].iloc[0] if cur is not None else None)


def _kz_section(r) -> None:
    """Komputer: ostatni kosztorys AI na żądanie obok rachunku bota + przycisk dla tej jednej oferty."""
    with connect() as c:
        last = llm.last_kosztorys(c, int(r.id))
    html = '<div class="sec">🧮 Kosztorys AI (z opisu, bez zdjęć)</div>'
    if last:
        d = dict(last["data"])
        d["_kosztorys"] = llm.pc_kosztorys(d, r.total_cost if pd.notna(r.total_cost) else r.price) or {}
        html += _kosztorys_html(d, r)
        if pd.notna(r.price) and last.get("price") is not None and abs(last["price"] - r.price) > 0.5:
            html += (f'<div class="note w">Liczony przy cenie {zl(last["price"])} – zysk przeliczony od dzisiejszej '
                     f'ceny.</div>')
        if d.get("uwagi"):
            html += f'<div class="note">{esc(d["uwagi"])}</div>'
        pew = {"wysoka": "wysoka", "srednia": "średnia", "niska": "niska"}.get(d.get("pewnosc"), "—")
        html += (f'<div class="meta">pewność {pew} · {esc(last["created_at"][:16].replace("T", " "))} UTC · '
                 f'{esc(last["model"] or "")} · {(last["cost_usd"] or 0):.4f} $</div>')
    st.html(html)


# ---------------- tabele ----------------
COLS = {
    "nr": st.column_config.NumberColumn("#", width=40, help="Miejsce w rankingu (wg zysku w zł)"),
    "obs": st.column_config.TextColumn("", help="⭐ = obserwowana", width=28),
    "nowosc": st.column_config.TextColumn("", help="🆕 = z ostatniej aktualizacji", width=28),
    "znaki": st.column_config.TextColumn("", help="⭐ obserwowana · 🆕 z ostatniej aktualizacji", width=44),
    "pref": st.column_config.TextColumn("", help="📦 przesyłka (OLX albo Vinted) · 📍 moje miasto", width=36),
    "status_ai": st.column_config.TextColumn("Agent AI", width=124,
                                             help="Status u agenta AI: ⏳ czeka → ✅ wstępnie OK → 🟢 potwierdzona"),
    "dzial": "Dział", "dzial_short": st.column_config.TextColumn("Dział", width=120),
    "title": st.column_config.TextColumn("Oferta", width=260),          # Z-3.7: 1440 px bez ucinania Miasta
    "dup": st.column_config.TextColumn("Kopie", width=52, help="👥N = ta sama oferta wystawiona z N kont · "
                                       "×N = sprzedawca wystawił ją N razy (pokazujemy jedną, flagi wszystkich kopii)"),
    "url": st.column_config.LinkColumn("Link", display_text="↗", width=40, help="Ogłoszenie na OLX albo Vinted"),
    "zr": st.column_config.TextColumn("", width=34, help="V = ogłoszenie z Vinted (bez znaku = OLX)"),
    # D-4: „Model” zostaje, węższy; Streamlit nie ma dymka z pełną treścią komórki – pełna nazwa w podglądzie 🔍
    "model_key": st.column_config.TextColumn("Model", width=120, help="Model, z którym bot porównuje cenę – pełna "
                                                                     "nazwa w podglądzie 🔍 i w karcie po kliknięciu wiersza"),
    "city": st.column_config.TextColumn("Miasto", width=130),
    "dost": st.column_config.TextColumn("Dostawa", width=92,
                                        help="📦 przesyłka (Przesyłka OLX albo Vinted) · 📍 moje miasto · odbiór = tylko odbiór osobisty"),
    "dost_ik": st.column_config.TextColumn("Dostawa", width=64,
                                           help="📦 przesyłka (Przesyłka OLX albo Vinted) · 📍 moje miasto · odbiór = tylko odbiór osobisty"),
    # data jako DATA (nie napis „05.12 17:46”) – klik w nagłówek sortuje chronologicznie
    "wystawiono": st.column_config.DatetimeColumn("Wystawiono", format="DD.MM HH:mm", width=80,
                                                  help="Data wystawienia ogłoszenia (OLX albo Vinted)"),
    "stan": st.column_config.TextColumn("Stan", width=74),
    "price": st.column_config.NumberColumn("Cena", format="%.0f zł", width=80),
    "zysk": st.column_config.NumberColumn("Zarobek", format="%+.0f zł", width=84,
                                          help=f"Ile zostanie po odsprzedaży: wartość po rabacie "
                                               f"{okazje.RABAT_SPRZEDAZY:.1%} i prowizji {okazje.PROWIZJA:.0%} − koszt z "
                                               f"dostawą. Komputery: zysk ze sprzedaży części".replace(".", ",")),
    "wartosc": st.column_config.NumberColumn("Sprzedamy za", format="%.0f zł", width=96,
                                             help="Za ile realnie się to sprzedaje (komputery: suma części)"),
    "ai_wartosc": st.column_config.NumberColumn("Wartość AI", format="%.0f zł", width=88,
                                                help="Suma części wg kosztorysu AI (na żądanie, z opisu, bez zdjęć)"),
    "ai_zysk": st.column_config.NumberColumn("Zysk AI", format="%+.0f zł", width=80,
                                             help="Zysk wg kosztorysu AI – liczony od dzisiejszej ceny, te same progi"),
    "vs_market_pct": st.column_config.NumberColumn("Vs rynek", format="%+.0f%%", width=76,
                                                   help="Koszt z dostawą względem wartości rynkowej (minus = taniej)"),
    "market_median": st.column_config.NumberColumn("Wartość rynkowa", format="%.0f zł"),
    "total_cost": st.column_config.NumberColumn("Koszt z dostawą", format="%.0f zł"),
    "target_price": st.column_config.NumberColumn("Cena docelowa", format="%.0f zł",
                                                  help="Przy tej cenie oferta byłaby dobra – kwota do negocjacji"),
    "fair_conf": st.column_config.TextColumn("Pewność", width=72, help="Pewność wyceny: wysoka / średnia / niska"),
    "dni_olx": st.column_config.NumberColumn("Dni wystawione", format="%d", width=78,
                                             help="Ile dni ogłoszenie wisi (na OLX albo na Vinted)"),
    "obnizki": st.column_config.NumberColumn("Obn.", format="%d", width=50, help="Ile razy sprzedawca obniżał cenę"),
    "schodzi": st.column_config.NumberColumn("Schodzi", format="%.1f d", width=72,
                                             help="Ile dni średnio sprzedają się podobne (znikają z OLX)"),
    "pln_per_tb": st.column_config.NumberColumn("Zł za TB", format="%.0f zł", width=84),
    "ocena": st.column_config.TextColumn("Ocena ceny", width=92), "ai": "Werdykt AI", "model": "Model",
    "werdykt_ui": st.column_config.TextColumn(
        "Werdykt", width=108, help="🟢 kupuj – TOP bez flag ryzyka i z pewną wyceną · 🟡 negocjuj – zarobek, ale mały, z flagą (np. są "
                                   "tańsze) albo agent AI radzi negocjować · 🔴 AI odradza · ⚪ pomiń – bez zarobku"),
    "typ": st.column_config.TextColumn("Typ", width=96),
    "capacity_gb": st.column_config.NumberColumn("Pojemność", format="%d GB", width=88),
    "health_pct": st.column_config.NumberColumn("Kondycja", format="%d%%", width=78),
    "foto": st.column_config.ImageColumn("", width=58, help="Zdjęcie z ogłoszenia"),
    "podglad": st.column_config.LinkColumn("🔍", display_text="🔍", width=40,
                                           help="Nasz podgląd: analiza i porównanie z bazą (nowa karta)"),
    "km": st.column_config.NumberColumn("km", format="%d km"),
    "sprzedawca": "Sprzedawca", "flagi": "Flagi", "na_olx": "Wystawiono",
}
_FMT = {"price": zl, "wartosc": zl, "market_median": zl, "total_cost": zl, "target_price": zl, "ai_wartosc": zl,
        "pln_per_tb": zl, "zysk": zl_signed, "ai_zysk": zl_signed, "zmiana": zl_signed, "vs_market_pct": pct,
        "dni_olx": lambda v: "—" if pd.isna(v) else f"{v:.0f}", "schodzi": days,
        "capacity_gb": lambda v: "—" if pd.isna(v) else f"{v:,.0f} GB".replace(",", NBSP).replace(" ", NBSP),
        "obnizki": lambda v: "—" if pd.isna(v) or not v else f"{v:.0f}",
        "health_pct": lambda v: "—" if pd.isna(v) else f"{v:.0f}%",
        "km": lambda v: "—" if pd.isna(v) else f"{v:.0f} km"}
_NUM = lambda v: "—" if pd.isna(v) else f"{v:,.0f}".replace(",", " ")
_DATA = lambda v: "—" if pd.isna(v) else v.strftime("%d.%m %H:%M")
_TXT = lambda v: "—" if v is None or (isinstance(v, float) and pd.isna(v)) or v == "None" else str(v)


TOP_ZYSK, TOP_ZWROT = 150, 0.25          # wiersz „TOP” (🔥 Świeże): zarobek ≥ 150 zł albo zwrot ≥ 25% (i ≥ 40 zł)
# jeden werdykt w wierszu (Z-2.2, D-2) zamiast „Ocena ceny” + „Vs rynek” + zarobek; TOP (bursztyn) = tylko 🟢 kupuj
W_KUPUJ, W_NEG_AI, W_NEG, W_ODPUSC, W_POMIN, W_BRAK = ("🟢 kupuj", "🟡 negocjuj (AI)", "🟡 negocjuj", "🔴 AI odradza",
                                                       "⚪ pomiń", "⚪ brak wyceny")


def top_mask(zysk: pd.Series, price: pd.Series, vs: pd.Series | None = None) -> pd.Series:
    """Próg TOP: zarobek ≥ TOP_ZYSK albo zwrot ≥ TOP_ZWROT (i ≥ 40 zł); ≥ 65% poniżej rynku to nie TOP."""
    z, p = zysk.astype(float), price.astype(float)
    top = ((z >= TOP_ZYSK) | ((z >= 40) & (z / p.where(p > 0) >= TOP_ZWROT))).fillna(False)
    if vs is not None:
        top &= ~(vs.astype(float) <= jakosc.PODEJRZANIE_TANIO_PCT).fillna(False)
    return top


def werdykt_ui(df: pd.DataFrame) -> pd.Series:
    """🟢 kupuj = TOP bez flag ryzyka (jakosc.HOT_BAD) · 🟡 negocjuj (AI) = agent radzi negocjować (bez TOP) ·
    🟡 negocjuj = zarobek > 0, ale poniżej TOP albo z flagą (np. są tańsze) · 🔴 AI odradza · ⚪ pomiń / brak wyceny.
    Tylko widok – `score` w bazie (Discord, ranking) bez zmian."""
    top = top_mask(df.zysk, df.price, df.vs_market_pct)
    if "fair_conf" in df:                           # Z-4.4: wycena z małej liczby sprzedaży (pewność niska) to nie TOP
        top &= ~(df.fair_conf.eq("niska") & df.profile.ne("komputery"))
    ryz = df.fl.map(lambda x: bool(set(x) & jakosc.HOT_BAD))
    odp = df.fl.map(lambda x: "ai_odpusc" in x)
    neg = df.fl.map(lambda x: "ai_negocjuj" in x)
    z = df.zysk
    return pd.Series(np.select([odp, neg, top & ~ryz, z > 0, z.notna()],
                               [W_ODPUSC, W_NEG_AI, W_KUPUJ, W_NEG, W_POMIN], W_BRAK), index=df.index)


def ukryte(frame: pd.DataFrame) -> pd.Series:
    """Jeden zbiór ukrytych w panelu (D-3): flagi jakosc.UKRYTE_W_PANELU albo ≥ 65% poniżej rynku."""
    h = frame.fl.map(lambda x: bool(set(x) & jakosc.UKRYTE_W_PANELU))
    return h | (frame.vs_market_pct <= jakosc.PODEJRZANIE_TANIO_PCT).fillna(False)


def ukryte_opis(hidden: pd.DataFrame, duplikaty: int = 0) -> str:
    """Podpis „ukryto N: handlarze X · stary tani Y · … · duplikaty D” (każda oferta liczona raz – pierwszy powód)."""
    ile: dict[str, int] = {}
    for fl, vs in zip(hidden.fl, hidden.vs_market_pct):
        fs = set(fl)
        why = next((n for n, z in jakosc.UKRYTE_POWODY if fs & z), None)
        if why is None:
            why = "podejrzanie tanie" if pd.notna(vs) and vs <= jakosc.PODEJRZANIE_TANIO_PCT else "inne"
        ile[why] = ile.get(why, 0) + 1
    czesci = [f"{k} {v}" for k, v in sorted(ile.items(), key=lambda kv: -kv[1])]
    if duplikaty:
        czesci.append(f"duplikaty {duplikaty}")
    if not len(hidden):
        return f"scalono duplikaty: {duplikaty}" if duplikaty else ""
    return f"ukryto {len(hidden) + duplikaty}: " + " · ".join(czesci)


def styled(frame: pd.DataFrame, wyroznij: bool = False, fmt: dict | None = None):
    """Kolory i formaty liczb w tabeli (zysk na zielono, tanio vs wartość, niska pewność). Duże tabele bez stylu
    (Styler jest wolny) – wtedy formaty z column_config. wyroznij=True: wiersze TOP z delikatnym bursztynowym tłem.
    fmt: dodatkowe formaty kolumn (nazwa -> funkcja), np. dla tabeli modeli. Wyświetlaj przez tabela() – zwykłe
    st.dataframe z column_config(format=…) nadpisuje formaty Stylera."""
    if "model_key" in frame:                         # komputery bez procesora: klucz „(procesor ?)” tylko w bazie
        mk = frame.model_key
        if mk.astype(str).str.contains("(procesor ?)", regex=False).any():
            frame = frame.assign(model_key=mk.str.replace("(procesor ?)", "(procesor nieznany)", regex=False))
    if frame.size > (90000 if wyroznij else 40000):
        return frame
    top = None
    if wyroznij and "werdykt_ui" in frame:           # jeden werdykt (Z-2.2): TOP = 🟢 kupuj (bez AI „negocjuj/odpuść”)
        top = frame.werdykt_ui.eq(W_KUPUJ)
    elif wyroznij and "zysk" in frame and "price" in frame:
        top = top_mask(frame.zysk, frame.price, frame.vs_market_pct if "vs_market_pct" in frame else None)
    c = colors()
    frame = frame.copy()
    # sortowanie po kliknięciu w nagłówek działa na WARTOŚCIACH: kolumna z samymi liczbami (z None, typ object) ma
    # zostać liczbą, a nie zamienić się w napisy („—”, „1 799”) sortowane alfabetycznie
    for col in frame.columns:
        if frame[col].dtype == object and col not in ("url", "podglad", "foto"):
            nn = frame[col].notna()
            if nn.any() and frame[col][nn].map(lambda x: isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, bool)).all():
                frame[col] = pd.to_numeric(frame[col], errors="coerce")
    for col in frame.columns:                        # puste pola tekstowe: „—” zamiast szarego „None”
        if frame[col].dtype == object and col not in ("url", "podglad", "foto"):
            frame[col] = frame[col].where(frame[col].notna(), "—")
        elif col in ("url", "podglad", "foto"):      # brak zdjęcia/linku: pusta komórka, nie napis „None”
            frame[col] = frame[col].where(frame[col].notna(), "")
    if "fair_conf" in frame:
        frame["fair_conf"] = frame.fair_conf.replace({"srednia": "średnia"})
    wlasne, fmt = {**_FMT, **(fmt or {})}, {}
    for col in frame.columns:
        if col in wlasne:
            fmt[col] = wlasne[col]
        elif pd.api.types.is_float_dtype(frame[col]):
            fmt[col] = _NUM                          # bez tego Styler pokazałby 8000.000000
        elif pd.api.types.is_datetime64_any_dtype(frame[col]):
            fmt[col] = _DATA                         # data zostaje datą (sortowanie), widać „05.12 17:46”
        elif frame[col].dtype == object and col not in ("url", "podglad", "foto"):
            fmt[col] = _TXT
    s = frame.style.format(fmt)
    if top is not None and top.any():
        tlo = "background-color:rgba(245,158,11,.10)" if dark() else "background-color:rgba(245,158,11,.09)"
        # Z-5.2: style całymi kolumnami (numpy), nie funkcją na każdy wiersz/komórkę – 1 000 wierszy ~0,1 s mniej
        t_ = top.reindex(frame.index, fill_value=False).to_numpy(bool)
        s = s.apply(lambda f: pd.DataFrame(np.repeat(np.where(t_, tlo, "")[:, None], f.shape[1], axis=1),
                                           index=f.index, columns=f.columns), axis=None)
    if "zr" in frame and frame.zr.eq("V").any():         # Etap 3: Vinted subtelnie – znak „V” i tytuł w kolorze Vinted
        v_ = frame.zr.eq("V").to_numpy(bool)
        for col in [x for x in ("zr", "title") if x in frame]:
            s = s.apply(lambda f: np.where(v_, f"color:{c['vinted']};font-weight:600" if f.name == "zr" else f"color:{c['vinted']}", ""),
                        subset=[col])
    for col in ("zysk", "ai_zysk"):
        if col in frame:
            s = s.apply(lambda v: np.where(v.notna() & v.fillna(0).ne(0), np.where(v.fillna(0) > 0,
                        f"color:{c['good']};font-weight:600", f"color:{c['muted']}"), ""), subset=[col])
    if top is not None and top.any() and "zysk" in frame:
        s = s.apply(lambda col: np.where(top.reindex(col.index, fill_value=False).to_numpy(bool), "font-weight:800", ""),
                    subset=["zysk"])
    if "vs_market_pct" in frame:
        s = s.map(lambda v: f"color:{c['good']}" if pd.notna(v) and v <= -25 else "", subset=["vs_market_pct"])
    if "zmiana" in frame:
        s = s.map(lambda v: (f"color:{c['good']}" if v < 0 else f"color:{c['warn']}") if pd.notna(v) and v else "",
                  subset=["zmiana"])
    if "fair_conf" in frame:
        s = s.map(lambda v: f"color:{c['warn']}" if v == "niska" else "", subset=["fair_conf"])
    return s


def bez_formatu(cfg: dict, kolumny) -> dict:
    """column_config bez `format` w kolumnach liczbowych z listy (typ, szerokość, pomoc zostają) – przy Stylerze
    formaty liczb (spacja tysięcy, „−”, „—”) daje Styler, a format z column_config by je nadpisał (Z-3.1)."""
    out = dict(cfg)
    for k in kolumny:
        c = cfg.get(k)
        if isinstance(c, dict) and (c.get("type_config") or {}).get("type") == "number" and c["type_config"].get("format"):
            out[k] = {**c, "type_config": {**c["type_config"], "format": None}}
    return out


def tabela(frame: pd.DataFrame, cfg: dict | None = None, wyroznij: bool = False, fmt: dict | None = None, **kw):
    """Jedna tabela panelu (Z-3.1): C.styled (kolory, formaty „1 799 zł”, „+106 zł”, „−45%”, „—”) + column_config
    bez `format` przy Stylerze. Za duża ramka na Styler – zostają formaty z column_config, puste pola „—”
    (placeholder). kw -> st.dataframe (key, on_select, height…)."""
    s = styled(frame, wyroznij, fmt)
    cfg = cfg or {}
    if not isinstance(s, pd.DataFrame):
        cfg = bez_formatu(cfg, frame.columns)
    kw.setdefault("hide_index", True)
    kw.setdefault("width", "stretch")
    return st.dataframe(s, column_config=cfg, **kw)


def table_height(n: int, max_rows: int = 24, row: int = ROW_H) -> int:
    return 40 + row * max(1, min(n, max_rows))


# ---------------- karta oferty (jedna dla wszystkich stron) ----------------
def _kv(pairs, one: bool = False) -> str:
    return (f'<dl class="kv{" one" if one else ""}">'
            + "".join(f"<dt>{esc(k)}</dt><dd>{v}</dd>" for k, v in pairs) + "</dl>")


def _num(v, cls: str = "") -> str:
    return f'<span class="mono {cls}">{esc(v)}</span>'


def _facts(r) -> list[tuple[str, str]]:
    """Pary (etykieta, gotowy HTML) – dwie na wiersz."""
    f = [("Cena", _num(zl(r.price))), ("Koszt z dost.", _num(zl(r.total_cost)))]
    f.append(("Wartość", _num(zl(r.wartosc))))
    if pd.notna(r.zysk):
        f.append(("Zysk", _num(zl_signed(r.zysk), "g" if r.zysk > 0 else "b")))
    else:
        f.append(("Zysk", _num("—", "m")))
    if pd.notna(r.vs_market_pct):
        f.append(("vs wartość", _num(pct(r.vs_market_pct), "g" if r.vs_market_pct <= -25 else "")))
    f.append(("Pewność", esc(r.fair_conf or "—")))
    if pd.notna(r.target_price) and r.target_price < (r.price or 0):
        f.append(("Cena docelowa", _num("≤ " + zl(r.target_price))))
    f.append(("Stan", esc(r.condition or "—")))
    if isinstance(r.model_key, str):
        f.append(("Grupa", esc(r.model_key)))
    cechy = [f"{int(r.capacity_gb)} GB" if pd.notna(r.capacity_gb) else None, r.typ if isinstance(r.typ, str) else None,
             f"kondycja {int(r.health_pct)}%" if pd.notna(r.health_pct) else None,
             f"{int(r.hours)} h" if pd.notna(r.hours) else None,
             f"{r.pln_per_tb:.0f} zł/TB" if pd.notna(r.pln_per_tb) else None]
    if any(cechy):
        f.append(("Cechy", esc(" · ".join(x for x in cechy if x))))
    if pd.notna(r.seller_id):
        since = f" · od {r.seller_since[:4]}" if isinstance(r.seller_since, str) else ""
        f.append(("Sprzedawca", esc(f"{r.seller_name or '?'} · {str(r.sprzedawca).split(' ', 1)[-1]}{since}")))
    f.append(("Wystawione", esc(f"{days(r.dni_olx)} (od {r.na_olx or '?'})")))
    f.append(("Obniżki", esc(f"{int(r.obnizki)}" if pd.notna(r.obnizki) and r.obnizki else "brak")))
    if r.flagi:
        f.append(("Flagi", f'<span class="w">{esc(r.flagi)}</span>'))
    return f


def _wycena_html(r) -> str:
    """Jak bot policzył wartość: poziomy porównań, korekty, dostawa, płynność + rachunek części komputera."""
    w = jd(getattr(r, "wy", None)) or wycena_oferty(int(r.id))
    out = '<div class="sec">Jak bot policzył wartość</div>'
    src = w.get("zrodlo")
    if src == "reczna":
        out += '<div class="note g">👤 Cena ustalona przez zespół w 💰 Cenniku.</div>'
    elif src == "sprzedaz":
        out += '<div class="note g">🟢 Z cen SPRZEDAŻY (ogłoszenia zdjęte z OLX + Wasze wpisy).</div>'
    elif src == "oferty":
        out += ('<div class="note w">🟡 Tymczasowo: najtańsza ćwiartka cen wystawienia – za mało sprzedaży tego '
                'modelu. Ustal cenę w 💰 Cenniku, jeśli wiesz lepiej.</div>')
    if w.get("poziomy"):
        what = "Ofert" if src == "oferty" else "Sprzedaży"
        rows = "".join(f'<tr><td>{esc(str(lv["poziom"]))}</td><td class="n m">{float(lv["ofert"]):.0f}</td>'
                       f'<td class="n">{zl(lv["wartosc"])}</td></tr>' for lv in w["poziomy"])
        out += (f'<table class="tb"><tr><th>Poziom porównań</th><th class="n">{what}</th><th class="n">Wartość</th></tr>'
                f'{rows}</table>')
    else:
        out += '<div class="note m">Brak wyceny rynkowej (za mało porównywalnych ofert).</div>'
    pl = w.get("plynnosc") or {}
    pairs = [("Korekty", esc(", ".join(w.get("korekty") or []) or "brak")),
             ("Dostawa", esc(w.get("dostawa") or (("Przesyłka Vinted" if getattr(r, "zrodlo", "olx") == "vinted" else "Przesyłka OLX")
                                                  if r.przesylka else "odbiór osobisty")))]
    if w.get("tanszych") is not None:
        n = int(w["tanszych"])
        pairs.append(("Tańsze teraz", f'<span class="{"b" if n >= 3 else "g" if n == 0 else ""}">'
                                      f'{n} ogłosz. tego modelu (📦/📍) taniej</span>'))
    if pl:
        pairs.append(("Rynek", esc(f"{pl.get('aktywnych', 0)} aktywnych · {pl.get('sprzedanych', pl.get('sprzedanych_30d')) or 0} "
                                   f"sprzedanych w {pl.get('okno_dni', 30)} dni")))
        pairs.append(("Schodzi w", esc(days(pl.get("dni_do_sprzedazy")) + " (średnio)"
                                       if pl.get("dni_do_sprzedazy") is not None else "za mało danych")))
    out += '<div style="height:6px"></div>' + _kv(pairs, one=True)
    if r.profile == "komputery":
        out += '<div style="height:10px"></div>' + _pc_parts_html(r)
    return out


def _pc_parts_html(r) -> str:
    """Komputer: rachunek bota – dokładnie te wartości części, z których bot policzył zysk."""
    ex = jd(r.pc)
    parts = ex.get("czesci") or {}
    head = '<div class="sec">Części wg bota</div>'
    if not parts:
        return head + '<div class="note w">Brak wyceny części – bot nie rozpoznał procesora ani karty.</div>'
    what = _bot_part_names(ex)
    rows = "".join(f'<tr><td class="m">{esc(k)}</td><td>{esc(str(what.get(k) or ""))}</td><td class="n">{zl(v)}</td></tr>'
                   for k, v in parts.items())
    fee = (cfg().get("komputery") or {}).get("koszt_sprzedazy_pct", 10)
    out = head + f'<table class="tb">{rows}'
    if ex.get("wartosc_czesci") is not None and ex.get("zysk_zl") is not None:
        z = ex["zysk_zl"]
        out += (f'<tr class="sum"><td colspan=2>Suma części</td><td class="n">{zl(ex["wartosc_czesci"])}</td></tr>'
                f'<tr><td colspan=2 class="m">− koszty sprzedaży {fee}% i cena zakupu</td><td></td></tr>'
                f'<tr class="sum"><td colspan=2>Zysk</td><td class="n {"g" if z >= 0 else "b"}">{zl_signed(z)} '
                f'({ex.get("rentownosc_pct", 0):+.0f}%)</td></tr>')
    elif ex.get("ocena_rent") == "brak_wyceny":
        out += '<tr><td colspan=3 class="m">Bez zysku: zestaw poniżej minimalnej ceny albo bez procesora/karty.</td></tr>'
    out += "</table>"
    out += _pc_set_price(r, ex)
    if ex.get("brakuje"):
        out += f'<div class="note w">Bez wyceny: {esc(", ".join(ex["brakuje"]))} – zysk może być wyższy.</div>'
    if ex.get("handlarz"):
        out += f'<div class="note b">Handlarz: {esc(", ".join(ex["handlarz"]))}</div>'
    return out


def _pc_set_price(r, ex: dict) -> str:
    """Po ile sprzedaje się CAŁY taki zestaw (💰 Cennik: konfiguracja+RAM > konfiguracja > klasa)."""
    from src import wycena
    key = r.model_key if isinstance(r.model_key, str) else None
    if not key or not ex.get("cpu_key"):
        return ""
    keys = ([f"komputery|pelna|{key}|{int(ex['ram_gb'])}"] if ex.get("ram_gb") else []) + [
        f"komputery|model|{key}", f"komputery|klasa|{wycena.pc_class(key)}"]
    try:
        with connect() as c:
            rows = {k: (n, cena, zr, ns) for k, n, cena, zr, ns in c.execute(
                f"""SELECT klucz, nazwa, cena, zrodlo, n_sprzedazy FROM cennik_dzienny
                    WHERE dzien = (SELECT MAX(dzien) FROM cennik_dzienny) AND klucz IN ({",".join("?" * len(keys))})""",
                keys)}
    except sqlite3.Error:
        return ""
    hit = next((k for k in keys if k in rows and rows[k][1]), None)
    if not hit:
        return ""
    name, cena, zr, ns = rows[hit]
    src = {"sprzedaz": f"z {ns:.0f} sprzedaży", "reczna": "cena ustalona", "oferty": "tymczasowo z ofert"}.get(zr, "")
    return (f'<div class="note">💰 Cały zestaw <b>{esc(name)}</b> sprzedaje się za ok. '
            f'<span class="mono">{zl(cena)}</span> <span class="m">({esc(src)})</span></div>')


def pos_name(k: str) -> str:
    """Czytelna nazwa pozycji cennika z klucza ("karty_graficzne|model|RTX 3060 12GB" -> "RTX 3060 12GB")."""
    from src import wycena
    parts = (k or "").split("|")
    if len(parts) < 3 or parts[1] == "nierozpoznane":
        return "❓ bez rozpoznanego modelu"
    n = wycena.key_name(tuple(parts))
    if parts[0] == "dyski":
        for typ, label in TYPE_LABELS.items():
            if n.startswith(typ + " "):
                return label + n[len(typ):]
    return n.replace("(procesor ?)", "(procesor nieznany)")              # klucz bez zmian, tylko nazwa


def viz() -> dict:
    """Kolory wykresów wg motywu – sprawdzone skryptem validate_palette (dataviz) na tłach panelu #F6F7F9 / #0B0D11:
    s1–s3 kategorie (wszystkie pary rozróżnialne także przy daltonizmie), lo/hi dwa odcienie jednej barwy (para "przed/po").
    W jasnym motywie s2/s3 mają kontrast < 3:1 -> wykres zawsze z podpisami albo tabelą danych."""
    # cat = 5 kategorii w stałej kolejności (sprawdzone dla par sąsiednich: linie, słupki) – kolor idzie za modelem
    if dark():
        return {"s1": "#3987e5", "s2": "#d95926", "s3": "#199e70", "lo": "#184f95", "hi": "#6da7ec",
                "cat": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"],
                "text": "#C9D0DA", "muted": "#A9B2C1", "rule": "#262C37", "bg": "#0B0E13"}
    return {"s1": "#2a78d6", "s2": "#eb6834", "s3": "#1baf7a", "lo": "#6da7ec", "hi": "#1c5cab",
            "cat": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"],
            "text": "#374151", "muted": "#4B5363", "rule": "#E4E7EC", "bg": "#F6F7F9"}


def _bot_part_names(ex: dict) -> dict:
    return {"procesor": ex.get("cpu_key") or ex.get("cpu"), "karta": ex.get("gpu_key") or ex.get("gpu"),
            "RAM": f"{ex.get('ram_gb')} GB {ex.get('ddr') or ''}" if ex.get("ram_gb") else "",
            "dyski": ", ".join(f"{d['gb']} GB {d.get('typ', '')}" for d in ex.get("dyski") or []),
            "reszta": "płyta, zasilacz, obudowa (szacunek)"}


PART_KEY = {"procesor": "procesor", "cpu": "procesor", "karta": "karta", "gpu": "karta", "ram": "RAM",
            "dysk": "dyski", "dyski": "dyski", "ssd": "dyski", "hdd": "dyski", "dodatki": "dodatki",
            "monitor": "dodatki"}


def _kosztorys_html(d: dict, r) -> str:
    """Kosztorys agenta obok rachunku bota (komputery) – od razu widać, gdzie bot zawyża albo zaniża."""
    bot = jd(r.pc).get("czesci") or {}
    agent, models = {}, {}
    for p in d.get("kosztorys") or []:
        k = PART_KEY.get(str(p.get("czesc", "")).strip().lower(), "reszta")
        agent[k] = agent.get(k, 0) + (p.get("wartosc_zl") or 0)
        models.setdefault(k, []).append(str(p.get("model") or ""))
    keys = [k for k in ("procesor", "karta", "RAM", "dyski", "reszta", "dodatki") if k in agent or k in bot]
    c = lambda a, b: "w" if a is not None and b is not None and abs(a - b) >= 50 else ""
    rows = "".join(f'<tr><td class="m">{esc(k)}</td><td>{esc(" + ".join(m for m in models.get(k, []) if m))}</td>'
                   f'<td class="n">{zl(agent.get(k))}</td><td class="n {c(agent.get(k), bot.get(k))}">{zl(bot.get(k))}</td></tr>'
                   for k in keys)
    k = d.get("_kosztorys") or {}
    ex = jd(r.pc)
    sum_b = ex.get("wartosc_czesci") if ex.get("wartosc_czesci") is not None else (sum(bot.values()) if bot else None)
    rows += (f'<tr class="sum"><td colspan=2>Suma części</td><td class="n">{zl(k.get("suma", sum(agent.values())))}</td>'
             f'<td class="n">{zl(sum_b)}</td></tr>')
    if k or ex.get("zysk_zl") is not None:
        za, zb = k.get("zysk"), ex.get("zysk_zl")
        rows += (f'<tr class="sum"><td colspan=2>Zysk</td><td class="n {"g" if (za or 0) > 0 else "b"}">{zl_signed(za)}</td>'
                 f'<td class="n {"g" if (zb or 0) > 0 else "b"}">{zl_signed(zb)}</td></tr>')
    return ('<table class="tb"><tr><th>Część</th><th>Model (agent)</th><th class="n">Agent</th><th class="n">Bot</th></tr>'
            f'{rows}</table>')


def render_analysis(res: dict, r=None) -> None:
    """Wynik analizy agenta AI – zwięźle: werdykt, uzasadnienie, kosztorys (komputery), wady, pytania."""
    d = res["data"]
    v = d.get("werdykt")
    cls = {"KUPUJ": "g", "NEGOCJUJ": "w", "ODPUŚĆ": "b"}.get(v, "m")
    meta = d.get("_meta") or {}
    stale = (r is not None and meta.get("cena") is not None and pd.notna(r.price) and abs(meta["cena"] - r.price) > 0.5)
    prop = (f' · proponuje <span class="mono">{zl(d["proponowana_cena_zl"])}</span>'
            if d.get("proponowana_cena_zl") else "")
    html = (f'<div><span class="vd {cls}">{esc(v or "—")}</span><span class="meta">{prop}</span></div>'
            f'<div class="note">{esc(d.get("uzasadnienie", ""))}</div>')
    if stale:
        html += (f'<div class="note w">⚠️ Werdykt dotyczy ceny {zl(meta["cena"])} – cena się zmieniła, '
                 f'warto analizować ponownie.</div>')
    if d.get("kosztorys") and r is not None:
        html += '<div style="height:8px"></div>' + _kosztorys_html(d, r)
    elif d.get("kosztorys"):
        html += '<table class="tb">' + "".join(
            f'<tr><td class="m">{esc(str(p.get("czesc", "")))}</td><td>{esc(str(p.get("model", "")))}</td>'
            f'<td class="n">{zl(p.get("wartosc_zl"))}</td></tr>' for p in d["kosztorys"]) + "</table>"
    wady = d.get("wady") or d.get("ryzyka") or []
    if wady:
        html += '<div class="meta" style="margin-top:8px">Wady</div><ul class="ls">' + "".join(
            f"<li>{esc(x)}</li>" for x in wady) + "</ul>"
    if d.get("pytania_do_sprzedawcy"):
        html += '<div class="meta">Zapytaj sprzedawcę</div><ul class="ls">' + "".join(
            f"<li>{esc(x)}</li>" for x in d["pytania_do_sprzedawcy"]) + "</ul>"
    if d.get("ocena_ceny"):
        html += f'<div class="meta">Ocena ceny</div><div class="note" style="margin:0 0 6px">{esc(d["ocena_ceny"])}</div>'
    if d.get("zgodnosc_z_ogloszeniem"):
        html += (f'<div class="meta">Zgodność ze zdjęciami</div>'
                 f'<div class="note" style="margin:0 0 6px">{esc(d["zgodnosc_z_ogloszeniem"])}</div>')
    cost = res.get("cost_usd") or meta.get("koszt_usd") or 0
    html += (f'<div class="meta">{esc(res["created_at"][:16].replace("T", " "))} UTC · {esc(res["model"])} · '
             f'zdjęć {meta.get("zdjec", "?")} · {cost:.4f} $</div>')
    st.html(html)
    z = {k: v for k, v in (d.get("ze_zdjec") or {}).items() if v not in (None, "", [])}
    if z:
        with st.popover("🔎 Odczytane ze zdjęć"):
            st.json(z)


def _ai_section(r) -> None:
    st.html('<div class="sec">Agent AI</div>')
    ok, msg = llm.available()
    with connect() as c:
        last = llm.last_analysis(c, int(r.id))
    if last:
        render_analysis(last, r)
    else:
        st.html('<div class="note m">Agent jeszcze nie sprawdzał tej oferty. Trafi do selekcji, gdy wejdzie do '
                'czołówki rankingu działu.</div>')
    label = "🔁 Analizuj ponownie" if last else "🤖 Analizuj teraz (zdjęcia + opis)"
    if st.button(label, key=f"ai_{int(r.id)}", disabled=not ok, type="secondary" if last else "primary",
                 help="Agent AI ogląda zdjęcia i czyta opis; werdykt koryguje opłacalność i trafia na Discord (#🤖)."):
        with st.spinner("Agent AI ogląda zdjęcia i czyta ogłoszenie (zwykle 15–60 s)..."):
            conn = dbmod.connect(DB)
            try:
                res = llm.analyze(conn, int(r.id))
                from src.extract import refresh_offer
                from src.sprawdzanie import post_analysis
                post_analysis(conn, int(r.id), res)
                refresh_offer(conn, int(r.id))           # dane ze zdjęć + korekta opłacalności
                invalidate()                             # ranking i statusy odświeżą się w tle
                st.rerun()
            except RuntimeError as e:
                st.error(str(e))
            except sqlite3.Error as e:
                st.caption(f"Analiza zrobiona, ale nie udało się zapisać zmian w bazie ({e.__class__.__name__}).")
            finally:
                conn.close()
    if not ok:
        st.caption(msg)


def _similar(r, df: pd.DataFrame) -> None:
    same = df[(df.active == 1) & (df.profile == r.profile) & (df.id != r.id)]
    if isinstance(r.model_key, str):
        same, what = same[same.model_key == r.model_key], f"„{r.model_key}”"
    elif pd.notna(r.capacity_gb) and isinstance(r.typ, str):
        same, what = same[(same.typ == r.typ) & (same.capacity_gb == r.capacity_gb)], f"{r.typ} {int(r.capacity_gb)} GB"
    else:
        return
    with st.expander(f"🔁 Takie same w bazie: {what} ({len(same)})"):
        if same.empty:
            st.caption("Brak innych aktywnych ofert tego produktu.")
            return
        cheaper = int((same.price < r.price).sum()) if pd.notna(r.price) else 0
        st.caption(f"od {zl(same.price.min())} · mediana {zl(same.price.median())} · "
                   + (f"**{cheaper} tańszych od tej**" if cheaper else "**ta jest najtańsza** 👍"))
        t = same.sort_values("price")[["dost", "title", "url", "price", "vs_market_pct", "city", "dni_olx"]].head(30)
        tabela(t, COLS, row_height=ROW_H, height=table_height(len(t), 12), key=f"sim_{int(r.id)}")


def offer_detail(r, df: pd.DataFrame, nr: int | None = None) -> None:
    """Karta oferty pod tabelą: fakty | jak bot policzył wartość | agent AI, niżej prowadzenie, zdjęcia, podobne."""
    oid = int(r.id)
    vs = (f'<span class="mono {"g" if r.vs_market_pct <= -25 else "w" if r.vs_market_pct > 0 else ""}">'
          f'{pct(r.vs_market_pct)} vs wartość</span>' if pd.notna(r.vs_market_pct) else "")
    status = f"<span>{esc(r.status_ai)}</span>" if r.status_ai else '<span class="m">⏳ czeka na agenta</span>'
    vt = getattr(r, "zrodlo", "olx") == "vinted"
    where = ("📦 Vinted – wysyłka" if vt else ("📦 Przesyłka OLX" if r.przesylka else "tylko odbiór") + f" · {r.city or '?'}" + (
        f" · {r.km:.0f} km" if pd.notna(r.km) and not r.lokalnie else ""))
    meta = " · ".join(x for x in [f"#{nr} w rankingu" if nr else None, r.dzial, getattr(r, "werdykt_ui", None) or r.ocena or "bez oceny"] if x)
    st.html(f'<div class="meta">{znaczek_vinted() if vt else ""}{esc(meta)}</div><div class="ttl">{esc(r.title)}</div>'
            f'<div class="pr"><span class="p">{zl(r.price)}</span>{vs}{status}'
            f'<span class="meta">{esc(where)}</span></div>')
    c1, c2, c3 = st.columns([1.15, 1, 1.2], gap="small", border=True)
    with c1:
        st.html('<div class="sec">Oferta</div>' + _kv(_facts(r)))
        b = st.columns(2)
        if b[0].button("⏭️ Pomiń", key=f"sk_{oid}", width="stretch", help="Nie pokazuj więcej (wróci, jeśli stanieje)"):
            if save_skip(oid, float(r.price) if pd.notna(r.price) else None):
                st.toast("Pominięta – wróci, jeśli stanieje")
                st.rerun()
            st.warning("Ta wersja panelu jest tylko do odczytu.")
        b[1].link_button("Vinted ↗" if vt else "OLX ↗", r.url, width="stretch")
    with c2:
        st.html(_wycena_html(r))
    with c3:
        if r.profile == "komputery":
            _kz_section(r)
        _ai_section(r)

    # sekcja „⭐ Prowadzenie” (etap, kto prowadzi) usunięta 16.11 razem ze stroną Obserwowane
    with connect() as c:
        row = c.execute("SELECT description, raw_json FROM offers WHERE id = ?", (oid,)).fetchone()
        hist = pd.read_sql("SELECT seen_at AS kiedy, price AS cena FROM price_history WHERE offer_id = ? "
                           "ORDER BY seen_at", c, params=(oid,))
    desc, raw = (row or ("", "{}"))
    urls = llm.photo_urls(json.loads(raw or "{}"), n=10)
    with st.expander(f"📷 Zdjęcia ({len(urls)}) i opis sprzedawcy", expanded=False):
        if urls:
            st.image(urls[0], width=520)
            if len(urls) > 1:
                st.image(urls[1:], width=96)
        st.text_area("Opis sprzedawcy", desc or "", height=220, disabled=True, key=f"desc_{oid}")
    if len(hist) > 1:
        with st.expander(f"📉 Historia ceny ({len(hist)})"):
            st.dataframe(hist, hide_index=True, width="stretch", row_height=ROW_H)
    _similar(r, df)
