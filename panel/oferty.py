"""Oferty: 🔥 Świeże ogłoszenia (panel/swieze.py, SWIEZE=True – okno 6 h–7 dni) i Wszystkie oferty (cała baza).

Filtry zawsze widoczne (szukaj, odbiór, sortowanie, cena od–do, tylko z zarobkiem); ukryte (jeden zbiór
C.ukryte / jakosc.UKRYTE_W_PANELU, w tym odrzucone przez agenta AI) widać po „Pokaż ukryte”.
Kolejność: przełącznik „Warszawa i Przesyłka OLX najpierw” (domyślnie włączony), potem wybrane sortowanie;
duplikaty scalone (C.bez_duplikatow). W wierszu jeden werdykt (C.werdykt_ui) zamiast oceny ceny i „Vs rynek”.
Widok „Grupami” (w dziale): grupa -> zwijane serie -> modele -> oferty; „Lista”: jedna tabela. Telefon: lista ofert.
Klik w wiersz (komputer) = karta oferty pod tabelą (w „Grupami” pod tabelą serii); lupa 🔍 = nasz podgląd w nowej karcie.
"""
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import katalog

C.setup()
SWIEZE = bool(globals().get("SWIEZE"))
KP = "sw_" if SWIEZE else "of_"                 # osobne klucze widżetów dla obu stron
MOB = C.telefon()
MAX_ROWS = 1000                                 # tyle wierszy naraz do przeglądarki (5000 = ~5 MB przy każdym kliknięciu)
OKNA = {"6 h": 6, "24 h": 24, "48 h": 48, "7 dni": 168}


def ile_ofert(n: int) -> str:
    if n == 1:
        return "1 oferta"
    return f"{n} oferty" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else f"{n} ofert"


def model_of(k: str) -> str:
    """Model do grupowania: pozycja cennika; komputery bez wariantu RAM."""
    p = k.split("|")
    return f"komputery|model|{p[2]}" if p[0] == "komputery" and len(p) > 3 and p[1] == "pelna" else k


# ---------------- zakres: okno czasu (Świeże) i dział ----------------
head = st.container()
okno = None
if SWIEZE:                                      # okno czasu i działy w osobnych wierszach (Z-3.7: układ nie skacze)
    with st.container(horizontal=True, key="hx_bar", vertical_alignment="center"):
        st.html('<span class="hx-l">Okno</span>', width="content")
        okno = st.segmented_control("Wystawione", list(OKNA), default="48 h", key=KP + "okno",
                                    label_visibility="collapsed", width="content") or "48 h"
df = C.load_offers()
with st.container(horizontal=True, key="hx_bar0", vertical_alignment="center"):       # Etap 3: OLX / Vinted / Mix
    st.html('<span class="hx-l">Źródło</span>', width="content")
    zrodlo = C.zrodlo_bar(KP + "zrodlo")
MIX = zrodlo == "Mix"
act = C.filtr_zrodla(df[df.active == 1], zrodlo)
if SWIEZE:
    ts = pd.to_datetime(act.created_at, errors="coerce", utc=True, format="ISO8601")
    act = act.assign(wystawiono_ts=ts)[ts >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=OKNA[okno])]
    act = act.assign(wystawiono=act.wystawiono_ts.dt.tz_convert("Europe/Warsaw").dt.tz_localize(None))   # data, nie napis
with st.container(horizontal=True, key="hx_bar2", vertical_alignment="center"):
    st.html('<span class="hx-l">Dział</span>', width="content")
    prof = C.profile_bar({"wszystkie": len(act), **act.profile.value_counts().to_dict()})
pool = act[act.profile == prof] if prof else act

# ---------------- filtry (zawsze widoczne; telefon: po dwa w rzędzie) ----------------
# sortowanie po 1–2 cechach z kierunkiem (C.sortowanie); „Data wystawienia” = chronologicznie
CECHY = {"Zarobek": "zysk", "Data wystawienia": "wystawiono_ts" if SWIEZE else "na_olx_ts", "Cena": "price",
         "Sprzedamy za": "wartosc", "Vs rynek": "vs_market_pct", "Dni wystawione": "dni_olx",
         **({"Zł za TB": "pln_per_tb"} if prof == "dyski" else {})}
