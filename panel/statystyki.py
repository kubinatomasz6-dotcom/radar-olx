"""📊 Statystyki rynku – co się sprzedaje, ile jest na rynku, ceny i okazje, ruch na rynku i nasze wyniki.

Jeden wiersz filtrów nad wszystkim (dział, grupa, seria, okres, modele do porównania) – każdy wykres liczy się z tego
samego wycinka. Dane: statystyki_dzienne (src/staty.py: każde ogłoszenie raz, przy swojej najbardziej konkretnej
pozycji), rejestr sprzedaży, cennik. Wykresy wg zasad dataviz: kolory z common.viz() (sprawdzone na obu motywach),
kolor i kształt idą za modelem (nie za miejscem w rankingu), legenda, podpowiedzi, tabela danych pod wykresem.
"""
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from panel import common as C
from src import katalog, wycena

C.setup()
V = C.viz()
PL = "replace(format(datum.value, ',.0f'), ',', ' ')"
SHAPES = ["circle", "square", "triangle-up", "diamond", "cross"]
TODAY = pd.Timestamp.now(tz="Europe/Warsaw").normalize().tz_localize(None)
zl = C.zl
# delta kafla ze spacją tysięcy; minus ASCII na początku – po nim Streamlit rysuje strzałkę w dół
delta_txt = lambda x: None if x is None else f"{int(x):+,}".replace(",", C.NBSP)  # noqa: E731

# ---------------- dział ----------------
DEPTS = list(C.PROFILE_UI)
if st.session_state.get("st_dzial") not in DEPTS:
    q, cur = st.query_params.get("dzial"), st.session_state.get("profil")
    st.session_state.st_dzial = q if q in DEPTS else cur if cur in DEPTS else "karty_graficzne"
head = st.container()
prof = st.segmented_control("Dział", DEPTS, key="st_dzial", label_visibility="collapsed", width="stretch",
                            format_func=lambda p: f"{C.PROFILE_UI[p]['icon']} {C.PROFILE_UI[p]['short']}") \
    or "karty_graficzne"
st.session_state.profil = prof


# ---------------- dane ----------------
def _name(k: str) -> str:
    parts = k.split("|")
    if len(parts) < 3 or parts[1] == "nierozpoznane":
        return "❓ bez rozpoznanego modelu"
    n = wycena.key_name(tuple(parts))
    if parts[0] == "dyski":
        for typ, label in C.TYPE_LABELS.items():
            if n.startswith(typ + " "):
                return label + n[len(typ):]
    return n


def _lay(frame: pd.DataFrame) -> pd.DataFrame:
    lay = {k: katalog.layout(k) for k in frame.klucz.unique()}
    frame["grupa"] = frame.klucz.map(lambda k: lay[k][0])
    frame["sekcja"] = frame.klucz.map(lambda k: lay[k][1] or "inne")
    frame.loc[frame.profile == "dyski", "sekcja"] = frame.sekcja.map(C.TYPE_LABELS).fillna(frame.sekcja)
    frame["nazwa"] = frame.klucz.map(_name)
    return frame


def _przerwy(dni) -> dict:
    """Dni bez skanów w środku historii: {pierwszy dzień PO przerwie: [dni przerwy]}."""
    dni = sorted(pd.to_datetime(pd.Series(list(dni))).dt.normalize().unique())
    out = {}
    for a, b in zip(dni, dni[1:]):
        if (b - a).days > 1:
            out[pd.Timestamp(b)] = list(pd.date_range(a + pd.Timedelta(days=1), b - pd.Timedelta(days=1), freq="D"))
    return out


PLYNNE = ["n_aktywnych", "med_sprzedazy", "med_ofert", "p25_ofert"]      # stan na koniec dnia -> interpolacja
ZDARZENIA = ["n_sprzedanych", "n_nowych", "n_obnizek"]                    # wykryte po przerwie -> rozłożenie


def _pelne_dni(p: str) -> list:
    """Dni pełnych skanów działu – tylko wtedy bot wykrywa zniknięte (= sprzedane) ogłoszenia."""
    with C.connect() as c:
        try:
            return [r[0] for r in c.execute("""SELECT DISTINCT date(run_ts, 'localtime') FROM run_stats
                                                WHERE profile = ? AND complete = 1""", (p,))]
        except Exception:      # noqa: BLE001
            return []


def _zalataj(d: pd.DataFrame, pelne: list) -> pd.DataFrame:
    """Dziury po dniach bez skanów (np. 21–25.11): stan (aktywne, mediany cen) interpolowany liniowo między dniem przed
    i po przerwie; zdarzenia wykryte pierwszego dnia PO przerwie (nowe, obniżki) rozłożone równo na dni przerwy + ten
    dzień. Sprzedaże (zniknięcia) wykrywa tylko PEŁNY skan, więc je rozkładamy między kolejne pełne skany.
    Kolumna szacunek=True dla tych dni. Liczone całą tabelą naraz (dzień × model) – komputery mają ~7 tys. modeli."""
    import numpy as np
    przerwy = _przerwy(d.d.unique())
    okresy = {D_: g for D_, g in _przerwy(pelne).items() if d.d.min() <= D_ <= d.d.max()}
    d = d.assign(szacunek=False)
    if not przerwy and not okresy:
        return d
    full = pd.date_range(d.d.min(), d.d.max(), freq="D")
    szac = {x for D_, g in [*przerwy.items(), *okresy.items()] for x in [*g, D_]}
    kol = [c for c in PLYNNE + ZDARZENIA if c in d]
    stale = [c for c in d.columns if c not in kol + ["d", "dzien", "szacunek", "klucz"]]
    meta = d.drop_duplicates("klucz").set_index("klucz")[stale]
    d1 = d.drop_duplicates(["d", "klucz"], keep="last")
    klucze = d1.klucz.unique()
    szer = {}
    for c in kol:
        w = d1.pivot(index="d", columns="klucz", values=c).reindex(index=full, columns=klucze).astype(float)
        if c in PLYNNE:
            w = w.interpolate(limit_area="inside")
        else:
            for D_, gaps in (okresy if c == "n_sprzedanych" else przerwy).items():
                if D_ not in w.index:
                    continue
                idx = [x for x in [*gaps, D_] if x in w.index]
                row = w.loc[D_]
                jest = row.notna().to_numpy()
                if jest.any():
                    vals = row.to_numpy()[jest] / len(idx)
                    w.loc[idx, w.columns[jest]] = np.broadcast_to(vals, (len(idx), len(vals)))
        szer[c] = w
    n_d, n_k = len(full), len(klucze)                     # „rozwinięcie” tabeli numpy (stack na 7 tys. kolumn jest wolny)
    out = pd.DataFrame({"d": np.repeat(full.values, n_k), "klucz": np.tile(klucze, n_d),
                        **{c: szer[c].to_numpy().ravel() for c in kol}})
    out = out[out[[c for c in ["n_aktywnych", *ZDARZENIA] if c in out]].notna().any(axis=1)]
    out = out.join(meta, on="klucz")
    out["szacunek"] = out.d.isin(szac)
    out["dzien"] = out.d.dt.strftime("%Y-%m-%d")
    for c in ZDARZENIA:
        if c in out:
            out[c] = out[c].fillna(0)
    return out.reset_index(drop=True)


