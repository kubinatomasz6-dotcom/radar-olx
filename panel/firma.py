"""📦 Nasz Ekwipunek (28.11) – aplikacja do zarządzania naszym towarem. Logika i zapis: src/magazyn.py.

Główne: lista towaru jako karty z akcją „następny krok” (w magazynie → Wystaw → Rezerwacja → Sprzedane, albo zwrot /
strata), ⋯ = edycja / zwrot / usunięcie, „Dodaj towar” w okienku, zakładki statusów z liczbami, szukaj, dział, sort.
Drobne statystyki: pasek na górze + „Więcej statystyk” (działy, miesiące). Dodatki: Excel (eksport z formułami,
import), kapitał startowy, wycena bota, historia zmian.
Każda zmiana = M.zapisz na jednej pozycji (walidacja, daty uzupełniane same, historia) i – z chmurą – commit
magazyn.json (wspólny dla strony online i panelu lokalnego).
"""
import html
import os
import time
from datetime import date

import pandas as pd
import streamlit as st

from panel import common as C
from src import db as dbmod
from src import github_dane as GH
from src import magazyn as M
from src import online

C.setup()
C.header("Nasz Ekwipunek", "Nasz towar: dodawaj, wystawiaj, sprzedawaj – reszta liczy się sama")

CHMURA = GH.wlaczone()
LOCAL = CHMURA or (os.access(C.DB, os.W_OK) and os.access(C.DB.parent, os.W_OK))
ZL = lambda v: "—" if v is None or pd.isna(v) else f"{v:,.0f} zł".replace(",", " ")   # noqa: E731
ZLS = lambda v: "—" if v is None or pd.isna(v) else f"{v:+,.0f} zł".replace(",", " ")  # noqa: E731
DZ = {k: v.split(" ", 1)[-1] for k, v in M.DZIALY.items()}                             # bez emoji
ZAKLADKI = {"Na stanie": ["w magazynie", "wystawione", "zarezerwowane"], "Niewystawione": ["w magazynie"],
            "Wystawione": ["wystawione"], "Zarezerwowane": ["zarezerwowane"],
            "Sprzedane": ["sprzedane"], "Zwroty / straty": ["zwrot / strata"], "Wszystko": M.STATUSY}
KOLOR = {"w magazynie": "#64748B", "wystawione": "#3B6BF5", "zarezerwowane": "#D97706", "sprzedane": "#059669",
         "zwrot / strata": "#DC2626"}
NA_STRONE = 40

st.html("""<style>
.ek-strip{display:flex;flex-wrap:wrap;gap:8px 22px;align-items:baseline;padding:10px 14px;border:1px solid var(--line);
  border-radius:14px;background:var(--card);margin-bottom:4px}
.ek-strip span{font-size:12.5px;color:var(--muted)}
.ek-strip b{font-family:var(--head);font-size:17px;color:var(--ink);margin-left:6px;letter-spacing:-.01em}
.ek-n{font-weight:650;font-size:14.5px;line-height:1.3}
.ek-m{font-size:12.5px;color:var(--muted);margin-top:2px}
.ek-p{font-family:var(--mono);font-size:13px;line-height:1.5}
.ek-p small{font-family:var(--body);color:var(--muted);font-size:11.5px;margin-right:6px}
.ek-b{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;border-radius:99px;
  padding:2px 9px;border:1px solid currentColor}
.ek-z{font-family:var(--mono);font-weight:700;font-size:13.5px;margin-top:4px}
[class*="st-key-ek_it_"]{padding:2px 0}
</style>""")


def _conn():
    """Baza magazynu: online osobny zapisywalny plik (główna kopia bazy jest tylko do odczytu)."""
    return dbmod.connect(online.magazyn_db() if online.wlaczone() else C.DB)


def _zmiana(fn, opis: str):
    """Zapis: najświeższy stan z GitHuba -> zmiana -> commit. Lokalnie bez GitHuba – zwykły zapis w bazie."""
    conn = _conn()
    try:
        sha = M.pobierz(conn)
        res = fn(conn)
        if not (isinstance(res, dict) and res.get("bledy")):
            M.wyslij(conn, sha, opis)
        st.session_state["fm_pull"] = time.time()
        return res
    except GH.Konflikt:
        st.error("Ktoś zapisał ekwipunek w tej samej chwili – odśwież stronę i powtórz zmianę.")
        st.stop()
    finally:
        conn.close()


