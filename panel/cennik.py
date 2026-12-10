"""💰 Cennik – po ile części NAPRAWDĘ się sprzedają na OLX (src/wycena.py). Z tego bot liczy wartość ofert,
części komputerów i ceny podawane agentowi AI.

Cena pozycji: ustalona przez zespół > mediana sprzedaży (ogłoszenia zdjęte przed wygaśnięciem + sprzedaże wpisane
tutaj, z ostatnich okno_sprzedanych_dni) > tymczasowo najtańsza ćwiartka cen wystawienia (za mało sprzedaży).
Ceny wystawienia są tu tylko do porównania. Zmiany działają od najbliższej wyceny (aktualizacja albo „Przelicz”).
"""
import re
import sqlite3
from html import escape as esc

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import db as dbmod
from src import katalog, wycena

C.setup()
head = st.container()
V = C.viz()
PL_NUM = "replace(format(datum.value, ',.0f'), ',', ' ')"

SRC = {"reczna": "👤 ustalona", "sprzedaz": "🟢 sprzedaże", "oferty": "🟡 z ofert (tymczasowo)"}
GROUPED = ("karty_graficzne", "procesory", "plyty_glowne")   # zwijane grupy: generacje kart/procesorów, platformy płyt
ZRODLA = {"nasza_sprzedaz": "💸 nasza sprzedaż", "nasz_zakup": "🛒 nasz zakup", "obserwacja": "👀 zaobserwowana",
          "olx_znikniecie": "📉 zniknęło z OLX"}


@st.cache_resource(ttl=300, max_entries=1, show_spinner=False)      # wspólne, bez kopii
@st.cache_data(ttl=1800, show_spinner=False)
def ceny_al(day: str | None, klucze: tuple) -> dict:
    """Osobna cena z Allegro Lokalnie dla pozycji cennika (ta sama co w nakładce OLX): {klucz: [mediana, najtaniej, url, n]}.
    Nie wpływa na cenę OLX ani wycenę – tylko do porównania."""
    from src import oceny
    with C.connect() as c:
        try:
            return oceny.ceny_al(c, {k: None for k in klucze})[0]
        except Exception:                                   # noqa: BLE001 – baza bez ofert AL / starsza: kolumna pusta
            return {}


