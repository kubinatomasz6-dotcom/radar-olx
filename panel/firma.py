"""💼 Firma – magazyn w przeglądarce (zamiast Excela Book.xlsx). Logika: src/magazyn.py.

Arkusz jak w Excelu: edycja w komórkach, dodawanie wierszy (+ na dole), usuwanie (zaznacz wiersz → kosz), sortowanie
po kliknięciu w nagłówek, listy wyboru statusu i działu, kolumny liczone (zysk, marża, dni, rabat). Zmiany trafiają do
bazy dopiero po „💾 Zapisz” – z kontrolą błędów i historią. Eksport do .xlsx z formułami, import z .xlsx.
"""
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
C.header("Firma – magazyn", "Nasz towar: co kupiliśmy, co wystawione, co sprzedane i ile zarobiliśmy")

# Gdzie żyje magazyn: z GitHubem (GITHUB_TOKEN + GITHUB_REPO_DANE) – plik magazyn.json w prywatnym repo, wspólny dla
# strony online i panelu lokalnego (lokalna tabela = kopia robocza); bez GitHuba – tylko baza na tym komputerze.
CHMURA = GH.wlaczone()
LOCAL = CHMURA or (os.access(C.DB, os.W_OK) and os.access(C.DB.parent, os.W_OK))
ZL = lambda v: "—" if v is None or pd.isna(v) else f"{v:,.0f} zł".replace(",", " ")   # noqa: E731
KLUCZ_ARK = f"fm_sheet_{st.session_state.get('fm_ver', 0)}"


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
        st.error("Ktoś zapisał magazyn w tej samej chwili – odśwież stronę i powtórz zmianę.")
        st.stop()
    finally:
        conn.close()


msg = st.session_state.pop("fm_msg", None)
if msg:
    (st.success if msg[0] == "ok" else st.error)(msg[1])

with _conn() as conn:
    pending = st.session_state.get(KLUCZ_ARK) or {}
    edytuje = any(pending.get(k) for k in ("edited_rows", "added_rows", "deleted_rows"))
    if CHMURA and not edytuje and time.time() - st.session_state.get("fm_pull", 0) > 20:
        try:
            M.pobierz(conn)                                    # stan z chmury (co najwyżej co 20 s, nie w trakcie edycji)
            st.session_state["fm_pull"] = time.time()
        except Exception as e:                                 # noqa: BLE001 – pokaż ostatnią kopię
            st.warning(f"Nie udało się pobrać magazynu z chmury ({e.__class__.__name__}) – pokazuję ostatnią kopię.")
    df = M.load(conn)
    kap = M.kapital(conn)
d = M.wylicz(df)
s = M.podsumowanie(d, kap)

# ---------------- podsumowanie (kafelki) ----------------
k = st.columns(5)
k[0].metric("💵 Gotówka", ZL(s["gotowka"]), help=f"Kapitał startowy {ZL(kap)} − zakupy i koszty + sprzedaże po prowizji")
k[1].metric("📦 W towarze", ZL(s["towar"]), help=f"{s['pozycji_w_towarze']} pozycji niesprzedanych (po cenie zakupu)")
k[2].metric("💰 Zarobione", ZL(s["zysk"]), help=f"Z {s['sprzedanych']} sprzedanych pozycji, po prowizjach i kosztach")
k[3].metric("📈 Marża", f"{s['marza_pct']:.0f}%" if s["sprzedanych"] else "—", help="Zysk ÷ koszt zakupu sprzedanych")
k[4].metric("⏱️ Do sprzedaży", f"{s['srednio_dni']:.0f} dni" if s["srednio_dni"] is not None else "—",
            help="Mediana dni od zakupu do sprzedaży (tylko pozycje z datą sprzedaży)")

# ---------------- filtry ----------------
f = st.columns([3, 2, 3], vertical_alignment="bottom")
stat = f[0].pills("Status", M.STATUSY, selection_mode="multi", key="fm_stat",
                  default=["w magazynie", "wystawione", "zarezerwowane", "sprzedane"])
dz = f[1].multiselect("Dział", list(M.DZIALY), format_func=M.DZIALY.get, key="fm_dz", placeholder="wszystkie")
q = f[2].text_input("Szukaj", key="fm_q", placeholder="nazwa albo notatka…")
v = d
if stat:
    v = v[v.status.isin(stat)]
if dz:
    v = v[v.dzial.isin(dz)]