def _rekord(r) -> dict:
    """Wiersz z tabeli -> słownik pól do zapisu (M.POLA)."""
    return {p: (None if (isinstance(r.get(p), float) and pd.isna(r.get(p))) or r.get(p) is pd.NaT else r.get(p))
            for p in M.POLA}


def _zapisz(rec: dict, rid: int | None, opis: str, ok: str) -> bool:
    """Jedna pozycja: dodaj (rid=None) albo zmień. Błędy pokazuje w okienku; True = zapisane."""
    row = pd.DataFrame([{"id": rid, **rec}])
    res = _zmiana(lambda conn: M.zapisz(conn, row, []), opis)
    if res["bledy"]:
        st.error("Nie zapisano: " + "; ".join(e for es in res["bledy"].values() for e in es))
        return False
    st.session_state["fm_msg"] = ok
    return True


def _usun(rid: int, nazwa: str) -> None:
    pusty = pd.DataFrame(columns=["id", *M.POLA])
    _zmiana(lambda conn: M.zapisz(conn, pusty, [rid]), f"Ekwipunek: usunięto „{nazwa}”")
    st.session_state["fm_msg"] = f"Usunięto „{nazwa}”."


# ---------------- okienka (dodaj / wystaw / sprzedaj / edytuj) ----------------
@st.dialog("Dodaj towar", width="large")
def okno_dodaj():
    with st.form("ek_dodaj", border=False):
        nazwa = st.text_input("Nazwa *", placeholder="np. RTX 3060 12GB Gigabyte Gaming OC")
        a = st.columns(3)
        dzial = a[0].selectbox("Dział", list(M.DZIALY), format_func=DZ.get)
        ilosc = a[1].number_input("Sztuk", min_value=1, value=1, step=1)
        cena = a[2].number_input("Cena zakupu (za wszystkie) [zł] *", min_value=0.0, value=None, step=10.0)
        b = st.columns(3)
        kupione = b[0].date_input("Kupione", value=date.today(), format="DD.MM.YYYY")
        koszty = b[1].number_input("Koszty (wysyłka, naprawa) [zł]", min_value=0.0, value=0.0, step=5.0)
        wyst = b[2].number_input("Od razu wystawione za [zł]", min_value=0.0, value=None, step=10.0,
                                 help="Zostaw puste, jeśli jeszcze nie wystawione")
        link = st.text_input("Link do ogłoszenia (skąd kupione)", placeholder="https://www.olx.pl/…")
        notatka = st.text_input("Notatka", placeholder="np. brak pudełka, sprawdzona w grze")
        if st.form_submit_button("Dodaj do ekwipunku", type="primary", width="stretch"):
            if not nazwa.strip() or cena is None:
                st.error("Podaj nazwę i cenę zakupu.")
                return
            rec = {p: None for p in M.POLA} | {"nazwa": nazwa.strip(), "dzial": dzial, "ilosc": ilosc,
                                                "cena_zakupu": cena, "data_zakupu": kupione, "koszty": koszty,
                                                "link": link.strip() or None, "notatka": notatka.strip() or None,
                                                "status": "wystawione" if wyst else "w magazynie",
                                                "cena_wystawienia": wyst}
            if _zapisz(rec, None, f"Ekwipunek: dodano „{nazwa.strip()}”", f"Dodano „{nazwa.strip()}”."):
                st.rerun()


@st.dialog("Wystaw na sprzedaż")
def okno_wystaw(r):
    st.markdown(f"**{html.escape(r['nazwa'])}** · kupione za {ZL(r['cena_zakupu'])}")
    with st.form("ek_wystaw", border=False):
        cena = st.number_input("Wystawione za [zł]", min_value=0.0, step=10.0,
                               value=float(r["cena_wystawienia"]) if pd.notna(r["cena_wystawienia"]) else None)
        link = st.text_input("Link do naszego ogłoszenia (opcjonalnie)", value=r["link"] or "")
        if st.form_submit_button("Wystaw", type="primary", width="stretch"):
            if not cena:
                st.error("Podaj cenę wystawienia.")
                return
            rec = _rekord(r) | {"status": "wystawione", "cena_wystawienia": cena, "link": link.strip() or None}
            if _zapisz(rec, int(r["id"]), f"Ekwipunek: wystawiono „{r['nazwa']}”", f"Wystawiono „{r['nazwa']}”."):
                st.rerun()