DOSTAWA = ["Każda dostawa", "Przesyłka lub " + C.pref_city(), "Tylko przesyłka", C.pref_city()]   # przesyłka = OLX albo Vinted
if st.session_state.get(KP + "dost") not in (None, *DOSTAWA):       # stara etykieta z poprzedniej wersji strony
    st.session_state[KP + "dost"] = DOSTAWA[0]
opcje_gdzie = st
if MOB:                                         # Z-3.6 (SW-15): telefon – poza wyszukiwarką wszystko pod „Filtry (n)”
    ss = st.session_state                       # ile filtrów odbiega od domyślnych (wartości z poprzedniego przebiegu)
    n_flt = ((ss.get(KP + "dost") not in (None, DOSTAWA[0])) + (ss.get(KP + "sort_s1") not in (None, "Zarobek"))
             + bool(ss.get(KP + "od")) + bool(ss.get(KP + "do")) + bool(ss.get(KP + "zysk"))
             + (ss.get(KP + "najpierw") is False) + bool(ss.get(KP + "ukryte")))
    f0 = st.container()
    opcje_gdzie = st.expander(f"Filtry ({n_flt})" if n_flt else "Filtry", icon=":material/tune:", key=KP + "filtry")
    with opcje_gdzie, st.container(key="flt_m"):
        f = [f0, *st.columns(2), *st.columns(2), st.container()]
    st.html("<style>.st-key-flt_m [data-testid='stHorizontalBlock']{flex-wrap:nowrap !important;gap:8px !important}"
            ".st-key-flt_m [data-testid='stColumn']{min-width:0 !important;width:auto !important;flex:1 1 0 !important}"
            ".st-key-flt_m [data-testid='stVerticalBlock']{gap:.5rem !important}</style>")
else:
    f = st.columns([2.6, 1.5, 1.5, 0.9, 0.9, 1.3], vertical_alignment="center")
szukaj = f[0].text_input("Szukaj", placeholder="🔍 Szukaj: tytuł, model, miasto", label_visibility="collapsed",
                         key=KP + "q")
dostawa = f[1].selectbox("Dostawa", DOSTAWA, label_visibility="collapsed", key=KP + "dost")
by, asc = C.sortowanie(CECHY, KP + "sort", gdzie=f[2], domyslna="Zarobek")
cena_od = f[3].number_input("Cena od", 0, 100000, value=None, step=50, placeholder="cena od" if MOB else "od zł",
                            label_visibility="collapsed", key=KP + "od")
cena_do = f[4].number_input("Cena do", 0, 100000, value=None, step=50, placeholder="cena do" if MOB else "do zł",
                            label_visibility="collapsed", key=KP + "do")
tylko_zysk = f[5].toggle("Tylko zarobek", key=KP + "zysk", help="Ukryj ogłoszenia bez wyceny i bez zarobku")
opcje = opcje_gdzie.container(horizontal=True, key=KP + "opcje", vertical_alignment="center", gap="medium")
with opcje:
    najpierw = st.toggle(f"{C.pref_city()} i przesyłka najpierw", value=True, key=KP + "najpierw",
                         help="Włączone: oferty z przesyłką (Przesyłka OLX albo Vinted) albo z naszego miasta na górze, potem sortowanie. "
                              "Wyłączone: czyste sortowanie (zarobek ofert „tylko odbiór” zawiera już koszt dojazdu).")
    pokaz_ukryte = st.toggle("Pokaż ukryte", key=KP + "ukryte",
                             help="Handlarze, stary tani sprzęt, uszkodzone, podróbki, komplety, odrzucone przez agenta "
                                  "AI i ≥ 65% poniżej rynku – zwykle chowane")
    opis_ukrytych = st.empty()

m = pd.Series(True, index=pool.index)
if szukaj:
    hay = pool.title.fillna("") + " " + pool.model.fillna("") + " " + pool.model_key.fillna("") + " " + pool.city.fillna("")
    m &= hay.str.contains(szukaj, case=False, regex=False)
if cena_od:
    m &= pool.price >= cena_od
if cena_do:
    m &= pool.price <= cena_do