if q.strip():
    t = q.strip().lower()
    v = v[(v.nazwa.fillna("") + " " + v.notatka.fillna("")).str.lower().str.contains(t, regex=False)]

# ---------------- arkusz ----------------
wb = st.session_state.get("fm_wycena")
cols = ["id", "nazwa", "dzial", "ilosc", "status", "cena_zakupu", "data_zakupu", "cena_wystawienia", "data_wystawienia",
        "cena_sprzedazy", "data_sprzedazy", "prowizja", "koszty", "zysk", "marza_pct", "dni_w_magazynie", "rabat_pct",
        "link", "notatka"]
sheet = v[cols].copy()
if wb is not None:
    sheet.insert(5, "bot", sheet.id.map(wb))
money = lambda lab, h=None, dis=False: st.column_config.NumberColumn(lab, format="%.0f zł", min_value=0, step=1,  # noqa: E731
                                                                     help=h, disabled=dis)
cfg = {
    "id": st.column_config.NumberColumn("ID", disabled=True, width=50),
    "nazwa": st.column_config.TextColumn("Nazwa", required=True, width="large"),
    "dzial": st.column_config.SelectboxColumn("Dział", options=list(M.DZIALY), width="small"),
    "ilosc": st.column_config.NumberColumn("Szt.", min_value=1, step=1, default=1, width=50),
    "status": st.column_config.SelectboxColumn("Status", options=M.STATUSY, required=True, default="w magazynie"),
    "cena_zakupu": money("Zakup", "Za wszystkie sztuki"),
    "data_zakupu": st.column_config.DateColumn("Kupione", format="DD.MM.YYYY"),
    "cena_wystawienia": money("Wystawione za"),
    "data_wystawienia": st.column_config.DateColumn("Wystawione", format="DD.MM.YYYY"),
    "cena_sprzedazy": money("Sprzedane za", "Za wszystkie sztuki"),
    "data_sprzedazy": st.column_config.DateColumn("Sprzedane", format="DD.MM.YYYY"),
    "prowizja": money("Prowizja"),
    "koszty": money("Koszty", "Wysyłka, naprawa, dokupione części"),
    "zysk": st.column_config.NumberColumn("Zysk", format="%.0f zł", disabled=True, help="Liczone: sprzedaż − zakup − koszty − prowizja"),
    "marza_pct": st.column_config.NumberColumn("Marża", format="%.0f%%", disabled=True),
    "dni_w_magazynie": st.column_config.NumberColumn("Dni", disabled=True, help="Od zakupu do sprzedaży (albo do dziś)"),
    "rabat_pct": st.column_config.NumberColumn("Rabat", format="%.0f%%", disabled=True,
                                               help="Sprzedaż vs cena wystawienia"),
    "bot": money("Bot: za ile sprzedamy", "Cena z cennika bota (orientacyjnie)", dis=True),
    "link": st.column_config.LinkColumn("Link", display_text="↗", width=50),
    "notatka": st.column_config.TextColumn("Notatka", width="medium"),
}
st.caption("Kliknij komórkę, żeby zmienić · nowy wiersz: ➕ pod tabelą · usunięcie: zaznacz wiersz z lewej i 🗑️ · "
           "sortowanie: klik w nagłówek · szare kolumny liczą się same · zmiany zapisuje dopiero „💾 Zapisz”.")
edited = st.data_editor(sheet, column_config=cfg, hide_index=True, num_rows="dynamic" if LOCAL else "fixed",
                        disabled=not LOCAL, width="stretch", height=min(640, 38 + 35 * (len(sheet) + 2)),
                        key=KLUCZ_ARK)
es = st.session_state.get(KLUCZ_ARK) or {}
n_zm = len(es.get("edited_rows", {})) + len(es.get("added_rows", [])) + len(es.get("deleted_rows", []))

b = st.columns([1.2, 1, 1.4, 1.6, 2], vertical_alignment="center")
if b[0].button(f"💾 Zapisz ({n_zm})", type="primary", disabled=not (LOCAL and n_zm), width="stretch"):
    res = _zmiana(lambda conn: M.zapisz(conn, edited.drop(columns=["bot"], errors="ignore"),
                                        [int(i) for i in sheet.id.dropna()]),
                  f"Magazyn: zmiany w arkuszu ({(st.session_state.get('ja') or 'panel').strip() or 'panel'})")
    if res["bledy"]:
        st.error("Nic nie zapisano – popraw wiersze:\n" + "\n".join(f"- wiersz {i}: {', '.join(e)}"
                                                                     for i, e in res["bledy"].items()))
    else:
        st.session_state["fm_msg"] = ("ok", f"Zapisano: dodane {res['dodane']}, zmienione {res['zmienione']}, "
                                            f"usunięte {res['usuniete']}.")
        st.session_state["fm_ver"] = st.session_state.get("fm_ver", 0) + 1
        st.rerun()