@st.dialog("Oznacz jako sprzedane")
def okno_sprzedaj(r):
    st.markdown(f"**{html.escape(r['nazwa'])}** · kupione za {ZL(r['cena_zakupu'])}"
                + (f" · wystawione za {ZL(r['cena_wystawienia'])}" if pd.notna(r["cena_wystawienia"]) else ""))
    with st.form("ek_sprzedaj", border=False):
        a = st.columns(2)
        cena = a[0].number_input("Sprzedane za (za wszystkie) [zł]", min_value=0.0, step=10.0,
                                 value=float(r["cena_wystawienia"]) if pd.notna(r["cena_wystawienia"]) else None)
        kiedy = a[1].date_input("Kiedy", value=date.today(), format="DD.MM.YYYY")
        b = st.columns(2)
        prow = b[0].number_input("Prowizja OLX [zł]", min_value=0.0, step=1.0, value=float(r["prowizja"] or 0))
        kosz = b[1].number_input("Koszty łącznie (wysyłka, naprawa) [zł]", min_value=0.0, step=5.0,
                                 value=float(r["koszty"] or 0))
        if cena:
            st.caption(f"Zarobek: **{ZLS(cena - (r['cena_zakupu'] or 0) - kosz - prow)}**")
        if st.form_submit_button("Sprzedane", type="primary", width="stretch"):
            if not cena:
                st.error("Podaj cenę sprzedaży.")
                return
            rec = _rekord(r) | {"status": "sprzedane", "cena_sprzedazy": cena, "data_sprzedazy": kiedy,
                                "prowizja": prow, "koszty": kosz}
            if _zapisz(rec, int(r["id"]), f"Ekwipunek: sprzedano „{r['nazwa']}”",
                       f"Sprzedano „{r['nazwa']}” · zarobek {ZLS(cena - (r['cena_zakupu'] or 0) - kosz - prow)}."):
                st.rerun()


@st.dialog("Edytuj pozycję", width="large")
def okno_edytuj(r):
    with st.form("ek_edytuj", border=False):
        nazwa = st.text_input("Nazwa *", value=r["nazwa"])
        a = st.columns(4)
        dzial = a[0].selectbox("Dział", list(M.DZIALY), format_func=DZ.get,
                               index=list(M.DZIALY).index(r["dzial"]) if r["dzial"] in M.DZIALY else 0)
        status = a[1].selectbox("Status", M.STATUSY, index=M.STATUSY.index(r["status"]))
        ilosc = a[2].number_input("Sztuk", min_value=1, value=int(r["ilosc"] or 1), step=1)
        cena_z = a[3].number_input("Cena zakupu [zł]", min_value=0.0, step=10.0,
                                   value=float(r["cena_zakupu"]) if pd.notna(r["cena_zakupu"]) else None)
        b = st.columns(4)
        d_z = b[0].date_input("Kupione", value=r["data_zakupu"] if pd.notna(r["data_zakupu"]) else None,
                              format="DD.MM.YYYY")
        c_w = b[1].number_input("Wystawione za [zł]", min_value=0.0, step=10.0,
                                value=float(r["cena_wystawienia"]) if pd.notna(r["cena_wystawienia"]) else None)
        d_w = b[2].date_input("Wystawione", value=r["data_wystawienia"] if pd.notna(r["data_wystawienia"]) else None,
                              format="DD.MM.YYYY")
        kosz = b[3].number_input("Koszty [zł]", min_value=0.0, step=5.0, value=float(r["koszty"] or 0))
        c = st.columns(4)
        c_s = c[0].number_input("Sprzedane za [zł]", min_value=0.0, step=10.0,
                                value=float(r["cena_sprzedazy"]) if pd.notna(r["cena_sprzedazy"]) else None)
        d_s = c[1].date_input("Sprzedane", value=r["data_sprzedazy"] if pd.notna(r["data_sprzedazy"]) else None,
                              format="DD.MM.YYYY")
        prow = c[2].number_input("Prowizja [zł]", min_value=0.0, step=1.0, value=float(r["prowizja"] or 0))
        link = c[3].text_input("Link", value=r["link"] or "")
        notatka = st.text_input("Notatka", value=r["notatka"] or "")
        if st.form_submit_button("Zapisz zmiany", type="primary", width="stretch"):
            rec = {"nazwa": nazwa.strip(), "dzial": dzial, "ilosc": ilosc, "cena_zakupu": cena_z,
                   "data_zakupu": d_z, "link": link.strip() or None, "status": status, "cena_wystawienia": c_w,
                   "data_wystawienia": d_w, "cena_sprzedazy": c_s, "data_sprzedazy": d_s, "prowizja": prow,
                   "koszty": kosz, "notatka": notatka.strip() or None}
            if _zapisz(rec, int(r["id"]), f"Ekwipunek: zmieniono „{nazwa.strip()}”", f"Zapisano „{nazwa.strip()}”."):
                st.rerun()