def load() -> tuple[pd.DataFrame, str | None, pd.DataFrame]:
    with C.connect() as c:
        day = c.execute("SELECT MAX(dzien) FROM cennik_dzienny").fetchone()[0]
        if day is None:
            return pd.DataFrame(), None, pd.DataFrame()
        df = pd.read_sql("""SELECT d.klucz, d.profile, d.poziom, d.nazwa, d.cena, d.zrodlo, d.n_sprzedazy, d.med_sprzedazy,
                                   d.min_sprzedazy, d.max_sprzedazy, d.n_ofert, d.p25_ofert, d.med_ofert,
                                   k.cena_reczna, k.kto, k.notatka
                            FROM cennik_dzienny d LEFT JOIN cennik k ON k.klucz = d.klucz WHERE d.dzien = ?""",
                         c, params=(day,))
        old = pd.read_sql("""SELECT klucz, cena AS cena_7d FROM cennik_dzienny WHERE dzien =
                               (SELECT MAX(dzien) FROM cennik_dzienny WHERE dzien <= date(?, '-7 day'))""",
                          c, params=(day,))
        reg = pd.read_sql("""SELECT klucz, klucze, profile, COALESCE(rodzaj, 'sprzedana') AS rodzaj,
                                    COALESCE(do_ceny, 1) AS do_ceny FROM sprzedaze""", c)
    # WSZYSTKIE sprzedaże z rejestru (cała historia, także uszkodzone / komplety / wpisane w panelu) przypisane do pozycji:
    # pozycja ogólna (układ, rodzina…) liczy też sprzedaże swoich modeli (kolumna klucze)
    sold = reg[reg.rodzaj == "sprzedana"]
    keys = pd.Series([(kz if isinstance(kz, str) and kz else f";{k};").strip(";").split(";")
                      for kz, k in zip(sold.klucze, sold.klucz)], dtype=object)
    per_key = keys.explode().value_counts() if len(keys) else pd.Series(dtype=int)
    jest = set(df.klucz)
    missing = [k for k in per_key.index if k not in jest]               # sprzedaże bez wiersza w cenniku – dokładamy
    if missing:
        extra = []
        for k in missing:
            parts = k.split("|")
            unknown = len(parts) < 3 or parts[1] == "nierozpoznane"
            extra.append({"klucz": k, "profile": parts[0], "n_sprzedazy": 0.0, "n_ofert": 0,
                          "poziom": "—" if unknown else wycena.level_name(tuple(parts)),
                          "nazwa": "❓ bez rozpoznanego modelu" if unknown else wycena.key_name(tuple(parts))})
        df = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
    df["sprzedanych"] = df.klucz.map(per_key).fillna(0).astype(int)
    df = df.merge(old, on="klucz", how="left")
    for typ, label in C.TYPE_LABELS.items():                      # "nvme_gen3 1000 GB" -> "NVMe Gen3 1000 GB"
        m = (df.profile == "dyski") & df.nazwa.str.startswith(typ + " ")
        df.loc[m, "nazwa"] = label + df.loc[m, "nazwa"].str[len(typ):]
    df["zrodlo_txt"] = df.zrodlo.map(SRC).fillna("— brak danych")
    df["zakres"] = [f"{a:.0f}–{b:.0f}{C.NBSP}zł" if pd.notna(a) else "" for a, b in zip(df.min_sprzedazy, df.max_sprzedazy)]
    df["zmiana_7d"] = df.cena - df.cena_7d
    al = ceny_al(day, tuple(sorted(df.klucz.dropna().unique())))
    df["al_med"] = df.klucz.map(lambda k: al[k][0] if k in al else None)
    df["al_txt"] = [f"{C.zl(al[k][0])} ({al[k][3]})" + ("?" if al[k][3] < 3 else "") if k in al else "—" for k in df.klucz]
    df["al_url"] = df.klucz.map(lambda k: al[k][2] if k in al else None)
    # katalog: kategoria, seria i porządek (src/katalog.py) – pozycja ogólna przed swoimi modelami
    d = [katalog.describe(k) if not k.endswith("|nierozpoznane") else (katalog.UNKNOWN, "bez modelu", katalog._pad(99), 0)
         for k in df.klucz]
    df["kategoria"], df["seria"], df["lvl"] = [x[0] for x in d], [x[1] for x in d], [x[3] for x in d]
    for i in range(katalog.N):
        df[f"s{i}"] = [x[2][i] for x in d]
    df.loc[df.profile == "dyski", "seria"] = df.seria.map(C.TYPE_LABELS).fillna(df.seria)
    df["p_order"] = df.profile.map({p: i for i, p in enumerate(C.PROFILE_UI)}).fillna(99)
    df["dzial"] = df.profile.map(lambda p: f"{C.PROFILE_UI[p]['icon']} {C.PROFILE_UI[p]['short']}"
                                 if p in C.PROFILE_UI else p)
    df["pozycja"] = [("  ↳ " if lv == 2 else "↳ " if lv == 1 else "") + n for lv, n in zip(df.lvl, df.nazwa)]
    # karty i procesory: bez pozycji ogólnych ("… (wszystkie wersje)", "(rodzina)") – w widoku grupuje generacja;
    # wycena nadal ich używa (oferty bez podanej pamięci karty / dokładnego modelu procesora)
    kind = df.klucz.str.split("|").str[1]
    df = df[~(kind.isin(["chip", "rodzina"]) & df.profile.isin(["karty_graficzne", "procesory"]))].copy()
    flat = df.profile.isin(GROUPED)
    df.loc[flat, "pozycja"] = df.loc[flat, "nazwa"]
    lay = [katalog.layout(k) for k in df.klucz]
    df["grupa"], df["sekcja"] = [x[0] for x in lay], [x[1] for x in lay]
    df.loc[df.profile == "dyski", "sekcja"] = df.sekcja.map(C.TYPE_LABELS).fillna(df.sekcja)
    opis = {k: ((katalog.UNKNOWN, "bez modelu") if k.endswith("|nierozpoznane") else katalog.describe(k)[:2])
            for k in reg.klucz.unique()}                   # raz na model, nie na każdą z ~20 tys. sprzedaży
    reg["kategoria"] = reg.klucz.map(lambda k: opis[k][0])
    reg["seria"] = reg.klucz.map(lambda k: opis[k][1])
    reg.loc[reg.profile == "dyski", "seria"] = reg.seria.map(C.TYPE_LABELS).fillna(reg.seria)   # jak w tabeli
    reg["p_order"] = reg.profile.map({p: i for i, p in enumerate(C.PROFILE_UI)}).fillna(99)
    return df, day, reg


try:
    df, day, reg = load()
except (sqlite3.Error, pd.errors.DatabaseError):
    df, day, reg = pd.DataFrame(), None, pd.DataFrame()
if df.empty:
    with head:
        C.header("Wyceny OLX", "jeszcze pusto")
    st.info("Cennik powstaje przy wycenie (najbliższa aktualizacja z OLX albo przycisk niżej).")
    df = pd.DataFrame(columns=["klucz", "profile", "nazwa", "n_ofert"])

counts = {"wszystkie": len(df), **df.profile.value_counts().to_dict()}
prof = C.profile_bar(counts, key="cn_bar")
v = df if prof is None else df[df.profile == prof]
# WY-05 (D-6): liczby przy działach to pozycje cennika (modele i warianty, także z 1 ogłoszeniem), nie suma grup niżej
st.caption("Liczby przy działach: ile pozycji cennika (wszystkie modele i warianty, także z 1 ogłoszeniem); tabela niżej "
           "domyślnie pokazuje pozycje z ≥ 3 ogłoszeniami.")

