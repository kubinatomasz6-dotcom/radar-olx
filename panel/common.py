"""Wspólne elementy panelu: dane z bazy, wygląd (motyw jasny/ciemny, gęste tabele), karta oferty (jedna dla wszystkich
stron), obserwowane, eksport.

Zasada: panel pokazuje to samo co Discord i ranking – te same zasady (src/ranking.py, src/jakosc.py, src/wycena.py),
żadnych osobnych, równoległych reguł w panelu.
Motyw: kolory w .streamlit/config.toml ([theme.light] / [theme.dark]); własne HTML-e w panelu używają tylko zmiennych
CSS liczonych od koloru tekstu (currentColor), więc same pasują do obu motywów.
"""
import json
import os
import sqlite3
import threading
import time
from html import escape as esc
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import pandas as pd
import streamlit as st

from src import aktualnosc, lokalizacja
from src import db as dbmod
from src import llm
from src.score import load_config

ROOT = Path(__file__).resolve().parent.parent
DB = Path(os.getenv("OLX_DB") or ROOT / "data" / "olx.db")

PROFILE_UI = {
    "dyski": {"name": "Dyski", "short": "Dyski", "icon": "💽", "typ": "Typ dysku", "cap": "Pojemność [GB]"},
    "karty_graficzne": {"name": "Karty graficzne", "short": "Karty", "icon": "🎮", "typ": "Producent układu",
                        "cap": "VRAM [GB]"},
    "procesory": {"name": "Procesory", "short": "Procesory", "icon": "🧠", "typ": "Socket", "cap": None},
    "ram": {"name": "Pamięci RAM", "short": "RAM", "icon": "🧩", "typ": "Typ pamięci", "cap": "Pojemność [GB]"},
    "komputery": {"name": "Komputery", "short": "Komputery", "icon": "🖥️", "typ": "Typ", "cap": "RAM [GB]"},
}
TYPE_LABELS = {
    "nvme_gen5": "NVMe Gen5", "nvme_gen4": "NVMe Gen4", "nvme_gen3": "NVMe Gen3", "nvme": "NVMe (gen. ?)",
    "m2_sata": "M.2 SATA", "sata_25": "SATA 2,5\"", "zewnetrzny_ssd": "SSD zewnętrzny", "sas_ssd": "SSD SAS",
    "ssd": "SSD (typ ?)", "hdd_35": "HDD 3,5\"", "hdd_25": "HDD 2,5\"", "zewnetrzny_hdd": "HDD zewnętrzny",
    "sas_hdd": "HDD SAS", "hdd": "HDD (typ ?)",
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
WATCH_STATUSES = ["obserwuję", "napisałem", "czekam na odpowiedź", "umówione", "kupione", "odpuszczone"]
COND_SHORT = {"Nowe": "nowy", "Używane": "używany", "Uszkodzone": "uszkodzony"}
ROW_H = 30                                   # wysokość wiersza w tabelach (gęsto, ale czytelnie)


def cfg() -> dict:
    return load_config()


def pref_city() -> str:
    return ((cfg().get("preferencje") or {}).get("miasto") or "Warszawa").strip()


def dzial(p: str) -> str:
    u = PROFILE_UI.get(p)
    return f"{u['icon']} {u['name']}" if u else p


def zl(v) -> str:
    return f"{v:,.0f} zł".replace(",", " ") if v is not None and pd.notna(v) else "—"


def zl_signed(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:+,.0f} zł".replace(",", " ").replace("-", "−")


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
        return {"good": "#34D399", "warn": "#FF9A52", "bad": "#FF6B6B", "blue": "#7DB4FF", "muted": "#98A2B3"}
    return {"good": "#047857", "warn": "#B4470B", "bad": "#B42318", "blue": "#1D4ED8", "muted": "#5B6472"}


# ---------------- MOTYW (jeden dla całej strony, projekt Claude Design „Radar OLX – nowe menu”, 28.11) ----------------
# Czcionki: Inter (tekst), Space Grotesk (nagłówki, duże liczby), JetBrains Mono (ceny, kody) – ładowane przez
# .streamlit/config.toml. Kolory: tokeny niżej (jasny/ciemny z TOKENY) + semantyczne liczone od currentColor.
TOKENY = {
    "light": {"acc": "#3B6BF5", "acc2": "#1D3FAF", "card": "#FFFFFF", "soft": "#F1F3F6", "line": "#E4E7EC",
              "line2": "#D3D8E0", "ink": "#111827", "muted": "#5B6472", "shadow": "0 1px 2px rgba(16,24,40,.06)"},
    "dark": {"acc": "#6E9BFF", "acc2": "#C9D8FF", "card": "#12161D", "soft": "#161B22", "line": "#262C37",
             "line2": "#343B48", "ink": "#EEF1F5", "muted": "#98A2B3", "shadow": "0 1px 2px rgba(0,0,0,.4)"},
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
[data-testid="stTabs"] [role="tablist"]{gap:4px;border-bottom:1px solid var(--line)}
[data-testid="stTabs"] button[role="tab"]{font-weight:600;padding:8px 12px;border-radius:var(--r-s) var(--r-s) 0 0}
[data-testid="stTabs"] button[role="tab"] p{font-weight:600;font-size:14px}
[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p{color:var(--acc)}
[data-testid="stTabs"] button[role="tab"]:hover{background:var(--soft)}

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

/* własne elementy panelu */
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


def bez_duplikatow(d: pd.DataFrame) -> pd.DataFrame:
    """Ta sama oferta wystawiona wiele razy (ten sam tytuł i cena; krótki tytuł – też ten sam sprzedawca) -> jedno:
    pierwsze w kolejności ramki (sortowanie z priorytetem Warszawa / Przesyłka OLX), w tytule „×N ogłoszeń (duplikaty)”.
    Kolumna kopii = ile takich ogłoszeń."""
    if d is None or d.empty or "title" not in d or "price" not in d:
        return d
    kto = d["seller_id"].astype("string") if "seller_id" in d else pd.Series(pd.NA, index=d.index, dtype="string")
    if "seller_name" in d:
        kto = kto.fillna(d["seller_name"].astype("string"))
    kto = kto.fillna(d.index.to_series().astype("string"))        # bez sprzedawcy: nie łączymy
    tyt = d.title.fillna("").str.lower().str.replace(r"[^0-9a-ząćęłńóśźż]+", " ", regex=True).str.strip()
    # długi, szczegółowy tytuł + ta sama cena = ta sama oferta, nawet z różnych kont (sieci handlarzy wystawiają
    # identyczne ogłoszenia z wielu kont); krótkie ogólne tytuły („rtx 3060”) łączymy tylko u tego samego sprzedawcy
    kto = kto.where(tyt.str.len() < 30, "")
    klucz = kto + "|" + tyt + "|" + d.price.round().astype("string")
    n = klucz.map(klucz.value_counts())
    out = d.assign(_k=klucz, kopii=n.values).drop_duplicates("_k", keep="first").drop(columns="_k")
    wiele = out.kopii > 1
    if wiele.any():
        out = out.copy()
        out.loc[wiele, "title"] = out.loc[wiele, "title"] + " · ×" + out.loc[wiele, "kopii"].astype(str) + " ogłoszeń (duplikaty)"
    return out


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
        if len(v) and v.str.match(r"^(https?:|/|data:)").any():     # linki i obrazki zostają puste
            continue
        data[c] = data[c].where(data[c].notna(), "—")
    return data


def _nakladka_tabel() -> None:
    from streamlit.delta_generator import DeltaGenerator
    if getattr(DeltaGenerator.dataframe, "_radar", False):
        return
    org = DeltaGenerator.dataframe

    def dataframe(self, data=None, *a, **k):
        return org(self, _bez_none(data), *a, **k)
    dataframe._radar = True
    DeltaGenerator.dataframe = dataframe
    st.dataframe = lambda *a, **k: dataframe(st._main, *a, **k)


_nakladka_tabel()

MOBILE_CSS = """<style>
@media (max-width: 640px){
  /* układ: mniej marginesów, niższy pasek u góry */
  [data-testid="stMainBlockContainer"]{padding:2.8rem .65rem 1.6rem !important}
  [data-testid="stVerticalBlock"]{gap:.5rem !important}
  .rh{gap:0 10px}.rh .t{font-size:20px}.rh .s{font-size:12px;width:100%;line-height:1.4}.rh .u{margin-left:0;font-size:11.5px}
  h2,[data-testid="stMarkdownContainer"] h2{font-size:1.15rem !important}
  h3,[data-testid="stMarkdownContainer"] h3{font-size:1rem !important}
  [data-testid="stMarkdownContainer"] p{font-size:14px}
  [data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{font-size:12px}
  /* chipy (działy, okno czasu, grupy, zakładki statusów): jeden rząd przewijany w bok */
  [data-testid="stButtonGroup"]>div{flex-wrap:nowrap !important;overflow-x:auto;scrollbar-width:none;
    -webkit-overflow-scrolling:touch;padding-bottom:2px}
  [data-testid="stButtonGroup"]>div::-webkit-scrollbar{display:none}
  [data-testid="stButtonGroup"] button{flex:0 0 auto !important;min-height:34px !important;padding:0 11px !important;
    white-space:nowrap}
  [data-testid="stButtonGroup"] button p{font-size:13px !important}
  /* pola: niższe, bez −/+ przy liczbach */
  [data-baseweb="select"]>div,[data-baseweb="input"],[data-testid="stNumberInputContainer"]{min-height:40px !important}
  [data-baseweb="select"] div,[data-baseweb="input"] input{font-size:14px !important}
  [data-testid="stNumberInputStepDown"],[data-testid="stNumberInputStepUp"]{display:none !important}
  [data-testid="stWidgetLabel"] p{font-size:12.5px}
  [data-testid="stHorizontalBlock"]{gap:.5rem !important}
  /* kafelki z liczbami po dwa w rzędzie */
  [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]){flex-wrap:wrap !important}
  [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"])>[data-testid="stColumn"]{flex:1 1 calc(50% - .5rem) !important;
    min-width:calc(50% - .5rem) !important;width:calc(50% - .5rem) !important}
  [data-testid="stMetric"]{padding:8px 10px}
  [data-testid="stMetricLabel"] p{font-size:11.5px}
  [data-testid="stMetricValue"]{font-size:1.1rem}
  /* zakładki, rozwijane, tabele, przyciski */
  [data-testid="stTabs"] [role="tablist"]{overflow-x:auto;flex-wrap:nowrap;scrollbar-width:none}
  [data-testid="stTabs"] button[role="tab"]{padding:6px 9px;white-space:nowrap}
  [data-testid="stTabs"] button[role="tab"] p{font-size:13px}
  [data-testid="stExpander"] summary{padding:9px 12px}
  [data-testid="stExpander"] summary p{font-size:13.5px}
  [data-testid="stDataFrame"],[data-testid="stDataFrameResizable"]{border-radius:10px}
  [data-testid^="stBaseButton-"]:not([data-testid="stBaseButton-tertiary"]){min-height:40px}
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


def _on_name() -> None:
    st.session_state["_ja_cookie"] = (st.session_state.get("ja") or "").strip()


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
def _swiezosc() -> dict | None:
    """Do kafelka w menu: wiek najnowszych danych i działy z danymi starszymi niż doba."""
    from src import admin
    try:
        with connect() as c:
            dz = admin.dzialy(c)
    except sqlite3.Error:
        return None
    hs = [d["h"] for d in dz if d["h"] is not None]
    if not hs:
        return None
    nazwa = lambda d: d["dzial"].split(" ", 1)[-1] if not d["dzial"][:1].isalnum() else d["dzial"]  # noqa: E731
    stare = [(nazwa(d), d["h"]) for d in dz if d["h"] is not None and d["h"] > 24]
    return {"h": min(hs), "stare": stare}


def _wiek(h: float) -> str:
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} dni"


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

    sw = _swiezosc()
    if sw is not None:
        kolor = "#10B981" if sw["h"] <= 2 and not sw["stare"] else "#F59E0B" if sw["h"] <= 24 else "#EF4444"
        t2 = (", ".join(f"{n}: {_wiek(h)}" for n, h in sw["stare"][:2]) + " · zrób update") if sw["stare"]             else "wszystkie działy aktualne"
        rk = st.session_state.get("_rk")
        sb.html(f'<a class="sb-card" href="update{"?rk=" + rk if rk else ""}" target="_self"><span class="d" style="background:{kolor};'
                f'box-shadow:0 0 0 3px {kolor}2e"></span><span style="flex:1;min-width:0"><span class="t1">Dane sprzed '
                f'{_wiek(sw["h"])}</span><span class="t2">{esc(t2)}</span></span></a>')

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
    spent = ai_spent_today()
    l, r = sb.columns([3, 2], vertical_alignment="center")
    l.html('<div class="sb-foot"><span>AI dziś <b>%s</b></span></div>'
           % ("–" if spent is None else f"{spent:.2f} $".replace(".", ",")))
    if logout and r.button("Wyloguj", icon=":material/logout:", type="tertiary", key="btn_wyloguj"):
        st.session_state["_wyloguj"] = True
        st.session_state.pop("_rk", None)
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
        return f"{name} {counts.get(x, 0)}" if counts is not None else name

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


def _reload(s: _Store, ver, background: bool = True) -> None:
    gen = s.gen
    try:
        df, rank = _build_offers(s.geo), _build_ranking()
        s.df, s.rank, s.ver = df, rank, ver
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


def _patch_watch(offer_id: int, status, note, kto, price) -> None:
    """Zmiana obserwowania widoczna od razu (podmiana kopii ramki); pełne odświeżenie i tak idzie w tle."""
    s = _store()
    if s.df is None:
        return
    df = s.df.copy()
    m = df.id == offer_id
    if not m.any():
        return
    if status is None:
        df.loc[m, ["obs_status", "obs_note", "obs_kto"]] = None
        df.loc[m, "obs"] = ""
    else:
        df.loc[m, ["obs_status", "obs_note", "obs_kto"]] = [status, note or None, kto or None]
        if df.loc[m, "price_when_added"].isna().all():
            df.loc[m, "price_when_added"] = price
            df.loc[m, "obs_added"] = dbmod.now_iso()
        df.loc[m, "obs"] = "⭐"
    df.loc[m, "znaki"] = df.loc[m, "obs"] + df.loc[m, "nowosc"]
    s.df = df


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
        df = pd.read_sql(
            f"""SELECT o.id, o.profile, o.title, o.url, o.price, o.city, o.region, o.condition, o.created_at,
                      o.refreshed_at, o.first_seen, o.last_seen, o.active, o.olx_delivery, o.seller_id, o.seller_name,
                      o.is_business, o.seller_since,
                      c.kind, c.reason, c.flags AS cflags,
                      f.capacity_gb, f.disk_type, f.brand, f.model, f.health_pct, f.hours, f.tbw, f.pln_per_tb,
                      f.score, f.flags AS fflags, f.model_key, f.market_n, f.market_median, f.vs_market_pct, f.extra,
                      f.total_cost, f.target_price, f.fair_conf, f.wycena,
                      w.status AS obs_status, w.note AS obs_note, w.kto AS obs_kto, w.price_when_added,
                      w.added_at AS obs_added, {kz_sql},
                      (SELECT json_extract(a.text, '$.werdykt') FROM llm_analyses a WHERE a.offer_id = o.id
                       ORDER BY a.created_at DESC LIMIT 1) AS werdykt
               FROM offers o JOIN classification c ON c.offer_id = o.id JOIN features f ON f.offer_id = o.id
               LEFT JOIN watchlist w ON w.offer_id = o.id
               WHERE c.is_target = 1""", c)
        # miniatura zdjęcia (28.11) – wszystkie oferty, też nieaktywne (sprzedane – widać je w profilach i podglądzie)
        foto = dict(c.execute("SELECT id, json_extract(raw_json, '$.photos[0].link') FROM offers"))
        new_ids = {r[0] for r in c.execute(
            """SELECT e.offer_id FROM offer_events e JOIN offers o ON o.id = e.offer_id WHERE e.event = 'nowa'
               AND e.run_ts = (SELECT MAX(s.run_ts) FROM run_stats s WHERE s.profile = o.profile)""")}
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
    wy = [json.loads(x) if x else {} for x in df.wycena]
    df["pc"] = [e if p == "komputery" else None for e, p in zip(ex, df.profile)]
    df["wy"] = wy
    num = lambda xs: pd.to_numeric(pd.Series(xs, index=df.index, dtype="object"), errors="coerce")
    # kosztorys AI na żądanie: rachunek od DZISIEJSZEJ ceny z dostawą (cena mogła spaść od kosztorysu)
    conf = cfg()
    kz = [llm.pc_kosztorys(json.loads(x), cost, conf) if isinstance(x, str) else None
          for x, cost in zip(df.kz, df.total_cost.fillna(df.price))]
    df["ai_wartosc"] = num([k["suma"] if k else None for k in kz])
    df["ai_zysk"] = num([k["zysk"] if k else None for k in kz])
    df["zysk"] = num([e.get("zysk_zl") if p == "komputery" else w.get("zysk_zl") for e, w, p in zip(ex, wy, df.profile)])
    # wartość pokazywana obok zysku: komputery – suma części (z niej jest zysk), reszta – wartość rynkowa
    df["wartosc"] = num([e.get("wartosc_czesci") if p == "komputery" and e.get("wartosc_czesci") is not None else m
                         for e, p, m in zip(ex, df.profile, df.market_median)])
    df["obnizki"] = num([w.get("obnizki") for w in wy])
    df["schodzi"] = num([(w.get("plynnosc") or {}).get("dni_do_sprzedazy") for w in wy])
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
    df["dost"] = np.where(df.przesylka, "📦 OLX", np.where(df.lokalnie, "📍 " + pref_city(), "odbiór"))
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
    return df.drop(columns=["extra", "wycena", "cflags", "fflags", "kz"])   # już rozpakowane do pc / wy / fl / ai_*


def _build_ranking() -> pd.DataFrame:
    """candidates(dział) = candidates(None) przefiltrowane po dziale (te same warunki i kolejność) – liczymy raz."""
    from src import ranking
    with connect() as c:
        rows = ranking.candidates(c, None)
    return pd.DataFrame(rows, columns=None if rows else ["id", "prof", "zysk", "ai"])


def load_skipped() -> dict:
    try:
        with connect() as c:
            return dict(c.execute("SELECT offer_id, price FROM skipped"))
    except sqlite3.Error:
        return {}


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


def save_watch(offer_id: int, status: str | None, note: str = "", price=None, kto: str = "") -> bool:
    """status None = usuń z obserwowanych. False, gdy baza jest tylko do odczytu (wersja www)."""
    try:
        c = dbmod.connect(DB)
        with c:
            if status is None:
                c.execute("DELETE FROM watchlist WHERE offer_id = ?", (offer_id,))
            else:
                c.execute("""INSERT INTO watchlist (offer_id, added_at, status, note, kto, price_when_added)
                             VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(offer_id) DO UPDATE SET
                             status = excluded.status, note = excluded.note, kto = excluded.kto""",
                          (offer_id, dbmod.now_iso(), status, note, kto or None, price))
        c.close()
        invalidate()
        _patch_watch(offer_id, status, note, kto, price)
        return True
    except sqlite3.Error:
        return False


def to_excel(frame: pd.DataFrame, names: dict, sheet: str = "Oferty") -> bytes:
    import io
    buf = io.BytesIO()
    out = frame.rename(columns=names)
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        out.to_excel(xw, index=False, sheet_name=sheet)
        ws = xw.sheets[sheet]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, col in enumerate(out.columns, start=1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 60 if col == "Tytuł" else 30 if col == "Link" else 15
    return buf.getvalue()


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


@st.cache_data(ttl=300, show_spinner=False)
def kosztorys_cost_est() -> float:
    """Koszt kosztorysu na komputer: średnia z dotychczasowych (od 5 sztuk), wcześniej szacunek z llm.py."""
    try:
        with connect() as c:
            r = c.execute("SELECT AVG(koszt_usd), COUNT(*) FROM ai_kosztorys").fetchone()
        return float(r[0]) if r and r[1] >= 5 and r[0] else llm.KOSZTORYS_EST_USD
    except sqlite3.Error:
        return llm.KOSZTORYS_EST_USD


def run_kosztorys(ids: list[int]) -> None:
    """Kosztorys AI (płatne zapytania) – tylko po sprawdzeniu, że baza przyjmie wynik (wersja www jest tylko do odczytu)."""
    try:
        conn = dbmod.connect(DB)
        conn.execute("BEGIN IMMEDIATE")
        conn.rollback()
    except sqlite3.Error:
        st.warning("Ta wersja panelu jest tylko do odczytu.")
        return
    try:
        with st.spinner(f"Agent AI liczy kosztorys {len(ids)} komp. (paczki po {llm.KOSZTORYS_BATCH}, "
                        f"zwykle 30–90 s)…"):
            res = llm.kosztorys(conn, ids)
    except RuntimeError as e:
        st.error(str(e))
        return
    except sqlite3.Error as e:
        st.error(f"Kosztorys policzony, ale nie udało się go zapisać ({e.__class__.__name__}).")
        return
    finally:
        conn.close()
    invalidate()
    _patch_kosztorys(res["wyniki"])
    msg = f"🧮 Kosztorys: {len(res['wyniki'])} z {len(ids)} komp. · {res['koszt_usd']:.4f} $"
    if res["bledy"]:
        msg += f" · problemy: {len(res['bledy'])} ({res['bledy'][0][:120]})"
    st.session_state["_kz_msg"] = msg
    st.rerun()


def kosztorys_button(sel: pd.DataFrame, key: str) -> None:
    """🧮 Kosztorys AI dla zaznaczonych komputerów (z tytułu i opisu, bez zdjęć). Inne działy są pomijane."""
    msg = st.session_state.pop("_kz_msg", None)
    if msg:
        st.toast(msg)
    ids = [int(i) for i in sel[sel.profile == "komputery"].id]
    ok, why = llm.available()
    est = kosztorys_cost_est()
    over = len(ids) > llm.KOSZTORYS_MAX
    tip = (f"Zaznacz komputery w tabeli (pola wyboru z lewej). Agent AI wycenia części z tytułu i opisu, bez zdjęć – "
           f"ok. {est:.4f} $ za komputer, najwyżej {llm.KOSZTORYS_MAX} naraz. Wynik: kolumny Wartość AI i Zysk AI oraz "
           f"karta oferty." + ("" if ok else f" {why}"))
    label = (f"🧮 Kosztorys AI ({len(ids)}) · ~{len(ids) * est:.3f} $" if ids else "🧮 Kosztorys AI (zaznacz)")
    if st.button(label, key=key, disabled=not ids or not ok or over, width="stretch", help=tip):
        run_kosztorys(ids)
    if over:
        st.caption(f"Najwyżej {llm.KOSZTORYS_MAX} naraz – odznacz część.")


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
    else:
        html += ('<div class="note m">Jeszcze nie liczony. Zaznacz komputery w tabeli i kliknij „🧮 Kosztorys AI” '
                 'albo policz tylko ten.</div>')
    st.html(html)
    ok, why = llm.available()
    if st.button("🔁 Przelicz kosztorys" if last else "🧮 Kosztorys AI tej oferty", key=f"kz_{int(r.id)}",
                 disabled=not ok, width="stretch", help=f"~{kosztorys_cost_est():.4f} $" + ("" if ok else f" · {why}")):
        run_kosztorys([int(r.id)])


def check_button(ids, source: str, key: str) -> None:
    """🔄 Sprawdź aktualność: kolejka dla skryptu na karcie OLX (sprawdza, czy ogłoszenia są i w jakiej cenie)."""
    ids = [int(i) for i in ids][:300]
    on = aktualnosc.wlaczone()
    if st.button(f"🔄 Sprawdź aktualność ({len(ids)})", key=key, disabled=not (ids and on), width="stretch",
                 help="Skrypt na karcie OLX sprawdzi, czy te ogłoszenia jeszcze są i w jakiej cenie (~2 s każde)."
                 if on else "Wyłączone: OLX odmawia sprawdzania pojedynczych ogłoszeń (403). Zniknięte ogłoszenia "
                            "wykrywa pełny skan co 12 h (config.yaml → aktualnosc.sprawdzanie_pojedynczych)."):
        try:
            c = dbmod.connect(DB)
            n = aktualnosc.enqueue(c, ids, source)
            c.close()
            st.toast(f"Dodano {n} ogłoszeń do sprawdzenia.")
        except sqlite3.Error:
            st.warning("Ta wersja panelu jest tylko do odczytu.")


# ---------------- tabele ----------------
COLS = {
    "nr": st.column_config.NumberColumn("#", width=40, help="Miejsce w rankingu (wg zysku w zł)"),
    "obs": st.column_config.TextColumn("", help="⭐ = obserwowana", width=28),
    "nowosc": st.column_config.TextColumn("", help="🆕 = z ostatniej aktualizacji", width=28),
    "znaki": st.column_config.TextColumn("", help="⭐ obserwowana · 🆕 z ostatniej aktualizacji", width=44),
    "pref": st.column_config.TextColumn("", help="📦 Przesyłka OLX · 📍 moje miasto", width=36),
    "status_ai": st.column_config.TextColumn("Agent AI", width=124,
                                             help="Status u agenta AI: ⏳ czeka → ✅ wstępnie OK → 🟢 potwierdzona"),
    "dzial": "Dział", "dzial_short": st.column_config.TextColumn("Dział", width=84),
    "title": st.column_config.TextColumn("Oferta", width=330),
    "url": st.column_config.LinkColumn("OLX", display_text="↗", width=40),
    "model_key": st.column_config.TextColumn("Model", width=170, help="Model, z którym bot porównuje cenę"),
    "city": st.column_config.TextColumn("Miasto", width=104),
    "dost": st.column_config.TextColumn("Dostawa", width=92,
                                        help="📦 Przesyłka OLX · 📍 moje miasto · odbiór = tylko odbiór osobisty"),
    "stan": st.column_config.TextColumn("Stan", width=74),
    "price": st.column_config.NumberColumn("Cena", format="%.0f zł", width=80),
    "zysk": st.column_config.NumberColumn("Zarobek", format="%+.0f zł", width=84,
                                          help="Komputery: zysk ze sprzedaży części. Reszta: wartość rynkowa − koszt z dostawą"),
    "wartosc": st.column_config.NumberColumn("Sprzedamy za", format="%.0f zł", width=100,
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
    "dni_olx": st.column_config.NumberColumn("Dni na OLX", format="%d", width=78, help="Ile dni ogłoszenie wisi na OLX"),
    "obnizki": st.column_config.NumberColumn("Obn.", format="%d", width=50, help="Ile razy sprzedawca obniżał cenę"),
    "schodzi": st.column_config.NumberColumn("Schodzi", format="%.1f d", width=72,
                                             help="Ile dni średnio sprzedają się podobne (znikają z OLX)"),
    "pln_per_tb": st.column_config.NumberColumn("Zł za TB", format="%.0f zł", width=84),
    "ocena": st.column_config.TextColumn("Ocena ceny", width=92), "ai": "Werdykt AI", "model": "Model",
    "typ": st.column_config.TextColumn("Typ", width=96),
    "capacity_gb": st.column_config.NumberColumn("Pojemność", format="%d GB", width=88),
    "health_pct": st.column_config.NumberColumn("Kondycja", format="%d%%", width=78),
    "foto": st.column_config.ImageColumn("", width=58, help="Zdjęcie z ogłoszenia"),
    "podglad": st.column_config.LinkColumn("🔍", display_text="🔍", width=40,
                                           help="Nasz podgląd: analiza i porównanie z bazą (nowa karta)"),
    "km": st.column_config.NumberColumn("km", format="%d km"),
    "sprzedawca": "Sprzedawca", "flagi": "Flagi", "na_olx": "Data na OLX",
}
EXCEL_NAMES = {"dzial": "Dział", "dzial_short": "Dział", "title": "Tytuł", "url": "Link", "price": "Cena [zł]",
               "zysk": "Zarobek [zł]", "wartosc": "Sprzedamy za [zł]", "vs_market_pct": "Vs rynek [%]",
               "market_median": "Wartość rynkowa [zł]", "total_cost": "Koszt z dostawą [zł]",
               "target_price": "Cena docelowa [zł]", "fair_conf": "Pewność", "status_ai": "Agent AI", "ocena": "Ocena",
               "model": "Model", "model_key": "Model / grupa", "city": "Miasto", "dost": "Dostawa", "stan": "Stan",
               "na_olx": "Data na OLX", "dni_olx": "Dni na OLX", "obnizki": "Obniżki", "schodzi": "Schodzi [dni]",
               "pln_per_tb": "zł/TB", "flagi": "Flagi", "ai_wartosc": "Wartość AI [zł]", "ai_zysk": "Zysk AI [zł]"}
_FMT = {"price": zl, "wartosc": zl, "market_median": zl, "total_cost": zl, "target_price": zl, "ai_wartosc": zl,
        "zysk": zl_signed, "ai_zysk": zl_signed, "zmiana": zl_signed, "vs_market_pct": pct, "dni_olx": days,
        "schodzi": days,
        "obnizki": lambda v: "—" if pd.isna(v) or not v else f"{v:.0f}",
        "health_pct": lambda v: "—" if pd.isna(v) else f"{v:.0f}%",
        "km": lambda v: "—" if pd.isna(v) else f"{v:.0f} km"}
_NUM = lambda v: "—" if pd.isna(v) else f"{v:,.0f}".replace(",", " ")
_TXT = lambda v: "—" if v is None or (isinstance(v, float) and pd.isna(v)) or v == "None" else str(v)


TOP_ZYSK, TOP_ZWROT = 150, 0.25          # wiersz „TOP” (🔥 Świeże): zarobek ≥ 150 zł albo zwrot ≥ 25% (i ≥ 40 zł)


def styled(frame: pd.DataFrame, wyroznij: bool = False):
    """Kolory i formaty liczb w tabeli (zysk na zielono, tanio vs wartość, niska pewność). Duże tabele bez stylu
    (Styler jest wolny) – wtedy formaty z column_config. wyroznij=True: wiersze TOP z delikatnym bursztynowym tłem."""
    if frame.size > (90000 if wyroznij else 40000):
        return frame
    top = None
    if wyroznij and "zysk" in frame and "price" in frame:
        z, p = frame.zysk.astype(float), frame.price.astype(float)
        top = ((z >= TOP_ZYSK) | ((z >= 40) & (z / p.where(p > 0) >= TOP_ZWROT))).fillna(False)
        if "vs_market_pct" in frame:                 # ≥ 65% poniżej rynku = zwykle oszustwo albo część, nie TOP
            top &= ~(frame.vs_market_pct.astype(float) <= -65).fillna(False)
    c = colors()
    frame = frame.copy()
    for col in frame.columns:                        # puste pola tekstowe: „—” zamiast szarego „None”
        if frame[col].dtype == object and col not in ("url", "podglad", "foto"):
            frame[col] = frame[col].where(frame[col].notna(), "—")
    if "fair_conf" in frame:
        frame["fair_conf"] = frame.fair_conf.replace({"srednia": "średnia"})
    fmt = {}
    for col in frame.columns:
        if col in _FMT:
            fmt[col] = _FMT[col]
        elif pd.api.types.is_float_dtype(frame[col]):
            fmt[col] = _NUM                          # bez tego Styler pokazałby 8000.000000
        elif frame[col].dtype == object and col not in ("url", "podglad", "foto"):
            fmt[col] = _TXT
    s = frame.style.format(fmt)
    if top is not None and top.any():
        tlo = "background-color:rgba(245,158,11,.10)" if dark() else "background-color:rgba(245,158,11,.09)"
        s = s.apply(lambda row: [tlo if top.get(row.name, False) else "" for _ in row], axis=1)
    for col in ("zysk", "ai_zysk"):
        if col in frame:
            s = s.map(lambda v: (f"color:{c['good']};font-weight:600" if v > 0 else f"color:{c['muted']}")
                      if pd.notna(v) and v else "", subset=[col])
    if top is not None and top.any() and "zysk" in frame:
        s = s.apply(lambda col: ["font-weight:800" if top.get(i, False) else "" for i in col.index], subset=["zysk"])
    if "vs_market_pct" in frame:
        s = s.map(lambda v: f"color:{c['good']}" if pd.notna(v) and v <= -25 else "", subset=["vs_market_pct"])
    if "zmiana" in frame:
        s = s.map(lambda v: (f"color:{c['good']}" if v < 0 else f"color:{c['warn']}") if pd.notna(v) and v else "",
                  subset=["zmiana"])
    if "fair_conf" in frame:
        s = s.map(lambda v: f"color:{c['warn']}" if v == "niska" else "", subset=["fair_conf"])
    return s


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
    f.append(("Na OLX", esc(f"{days(r.dni_olx)} (od {r.na_olx or '?'})")))
    f.append(("Obniżki", esc(f"{int(r.obnizki)}" if pd.notna(r.obnizki) and r.obnizki else "brak")))
    if r.flagi:
        f.append(("Flagi", f'<span class="w">{esc(r.flagi)}</span>'))
    return f


def _wycena_html(r) -> str:
    """Jak bot policzył wartość: poziomy porównań, korekty, dostawa, płynność + rachunek części komputera."""
    w = r.wy if isinstance(r.wy, dict) else {}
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
             ("Dostawa", esc(w.get("dostawa") or ("Przesyłka OLX" if r.przesylka else "odbiór osobisty")))]
    if w.get("tanszych") is not None:
        n = int(w["tanszych"])
        pairs.append(("Tańsze teraz", f'<span class="{"b" if n >= 3 else "g" if n == 0 else ""}">'
                                      f'{n} ogłosz. tego modelu (📦/📍) taniej</span>'))
    if pl:
        pairs.append(("Rynek", esc(f"{pl.get('aktywnych', 0)} aktywnych · {pl.get('sprzedanych_30d', 0)} "
                                   f"sprzedanych w {pl.get('okno_dni', 30)} dni")))
        pairs.append(("Schodzi w", esc(days(pl.get("dni_do_sprzedazy")) + " (średnio)"
                                       if pl.get("dni_do_sprzedazy") is not None else "za mało danych")))
    out += '<div style="height:6px"></div>' + _kv(pairs, one=True)
    if r.profile == "komputery":
        out += '<div style="height:10px"></div>' + _pc_parts_html(r)
    return out


def _pc_parts_html(r) -> str:
    """Komputer: rachunek bota – dokładnie te wartości części, z których bot policzył zysk."""
    ex = r.pc if isinstance(r.pc, dict) else {}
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
    return n


def viz() -> dict:
    """Kolory wykresów wg motywu – sprawdzone skryptem validate_palette (dataviz) na tłach panelu #F6F7F9 / #0B0D11:
    s1–s3 kategorie (wszystkie pary rozróżnialne także przy daltonizmie), lo/hi dwa odcienie jednej barwy (para "przed/po").
    W jasnym motywie s2/s3 mają kontrast < 3:1 -> wykres zawsze z podpisami albo tabelą danych."""
    # cat = 5 kategorii w stałej kolejności (sprawdzone dla par sąsiednich: linie, słupki) – kolor idzie za modelem
    if dark():
        return {"s1": "#3987e5", "s2": "#d95926", "s3": "#199e70", "lo": "#184f95", "hi": "#6da7ec",
                "cat": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"],
                "text": "#C9D0DA", "muted": "#98A2B3", "rule": "#262C37", "bg": "#0B0E13"}
    return {"s1": "#2a78d6", "s2": "#eb6834", "s3": "#1baf7a", "lo": "#6da7ec", "hi": "#1c5cab",
            "cat": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"],
            "text": "#374151", "muted": "#5B6472", "rule": "#E4E7EC", "bg": "#F6F7F9"}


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
    bot = ((r.pc if isinstance(r.pc, dict) else {}) or {}).get("czesci") or {}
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
    ex = r.pc if isinstance(r.pc, dict) else {}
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


def _watch_form(r) -> None:
    watched = isinstance(r.obs_status, str)
    with st.form(f"obs_{int(r.id)}", border=True):
        st.html('<div class="sec">⭐ Prowadzenie</div><div class="meta">Alert na Discordzie, gdy stanieje albo '
                'zniknie.</div>')
        cur = r.obs_status if watched else "obserwuję"
        a, b = st.columns([1.3, 1])
        stt = a.selectbox("Etap", WATCH_STATUSES, index=WATCH_STATUSES.index(cur) if cur in WATCH_STATUSES else 0)
        kto = b.text_input("Kto prowadzi", r.obs_kto if isinstance(r.obs_kto, str) else st.session_state.get("ja", ""),
                           placeholder="imię")
        note = st.text_input("Notatka", r.obs_note if isinstance(r.obs_note, str) else "",
                             placeholder="np. pytałem o SMART, odbiór w sobotę")
        f1, f2 = st.columns(2)
        save = f1.form_submit_button("Zapisz" if watched else "⭐ Obserwuj", type="primary", width="stretch")
        drop = f2.form_submit_button("Usuń z obserwowanych", disabled=not watched, width="stretch")
    if save or drop:
        if save_watch(int(r.id), None if drop else stt, note, float(r.price) if pd.notna(r.price) else None, kto):
            st.rerun()
        st.warning("Ta wersja panelu jest tylko do odczytu.")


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
        st.dataframe(styled(t), hide_index=True, width="stretch", row_height=ROW_H, column_config=COLS,
                     height=table_height(len(t), 12), key=f"sim_{int(r.id)}")


def offer_detail(r, df: pd.DataFrame, nr: int | None = None) -> None:
    """Karta oferty pod tabelą: fakty | jak bot policzył wartość | agent AI, niżej prowadzenie, zdjęcia, podobne."""
    oid = int(r.id)
    vs = (f'<span class="mono {"g" if r.vs_market_pct <= -25 else "w" if r.vs_market_pct > 0 else ""}">'
          f'{pct(r.vs_market_pct)} vs wartość</span>' if pd.notna(r.vs_market_pct) else "")
    status = f"<span>{esc(r.status_ai)}</span>" if r.status_ai else '<span class="m">⏳ czeka na agenta</span>'
    where = ("📦 Przesyłka OLX" if r.przesylka else "tylko odbiór") + f" · {r.city or '?'}" + (
        f" · {r.km:.0f} km" if pd.notna(r.km) and not r.lokalnie else "")
    meta = " · ".join(x for x in [f"#{nr} w rankingu" if nr else None, r.dzial, r.ocena or "bez oceny"] if x)
    st.html(f'<div class="meta">{esc(meta)}</div><div class="ttl">{esc(r.title)}</div>'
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
        b[1].link_button("OLX ↗", r.url, width="stretch")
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