# ---------------- dane ----------------
msg = st.session_state.pop("fm_msg", None)
if msg:
    st.toast(msg, icon=":material/check_circle:")
with _conn() as conn:
    if CHMURA and time.time() - st.session_state.get("fm_pull", 0) > 20:
        try:
            M.pobierz(conn)                                    # stan z chmury (co najwyżej co 20 s)
            st.session_state["fm_pull"] = time.time()
        except Exception as e:                                 # noqa: BLE001 – pokaż ostatnią kopię
            st.warning(f"Nie udało się pobrać ekwipunku z chmury ({e.__class__.__name__}) – pokazuję ostatnią kopię.")
    df = M.load(conn)
    kap = M.kapital(conn)
d = M.wylicz(df)
s = M.podsumowanie(d, kap)
wb = st.session_state.get("fm_wycena")

# ---------------- drobne statystyki (pasek) ----------------
st.html('<div class="ek-strip">'
        f'<span>Gotówka<b>{ZL(s["gotowka"])}</b></span>'
        f'<span>W towarze<b>{ZL(s["towar"])}</b> · {s["pozycji_w_towarze"]} poz.</span>'
        f'<span>Zarobione<b>{ZL(s["zysk"])}</b> · {s["sprzedanych"]} sprzedanych</span>'
        f'<span>Marża<b>{(str(round(s["marza_pct"])) + "%") if s["sprzedanych"] else "—"}</b></span>'
        f'<span>Sprzedaż średnio po<b>{(str(round(s["srednio_dni"])) + " dniach") if s["srednio_dni"] is not None else "—"}</b></span>'
        "</div>")

# ---------------- pasek akcji ----------------
licz = d.status.value_counts()
r1 = st.columns([1.35, 5], vertical_alignment="center")
if r1[0].button("Dodaj towar", icon=":material/add:", type="primary", width="stretch", disabled=not LOCAL):
    okno_dodaj()
zak = r1[1].segmented_control(
    "Status", list(ZAKLADKI), default="Na stanie", key="ek_zak", label_visibility="collapsed",
    format_func=lambda z: f"{z} {sum(int(licz.get(x, 0)) for x in ZAKLADKI[z])}") or "Na stanie"
r2 = st.columns([3, 2, 1.6], vertical_alignment="center")
q = r2[0].text_input("Szukaj", key="ek_q", placeholder="Szukaj: nazwa albo notatka", label_visibility="collapsed")
dz = r2[1].multiselect("Dział", list(M.DZIALY), format_func=DZ.get, key="ek_dz", placeholder="Wszystkie działy",
                       label_visibility="collapsed")
SORT = {"Najnowsze": ("data_zakupu", False), "Najdłużej na stanie": ("dni_w_magazynie", False),
        "Najdroższe": ("cena_zakupu", False), "Największy zarobek": ("zysk", False), "Nazwa A–Z": ("nazwa", True)}
sort = r2[2].selectbox("Sortuj", list(SORT), key="ek_sort", label_visibility="collapsed")