if dostawa == DOSTAWA[1]:
    m &= pool.przesylka | pool.lokalnie
elif dostawa == DOSTAWA[2]:
    m &= pool.przesylka
elif dostawa == DOSTAWA[3]:
    m &= pool.lokalnie
if tylko_zysk:
    m &= pool.zysk.fillna(0) > 0
h = C.ukryte(pool)                              # jeden zbiór ukrytych (D-3)
widoczne = m if pokaz_ukryte else m & ~h
Z ="swieze" if SWIEZE else "oferty"           # skąd (link „wróć” w Podglądzie, Z-3.9)
d = pool[widoczne].assign(podglad=W.linki_ofert(pool.id[widoczne], Z),          # Z-5.2: wektorowo
                          _daleko=~(pool.przesylka[widoczne] | pool.lokalnie[widoczne]))
d = d.sort_values((["_daleko"] if najpierw else []) + by, ascending=([True] if najpierw else []) + asc,
                  na_position="last").drop(columns="_daleko")
n_przed = len(d)
# ta sama oferta wystawiona kilka razy -> jedna; flagi wszystkich kopii (też ukrytych) – najgorsza wygrywa (Z-4.5)
d = C.bez_duplikatow(d, pula=pool[m], ukryj=not pokaz_ukryte)
opis = C.ukryte_opis(pool.iloc[0:0] if pokaz_ukryte else pool[m & h], n_przed - len(d))
if opis:
    opis_ukrytych.caption(opis + (" · widać je po „Pokaż ukryte”" if not pokaz_ukryte and (m & h).any() else ""))

with head:
    n_zysk = int((d.zysk.fillna(0) > 0).sum())  # po filtrach – tyle wierszy zostaje po „Tylko zarobek”
    # najlepszy zarobek: bez ofert, przy których agent AI radzi negocjować / odradza (D-2); kafel = link do oferty
    kand = d[(d.zysk > 0) & ~d.werdykt_ui.isin([C.W_NEG_AI, C.W_ODPUSC])]
    best = kand.loc[kand.zysk.idxmax()] if len(kand) else None
    daleko = best is not None and najpierw and not (best.przesylka or best.lokalnie)
    zakres = f"Wystawione w ostatnich <b>{okno}</b>" if SWIEZE else "Wszystkie aktywne oferty"
    C.hero("Świeże ogłoszenia" if SWIEZE else "Wszystkie oferty",
           zakres + (f" · {C.esc(C.dzial(prof))}" if prof else "")
           + (f" · {C.esc(C.pref_city())} i przesyłka najpierw" if najpierw else " · bez priorytetu dostawy")
           + (f" · tylko {zrodlo}" if not MIX else ""),
           [(C.liczba(len(pool)), f"ogłoszeń z {okno}" if SWIEZE else "aktywnych ofert", ""),
            (C.liczba(n_zysk), "z zarobkiem", "zy"),
            (C.zl_signed(best.zysk) if best is not None else "—",
             "najlepszy zarobek" + (" (odbiór daleko)" if daleko else ""), "top",
             W.link_oferty(best.id, Z) if best is not None else None),
            (C.liczba(len(d)), "po filtrach", "ak")])

# ---------------- kolumny tabeli ----------------
if not SWIEZE:                                  # czas dodania widoczny po lewej także we Wszystkich ofertach
    d = d.assign(wystawiono=d.na_olx_ts.dt.tz_convert("Europe/Warsaw").dt.tz_localize(None))
cols = ["podglad", "foto", "wystawiono", *(["dzial_short"] if prof is None else []),
        *(["zr"] if MIX else []), "title", "dup", "price", "zysk", "werdykt_ui", "wartosc"]   # bez „Vs rynek” (D-4, jest w Podglądzie)
if prof == "dyski":
    cols += ["typ", "capacity_gb", "pln_per_tb", "health_pct"]
elif prof in ("ram", "karty_graficzne"):
    cols += ["capacity_gb"]
elif prof == "plyty_glowne":
    cols += ["typ"]                                   # gniazdo (AM4, LGA1700…); chipset jest w kolumnie Model
