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
# bez emoji; działy rynku – ta sama nazwa co w reszcie panelu (Z-3.5, C.PROFILE_UI), „Zestaw części” / „Inne” – własne.
# Tylko wyświetlanie: w bazie i w Excelu zostają klucze / nazwy z src/magazyn.DZIALY.
DZ = {k: C.PROFILE_UI[k]["name"] if k in C.PROFILE_UI else v.split(" ", 1)[-1] for k, v in M.DZIALY.items()}
ZAKLADKI = {"Na stanie": ["w magazynie", "wystawione", "zarezerwowane"], "Niewystawione": ["w magazynie"],
            "Wystawione": ["wystawione"], "Zarezerwowane": ["zarezerwowane"],
            "Sprzedane": ["sprzedane"], "Zwroty / straty": ["zwrot / strata"], "Wszystko": M.STATUSY}
KOLOR = {"w magazynie": "#64748B", "wystawione": "#3B6BF5", "zarezerwowane": "#D97706", "sprzedane": "#059669",
         "zwrot / strata": "#DC2626"}

st.html("""<style>
.ek-strip{display:flex;flex-wrap:wrap;gap:8px 22px;align-items:baseline;padding:10px 14px;border:1px solid var(--line);
  border-radius:14px;background:var(--card);margin-bottom:4px}
.ek-strip span{font-size:12.5px;color:var(--muted)}
.ek-strip b{font-family:var(--head);font-size:17px;color:var(--ink);margin-left:6px;letter-spacing:-.01em}
/* telefon: towar jako karty (Z-2.8) – status i zarobek bez przewijania w bok */
.ek-l{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:14px;overflow:hidden;background:var(--card)}
.ek-r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;padding:10px 12px;border-top:1px solid var(--line)}
.ek-r:first-child{border-top:0}
.ek-n{font-size:13.5px;font-weight:600;line-height:1.32;color:var(--ink);overflow-wrap:anywhere}
.ek-s{font-size:11.5px;font-weight:700;white-space:nowrap;text-align:right}
.ek-m{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.ek-z{font-size:13px;font-weight:700;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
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
        koszty = b[1].number_input("Koszty (wysyłka, naprawa) [zł]", min_value=0.0, value=0.0, step=1.0, format="%.0f")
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
        + (f'<span>Sprzedaż średnio po<b>{round(s["srednio_dni"])} dniach</b></span>' if s["srednio_dni"] is not None else "")
        + "</div>")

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

# ---------------- tabela towaru (jak reszta tabel w panelu) + akcje dla zaznaczonego wiersza ----------------
if v.empty:
    st.info("Brak pozycji w tym widoku." + (" Kliknij „Dodaj towar”, żeby wpisać pierwszy zakup." if d.empty else ""))
koszt_all = v.cena_zakupu.fillna(0) + v.koszty.fillna(0)
tab = pd.DataFrame({
    "nazwa": v.nazwa, "dzial": v.dzial.map(DZ).fillna("—"), "ilosc": v.ilosc, "status": v.status,
    "cena_zakupu": v.cena_zakupu, "cena_wystawienia": v.cena_wystawienia, "cena_sprzedazy": v.cena_sprzedazy,
    "zysk": v.zysk.where(v.status == "sprzedane", (v.cena_wystawienia - koszt_all).where(v.cena_wystawienia.notna())),
    "bot": v.id.map(wb) if wb is not None else None,
    "data_zakupu": pd.to_datetime(v.data_zakupu), "dni": v.dni_w_magazynie, "link": v.link, "notatka": v.notatka,
}, index=v.index)
if wb is None:
    tab = tab.drop(columns="bot")
c = C.colors()
kol_st = {"w magazynie": c["muted"], "wystawione": c["blue"], "zarezerwowane": c["warn"], "sprzedane": c["good"],
          "zwrot / strata": c["bad"]}
tab = tab[C.kolumny(list(tab.columns), ["nazwa", "status", "cena_zakupu", "cena_sprzedazy", "zysk"])]
sty = (tab.style
       .format({k: C.zl for k in ("cena_zakupu", "cena_wystawienia", "cena_sprzedazy", "bot") if k in tab}
               | {"zysk": C.zl_signed, "ilosc": lambda x: "—" if pd.isna(x) else f"{x:.0f}",
                  "dni": lambda x: "—" if pd.isna(x) else f"{x:.0f}",
                  "data_zakupu": lambda x: "—" if pd.isna(x) else f"{x:%d.%m.%Y}"}, na_rep="—")
       .map(lambda x: f"color:{kol_st.get(x, '')};font-weight:600" if x in kol_st else "", subset=["status"])
       .map(lambda x: (f"color:{c['good']};font-weight:600" if x > 0 else f"color:{c['muted']}")
            if pd.notna(x) and x else "", subset=["zysk"])
       .apply(lambda col: ["font-style:italic" if st_ != "sprzedane" and pd.notna(z) else ""
                           for st_, z in zip(v.status, col)], subset=["zysk"])
       .set_properties(subset=[k for k in ("cena_zakupu", "cena_wystawienia", "cena_sprzedazy", "zysk", "bot", "ilosc",
                                           "dni") if k in tab], **{"text-align": "right"}))
zl_ = lambda lab, h=None: st.column_config.NumberColumn(lab, format="%.0f zł", help=h)  # noqa: E731


def _karty(v: pd.DataFrame, tab: pd.DataFrame) -> None:
    """Telefon: każda pozycja jako karta – nazwa · status, zakup → wystawione/sprzedane, zarobek, dni (tylko widok)."""
    out = []
    for i in range(len(v)):
        r, z = v.iloc[i], tab["zysk"].iloc[i]
        kol = kol_st.get(r["status"], c["muted"])
        cena = (f"sprzedane {ZL(r['cena_sprzedazy'])}" if r["status"] == "sprzedane" and pd.notna(r["cena_sprzedazy"])
                else f"wystawione {ZL(r['cena_wystawienia'])}" if pd.notna(r["cena_wystawienia"]) else "niewystawione")
        # „· N dni” jak na wystawionych; sprzedane bez daty sprzedaży – liczby dni nie da się policzyć (tylko widok)
        dni = (f" · {r['dni_w_magazynie']:.0f} dni" if pd.notna(r["dni_w_magazynie"])
               else " · bez daty sprzedaży" if r["status"] == "sprzedane" else "")
        zk = (c["good"] if z > 0 else c["muted"]) if pd.notna(z) and z else c["muted"]
        zt = ZLS(z) if pd.notna(z) and z else "—"
        if r["status"] != "sprzedane" and pd.notna(z):
            zt = f"<i>{zt}</i>"                              # jak kursywa w tabeli: zarobek przy cenie wystawienia
        out.append(f'<div class="ek-r"><div class="ek-n">{html.escape(str(r["nazwa"]))}</div>'
                   f'<div class="ek-s" style="color:{kol}">{html.escape(str(r["status"]))}</div>'
                   f'<div class="ek-m">zakup {ZL(r["cena_zakupu"])} → {cena}{dni}</div>'
                   f'<div class="ek-z" style="color:{zk}">{zt}</div></div>')
    if out:
        st.html('<div class="ek-l">' + "".join(out) + "</div>")


if C.telefon():                                  # Z-2.8: karty zamiast szerokiej tabeli; edycja przez wybór pozycji
    _karty(v, tab)
    nazwy = dict(zip(v.id, v.nazwa))
    wyb = st.selectbox("Pozycja do zmiany", [None, *nazwy], key=f"ek_sel_{zak}", label_visibility="collapsed",
                       format_func=lambda i: "Wybierz pozycję, żeby ją zmienić…" if i is None else str(nazwy[i]))
    rows = [list(v.id).index(wyb)] if wyb in nazwy else []
else:
    ev = st.dataframe(sty, hide_index=True, width="stretch", height=C.table_height(len(tab), 18), row_height=C.ROW_H,
                      on_select="rerun", selection_mode="single-row", key=f"ek_tab_{zak}",
                      column_config=C.bez_formatu({                    # formaty liczb ze Stylera (Z-3.1)
                          "nazwa": st.column_config.TextColumn("Nazwa", width="large"),
                          "dzial": st.column_config.TextColumn("Dział"),
                          "ilosc": st.column_config.NumberColumn("Szt.", format="%d", width=50),
                          "status": st.column_config.TextColumn("Status"),
                          "cena_zakupu": zl_("Zakup", "Za wszystkie sztuki"),
                          "cena_wystawienia": zl_("Wystawione za"),
                          "cena_sprzedazy": zl_("Sprzedane za", "Za wszystkie sztuki"),
                          "zysk": st.column_config.NumberColumn("Zarobek", format="%+.0f zł",
                                                                help="Sprzedane: zarobek po kosztach i prowizji. Pozostałe "
                                                                     "(kursywa): ile zarobimy, jeśli sprzedamy za cenę "
                                                                     "wystawienia."),
                          "bot": zl_("Bot: sprzedamy za", "Wycena z cennika bota (orientacyjnie)"),
                          "data_zakupu": st.column_config.DateColumn("Kupione", format="DD.MM.YYYY"),
                          "dni": st.column_config.NumberColumn("Dni", format="%d",
                                                               help="Na stanie (albo do sprzedaży, jeśli sprzedane)"),
                          "link": st.column_config.LinkColumn("Link", display_text="↗", width=50),
                          "notatka": st.column_config.TextColumn("Notatka", width="medium"),
                      }, tab.columns))
    rows = ev.selection.rows if ev and ev.selection else []
if rows:
    r = v.iloc[rows[0]]
    rid = int(r["id"])
    with st.container(border=True, key="ek_akcje"):
        st.markdown(f"**{html.escape(r['nazwa'])}** · {r['status']}")
        b = st.columns(6)
        if r["status"] == "w magazynie" and b[0].button("Wystaw", key="ek_w", icon=":material/sell:", type="primary",
                                                         width="stretch", disabled=not LOCAL):
            okno_wystaw(r)
        if r["status"] in ("wystawione", "zarezerwowane") and b[0].button(
                "Sprzedane", key="ek_s", icon=":material/payments:", type="primary", width="stretch",
                disabled=not LOCAL):
            okno_sprzedaj(r)
        if b[1].button("Edytuj", key="ek_e", icon=":material/edit:", width="stretch", disabled=not LOCAL):
            okno_edytuj(r)
        if r["status"] == "wystawione" and b[2].button("Rezerwacja", key="ek_r", icon=":material/bookmark:",
                                                        width="stretch", disabled=not LOCAL):
            if _zapisz(_rekord(r) | {"status": "zarezerwowane"}, rid, f"Ekwipunek: rezerwacja „{r['nazwa']}”",
                       f"„{r['nazwa']}” zarezerwowane."):
                st.rerun()
        if r["status"] == "zarezerwowane" and b[2].button("Cofnij rezerwację", key="ek_cr", icon=":material/undo:",
                                                           width="stretch", disabled=not LOCAL):
            if _zapisz(_rekord(r) | {"status": "wystawione"}, rid, f"Ekwipunek: bez rezerwacji „{r['nazwa']}”",
                       f"„{r['nazwa']}” znów wystawione."):
                st.rerun()
        if r["status"] in ("w magazynie", "wystawione", "zarezerwowane") and b[3].button(
                "Zwrot / strata", key="ek_z", icon=":material/report:", width="stretch", disabled=not LOCAL):
            if _zapisz(_rekord(r) | {"status": "zwrot / strata"}, rid, f"Ekwipunek: strata „{r['nazwa']}”",
                       f"„{r['nazwa']}” oznaczone jako zwrot / strata."):
                st.rerun()
        with b[5].popover("Usuń", icon=":material/delete:", width="stretch", disabled=not LOCAL):
            st.write(f"Usunąć „{r['nazwa']}” na zawsze? Zostanie tylko wpis w historii zmian.")
            if st.button("Tak, usuń", key="ek_d", type="primary"):
                _usun(rid, r["nazwa"])
                st.rerun()
elif len(v) and not C.telefon():
    st.caption("Kliknij wiersz, żeby go wystawić, oznaczyć jako sprzedany, edytować albo usunąć.")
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