v = d[d.status.isin(ZAKLADKI[zak])]
if dz:
    v = v[v.dzial.isin(dz)]
if q.strip():
    t = q.strip().lower()
    v = v[(v.nazwa.fillna("") + " " + v.notatka.fillna("")).str.lower().str.contains(t, regex=False)]
by, asc = SORT[sort]
v = v.sort_values(by, ascending=asc, na_position="last")

# ---------------- lista towaru ----------------
if v.empty:
    st.info("Brak pozycji w tym widoku." + (" Kliknij „Dodaj towar”, żeby wpisać pierwszy zakup." if d.empty else ""))
ile = st.session_state.get("ek_ile", NA_STRONE)
for _, r in v.head(ile).iterrows():
    rid = int(r["id"])
    koszt = (r["cena_zakupu"] or 0) + (r["koszty"] or 0)
    meta = [DZ.get(r["dzial"], r["dzial"] or "—")]
    if (r["ilosc"] or 1) > 1:
        meta.append(f"{int(r['ilosc'])} szt.")
    if pd.notna(r["data_zakupu"]):
        meta.append(f"kupione {r['data_zakupu']:%d.%m.%Y}")
    if pd.notna(r["dni_w_magazynie"]):
        meta.append(f"{int(r['dni_w_magazynie'])} dni" + (" do sprzedaży" if r["status"] == "sprzedane" else " na stanie"))
    if r["notatka"]:
        meta.append(html.escape(str(r["notatka"])))
    ceny = f'<div class="ek-p"><small>zakup</small>{ZL(r["cena_zakupu"])}</div>'
    if pd.notna(r["cena_wystawienia"]):
        ceny += f'<div class="ek-p"><small>wystawione</small>{ZL(r["cena_wystawienia"])}</div>'
    if r["status"] == "sprzedane":
        ceny += f'<div class="ek-p"><small>sprzedane</small>{ZL(r["cena_sprzedazy"])}</div>'
    elif wb is not None and rid in wb.index and pd.notna(wb[rid]):
        ceny += f'<div class="ek-p"><small>bot: sprzedamy za</small>{ZL(wb[rid])}</div>'
    kol = KOLOR.get(r["status"], "#64748B")
    if r["status"] == "sprzedane":
        z = r["zysk"]
        wynik = f'<div class="ek-z" style="color:{"var(--good)" if z and z > 0 else "var(--bad)"}">{ZLS(z)}</div>'
    elif pd.notna(r["cena_wystawienia"]):
        wynik = f'<div class="ek-m">jeśli sprzedamy za tyle: {ZLS(r["cena_wystawienia"] - koszt)}</div>'
    else:
        wynik = ""
    with st.container(border=True, key=f"ek_it_{rid}"):
        c = st.columns([4.6, 2.1, 2.0, 2.3], vertical_alignment="center")
        link = (f' <a href="{html.escape(r["link"])}" target="_blank" rel="noopener">↗</a>' if r["link"] else "")
        c[0].html(f'<div class="ek-n">{html.escape(r["nazwa"])}{link}</div><div class="ek-m">{" · ".join(meta)}</div>')
        c[1].html(ceny)
        c[2].html(f'<span class="ek-b" style="color:{kol}">{r["status"]}</span>{wynik}')
        with c[3]:
            b = st.columns([3, 1], vertical_alignment="center")
            if r["status"] == "w magazynie":
                if b[0].button("Wystaw", key=f"ek_w_{rid}", icon=":material/sell:", width="stretch", disabled=not LOCAL):
                    okno_wystaw(r)
            elif r["status"] == "wystawione":
                if b[0].button("Sprzedane", key=f"ek_s_{rid}", icon=":material/payments:", type="primary",
                               width="stretch", disabled=not LOCAL):
                    okno_sprzedaj(r)
            elif r["status"] == "zarezerwowane":
                if b[0].button("Sprzedane", key=f"ek_s_{rid}", icon=":material/payments:", type="primary",
                               width="stretch", disabled=not LOCAL):
                    okno_sprzedaj(r)
            with b[1].popover("", icon=":material/more_horiz:", disabled=not LOCAL):
                if st.button("Edytuj", key=f"ek_e_{rid}", icon=":material/edit:", width="stretch"):
                    okno_edytuj(r)
                if r["status"] == "wystawione" and st.button("Rezerwacja", key=f"ek_r_{rid}",
                                                             icon=":material/bookmark:", width="stretch"):
                    if _zapisz(_rekord(r) | {"status": "zarezerwowane"}, rid, f"Ekwipunek: rezerwacja „{r['nazwa']}”",
                               f"„{r['nazwa']}” zarezerwowane."):
                        st.rerun()
                if r["status"] == "zarezerwowane" and st.button("Cofnij rezerwację", key=f"ek_cr_{rid}",
                                                                icon=":material/undo:", width="stretch"):
                    if _zapisz(_rekord(r) | {"status": "wystawione"}, rid, f"Ekwipunek: bez rezerwacji „{r['nazwa']}”",
                               f"„{r['nazwa']}” znów wystawione."):
                        st.rerun()
                if r["status"] in ("w magazynie", "wystawione", "zarezerwowane") and st.button(
                        "Zwrot / strata", key=f"ek_z_{rid}", icon=":material/report:", width="stretch"):
                    if _zapisz(_rekord(r) | {"status": "zwrot / strata"}, rid, f"Ekwipunek: strata „{r['nazwa']}”",
                               f"„{r['nazwa']}” oznaczone jako zwrot / strata."):
                        st.rerun()
                if st.toggle("Pokaż usuwanie", key=f"ek_du_{rid}"):
                    if st.button("Usuń na zawsze", key=f"ek_d_{rid}", icon=":material/delete:", width="stretch"):
                        _usun(rid, r["nazwa"])
                        st.rerun()