# poprawka po weryfikacji 4: Dostawa i Miasto zaraz za ceną (priorytet: Przesyłka OLX / nasze miasto), wiek i Model
# dalej; w Świeżych bez „Dni wystawione” (jest „Wystawiono”). „Wszystkie”: węższe Dział i Oferta – na 1440 px Dostawa
# i Miasto w ekranie (z kolumną zaznaczania ~1 130 px)
cols += ["dost_ik", "city", *([] if SWIEZE else ["dni_olx"]), "model_key", "url"]
CFG = dict(C.COLS)
if prof is None:
    CFG |= {"dzial_short": st.column_config.TextColumn("Dział", width=96),
            "title": st.column_config.TextColumn("Oferta", width=220),
            "city": st.column_config.TextColumn("Miasto", width=120)}
MODEL_CFG = {"nazwa": st.column_config.TextColumn("Model", width=280),
             "ofert": st.column_config.NumberColumn("Ofert", format="%d", width=70),
             "od": st.column_config.NumberColumn("Najtaniej", format="%.0f zł", width=90),
             "mediana": st.column_config.NumberColumn("Mediana wystawionych", format="%.0f zł", width=150),
             "cena": st.column_config.NumberColumn("Sprzedamy za", format="%.0f zł", width=110,
                                                   help="Mediana „Sprzedamy za” ofert tego modelu (jak w liście niżej)"),
             "zysk": st.column_config.NumberColumn("Najlepszy zarobek", format="%+.0f zł", width=130)}
MODEL_CFG_PC = {**MODEL_CFG,
                "cena": st.column_config.NumberColumn("Suma części (mediana)", format="%.0f zł", width=150,
                                                      help="Mediana wartości części ofert tej konfiguracji"),
                "zysk_pc": st.column_config.TextColumn(
                    "Najlepszy zarobek", width=130,
                    help="„≥” = część bez wyceny (za mało danych) liczona jako 0 zł – zarobek może być wyższy; "
                         "„—” = przy niepełnej wycenie strata nic nie mówi")}


def zysk_pc(z, niepelna: bool) -> str:
    """Najlepszy zarobek konfiguracji PC: przy brakującej części – dolna granica „≥ +X zł” albo „—” (nie strata)."""
    if z is None or pd.isna(z):
        return "—"
    if niepelna:
        return f"≥{C.NBSP}{C.zl_signed(z)}" if z > 0 else "—"
    return C.zl_signed(z)


def tabela(frame: pd.DataFrame, key: str, wiersze: int) -> tuple:
    ev = C.tabela(frame.assign(dost_ik=C.dost_ikona(frame), zr=C.znak_zrodla(frame), **({} if "dup" in frame else {"dup": ""}))[cols], CFG, wyroznij=True, height=C.table_height(len(frame), wiersze, 44), row_height=44,
                  on_select="rerun", selection_mode="single-row", key=key)
    rows = ev.selection.rows if ev and ev.selection else []
    return frame.iloc[rows[0]] if rows else None