# ---------- sprzedaże działu: liczby, które się sumują (każda sprzedaż raz) ----------
rv = reg if prof is None or reg.empty else reg[reg.profile == prof]
if len(rv):
    sold_v = rv[rv.rodzaj == "sprzedana"]
    n_clean = int((sold_v.do_ceny == 1).sum())
    n_unk = int(sold_v.klucz.str.endswith("|nierozpoznane").sum())
    m = st.columns(5)
    m[0].metric("Zniknęło z OLX", C.liczba(len(rv)), border=True, help="Wszystkie ogłoszenia działu, które zniknęły (cała historia)")
    m[1].metric("Sprzedanych", C.liczba(len(sold_v)), border=True,
                help="Zdjęte przed wygaśnięciem + wpisane w panelu – WSZYSTKIE, także uszkodzone i bez rozpoznanego modelu")
    m[2].metric("w tym do ceny", C.liczba(n_clean), border=True, help="Czyste sprzedaże rozpoznanych pozycji – z nich cena")
    m[3].metric("tylko w statystykach", C.liczba(len(sold_v) - n_clean), border=True,
                help=f"Uszkodzone, komplety, podejrzane, nierozpoznane ({n_unk} bez modelu) – liczą się w sumach, nie w cenie")
    m[4].metric("Wygasło", C.liczba(int((rv.rodzaj == "wygasla").sum())), border=True,
                help="Zniknęły przy końcu ważności ogłoszenia – nie liczymy jako sprzedaż")
    with st.expander("📊 Sprzedane wg kategorii i serii (każda sprzedaż liczona raz – te liczby się sumują)"):
        t = (sold_v.groupby(["p_order", "profile", "kategoria", "seria"]).agg(
            sprzedanych=("klucz", "size"), do_ceny=("do_ceny", "sum")).reset_index()
             .sort_values(["p_order", "sprzedanych"], ascending=[True, False]))
        t["profile"] = t.profile.map(lambda p: C.PROFILE_UI.get(p, {}).get("short", p))
        t.loc[t.profile.eq("Dyski"), "seria"] = t.seria.map(C.TYPE_LABELS).fillna(t.seria)
        st.dataframe(t.drop(columns="p_order"), hide_index=True, width="stretch", row_height=C.ROW_H,
                     height=C.table_height(len(t), 14),
                     column_config={"profile": "Dział", "kategoria": "Kategoria", "seria": "Seria",
                                    "sprzedanych": st.column_config.NumberColumn("Sprzedanych", format="%d"),
                                    "do_ceny": st.column_config.NumberColumn("w tym do ceny", format="%d")})
        st.caption(f"Razem {int(t.sprzedanych.sum())} = kafelek „Sprzedanych”. W tabeli niżej pozycja ogólna "
                   "(np. „GTX 1050 Ti (wszystkie wersje)”) zawiera sprzedaże swoich modeli – nie sumuj obu poziomów.")

SORTS = {"Porządek: kategorie i serie": None, "Najpopularniejsze (aktywne)": ("n_ofert", False),
         "Najwięcej sprzedanych": ("sprzedanych", False), "Najdroższe": ("cena", False), "Najtańsze": ("cena", True)}
MOB = C.telefon()
if MOB:                                          # Z-2.9: telefon – filtry pod jednym „Filtry (n)”
    ss = st.session_state                        # ile filtrów odbiega od domyślnych (wartości z poprzedniego przebiegu)
    n_flt = (bool(ss.get("cn_q")) + (not str(ss.get("cn_kat") or "Kategoria:").startswith("Kategoria:"))
             + (not str(ss.get("cn_ser") or "Seria:").startswith("Seria:"))
             + (not str(ss.get("cn_zr") or "Źródło:").startswith("Źródło:"))
             + (ss.get("cn_sort") not in (None, "Porządek: kategorie i serie"))
             + (ss.get("cn_min") not in (None, "≥ 3 ogłosz.")))
    with st.expander(f"Filtry ({n_flt})" if n_flt else "Filtry", icon=":material/tune:"):
        f = [st.container() for _ in range(7)]
else:                                            # PC: dwa rzędy (szukaj + kategoria + seria | źródło, sort, ile, przelicz)
    f = [*st.columns([2.6, 1.5, 1.8], vertical_alignment="center"),
         *st.columns([1.5, 1.7, 1.2, 1.1], vertical_alignment="center")]
szukaj = f[0].text_input("Szukaj", placeholder="np. 1050 Ti, i5-8500", key="cn_q",
                         label_visibility="collapsed")
kat_opts = ["Kategoria: wszystkie", *dict.fromkeys(v.sort_values(["p_order", "s0"]).kategoria)] if len(v) \
    else ["Kategoria: wszystkie"]
if st.session_state.get("cn_kat") not in kat_opts:              # inny dział -> kategoria z poprzedniego nie pasuje
    st.session_state.cn_kat = kat_opts[0]
kat = f[1].selectbox("Kategoria", kat_opts, label_visibility="collapsed", key="cn_kat")
if not kat.startswith("Kategoria:") and len(v):
    v = v[v.kategoria == kat]
ser_opts = ["Seria: wszystkie", *[s for s in dict.fromkeys(
    v.sort_values(["p_order", *[f"s{i}" for i in range(katalog.N)]]).seria) if s]] if len(v) else ["Seria: wszystkie"]
if st.session_state.get("cn_ser") not in ser_opts:
    st.session_state.cn_ser = ser_opts[0]
ser = f[2].selectbox("Seria", ser_opts, label_visibility="collapsed", key="cn_ser")
zr = f[3].selectbox("Źródło", ["Źródło: każde", *SRC.values(), "— brak danych"], label_visibility="collapsed",
                    key="cn_zr")
sort = f[4].selectbox("Sortuj", list(SORTS), label_visibility="collapsed", key="cn_sort")
MIN_N = {"≥ 3 ogłosz.": 3, "≥ 10 ogłosz.": 10, "≥ 1 ogłosz.": 1, "wszystkie": 0}
min_n = MIN_N[f[5].selectbox("Pokaż", list(MIN_N), label_visibility="collapsed", key="cn_min",
                             help="Ile ogłoszeń (aktywnych + sprzedanych) musi mieć pozycja. Pojedyncze to zwykle "
                                  "literówki sprzedawców – domyślnie ukryte.")]