if b[1].button("↩️ Cofnij", disabled=not n_zm, width="stretch", help="Odrzuć niezapisane zmiany"):
    st.session_state["fm_ver"] = st.session_state.get("fm_ver", 0) + 1
    st.rerun()
b[2].download_button("⬇️ Pobierz Excel", M.eksport_xlsx(d.drop(columns=["zysk", "marza_pct", "dni_w_magazynie",
                                                                       "rabat_pct", "zamrozone"]), kap),
                     file_name=f"magazyn_{date.today():%Y-%m-%d}.xlsx", width="stretch",
                     mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     help="Cały magazyn z formułami (zysk, marża, podsumowanie) – działa w Excelu bez makr")
if b[3].button("🤖 Wyceń towar wg bota", width="stretch",
               help="Dla niesprzedanych: za ile bot sprzedałby to dziś (cennik realnych cen sprzedaży)"):
    with st.spinner("Wyceniam…"):
        with C.connect() as conn:                                # cennik z bazy bota (tylko odczyt)
            st.session_state["fm_wycena"] = M.wycena_bota(conn, d)
    st.rerun()
b[4].caption(f"{len(v)} z {len(d)} pozycji" + (" · tylko do odczytu" if not LOCAL else ""))

# ---------------- import, kapitał, historia ----------------
with st.expander("⬆️ Wczytaj z Excela"):
    up = st.file_uploader("Plik .xlsx – nasz eksport albo stary Book.xlsx", type=["xlsx"], key="fm_up",
                          disabled=not LOCAL)
    if up is not None:
        try:
            nowe, kap_x, fmt = M.czytaj_xlsx(up.getvalue())
            st.markdown(f"Rozpoznano: **{fmt}**, {len(nowe)} pozycji" + (f", kapitał startowy {ZL(kap_x)}" if kap_x else ""))
            st.dataframe(nowe.head(30), hide_index=True, width="stretch")
            dup = set(nowe.nazwa) & set(d.nazwa)
            if dup:
                st.warning(f"{len(dup)} pozycji o tej samej nazwie już jest w magazynie – zostaną dodane drugi raz.")
            if st.button(f"Dopisz {len(nowe)} pozycji do magazynu", type="primary"):
                def _imp(conn):
                    r = M.importuj(conn, nowe)
                    if kap_x and not M.kapital(conn) and not r["bledy"]:
                        M.set_kapital(conn, kap_x)
                    return r
                res = _zmiana(_imp, f"Magazyn: import z pliku ({len(nowe)} pozycji)")
                if res["bledy"]:
                    st.error(f"Nic nie zapisano – błędy w wierszach: {res['bledy']}")
                else:
                    st.session_state["fm_msg"] = ("ok", f"Wczytano {res['dodane']} pozycji z pliku.")
                    st.session_state["fm_ver"] = st.session_state.get("fm_ver", 0) + 1
                    st.rerun()
        except Exception as e:      # noqa: BLE001 – zły plik
            st.error(str(e))

with st.expander(f"💵 Kapitał startowy: {ZL(kap)}"):
    nk = st.number_input("Ile pieniędzy firma miała na start [zł]", min_value=0.0, value=float(kap), step=100.0,
                         disabled=not LOCAL)
    if st.button("Zapisz kapitał", disabled=not LOCAL or nk == kap):
        _zmiana(lambda conn: M.set_kapital(conn, nk), f"Magazyn: kapitał startowy {nk:.0f} zł")
        st.rerun()

with st.expander("🕑 Historia zmian"):
    with _conn() as conn:
        h = M.historia(conn)
    if h.empty:
        st.caption("Brak zmian.")
    else:
        h["kiedy"] = pd.to_datetime(h.kiedy, utc=True).dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m %H:%M")
        st.dataframe(h, hide_index=True, width="stretch", height=C.table_height(len(h), 12),
                     column_config={"kiedy": "Kiedy", "pozycja": "ID", "nazwa": "Pozycja", "pole": "Co",
                                    "stara": "Było", "nowa": "Jest"})