@st.fragment
def seria(g: pd.DataFrame, key: str) -> None:
    """Rozwinięta seria: modele -> oferty -> karta zaznaczonej. Z-5.2 (GL-10): fragment – klik w model albo w wiersz
    przelicza tylko tę serię, nie całą stronę (filtry, nagłówek, scalanie duplikatów ~20 tys. ofert)."""
    mk = g.pozycja_klucz.map(model_of)                # modele serii: klik = tylko jego oferty niżej
    # Z-4.3 (SW-09, DA-08): „Sprzedamy za” modelu = mediana tej samej kolumny co w liście ofert (wycena
    # oferty), nie cena z Wycen; komputery – mediana sumy części
    mt = (g.assign(model=mk).groupby("model")
          .agg(ofert=("id", "size"), od=("price", lambda x: x[x > 1].min()), mediana=("price", "median"),
               cena=("wartosc", "median"), zysk=("zysk", "max")).reset_index())
    mt["s"] = mt.model.map(lambda k: (1,) if k.endswith("|nierozpoznane") else (0, *katalog.describe(k)[2]))
    mt = mt.sort_values("s").reset_index(drop=True)
    mt["nazwa"] = mt.model.map(C.pos_name)
    if prof == "komputery":                           # części bez wyceny = 0 zł -> zarobek to dolna granica
        gz = g.assign(model=mk).dropna(subset=["zysk"])
        best_i = gz.groupby("model").zysk.idxmax() if len(gz) else pd.Series(dtype=object)
        niep = best_i.map(lambda i: bool(C.jd(g.pc.get(i)).get("brakuje")))
        mt["zysk_pc"] = [zysk_pc(z, bool(niep.get(m_, False))) for m_, z in zip(mt.model, mt.zysk)]
    if MOB:                                           # telefon: ten sam poziom modeli – jako chipy
        if len(mt) > 1:
            opis = {r.model: f"{r.nazwa} · {r.ofert} · od {C.zl(r.od)}" for r in mt.itertuples()}
            wyb = st.pills("Model", list(mt.model), key=key + "_mp", format_func=opis.get,
                           label_visibility="collapsed")
            if wyb:
                g = g[mk == wyb]
        W.lista_telefon(g, key + "_mb", n=20, z=Z)
        return
    if len(mt) > 1:
        evm = C.tabela(mt[["nazwa", "ofert", "od", "mediana", "cena",
                           "zysk_pc" if prof == "komputery" else "zysk"]],
                       MODEL_CFG_PC if prof == "komputery" else MODEL_CFG,
                       fmt={"od": C.zl, "mediana": C.zl, "cena": C.zl, "ofert": C.liczba},
                       height=C.table_height(len(mt), 8), row_height=C.ROW_H,
                       on_select="rerun", selection_mode="single-row", key=key + "_m")
        mrows = evm.selection.rows if evm and evm.selection else []
        if mrows:
            wybrany = mt.model.iloc[mrows[0]]
            g, key = g[mk == wybrany], key + "_" + re.sub(r"\W", "_", wybrany)
            st.caption(f"Oferty modelu **{C.pos_name(wybrany)}** · odznacz model, żeby zobaczyć całą serię")
    r_g = tabela(g, key, 15)
    if r_g is not None:                               # karta zaznaczonej oferty od razu pod tabelą serii (we fragmencie)
        st.divider()
        C.offer_detail(r_g, df)


# ---------------- widok: Grupami (seria -> modele -> oferty) albo Lista ----------------
W_DOM = "📋 Lista" if MOB else "📂 Grupami"     # D-8: telefon domyślnie Lista (pierwsza oferta od razu na ekranie)
widok = (st.segmented_control("Widok", ["📂 Grupami", "📋 Lista"], default=W_DOM, key=KP + "widok",
                              label_visibility="collapsed") or W_DOM) if prof else "📋 Lista"
wybrana = None
if len(d):                                        # legenda bursztynowego tła (C.styled i lista na telefonie)
    st.caption(f"▮ bursztyn = {C.W_KUPUJ}: zarobek ≥ {C.TOP_ZYSK} zł lub zwrot ≥ {C.TOP_ZWROT:.0%} (i ≥ 40 zł), "
               "bez flag ryzyka, bez zastrzeżeń agenta AI i z pewną wyceną (nie z 1–4 sprzedaży)")
if not len(d):
    sd = C.stan_danych()
    if SWIEZE and not len(pool) and sd is not None and sd["wiek_h"] >= OKNA[okno]:   # pusto, bo dane są stare (SW-07)
        from src import admin
        st.warning(f"Brak ofert z {okno}, bo ostatnia aktualizacja była {admin.wiek_tekst(sd['wiek_h'])} temu → "
                   "zrób update danych.", icon="⏳")
        st.page_link("panel/update.py", label="Update danych", icon=":material/sync:")
    else:
        st.info("Nic nie pasuje do filtrów – zmień okno czasu, dział albo wyczyść cenę i szukaj.")