if f[6].button("🔁 Przelicz", width="stretch",
               help="Przelicza wartość wszystkich ofert z obecnego cennika (to samo, co bot robi po aktualizacji, ~5 s)"):
    try:
        conn = dbmod.connect(C.DB)
        conn.execute("BEGIN IMMEDIATE")
        conn.rollback()
        with st.spinner("Przeliczam wycenę wszystkich ofert…"):
            from src import extract
            extract.market_pass(conn, extract.load_config())
            conn.commit()
        conn.close()
        load.clear()
        C.invalidate()
        st.toast("Wycena przeliczona z obecnego cennika")
        st.rerun()
    except sqlite3.Error as e:
        st.warning(f"Nie udało się przeliczyć ({e.__class__.__name__}) – baza zajęta albo wersja tylko do odczytu.")

if szukaj and len(v):
    v = v[(v.nazwa.fillna("") + " " + v.seria.fillna("")).str.contains(szukaj, case=False, regex=False)]
if not ser.startswith("Seria:") and len(v):
    v = v[v.seria == ser]
if not zr.startswith("Źródło:"):
    v = v[v.zrodlo_txt == zr]
if min_n and len(v):
    v = v[(v.n_ofert.fillna(0) + v.sprzedanych.fillna(0) >= min_n) | v.klucz.str.endswith("|nierozpoznane")]
if len(v):
    by = SORTS[sort]
    v = (v.sort_values(["p_order", *[f"s{i}" for i in range(katalog.N)], "nazwa"]) if by is None
         else v.sort_values([by[0], "n_ofert"], ascending=[by[1], False]))

with head:
    n_s = int((df.zrodlo == "sprzedaz").sum()) if len(df) else 0
    n_r = int((df.zrodlo == "reczna").sum()) if len(df) else 0
    n_o = int((df.zrodlo == "oferty").sum()) if len(df) else 0
    ile = C.liczba
    stan = pd.to_datetime(day, errors="coerce")
    C.header("Wyceny OLX – ceny sprzedaży", f"{ile(len(df))} pozycji · 🟢 ceny z prawdziwych sprzedaży: {ile(n_s)} · "
                                        f"🟡 szacowane z ogłoszeń: {ile(n_o)} · 👤 ręczne: {ile(n_r)} · "
                                        f"stan z {f'{stan:%d.%m}' if pd.notna(stan) else '—'}")

if prof == "komputery":
    st.caption("Komputery: ceny CAŁYCH zestawów z rozpoznanym procesorem (także od handlarzy), bez niekompletnych i bez "
               "monitora w cenie; nowe przeliczone na używane. Klasa = generacja procesora + układ karty, pod nią dokładne "
               "konfiguracje i konfiguracje z RAM-em.")
COLCFG = {
    "klucz": None,
    "kategoria": st.column_config.TextColumn("Kategoria", width=130),
    "seria": st.column_config.TextColumn("Seria", width=170),
    "pozycja": st.column_config.TextColumn("Pozycja", width=260,
                                           help="↳ = model w obrębie pozycji ogólnej (typ+pojemność, klasa)"),
    "dzial": st.column_config.TextColumn("Dział", width=115),
    # kwoty tylko do odczytu jako tekst „1 200 zł” (format NumberColumn w data_editor nie ma spacji tysięcy)
    "cena": st.column_config.TextColumn("Cena OLX", width=110,
                                          help="Tej ceny używa wycena (ręczna > mediana sprzedaży > tania ćwiartka ofert)"),
    "al_txt": st.column_config.TextColumn("Allegro Lokalnie", width=120,
                                          help="Osobna cena: mediana ofert z Allegro Lokalnie (w nawiasie liczba ofert, "
                                               "„?” = mniej niż 3). Nie wpływa na cenę OLX ani wycenę."),
    "al_url": st.column_config.LinkColumn("AL", display_text="↗", width=40,
                                          help="Ogłoszenie na Allegro Lokalnie reprezentujące tę cenę"),
    "zrodlo_txt": st.column_config.TextColumn("Skąd", width=150),
    "sprzedanych": st.column_config.NumberColumn("Sprzedanych", format="%d", width=92,
                                                 help="WSZYSTKIE sprzedaże tej pozycji z rejestru (cała historia, także "
                                                      "uszkodzone i wpisane w panelu)"),
    "n_sprzedazy": st.column_config.NumberColumn("Do ceny", format="%.0f", width=72,
                                                 help="Czyste sprzedaże z ostatnich okno_sprzedanych_dni, z których "
                                                      "liczona jest cena (wpisane ręcznie liczą się ×2)"),
    "zakres": st.column_config.TextColumn("Zakres sprzedaży", width=120),
    "p25_ofert": st.column_config.TextColumn("Tania ćwiartka ofert", width=120,
                                               help="25% wystawionych jest tańszych – tylko do porównania"),
    "med_ofert": st.column_config.TextColumn("Mediana wystawionych", width=120,
                                               help="Po ile wystawiają – NIE po ile się sprzedaje"),
    "n_ofert": st.column_config.NumberColumn("Aktywnych", format="%d", width=76),
    "zmiana_7d": st.column_config.TextColumn("Zmiana 7 d", width=86),
    "cena_reczna": st.column_config.NumberColumn("✏️ Wasza cena", format="%.0f zł", min_value=0, width=100,
                                                 help="Ustalona przez zespół – ma pierwszeństwo. Puste = z danych."),
    "notatka": st.column_config.TextColumn("✏️ Notatka", width=200),
}
EDITABLE = ("cena_reczna", "notatka")