if len(v) > ile:
    if st.button(f"Pokaż kolejne ({len(v) - ile} ukrytych)", width="stretch"):
        st.session_state["ek_ile"] = ile + NA_STRONE
        st.rerun()
st.caption(f"{len(v)} z {len(d)} pozycji" + (" · tylko do odczytu" if not LOCAL else ""))

# ---------------- więcej statystyk ----------------
with st.expander("Więcej statystyk", icon=":material/bar_chart:"):
    if d.empty:
        st.caption("Brak danych.")
    else:
        sold = d[d.status == "sprzedane"]
        dzt = (d.assign(dz=d.dzial.map(DZ).fillna("—"))
               .groupby("dz").agg(pozycji=("id", "size"), na_stanie=("zamrozone", lambda x: int((x > 0).sum())),
                                  w_towarze=("zamrozone", "sum")))
        dzt["sprzedanych"] = sold.assign(dz=sold.dzial.map(DZ).fillna("—")).groupby("dz").size()
        dzt["zarobek"] = sold.assign(dz=sold.dzial.map(DZ).fillna("—")).groupby("dz").zysk.sum()
        a = st.columns(2)
        a[0].markdown("**Po działach**")
        a[0].dataframe(dzt.fillna(0).reset_index(), hide_index=True, width="stretch",
                       column_config={"dz": "Dział", "pozycji": "Pozycji", "na_stanie": "Na stanie",
                                      "w_towarze": st.column_config.NumberColumn("W towarze", format="%.0f zł"),
                                      "sprzedanych": st.column_config.NumberColumn("Sprzedanych", format="%d"),
                                      "zarobek": st.column_config.NumberColumn("Zarobek", format="%.0f zł")})
        a[1].markdown("**Po miesiącach (sprzedaż)**")
        sm = sold[sold.data_sprzedazy.notna()]
        if sm.empty:
            a[1].caption("Brak sprzedaży z datą.")
        else:
            mt = (sm.assign(m=pd.to_datetime(sm.data_sprzedazy).dt.strftime("%Y-%m")).groupby("m")
                  .agg(sprzedanych=("id", "size"), obrot=("cena_sprzedazy", "sum"), zarobek=("zysk", "sum"))
                  .reset_index().sort_values("m", ascending=False))
            a[1].dataframe(mt, hide_index=True, width="stretch",
                           column_config={"m": "Miesiąc", "sprzedanych": "Sprzedanych",
                                          "obrot": st.column_config.NumberColumn("Obrót", format="%.0f zł"),
                                          "zarobek": st.column_config.NumberColumn("Zarobek", format="%.0f zł")})
        if s["rabat_pct"] is not None:
            st.caption(f"Sprzedajemy średnio {abs(s['rabat_pct']):.0f}% "
                       f"{'poniżej' if s['rabat_pct'] < 0 else 'powyżej'} ceny wystawienia · straty: {ZL(s['straty'])}.")