@st.cache_resource(ttl=600, max_entries=2, show_spinner=False)      # wspólne, bez kopii
def daily(p: str) -> pd.DataFrame:
    with C.connect() as c:
        try:
            d = pd.read_sql("SELECT * FROM statystyki_dzienne WHERE profile = ?", c, params=(p,))
        except pd.errors.DatabaseError:
            return pd.DataFrame()
    if d.empty:
        return d
    d["d"] = pd.to_datetime(d.dzien)
    return _zalataj(_lay(d), _pelne_dni(p))


@st.cache_resource(ttl=600, max_entries=2, show_spinner=False)
def sales(p: str) -> pd.DataFrame:
    with C.connect() as c:
        try:
            s = pd.read_sql("""SELECT klucz, profile, price, sold_at, dni_na_olx, obnizki, zrodlo, url,
                                      COALESCE(do_ceny, 1) AS do_ceny, COALESCE(rodzaj, 'sprzedana') AS rodzaj
                               FROM sprzedaze WHERE profile = ?""", c, params=(p,))
        except pd.errors.DatabaseError:
            return pd.DataFrame()
    if s.empty:
        return s
    s["d"] = pd.to_datetime(s.sold_at, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(
        "Europe/Warsaw").dt.tz_localize(None)
    # sprzedaże wykryte pierwszego dnia po przerwie w skanach stały się gdzieś w przerwie -> rozłóż je równo na dni
    # przerwy + ten dzień (te same dni co w statystyki_dzienne), oznacz jako szacunek
    s["szacunek"] = False
    for D_, gaps in _przerwy(_pelne_dni(p)).items():
        m = s.d.dt.normalize() == D_
        if m.any():
            idx = [*gaps, D_]
            pos = pd.Series(range(int(m.sum())), index=s.index[m]) % len(idx)
            s.loc[m, "d"] = [idx[i] + (t - t.normalize()) for i, t in zip(pos, s.loc[m, "d"])]
            s.loc[m, "szacunek"] = True
    return _lay(s)


@st.cache_data(ttl=120, max_entries=2, show_spinner=False)
def pricelist(p: str) -> pd.DataFrame:
    with C.connect() as c:
        try:
            d = pd.read_sql("""SELECT klucz, profile, poziom, cena, n_sprzedazy, med_sprzedazy, n_ofert, med_ofert
                               FROM cennik_dzienny WHERE dzien = (SELECT MAX(dzien) FROM cennik_dzienny)
                                 AND profile = ?""", c, params=(p,))
        except pd.errors.DatabaseError:
            return pd.DataFrame()
    return _lay(d) if len(d) else d


@st.cache_data(ttl=120, max_entries=2, show_spinner=False)
def drops(p: str) -> pd.DataFrame:
    with C.connect() as c:
        ev = pd.read_sql("""SELECT e.offer_id AS id, e.run_ts, e.old_price, e.new_price, o.first_seen
                            FROM offer_events e JOIN offers o ON o.id = e.offer_id
                            WHERE e.event = 'obnizka' AND o.profile = ? AND e.old_price > 0""", c, params=(p,))
    ev["d"] = pd.to_datetime(ev.run_ts, utc=True, format="ISO8601").dt.tz_convert("Europe/Warsaw").dt.tz_localize(None)
    ev["po_dniach"] = (pd.to_datetime(ev.run_ts, utc=True, format="ISO8601")
                       - pd.to_datetime(ev.first_seen, utc=True, format="ISO8601")).dt.total_seconds() / 86400
    ev["proc"] = (1 - ev.new_price / ev.old_price) * 100
    return ev


dd, ss, cn = daily(prof), sales(prof), pricelist(prof)
offers = C.load_offers()
of = offers[offers.profile == prof]
sold = ss[ss.rodzaj == "sprzedana"] if len(ss) else ss

# ---------------- filtry (jeden wiersz – dotyczą wszystkich wykresów) ----------------
keys_all = pd.concat([x[["klucz", "grupa", "sekcja"]] for x in (dd, ss, cn) if len(x)]).drop_duplicates("klucz") \
    if any(len(x) for x in (dd, ss, cn)) else pd.DataFrame(columns=["klucz", "grupa", "sekcja"])
keys_all["s"] = keys_all.klucz.map(lambda k: katalog.describe(k)[2])
keys_all = keys_all.sort_values("s")
f = st.columns([1.7, 1.7, 1.6], vertical_alignment="center")
g_opts = ["Wszystkie grupy", *dict.fromkeys(keys_all.grupa)]
if st.session_state.get(f"st_grp_{prof}") not in g_opts:
    st.session_state[f"st_grp_{prof}"] = g_opts[0]
grp = f[0].selectbox("Grupa", g_opts, key=f"st_grp_{prof}", label_visibility="collapsed")
ks = keys_all if grp == g_opts[0] else keys_all[keys_all.grupa == grp]
s_opts = ["Wszystkie serie", *dict.fromkeys(ks.sekcja)]
if st.session_state.get(f"st_sek_{prof}") not in s_opts:
    st.session_state[f"st_sek_{prof}"] = s_opts[0]
sek = f[1].selectbox("Seria", s_opts, key=f"st_sek_{prof}", label_visibility="collapsed")
OKRES = {"7 dni": 7, "30 dni": 30, "90 dni": 90, "Całość": None}
if st.session_state.get("st_okres") not in OKRES:
    st.session_state.st_okres = "30 dni"
okres = f[2].segmented_control("Okres", list(OKRES), key="st_okres", label_visibility="collapsed",
                               width="stretch") or "30 dni"
N = OKRES[okres]
since = TODAY - pd.Timedelta(days=N - 1) if N else pd.Timestamp("2000-01-01")
prev = (since - pd.Timedelta(days=N), since) if N else None


def scope(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return frame
    m = pd.Series(True, index=frame.index)
    if grp != g_opts[0]:
        m &= frame.grupa == grp
    if sek != s_opts[0]:
        m &= frame.sekcja == sek
    return frame[m]


D, S, CN = scope(dd), scope(sold), scope(cn)
OF = scope(of)
Sp = S[S.d >= since] if len(S) else S                                  # sprzedaże w okresie
Dp = D[D.d >= since] if len(D) else D

# modele do porównania: domyślnie najczęściej sprzedawane w okresie (kolor i kształt idą za modelem)
rank = (Sp[~Sp.klucz.str.endswith("|nierozpoznane")].groupby("klucz").size().sort_values(ascending=False)
        if len(Sp) else pd.Series(dtype=int))
act_now = D[D.d == D.d.max()].groupby("klucz").n_aktywnych.sum() if len(D) else pd.Series(dtype=int)
# wszystkie modele wycinka (wcześniej tylko 80 – reszta była nie do wybrania): najpierw sprzedawane w okresie, potem
# wiszące teraz, na końcu pozostałe znane z cennika / historii; bez „nierozpoznanych”
_wszystkie = keys_all.klucz if grp == g_opts[0] and sek == s_opts[0] else scope(keys_all).klucz
cand = [k for k in dict.fromkeys([*rank.index, *act_now.sort_values(ascending=False).index, *_wszystkie])
        if isinstance(k, str) and not k.endswith("|nierozpoznane")][:3000]   # komputery: ~13 tys. konfiguracji
names = {k: _name(k) for k in cand}
mkey = f"st_mod_{prof}_{grp}_{sek}"
if mkey not in st.session_state:
    st.session_state[mkey] = cand[:4]
else:                                       # inny okres -> modele spoza listy wypadają (inaczej błąd widżetu)
    st.session_state[mkey] = [x for x in st.session_state[mkey] if x in cand]
sel = st.multiselect("Modele do porównania (do 5)", cand, key=mkey, max_selections=5, format_func=names.get,
                     placeholder=f"wybierz modele do porównania (do 5 z {len(cand)} – wpisz nazwę, żeby szukać)",
                     label_visibility="collapsed")
cmap = st.session_state.setdefault("st_cmap", {})
for k in [k for k in cmap if k not in sel]:
    del cmap[k]
for k in sel:
    if k not in cmap:
        cmap[k] = min(set(range(5)) - set(cmap.values()))
MCOL = alt.Scale(domain=[names[k] for k in sel], range=[V["cat"][cmap[k]] for k in sel])
MSHP = alt.Scale(domain=[names[k] for k in sel], range=[SHAPES[cmap[k]] for k in sel])
legend = alt.Legend(orient="top", direction="horizontal", title=None, labelLimit=240)

with head:
    C.header("Statystyki rynku", f"{C.dzial(prof)} · {grp if grp != g_opts[0] else 'wszystkie grupy'}"
                                 f"{' · ' + sek if sek != s_opts[0] else ''} · {okres.lower()}")

# ---------------- kafelki ----------------
days_d = D.groupby("d").agg(akt=("n_aktywnych", "sum"), nowe=("n_nowych", "sum"), sprz=("n_sprzedanych", "sum"),
                            obn=("n_obnizek", "sum")).sort_index() if len(D) else pd.DataFrame()
MINI = not C.telefon()                           # Z-3.6 (ST-05): telefon – kafle 3×2 bez mini-wykresów
with st.container(key="st_kafle"):
    k = st.columns(6)
if len(days_d):
    akt = days_d.akt
    k[0].metric("Aktywne", C.liczba(int(akt.iloc[-1])),
                delta=delta_txt(akt.iloc[-1] - akt[akt.index >= since].iloc[0]) if len(akt[akt.index >= since]) > 1 else None,
                delta_color="off", border=True, chart_data=akt[akt.index >= since].tolist() if MINI else None, chart_type="line",
                help="Ile ogłoszeń z rozpoznanym modelem wisi teraz; zmiana od początku okresu")
else:
    k[0].metric("Aktywne", "—", border=True)
n_prev = int(((S.d >= prev[0]) & (S.d < prev[1])).sum()) if prev and len(S) else None
k[1].metric("Sprzedane", C.liczba(len(Sp)), border=True, delta=delta_txt(len(Sp) - n_prev) if n_prev else None,
            chart_data=days_d.sprz[days_d.index >= since].tolist() if len(days_d) and MINI else None, chart_type="bar",
            help="Wszystkie sprzedaże w okresie (zdjęte z OLX + wpisane w panelu); zmiana vs poprzedni okres")
k[2].metric("Czas sprzedaży", f"{Sp.dni_na_olx.median():.1f} d".replace(".", ",") if len(Sp) else "—",
            border=True, help="Dni do sprzedaży (mediana): ile dni ogłoszenie wisiało, zanim się sprzedało")
k[3].metric("Po obniżce", f"{(Sp.obnizki.fillna(0) > 0).mean() * 100:.0f}%" if len(Sp) else "—",
            border=True, help="Jaka część sprzedanych w okresie miała wcześniej obniżoną cenę")
k[4].metric("Nowe / dzień", f"{days_d.nowe[days_d.index >= since].mean():.0f}" if len(days_d) else "—",
            border=True, chart_data=days_d.nowe[days_d.index >= since].tolist() if len(days_d) and MINI else None,
            chart_type="bar", help="Średnio nowych ogłoszeń na dzień (bez startowego importu)")
rk = C.load_ranking(prof)
okazje = int(OF[OF.id.isin(set(rk.id))].shape[0]) if len(rk) and len(OF) else 0
k[5].metric("W rankingu 🏆", C.liczba(okazje), border=True,
            help="Oferty z listy kandydatów 🏆 Rankingu (ta sama co #🏆-ranking na Discordzie) w tym wycinku – to nie to samo "
                 "co „z zarobkiem” w Świeżych, ranking ma własne progi")
span_days = int((D.d.max() - D.d.min()).days) + 1 if len(D) else 0
if span_days < 7:
    st.caption(f"ℹ️ Historia ma dopiero {span_days} dni – wykresy w czasie nabiorą kształtu po 1–2 tygodniach.")
elif len(D) and (N is None or span_days < N):                # 90 dni / Całość przy krótszej historii = to samo
    st.caption(f"ℹ️ Historia od {D.d.min():%d.%m} ({span_days} dni)"
               + (f" – okres „{okres}” pokazuje całą zebraną historię." if N else "."))


def table(frame: pd.DataFrame, cfg: dict | None = None, label: str = "Tabela danych") -> None:
    with st.expander(label):
        st.dataframe(frame, hide_index=True, width="stretch", row_height=C.ROW_H,
                     height=C.table_height(len(frame), 14), column_config=cfg or {})


def przerwa_info(frame: pd.DataFrame) -> None:
    """Podpis pod wykresem, gdy w okresie są dni bez skanów (wartości oszacowane)."""
    if frame is None or frame.empty or "szacunek" not in frame or not frame.szacunek.any():
        return
    dni = sorted(frame[frame.szacunek].d.dt.normalize().unique())
    zakres = ", ".join(f"{pd.Timestamp(a):%d.%m}" if a == b else f"{pd.Timestamp(a):%d.%m}–{pd.Timestamp(b):%d.%m}"
                       for a, b in _ciagi(dni))
    st.caption(f"Dni {zakres}: przerwa w skanach – wartości oszacowane. Ceny i liczba ogłoszeń: linia między dniem "
               "przed i po przerwie (bez kropek). Sprzedaże (wykrywane tylko przy pełnym skanie) rozłożone równo na dni "
               "od poprzedniego pełnego skanu (bledsze słupki).")


def _ciagi(dni):
    out, start, prev = [], None, None
    for x in dni:
        x = pd.Timestamp(x)
        if start is None:
            start = prev = x
        elif (x - prev).days == 1:
            prev = x
        else:
            out.append((start, prev))
            start = prev = x
    if start is not None:
        out.append((start, prev))
    return out


def xday():
    """Oś dni: podziałka co dzień (przy długim okresie co kilka dni), bez godzin."""
    n_days = max(1, min(N or span_days, span_days))
    return alt.X("d:T", title=None, scale=alt.Scale(padding=28),       # margines: słupki nie na krawędzi
                 axis=alt.Axis(format="%d.%m", labelAngle=0, domain=False,
                               tickCount={"interval": "day", "step": max(1, n_days // 12)}))


TABS = {"sprzedaz": "🏆 Co się sprzedaje", "podaz": "📦 Podaż i popyt", "ceny": "💰 Ceny i okazje",
        "ruch": "🔄 Ruch na rynku", "wyniki": "🧾 Nasze wyniki"}
T = st.tabs(list(TABS.values()), default=TABS.get(st.query_params.get("widok")))      # link: ?widok=ceny

# ======================= 1. CO SIĘ SPRZEDAJE =======================
with T[0]:
    if Sp.empty:
        st.info("Brak sprzedaży w tym wycinku i okresie.")
    else:
        left, right = st.columns([1, 1.35], gap="large")
        with left:
            top = Sp.groupby("klucz").agg(n=("price", "size")).reset_index()
            med = Sp[Sp.do_ceny == 1].groupby("klucz").price.median()
            top["cena"] = top.klucz.map(med)
            top = top.sort_values("n", ascending=False).head(10)
            top["etykieta"] = [f"{_name(k_)}  ·  {zl(c_)}" for k_, c_ in zip(top.klucz, top.cena)]
            top["kolor"] = [V["cat"][cmap[k_]] if k_ in cmap else V["muted"] for k_ in top.klucz]
            top["szt"] = top.n.astype(str) + " szt."
            st.markdown("**Najczęściej sprzedawane**")
            base = alt.Chart(top).encode(
                y=alt.Y("etykieta:N", sort=list(top.etykieta), title=None,
                        axis=alt.Axis(labelLimit=300, domain=False, ticks=False)),
                x=alt.X("n:Q", title=None, axis=alt.Axis(tickCount=4, format="d", domain=False)),
                tooltip=[alt.Tooltip("etykieta:N", title="Model"), alt.Tooltip("n:Q", title="Sprzedanych")])
            st.altair_chart((base.mark_bar(size=16, cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                color=alt.Color("kolor:N", scale=None))
                + base.mark_text(align="left", dx=5, fontSize=11, color=V["text"]).encode(text="szt:N"))
                .properties(height=max(180, 26 * len(top) + 20)), width="stretch")
            st.caption("Kolorowe = modele wybrane do porównania (te same kolory na wykresach obok i niżej) · przy nazwie "
                       "mediana ceny sprzedaży")
        with right:
            tryb = st.segmented_control("Cena", ["Cena sprzedaży", "Cena wystawienia"], default="Cena sprzedaży",
                                        key="st_tryb", label_visibility="collapsed") or "Cena sprzedaży"
            st.markdown(f"**{tryb} wybranych modeli w czasie** (mediana dzienna)")
            col = "med_sprzedazy" if tryb == "Cena sprzedaży" else "med_ofert"
            lines = D[D.klucz.isin(sel) & D[col].notna() & (D.d >= since)].copy() if sel and len(D) else pd.DataFrame()
            if lines.empty:
                st.info("Wybierz modele powyżej (albo brak danych w okresie).")
            else:
                lines["model"], lines["cena"] = lines.klucz.map(names), lines[col]
                enc = dict(x=xday(), y=alt.Y("cena:Q", title=None, scale=alt.Scale(zero=False, nice=True),
                                            axis=alt.Axis(labelExpr=PL + " + ' zł'", tickCount=5, domain=False)),
                           color=alt.Color("model:N", scale=MCOL, legend=legend))
                tip = [alt.Tooltip("model:N", title="Model"), alt.Tooltip("d:T", title="Dzień", format="%d.%m"),
                       alt.Tooltip("cena:Q", title=tryb, format=",.0f")]
                layers = []
                if tryb == "Cena sprzedaży":                          # pojedyncze sprzedaże jako tło
                    bg = Sp[Sp.klucz.isin(sel) & (Sp.do_ceny == 1)].copy()
                    bg["model"] = bg.klucz.map(names)
                    bg["d"] = bg.d.dt.normalize()                     # w kolumnie dnia, jak punkty linii
                    layers.append(alt.Chart(bg).mark_circle(size=28, opacity=0.35, color=V["muted"]).encode(
                        x="d:T", y="price:Q", tooltip=[alt.Tooltip("model:N", title="Model"),
                                                       alt.Tooltip("price:Q", title="Sprzedaż", format=",.0f")]))
                layers.append(alt.Chart(lines).mark_line(strokeWidth=2).encode(**enc))
                layers.append(alt.Chart(lines[~lines.szacunek]).mark_point(size=60, filled=True, opacity=1).encode(
                    **enc, shape=alt.Shape("model:N", scale=MSHP, legend=None), tooltip=tip))
                st.altair_chart(alt.layer(*layers).properties(height=300), width="stretch")
                przerwa_info(lines)
                st.caption("Linia = mediana dnia, szare kropki = pojedyncze sprzedaże" if tryb == "Cena sprzedaży"
                           else "Mediana cen wystawienia aktywnych ogłoszeń na koniec dnia")
                table(lines.pivot_table(index="d", columns="model", values="cena").reset_index()
                      .assign(d=lambda x: x.d.dt.strftime("%d.%m")).rename(columns={"d": "Dzień"}))
        if sek == s_opts[0]:
            st.markdown("**Sprzedaż według serii**")
            bys = Sp.groupby("sekcja").size().sort_values(ascending=False).head(15).reset_index(name="n")
            bys["szt"] = bys.n.astype(str) + " szt."
            b = alt.Chart(bys).encode(y=alt.Y("sekcja:N", sort=list(bys.sekcja), title=None,
                                              axis=alt.Axis(labelLimit=300, domain=False, ticks=False)),
                                      x=alt.X("n:Q", title=None, axis=alt.Axis(tickCount=4, format="d", domain=False)),
                                      tooltip=[alt.Tooltip("sekcja:N", title="Seria"), alt.Tooltip("n:Q", title="Sprzedanych")])
            st.altair_chart((b.mark_bar(size=14, color=V["s1"], cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                             + b.mark_text(align="left", dx=5, fontSize=11, color=V["text"]).encode(text="szt:N"))
                            .properties(height=max(150, 24 * len(bys) + 20)), width="stretch")

# ======================= 2. PODAŻ I POPYT =======================
with T[1]:
    if not sel or D.empty:
        st.info("Wybierz modele do porównania (pole nad zakładkami).")
    else:
        sub = D[D.klucz.isin(sel) & (D.d >= since)].copy()
        sub["model"] = sub.klucz.map(names)
        enc_c = alt.Color("model:N", scale=MCOL, legend=legend)
        st.markdown("**Ile ogłoszeń wisi na OLX** (koniec dnia)")
        y_a = alt.Y("n_aktywnych:Q", title=None, axis=alt.Axis(tickCount=4, format="d", domain=False))
        st.altair_chart(alt.layer(
            alt.Chart(sub).mark_line(strokeWidth=2).encode(x=xday(), y=y_a, color=enc_c),
            alt.Chart(sub[~sub.szacunek]).mark_point(size=55, filled=True, opacity=1).encode(
                x=xday(), y=y_a, color=enc_c, shape=alt.Shape("model:N", scale=MSHP, legend=None),
                tooltip=[alt.Tooltip("model:N", title="Model"), alt.Tooltip("d:T", title="Dzień", format="%d.%m"),
                         alt.Tooltip("n_aktywnych:Q", title="Aktywnych")])).properties(height=240), width="stretch")
        st.markdown("**Ile sprzedało się dziennie** (ta sama oś czasu)")
        st.altair_chart(alt.Chart(sub[sub.n_sprzedanych > 0].assign(szac=lambda x: x.szacunek.map(
                            {True: "szacunek", False: "dane"}))).mark_bar(size=18, stroke=V["bg"], strokeWidth=2)
                        .encode(x=xday(), y=alt.Y("sum(n_sprzedanych):Q", title=None, stack="zero",
                                                    axis=alt.Axis(tickCount=4, format=".0f", domain=False)),
                                color=alt.Color("model:N", scale=MCOL, legend=None),
                                opacity=alt.Opacity("szac:N", scale=alt.Scale(domain=["dane", "szacunek"],
                                                                              range=[1, 0.4]), legend=None),
                                tooltip=[alt.Tooltip("model:N", title="Model"),
                                         alt.Tooltip("d:T", title="Dzień", format="%d.%m"),
                                         alt.Tooltip("sum(n_sprzedanych):Q", title="Sprzedanych")])
                        .properties(height=170), width="stretch")
        przerwa_info(sub)
        table(sub.pivot_table(index="d", columns="model", values=["n_aktywnych", "n_sprzedanych"]).reset_index()
              .pipe(lambda x: x.set_axis([" ".join(c).strip() if isinstance(c, tuple) else c for c in x.columns], axis=1)))

    st.markdown("**Co schodzi, a czego jest za dużo** – dni zapasu = aktywne ogłoszenia ÷ sprzedaż dziennie")
    if Sp.empty or D.empty:
        st.info("Za mało danych w okresie.")
    else:
        dni = max(1, min(N or span_days, span_days))
        z = Sp.groupby("klucz").agg(sprzedanych=("price", "size"), dni_na_olx=("dni_na_olx", "median")).reset_index()
        z["aktywnych"] = z.klucz.map(act_now).fillna(0).astype(int)
        z["dziennie"] = z.sprzedanych / dni
        z["zapas"] = z.aktywnych / z.dziennie
        z["cena"] = z.klucz.map(Sp[Sp.do_ceny == 1].groupby("klucz").price.median())
        z["ocena"] = np.select([z.zapas < 7, z.zapas > 30], ["🔥 schodzi szybko", "🧊 dużo na rynku"], "⚖️ normalnie")
        z["model"] = z.klucz.map(_name)
        z = z[~z.klucz.str.endswith("|nierozpoznane")]
        if (z.sprzedanych >= 3).any():                          # pojedyncza sprzedaż to szum, nie tempo rynku
            z = z[z.sprzedanych >= 3]
        z = z.sort_values("zapas")
        st.dataframe(z[["model", "ocena", "zapas", "aktywnych", "sprzedanych", "dziennie", "dni_na_olx", "cena"]],
                     hide_index=True, width="stretch", row_height=C.ROW_H, height=C.table_height(len(z), 16),
                     column_config={"model": "Model", "ocena": "Ocena",
                                    "zapas": st.column_config.NumberColumn("Dni zapasu", format="%.1f",
                                                                           help="Przy obecnym tempie sprzedaży"),
                                    "aktywnych": st.column_config.NumberColumn("Aktywnych", format="%d"),
                                    "sprzedanych": st.column_config.NumberColumn("Sprzedanych", format="%d"),
                                    "dziennie": st.column_config.NumberColumn("Sprzedaż / dzień", format="%.1f"),
                                    "dni_na_olx": st.column_config.NumberColumn("Mediana dni na OLX", format="%.1f"),
                                    "cena": st.column_config.NumberColumn("Mediana ceny", format="%.0f zł")})

# ======================= 3. CENY I OKAZJE =======================
with T[2]:
    # a) wystawiają vs sprzedają
    lvl = {"karty_graficzne": "model", "procesory": "model", "ram": "typ+pojemność", "dyski": "typ+pojemność",
           "komputery": "klasa", "plyty_glowne": "chipset"}.get(prof, "model")
    gap = CN[(CN.poziom == lvl) & (CN.n_sprzedazy >= 5) & CN.med_sprzedazy.notna() & CN.med_ofert.notna()
             & (CN.n_ofert >= 3)].copy() if len(CN) else pd.DataFrame()
    st.markdown("**Po ile wystawiają, a po ile naprawdę sprzedają** – pozycje z ≥ 5 sprzedażami")
    if gap.empty:
        st.info("Za mało sprzedaży w tym wycinku – wykres pojawi się, gdy modele zbiorą po 5 sprzedaży.")
    else:
        gap = gap.sort_values("n_sprzedazy", ascending=False).head(15)
        gap["roznica"] = (gap.med_ofert / gap.med_sprzedazy - 1) * 100
        gap["etykieta"] = [f"{n_}  ({r_:+.0f}%)".replace("-", "−") for n_, r_ in zip(gap.nazwa, gap.roznica)]
        lg = gap.melt(id_vars=["etykieta", "nazwa", "n_sprzedazy", "roznica"], value_vars=["med_ofert", "med_sprzedazy"],
                      var_name="co", value_name="zl")
        lg["co"] = lg.co.map({"med_ofert": "Mediana wystawionych", "med_sprzedazy": "Mediana sprzedaży"})
        yy = alt.Y("etykieta:N", sort=list(gap.etykieta), title=None, axis=alt.Axis(labelLimit=320, domain=False, ticks=False))
        st.altair_chart((alt.Chart(gap).mark_rule(strokeWidth=2, color=V["rule"]).encode(
            y=yy, x="med_sprzedazy:Q", x2="med_ofert:Q")
            + alt.Chart(lg).mark_circle(size=110, opacity=1).encode(
                y=yy, x=alt.X("zl:Q", title=None, scale=alt.Scale(zero=False, nice=True),
                              axis=alt.Axis(labelExpr=PL + " + ' zł'", tickCount=5, domain=False)),
                color=alt.Color("co:N", title=None, scale=alt.Scale(
                    domain=["Mediana wystawionych", "Mediana sprzedaży"], range=[V["s2"], V["s1"]]), legend=legend),   # ST-02: jak w Podglądzie
                tooltip=[alt.Tooltip("nazwa:N", title="Pozycja"), alt.Tooltip("co:N", title="Co"),
                         alt.Tooltip("zl:Q", title="Cena", format=",.0f"),
                         alt.Tooltip("roznica:Q", title="Wystawiają drożej o %", format="+.0f")]))
            .properties(height=max(200, 30 * len(gap) + 40)), width="stretch")

    # b) rozkład cen modelu
    st.markdown("**Rozkład cen modelu** – gdzie wypada cena, którą widzisz w ogłoszeniu")
    if not cand:
        st.info("Brak modeli w tym wycinku.")
    else:
        mk = st.selectbox("Model", cand, index=cand.index(sel[0]) if sel and sel[0] in cand else 0,
                          format_func=names.get, key=f"st_rozklad_{prof}", label_visibility="collapsed")
        a_ = OF[(OF.pozycja_klucz == mk) & (OF.active == 1) & (OF.price > 1)][["price", "title"]].assign(co="Wystawione teraz")
        s_ = Sp[Sp.klucz == mk][["price"]].assign(co="Sprzedane w okresie", title="")
        dist = pd.concat([a_, s_], ignore_index=True)
        if dist.empty:
            st.info("Brak cen dla tego modelu.")
        else:
            dist["y"] = np.random.default_rng(1).uniform(-0.35, 0.35, len(dist))
            cena_c = cn.loc[cn.klucz == mk, "cena"]
            ch = alt.Chart(dist).mark_circle(size=60, opacity=0.75).encode(
                x=alt.X("price:Q", title=None, scale=alt.Scale(zero=False, nice=True),
                        axis=alt.Axis(labelExpr=PL + " + ' zł'", tickCount=6, domain=False)),
                y=alt.Y("co:N", title=None, sort=["Sprzedane w okresie", "Wystawione teraz"],
                        axis=alt.Axis(domain=False, ticks=False, labelLimit=200)),
                yOffset=alt.YOffset("y:Q", scale=alt.Scale(domain=[-0.5, 0.5])),
                color=alt.Color("co:N", scale=alt.Scale(domain=["Wystawione teraz", "Sprzedane w okresie"],
                                                        range=[V["lo"], V["hi"]]), legend=None),
                tooltip=[alt.Tooltip("co:N", title="Co"), alt.Tooltip("price:Q", title="Cena", format=",.0f"),
                         alt.Tooltip("title:N", title="Ogłoszenie")])
            layers = [ch]
            if len(cena_c) and pd.notna(cena_c.iloc[0]):
                layers.append(alt.Chart(pd.DataFrame({"x": [cena_c.iloc[0]], "t": [f"cennik {zl(cena_c.iloc[0])}"]}))
                              .mark_rule(strokeWidth=2, color=V["s2"]).encode(x="x:Q", tooltip=[alt.Tooltip("t:N", title="")]))
            st.altair_chart(alt.layer(*layers).properties(height=170), width="stretch")
            q = a_.price.quantile([0.1, 0.25, 0.5]) if len(a_) else None
            st.caption(f"Pomarańczowa linia = cena w 💰 Cenniku · {len(a_)} wystawionych, {len(s_)} sprzedanych"
                       + (f" · najtańsze 10% wystawionych do {zl(q[0.1])}, 25% do {zl(q[0.25])}" if q is not None else ""))

    # c) trendy cen
    st.markdown("**Trendy cen** – mediana sprzedaży ostatnie 7 dni vs 7 dni wcześniej")
    s7 = S[S.d >= TODAY - pd.Timedelta(days=6)] if len(S) else None
    s14 = S[(S.d < TODAY - pd.Timedelta(days=6)) & (S.d >= TODAY - pd.Timedelta(days=13))] if len(S) else None
    tr = pd.DataFrame(columns=["klucz", "teraz", "n_teraz", "wczesniej", "n_wczesniej"]) if s7 is None else pd.DataFrame({"teraz": s7[s7.do_ceny == 1].groupby("klucz").price.median(),
                       "n_teraz": s7.groupby("klucz").size(),
                       "wczesniej": s14[s14.do_ceny == 1].groupby("klucz").price.median(),
                       "n_wczesniej": s14.groupby("klucz").size()}).reset_index(names="klucz")
    tr = tr[(tr.n_teraz.fillna(0) >= 2)]
    if tr.empty or tr.wczesniej.isna().all():
        st.info("Trendy pojawią się po dwóch tygodniach historii (potrzebne sprzedaże w obu tygodniach).")
    else:
        tr["zmiana"] = (tr.teraz / tr.wczesniej - 1) * 100
        tr["model"] = tr.klucz.map(_name)
        tr["kierunek"] = np.select([tr.zmiana <= -5, tr.zmiana >= 5], ["▼ tanieje", "▲ drożeje"], "≈ stabilnie")
        tr = tr.dropna(subset=["zmiana"]).sort_values("zmiana")
        st.dataframe(tr[["model", "kierunek", "zmiana", "teraz", "wczesniej", "n_teraz", "n_wczesniej"]], hide_index=True,
                     width="stretch", row_height=C.ROW_H, height=C.table_height(len(tr), 14),
                     column_config={"model": "Model", "kierunek": "Kierunek",
                                    "zmiana": st.column_config.NumberColumn("Zmiana", format="%+.0f%%"),
                                    "teraz": st.column_config.NumberColumn("Ostatnie 7 dni", format="%.0f zł"),
                                    "wczesniej": st.column_config.NumberColumn("7 dni wcześniej", format="%.0f zł"),
                                    "n_teraz": st.column_config.NumberColumn("Sprzedaży (teraz)", format="%d"),
                                    "n_wczesniej": st.column_config.NumberColumn("Sprzedaży (wcześniej)", format="%d")})

    # d) obniżki
    st.markdown("**Obniżki cen** – ilu sprzedawców obniża, o ile i po ilu dniach")
    ev = drops(prof)
    ev = ev.merge(of[["id", "pozycja_klucz", "grupa", "sekcja"]], on="id", how="inner") if len(ev) else ev
    if len(ev):
        ev = ev.rename(columns={"pozycja_klucz": "klucz"})
        ev = scope(ev)
        ev = ev[ev.d >= since]
    if ev is None or ev.empty:
        st.info("Brak obniżek w tym wycinku i okresie.")
    else:
        o = st.columns(4)
        o[0].metric("Obniżek", C.liczba(len(ev)), border=True)
        o[1].metric("Mediana obniżki", f"{ev.proc.median():.0f}%", border=True)
        o[2].metric("Po ilu dniach (mediana)", f"{ev.po_dniach.median():.1f}".replace(".", ","), border=True,
                    help="Od pojawienia się ogłoszenia w bocie do obniżki")
        o[3].metric("Sprzedanych po obniżce", f"{(Sp.obnizki.fillna(0) > 0).sum() if len(Sp) else 0}", border=True)
        bins = pd.cut(ev.proc.clip(0, 60), [0, 5, 10, 15, 20, 30, 60], include_lowest=True,
                      labels=["do 5%", "5–10%", "10–15%", "15–20%", "20–30%", "ponad 30%"])
        h = bins.value_counts().reindex(bins.cat.categories, fill_value=0).reset_index()
        h.columns = ["o_ile", "n"]
        hb = alt.Chart(h).encode(x=alt.X("o_ile:N", sort=list(h.o_ile), title=None, axis=alt.Axis(labelAngle=0)),
                                 y=alt.Y("n:Q", title=None, axis=alt.Axis(tickCount=4, format="d", domain=False)),
                                 tooltip=[alt.Tooltip("o_ile:N", title="Obniżka"), alt.Tooltip("n:Q", title="Ile")])
        st.altair_chart((hb.mark_bar(size=34, color=V["s1"], cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                         + hb.mark_text(dy=-7, fontSize=11, color=V["text"]).encode(text="n:Q"))
                        .properties(height=200), width="stretch")
        per = ev.groupby("klucz").agg(obnizek=("proc", "size"), mediana=("proc", "median"),
                                      po_dniach=("po_dniach", "median")).reset_index()
        per["model"] = per.klucz.map(_name)
        table(per.sort_values("obnizek", ascending=False)[["model", "obnizek", "mediana", "po_dniach"]],
              {"model": "Model", "obnizek": st.column_config.NumberColumn("Obniżek", format="%d"),
               "mediana": st.column_config.NumberColumn("Mediana obniżki", format="%.0f%%"),
               "po_dniach": st.column_config.NumberColumn("Po ilu dniach", format="%.1f")}, "Obniżki według modeli")

# ======================= 4. RUCH NA RYNKU =======================
with T[3]:
    if days_d.empty:
        st.info("Brak danych.")
    else:
        r = days_d[days_d.index >= since].reset_index()
        r["dzien"] = r.d.dt.strftime("%d.%m")
        nm = {"nowe": "Nowe ogłoszenia", "sprz": "Sprzedane", "obn": "Obniżki"}
        lr = r.melt(id_vars="dzien", value_vars=list(nm), var_name="co", value_name="ile")
        lr["co"] = lr.co.map(nm)
        order, days_ = list(nm.values()), list(r.dzien)
        enc = dict(x=alt.X("dzien:N", sort=days_, title=None, axis=alt.Axis(labelAngle=0)),
                   xOffset=alt.XOffset("co:N", sort=order, scale=alt.Scale(paddingInner=0.12)),
                   tooltip=[alt.Tooltip("dzien:N", title="Dzień"), alt.Tooltip("co:N", title="Co"),
                            alt.Tooltip("ile:Q", title="Ile", format=",d")])
        bars = alt.Chart(lr).mark_bar(size=18, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            y=alt.Y("ile:Q", title=None, axis=alt.Axis(tickCount=4, labelExpr=PL, domain=False)),
            color=alt.Color("co:N", sort=order, title=None, scale=alt.Scale(domain=order, range=[V["s1"], V["s3"], V["s2"]]),
                            legend=alt.Legend(orient="top", direction="horizontal", labelLimit=220)), **enc)
        # ST-06: podpisy tylko niezerowych słupków ostatniego dnia (zera nachodziły na sąsiednie słupki)
        lab = alt.Chart(lr[(lr.dzien == days_[-1]) & (lr.ile > 0)]).mark_text(dy=-7, fontSize=10.5, color=V["text"]).encode(
            y="ile:Q", text=alt.Text("ile:Q", format=",d"), **enc)
        st.markdown("**Ruch na rynku dzień po dniu** (w wycinku z filtrów)")
        w = None if len(days_) > 8 else max(480, len(days_) * 3 * 26 + len(days_) * 40 + 60)
        st.altair_chart((bars + lab).properties(height=270, **({"width": w} if w else {})),
                        width="content" if w else "stretch")
        table(r[["dzien", "nowe", "sprz", "obn", "akt"]].rename(columns={"dzien": "Dzień", "nowe": "Nowe",
                                                                         "sprz": "Sprzedane", "obn": "Obniżki",
                                                                         "akt": "Aktywnych"}))

# ======================= 5. NASZE WYNIKI =======================
with T[4]:
    # nasze wyniki = Nasz Ekwipunek (src/magazyn.py – ten sam stan co strona Ekwipunku; online osobna kopia z chmury).
    # Wcześniej: pusty rejestr „nasz zakup / nasza sprzedaż” – nikt go nie wypełniał, zakładka zawsze była pusta.
    from src import magazyn as M
    from src import online as ONL
    try:
        from src import db as _db
        with _db.connect(ONL.magazyn_db() if ONL.wlaczone() else C.DB) as c:
            mag = M.wylicz(M.load(c))
    except Exception:                                    # noqa: BLE001 – brak kopii magazynu online
        mag = pd.DataFrame()
    with C.connect() as c:
        ai = pd.read_sql("""SELECT a.offer_id AS id, json_extract(a.text, '$.werdykt') AS werdykt, a.created_at, o.active
                            FROM llm_analyses a JOIN offers o ON o.id = a.offer_id WHERE o.profile = ?""", c, params=(prof,))
    md = mag[mag.dzial == prof] if len(mag) else mag
    if len(md) and N:                                    # okres: zakupy i sprzedaże z okresu (bez daty – zostają)
        dz = pd.to_datetime(md.data_zakupu, errors="coerce")
        ds = pd.to_datetime(md.data_sprzedazy, errors="coerce")
        md = md[(dz.isna() | (dz >= since)) | (ds >= since)]
    sold_m = md[md.status == "sprzedane"] if len(md) else md
    w = st.columns(4)
    w[0].metric("Kupione", C.liczba(len(md)), border=True,
                help=(f"Za {zl(md.cena_zakupu.sum())} (z kosztami {zl(md.cena_zakupu.fillna(0).sum() + md.koszty.fillna(0).sum())})"
                      if len(md) else "Pozycje Ekwipunku w tym dziale i okresie"))
    w[1].metric("Sprzedane", C.liczba(len(sold_m)), border=True,
                help=f"Za {zl(sold_m.cena_sprzedazy.sum())}" if len(sold_m) else None)
    w[2].metric("Zysk ze sprzedanych", zl(sold_m.zysk.sum()) if len(sold_m) else "—", border=True,
                help="Sprzedaż − zakup − koszty − prowizja (jak w Ekwipunku)")
    kup = ai[ai.werdykt == "KUPUJ"].drop_duplicates("id")
    gone_kup = int((kup.active == 0).sum())
    w[3].metric("Werdykty KUPUJ agenta", len(kup), border=True,
                help=f"{gone_kup} z nich zniknęło już z OLX (ktoś kupił – sygnał, że to była okazja)")
    if len(md):
        x = md.copy()
        x["kupiono"] = pd.to_datetime(x.data_zakupu, errors="coerce").dt.strftime("%d.%m.%Y")
        x["sprzedano"] = pd.to_datetime(x.data_sprzedazy, errors="coerce").dt.strftime("%d.%m.%Y")
        st.markdown("**Nasze pozycje w tym dziale** (z Ekwipunku)")
        st.dataframe(x[["nazwa", "status", "kupiono", "cena_zakupu", "sprzedano", "cena_sprzedazy", "zysk",
                        "dni_w_magazynie"]],
                     hide_index=True, width="stretch", row_height=C.ROW_H, height=C.table_height(len(x), 14),
                     placeholder="—",
                     column_config={"nazwa": "Towar", "status": "Status", "kupiono": "Kupiono", "sprzedano": "Sprzedano",
                                    "cena_zakupu": st.column_config.NumberColumn("Zakup", format="%.0f zł"),
                                    "cena_sprzedazy": st.column_config.NumberColumn("Sprzedaż", format="%.0f zł"),
                                    "zysk": st.column_config.NumberColumn("Zysk", format="%+.0f zł"),
                                    "dni_w_magazynie": st.column_config.NumberColumn("Dni", format="%d")})
    else:
        st.info(f"Brak naszych pozycji w dziale {C.dzial(prof)}" + (" w tym okresie" if N else "")
                + " w dawnej aplikacji Ekwipunku (od 06.12 Ekwipunek to podgląd arkusza Google).")