NO_WEEK = "zmiana_7d" not in df or df.zmiana_7d.isna().all()   # brak tygodnia historii -> kolumna same "None"


LISTA_MAX = 150                                  # telefon: tyle pozycji na listę (reszta – zawęź filtry)


def lista_tel(frame: pd.DataFrame) -> None:
    """Telefon (Z-2.9): pozycja – cena sprzedaży – ile sprzedaży, klik = profil produktu (bez edycji cen)."""
    rows = []
    for r in frame.head(LISTA_MAX).itertuples():
        cena = C.zl(r.cena)                      # spacje niełamiące – kwota nie łamie się na „606 / zł”
        n = int(r.sprzedanych) if pd.notna(r.sprzedanych) else 0
        rows.append(f'<a class="mb-r" href="{esc(W.link_produktu(r.klucz, "wyceny"))}" {W.cel()}>'
                    f'<div style="min-width:0"><div class="mb-t">{esc(str(r.pozycja).strip())}</div>'
                    f'<div class="mb-m">{esc(str(r.zrodlo_txt))} · {n} sprzedaży</div></div>'
                    f'<div class="mb-p"><div class="c">{cena}</div></div></a>')
    if rows:
        st.markdown(W.LISTA_CSS + '<div class="mb-l">' + "".join(rows) + "</div>", unsafe_allow_html=True)
    if len(frame) > LISTA_MAX:
        st.caption(f"Pierwsze {LISTA_MAX} z {len(frame)} – zawęź filtry albo wpisz nazwę.")


def editor(frame: pd.DataFrame, cols: list, key: str, rows: int = 22):
    if MOB:                                      # telefon: lista zamiast szerokiej tabeli; ceny edytuje się na PC
        lista_tel(frame)
        shown = frame[["klucz", "cena_reczna", "notatka"]].reset_index(drop=True)
        return shown, shown
    cols = [c for c in cols if not (c == "zmiana_7d" and NO_WEEK)]
    cols = C.kolumny(cols, ["klucz", "pozycja", "cena", "sprzedanych", "med_ofert", "cena_reczna", "notatka"])  # telefon
    shown = frame[cols].reset_index(drop=True)
    for c in shown.columns:                         # liczby jako liczby (puste = puste, nie „None”), tekst bez „None”
        if c in ("cena", "p25_ofert", "med_ofert"):         # „1 200 zł” (spacja tysięcy), brak -> „—”
            shown[c] = pd.to_numeric(shown[c], errors="coerce").map(C.zl)
        elif c == "zmiana_7d":
            shown[c] = pd.to_numeric(shown[c], errors="coerce").map(lambda x: "—" if pd.isna(x) else C.zl_signed(x))
        elif c in ("sprzedanych", "n_sprzedazy", "n_ofert", "cena_reczna"):
            shown[c] = pd.to_numeric(shown[c], errors="coerce")
        elif c == "notatka":
            shown[c] = shown[c].fillna("")
    if "klucz" in shown:                            # 🔍 = profil produktu (podgląd modelu) – dla każdego podzespołu
        shown.insert(0, "profil", shown.klucz.map(lambda k: W.link_produktu(k, "wyceny")))
    e = st.data_editor(shown, hide_index=True, width="stretch", key=key, row_height=C.ROW_H, placeholder="—",
                       height=C.table_height(len(shown), rows),
                       disabled=[c for c in shown.columns if c not in EDITABLE],
                       column_config={**COLCFG, "profil": st.column_config.LinkColumn(
                           "🔍", display_text="🔍", width=40,
                           help="Profil produktu: realna cena, sprzedaże, oferty i wykresy tego modelu (nowa karta)")})
    return e, shown


pairs = []
if prof is not None and SORTS[sort] is None and len(v):
    # GRUPA (przełącznik) -> zwijane SEKCJE (domyślnie zamknięte, w nagłówku liczby) -> pozycje po rozwinięciu
    cols = ["klucz", "pozycja", "cena", "al_txt", "al_url", "zrodlo_txt", "sprzedanych", "n_sprzedazy", "zakres", "p25_ofert", "med_ofert",
            "n_ofert", "zmiana_7d", "cena_reczna", "notatka"]
    grupy = list(dict.fromkeys(v.grupa))
    gkey = f"cn_grp_{prof}"
    if szukaj or len(grupy) == 1:
        wybrane = grupy                                             # szukanie: wszystkie pasujące grupy naraz
    else:
        if st.session_state.get(gkey) not in grupy:
            st.session_state[gkey] = grupy[0]
        cnt = v.groupby("grupa").sprzedanych.sum()
        n_mod = v.groupby("grupa").size()
        st.segmented_control("Grupa", grupy, key=gkey, label_visibility="collapsed", width="stretch",
                             format_func=lambda x: f"{x} · {n_mod[x]} · {int(cnt[x])} sprz.")
        wybrane = [st.session_state.get(gkey) or grupy[0]]
    for grp in wybrane:
        vg = v[v.grupa == grp]
        if len(wybrane) > 1:
            st.html(f'<div class="sec" style="margin:14px 0 4px">{esc(grp)}</div>')
        sekcje = list(dict.fromkeys(vg.sekcja))
        open_all = len(sekcje) == 1 or bool(szukaj)
        for sek in sekcje:
            g = vg[vg.sekcja == sek]
            ceny = g.cena.dropna()
            rng = (f" · {C.liczba(ceny.min())}\u2060–\u2060{C.zl(ceny.max())}" if len(ceny) > 1    # bez łamania „1 200 / zł”
                   else f" · {C.zl(ceny.iloc[0])}" if len(ceny) else "")
            n = len(g)
            label = (f"**{sek or 'inne'}** · {n} {'pozycja' if n == 1 else 'pozycje' if n < 5 else 'pozycji'}"
                     f" · {int(g.sprzedanych.sum())} sprzedanych{rng}")
            with st.expander(label, expanded=open_all):
                pairs.append(editor(g, cols, "cn_ed_" + re.sub(r"\W", "_", f"{prof}_{grp}_{sek}"), 30))