elif widok == "📂 Grupami":
    kk = d[["grupa", "sekcja", "pozycja_klucz"]].drop_duplicates("pozycja_klucz").copy()
    kk["s"] = kk.pozycja_klucz.map(lambda k: (1,) if k.endswith("|nierozpoznane") else (0, *katalog.describe(k)[2]))
    kk = kk.sort_values("s")
    grupy = list(dict.fromkeys(kk.grupa))
    gkey = KP + f"grp_{prof}"
    if szukaj or len(grupy) == 1:
        wybrane = grupy
    elif prof == "procesory" and len(grupy) > 6:    # SW-12 (D-6): Intel / AMD / Inne + select serii zamiast 17 zakładek
        n_g = d.groupby("grupa").size()
        marka_of = lambda x: "Intel" if x.startswith("Intel") else "AMD" if x.startswith("AMD") else "Inne"  # noqa: E731
        marki = [mm for mm in ("Intel", "AMD", "Inne") if any(marka_of(x) == mm for x in grupy)]
        n_m = {mm: sum(int(n_g.get(x, 0)) for x in grupy if marka_of(x) == mm) for mm in marki}
        mkey, skey = KP + "grp_procesory_marka", KP + "grp_procesory_seria"
        if st.session_state.get(mkey) not in marki:
            st.session_state[mkey] = marki[0]
        k_m, k_s = (st.container(), st.container()) if MOB else st.columns([1, 1.4], vertical_alignment="center")
        k_m.segmented_control("Marka", marki, key=mkey, label_visibility="collapsed", width="stretch",
                              format_func=lambda x: f"{x} · {C.liczba(n_m[x])}")
        w_marce = [x for x in grupy if marka_of(x) == (st.session_state.get(mkey) or marki[0])]
        if st.session_state.get(skey) not in w_marce:              # domyślnie seria z największą liczbą ofert
            st.session_state[skey] = max(w_marce, key=lambda x: int(n_g.get(x, 0)))
        k_s.selectbox("Seria", w_marce, key=skey, label_visibility="collapsed",
                      format_func=lambda x: f"{x} · {ile_ofert(int(n_g.get(x, 0))).replace(' ', C.NBSP, 1)}")
        wybrane = [st.session_state.get(skey) or w_marce[0]]
    else:
        if st.session_state.get(gkey) not in grupy:
            st.session_state[gkey] = grupy[0]
        n_g = d.groupby("grupa").size()
        st.segmented_control("Grupa", grupy, key=gkey, label_visibility="collapsed", width="stretch",
                             format_func=lambda x: f"{x} · {n_g.get(x, 0)}")
        wybrane = [st.session_state.get(gkey) or grupy[0]]
    for grp in wybrane:
        if len(wybrane) > 1:
            st.html(f'<div class="sec" style="margin:14px 0 4px">{grp}</div>')
        sekcje = list(dict.fromkeys(kk[kk.grupa == grp].sekcja))
        for sek in sekcje:
            g = d[(d.grupa == grp) & (d.sekcja == sek)].head(2000)
            best = g.zysk.max()
            label = (f"**{sek or 'inne'}** · {ile_ofert(len(g))} · od {C.zl(g.price[g.price > 1].min())}"
                     + (f" · max zarobek {C.zl_signed(best)}" if pd.notna(best) else " · brak wyceny"))
            key = KP + "t_" + re.sub(r"\W", "_", f"{prof}_{grp}_{sek}")
            ex = st.expander(label, expanded=bool(szukaj) or len(sekcje) == 1, key=key + "_ex", on_change="rerun")
            with ex:
                if ex.open is False:                              # zwinięta seria nic nie wysyła do przeglądarki
                    continue
                seria(g, key)
elif MOB:
    W.lista_telefon(d, KP + "mb", z=Z)
else:
    ile = st.session_state.get(KP + "ile", MAX_ROWS)
    wybrana = tabela(d.head(ile), KP + "tab", 30)
    if len(d) > ile:
        k1, k2 = st.columns([3, 1], vertical_alignment="center")
        k1.caption(f"Pokazano {ile} z {len(d)} wg sortowania – zawęź filtry albo dociągnij kolejne.")
        if k2.button(f"Pokaż {min(MAX_ROWS, len(d) - ile)} więcej", key=KP + "wiecej", width="stretch"):
            st.session_state[KP + "ile"] = ile + MAX_ROWS
            st.rerun()

if wybrana is not None:                          # komputer: karta zaznaczonej oferty pod tabelą
    st.divider()
    C.offer_detail(wybrana, df)