# ---------------- dodatki: Excel, kapitał, wycena bota, historia ----------------
with st.expander("Dodatki: Excel, kapitał startowy, wycena bota, historia", icon=":material/tune:"):
    t1, t2, t3, t4 = st.tabs(["Excel", "Kapitał startowy", "Wycena bota", "Historia zmian"])
    with t1:
        st.download_button("Pobierz cały ekwipunek (.xlsx)", M.eksport_xlsx(
            d.drop(columns=["zysk", "marza_pct", "dni_w_magazynie", "rabat_pct", "zamrozone"]), kap),
            file_name=f"ekwipunek_{date.today():%Y-%m-%d}.xlsx", icon=":material/download:",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            help="Z formułami (zysk, marża, podsumowanie) – działa w Excelu bez makr")
        up = st.file_uploader("Wczytaj z Excela (nasz eksport albo stary Book.xlsx)", type=["xlsx"], key="fm_up",
                              disabled=not LOCAL)
        if up is not None:
            try:
                nowe, kap_x, fmt = M.czytaj_xlsx(up.getvalue())
                st.markdown(f"Rozpoznano: **{fmt}**, {len(nowe)} pozycji"
                            + (f", kapitał startowy {ZL(kap_x)}" if kap_x else ""))
                st.dataframe(nowe.head(30), hide_index=True, width="stretch")
                dup = set(nowe.nazwa) & set(d.nazwa)
                if dup:
                    st.warning(f"{len(dup)} pozycji o tej samej nazwie już jest – zostaną dodane drugi raz.")
                if st.button(f"Dopisz {len(nowe)} pozycji", type="primary"):
                    def _imp(conn):
                        r_ = M.importuj(conn, nowe)
                        if kap_x and not M.kapital(conn) and not r_["bledy"]:
                            M.set_kapital(conn, kap_x)
                        return r_
                    res = _zmiana(_imp, f"Ekwipunek: import z pliku ({len(nowe)} pozycji)")
                    if res["bledy"]:
                        st.error(f"Nic nie zapisano – błędy w wierszach: {res['bledy']}")
                    else:
                        st.session_state["fm_msg"] = f"Wczytano {res['dodane']} pozycji z pliku."
                        st.rerun()
            except Exception as e:      # noqa: BLE001 – zły plik
                st.error(str(e))
    with t2:
        nk = st.number_input("Ile pieniędzy firma miała na start [zł]", min_value=0.0, value=float(kap), step=100.0,
                             disabled=not LOCAL)
        if st.button("Zapisz kapitał", disabled=not LOCAL or nk == kap):
            _zmiana(lambda conn: M.set_kapital(conn, nk), f"Ekwipunek: kapitał startowy {nk:.0f} zł")
            st.session_state["fm_msg"] = "Zapisano kapitał startowy."
            st.rerun()
    with t3:
        st.caption("Dla niesprzedanych: za ile bot sprzedałby to dziś (cennik realnych cen sprzedaży). "
                   "Wynik pojawi się na kartach jako „bot: sprzedamy za”.")
        if st.button("Wyceń towar wg bota", icon=":material/smart_toy:"):
            with st.spinner("Wyceniam…"):
                with C.connect() as conn:
                    st.session_state["fm_wycena"] = M.wycena_bota(conn, d)
            st.rerun()
    with t4:
        with _conn() as conn:
            h = M.historia(conn)
        if h.empty:
            st.caption("Brak zmian.")
        else:
            h["kiedy"] = pd.to_datetime(h.kiedy, utc=True).dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m %H:%M")
            st.dataframe(h, hide_index=True, width="stretch", height=C.table_height(len(h), 12),
                         column_config={"kiedy": "Kiedy", "pozycja": "ID", "nazwa": "Pozycja", "pole": "Co",
                                        "stara": "Było", "nowa": "Jest"})