else:
    cols = ["klucz", *(["dzial"] if prof is None else []), "kategoria", "seria", "pozycja", "cena", "al_txt", "al_url", "zrodlo_txt",
            "sprzedanych", "n_sprzedazy", "zakres", "p25_ofert", "med_ofert", "n_ofert", "zmiana_7d", "cena_reczna",
            "notatka"]
    pairs.append(editor(v.head(3000) if len(v) else pd.DataFrame(columns=cols), cols, "cn_edit"))

num = lambda x: None if x is None or pd.isna(x) or x <= 0 else float(x)
txt = lambda x: "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x).strip()
changed = [(r, o) for e, shown in pairs for r, o in zip(e.itertuples(), shown.itertuples())
           if (num(r.cena_reczna), txt(r.notatka)) != (num(o.cena_reczna), txt(o.notatka))]
a = st.columns([3, 1.4], vertical_alignment="center")
a[0].caption(f"{len(v)} pozycji po filtrach" + (" (w tabeli pierwsze 3000)" if len(v) > 3000 and prof not in GROUPED else "")
             + (" · ceny ręczne zmienia się na komputerze" if MOB else
                " · ✏️ = do edycji · zmiany działają od najbliższej wyceny („Przelicz” albo aktualizacja z OLX)"))
if a[1].button(f"💾 Zapisz ceny ({len(changed)})", type="primary", disabled=not changed, width="stretch"):
    try:
        conn = dbmod.connect(C.DB)
        now, kto = dbmod.now_iso(), st.session_state.get("_osoba") or None     # kto = osobisty PIN (src/osoby.py)
        with conn:
            for r, _ in changed:
                prof_r, nazwa_r = df.loc[df.klucz == r.klucz, ["profile", "nazwa"]].iloc[0]
                conn.execute("""INSERT INTO cennik (klucz, profile, nazwa, cena_reczna, kto, notatka, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(klucz) DO UPDATE SET
                                cena_reczna = excluded.cena_reczna, kto = excluded.kto, notatka = excluded.notatka,
                                updated_at = excluded.updated_at""",
                             (r.klucz, prof_r, nazwa_r, num(r.cena_reczna), kto, txt(r.notatka) or None, now))
                conn.execute("INSERT INTO cennik_historia (klucz, cena_reczna, kto, notatka, changed_at) VALUES (?, ?, ?, ?, ?)",
                             (r.klucz, num(r.cena_reczna), kto, txt(r.notatka) or None, now))
        conn.close()
        load.clear()
        st.toast(f"Zapisano {len(changed)} – kliknij „Przelicz”, żeby od razu zadziałało")
        st.rerun()
    except sqlite3.Error:
        st.warning("Ta wersja panelu jest tylko do odczytu.")

# ---------- historia sprzedaży: cały typ (seria / generacja) albo pojedynczy model ----------
st.html('<div class="sec" style="margin-top:18px">📜 Historia sprzedaży</div>')
names = dict(zip(df.klucz, df.nazwa)) if len(df) else {}
profs = dict(zip(df.klucz, df.profile)) if len(df) else {}
# Historia: WSZYSTKIE pozycje z co najmniej jedną sprzedażą (wcześniej pierwsze 3000 wierszy tabeli – przy „Wszystkich”
# działach odcinało procesory, RAM i komputery), w kolejności działów, w dziale od najczęściej sprzedawanych.
# Filtry tabeli (szukaj, kategoria, seria) zawężają też tę listę; pozycje bez sprzedaży nie mają historii.
_zn = v[~v.klucz.str.endswith("|nierozpoznane") & (v.sprzedanych > 0)] if len(v) and "sprzedanych" in v \
    else v.iloc[0:0]
_zn = _zn.sort_values(["p_order", "sprzedanych"], ascending=[True, False]) if len(_zn) else _zn
pos_opts = list(dict.fromkeys(_zn.klucz))
top_k = _zn.sort_values("sprzedanych", ascending=False).klucz.iloc[0] if len(_zn) else None
h_opts = ([f"seria::{p}::{s}" for p, s in dict.fromkeys(zip(v.sort_values("p_order").profile,
                                                             v.sort_values("p_order").seria)) if s]
          + pos_opts) if len(v) else []
_n_sprz = dict(zip(_zn.klucz, _zn.sprzedanych)) if len(_zn) else {}


def h_label(o: str) -> str:
    dz = lambda p: "" if prof else f"  · {C.PROFILE_UI.get(p, {}).get('short', p)}"   # noqa: E731
    if o.startswith("seria::"):
        _, p, s = o.split("::", 2)
        return f"📦 Cały typ: {s}{dz(p)}"
    n = _n_sprz.get(o)
    return f"• {names.get(o, o)}{dz(profs.get(o, ''))}" + (f"  ({int(n)} sprz.)" if n else "")


left = st.container()                                   # historia na całą szerokość (bez formularza)
pick = None
with left:
    if st.session_state.get("cn_hist") not in h_opts:   # WY-04: domyślnie top_k (wyżej), inaczej pierwszy typ
        st.session_state.cn_hist = top_k if top_k in h_opts else (h_opts[0] if h_opts else None)
    pick = st.selectbox("Co pokazać", h_opts, format_func=h_label, key="cn_hist", label_visibility="collapsed",
                        placeholder="wybierz typ albo model (wpisz nazwę, żeby szukać)",
                        help=f"{len(pos_opts)} modeli ze sprzedażami + całe typy · lista idzie za filtrami tabeli wyżej "
                             "(dział, szukaj, kategoria, seria)")
    if pick:
        series = pick.startswith("seria::")
        p_ = pick.split("::")[1] if series else pick.split("|")[0]
        with C.connect() as c:
            s = pd.read_sql("""SELECT sold_at, price, zrodlo, nazwa, klucz, klucze, stan, dni_na_olx, obnizki, url, kto,
                                      notatka, COALESCE(rodzaj, 'sprzedana') AS rodzaj, COALESCE(do_ceny, 1) AS do_ceny,
                                      powod
                               FROM sprzedaze WHERE profile = ? ORDER BY sold_at DESC""", c, params=(p_,))
            hist = pd.DataFrame() if series else pd.read_sql(
                "SELECT dzien, cena FROM cennik_dzienny WHERE klucz = ? ORDER BY dzien", c, params=(pick,))
            hand = pd.DataFrame() if series else pd.read_sql(
                "SELECT changed_at, cena_reczna, kto, notatka FROM cennik_historia WHERE klucz = ? "
                "ORDER BY changed_at DESC LIMIT 20", c, params=(pick,))
        if series:
            keys = set(reg[(reg.profile == p_) & (reg.seria == pick.split("::", 2)[2])].klucz)
            s = s[s.klucz.isin(keys)]
        else:
            s = s[(s.klucz == pick) | s.klucze.fillna("").str.contains(f";{pick};", regex=False)]
        n_exp = int((s.rodzaj == "wygasla").sum())
        s = s[s.rodzaj == "sprzedana"].copy()
        if s.empty:
            st.info("Brak sprzedaży tego typu w rejestrze.")
        else:
            s["d"] = pd.to_datetime(s.sold_at, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(
                "Europe/Warsaw").dt.tz_localize(None)
            clean = s[s.do_ceny == 1]
            week = int((s.d >= pd.Timestamp.now() - pd.Timedelta(days=7)).sum())
            k = st.columns(4)
            k[0].metric("Sprzedanych", C.liczba(len(s)), border=True, help=f"Wszystkie sprzedaże; osobno {n_exp} wygasłych ogłoszeń")
            k[1].metric("Mediana ceny", C.zl(clean.price.median()) if len(clean) else "—",
                        border=True, help="Z czystych sprzedaży (bez uszkodzonych, kompletów itp.)")
            k[2].metric("Najtaniej – najdrożej",
                        f"{C.liczba(clean.price.min())}⁠–⁠{C.zl(clean.price.max())}" if len(clean) else "—",
                        border=True)
            k[3].metric("Ostatnie 7 dni", C.liczba(week), border=True)
            TYP = ["Sprzedaż – liczy się do ceny", "Sprzedaż – tylko statystyki", "Cena w cenniku"]
            s["typ"] = np.where(s.do_ceny == 1, TYP[0], TYP[1])
            span = (s.d.max() - s.d.min()).days if len(s) > 1 else 0
            xfmt = "%d.%m" if span >= 3 else "%d.%m %H:%M"
            color = alt.Color("typ:N", title=None, scale=alt.Scale(domain=TYP, range=[V["s1"], V["muted"], V["s2"]]),
                              legend=alt.Legend(orient="top", direction="horizontal", labelLimit=260))
            x = alt.X("d:T", title=None, axis=alt.Axis(format=xfmt, labelAngle=0, tickCount=6, domain=False))
            # czytelność (28.11): oś cen od 3. do 97. percentyla – pojedyncze skrajne ceny (np. 35 000 zł przy medianie
            # 3 300 zł) nie spłaszczają reszty; kropki z jednego dnia rozsunięte w poziomie; linia = mediana dnia
            q_lo, q_hi = s.price.quantile(.03), s.price.quantile(.97)
            pad = max((q_hi - q_lo) * 0.08, 1)
            dom = [max(0, q_lo - pad), q_hi + pad]
            poza = int(((s.price < dom[0]) | (s.price > dom[1])).sum())
            y = alt.Y("price:Q", title=None, scale=alt.Scale(domain=dom, zero=False, nice=True, clamp=True),
                      axis=alt.Axis(tickCount=6, labelExpr=PL_NUM + " + ' zł'", domain=False))
            rng = np.random.default_rng(0)
            s["d0"] = s.d                                    # prawdziwy czas – wraca do tabeli po wykresie
            s["d"] = s.d.dt.normalize() + pd.to_timedelta(rng.uniform(1, 23, len(s)), unit="h")
            med = (s[s.do_ceny == 1].assign(dz=s.d.dt.normalize() + pd.Timedelta(hours=12)).groupby("dz").price.median()
                   .reset_index().rename(columns={"dz": "d"}))
            pts = alt.Chart(s).mark_circle(size=34, opacity=0.55).encode(
                x=x, y=y, color=color,
                tooltip=[alt.Tooltip("nazwa:N", title="Model"), alt.Tooltip("price:Q", title="Cena", format=",.0f"),
                         alt.Tooltip("d:T", title="Kiedy", format="%d.%m %H:%M"),
                         alt.Tooltip("powod:N", title="Dlaczego nie do ceny"),
                         alt.Tooltip("dni_na_olx:Q", title="Wisiało dni", format=".1f")])
            layers = [pts]
            if not series and len(hist) and hist.cena.notna().any():
                h = hist.dropna(subset=["cena"]).copy()
                h["d"] = pd.to_datetime(h.dzien) + pd.Timedelta(hours=23, minutes=59)
                h["typ"], h["price"] = TYP[2], h.cena
                layers.append(alt.Chart(h).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=45, filled=True)).encode(
                    x=x, y=y, color=color, tooltip=[alt.Tooltip("dzien:N", title="Dzień"),
                                                     alt.Tooltip("cena:Q", title="Cena w cenniku", format=",.0f")]))
            if len(med) > 1:
                layers.append(alt.Chart(med).mark_line(strokeWidth=2.5, color=V["text"]).encode(
                    x=x, y=y, tooltip=[alt.Tooltip("d:T", title="Dzień", format="%d.%m"),
                                       alt.Tooltip("price:Q", title="Mediana dnia", format=",.0f")]))
            st.altair_chart(alt.layer(*layers).properties(height=320), width="stretch")
            st.caption("Kropka = jedna sprzedaż (z jednego dnia rozsunięte w poziomie), ciemna linia = mediana dnia."
                       + (f" Oś przycięta do typowych cen – {poza} skrajnych sprzedaży jest na krawędzi wykresu "
                          f"(pełne ceny w tabeli niżej)." if poza else ""))
            s["d"] = s.pop("d0")
            s["kiedy"] = s.d.dt.strftime("%d.%m %H:%M")
            s["skad"] = s.zrodlo.map(ZRODLA).fillna(s.zrodlo)
            s["w_cenie"] = s.do_ceny.map({1: "✅", 0: "—"}) + s.powod.fillna("").map(lambda t_: f" {t_}" if t_ else "")
            st.dataframe(s[["kiedy", "nazwa", "price", "skad", "w_cenie", "stan", "dni_na_olx", "obnizki", "url", "kto",
                            "notatka"]],
                         hide_index=True, width="stretch", row_height=C.ROW_H, height=C.table_height(len(s), 12),
                         column_config={"kiedy": "Kiedy", "nazwa": "Model",
                                        "price": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                                        "skad": "Skąd", "w_cenie": st.column_config.TextColumn("Do ceny", width=160),
                                        "stan": "Stan", "dni_na_olx": st.column_config.NumberColumn("Wisiało",
                                                                                                   format="%.0f d"),
                                        "obnizki": st.column_config.NumberColumn("Obniżki", format="%d"),
                                        "url": st.column_config.LinkColumn("OLX", display_text="↗", width=40),
                                        "kto": "Kto", "notatka": "Notatka"})
        if len(hand):
            with st.expander(f"✏️ Historia Waszych cen ({len(hand)})"):
                st.dataframe(hand, hide_index=True, width="stretch", row_height=C.ROW_H)

# ---------- sprzedaże bez pozycji w cenniku: są w statystykach, ale nie mają modelu – do poprawy rozpoznawania ----------
try:
    with C.connect() as c:
        unk = pd.read_sql(f"""SELECT sold_at, profile, nazwa, price, powod, url FROM sprzedaze
                              WHERE klucz LIKE '%|nierozpoznane' AND COALESCE(rodzaj, 'sprzedana') = 'sprzedana'
                              {"AND profile = ?" if prof else ""} ORDER BY sold_at DESC""",
                          c, params=(prof,) if prof else ())
except pd.errors.DatabaseError:
    unk = pd.DataFrame()
if len(unk):
    with st.expander(f"❓ Sprzedaże bez pozycji w cenniku ({len(unk)}) – liczą się w statystykach, ale bot nie "
                     f"rozpoznał modelu"):
        unk["kiedy"] = pd.to_datetime(unk.sold_at, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(
            "Europe/Warsaw").dt.strftime("%d.%m %H:%M")
        st.dataframe(unk[["kiedy", "profile", "nazwa", "price", "powod", "url"]], hide_index=True, width="stretch",
                     row_height=C.ROW_H, height=C.table_height(len(unk), 12),
                     column_config={"kiedy": "Kiedy", "profile": "Dział", "nazwa": "Tytuł ogłoszenia",
                                    "price": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                                    "powod": "Dlaczego bez pozycji",
                                    "url": st.column_config.LinkColumn("OLX", display_text="↗", width=40)})
