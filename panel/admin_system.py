"""⚙️ Administracja – zakładki 📜 Dziennik, 🔧 Ustawienia, 🗄️ Baza i kopie (obliczenia: src/admin.py, src/ustawienia.py)."""
import pandas as pd
import streamlit as st

from panel import common as C
from src import admin, ustawienia
from src import db as dbmod

RO_HELP = "Tylko w panelu na komputerze z bazą (ta wersja jest tylko do odczytu)."


def _flash(kind: str, text: str) -> None:
    st.session_state["adm_msg"] = (kind, text)


def _kiedy(s) -> str:
    d = admin.parse_ts(s) if isinstance(s, str) else s
    if d is None:
        return "–"
    ts = pd.Timestamp(d)
    return (ts.tz_convert("Europe/Warsaw") if ts.tzinfo else ts).strftime("%d.%m %H:%M")


def _kto() -> str:
    return (st.session_state.get("ja") or "").strip()


# ============================== 📜 Dziennik ==============================
@st.cache_data(ttl=30, show_spinner=False)
def _dziennik(dni: float) -> list[dict]:
    with C.connect() as c:
        return admin.dziennik(c, dni)


def render_dziennik() -> None:
    zakresy = {1: "24 h", 7: "7 dni", 30: "30 dni"}
    a = st.columns([1, 3], vertical_alignment="bottom")
    dni = a[0].segmented_control("Zakres", list(zakresy), default=1, format_func=zakresy.get, key="adm_dz_z") or 1
    szukaj = a[1].text_input("Szukaj", key="adm_dz_q", placeholder="np. karty, czat, błąd, Ola…")
    ev = _dziennik(dni)
    cnt = {k: sum(r["rodzaj"] == k for r in ev) for k in admin.DZIENNIK_RODZAJE}
    rodz = st.pills("Rodzaj", list(admin.DZIENNIK_RODZAJE), selection_mode="multi", key="adm_dz_r",
                    format_func=lambda k: f"{admin.DZIENNIK_RODZAJE[k]} {cnt[k]}", label_visibility="collapsed")
    rows = [r for r in ev if (not rodz or r["rodzaj"] in rodz)]
    if szukaj.strip():
        s = szukaj.strip().lower()
        rows = [r for r in rows if s in " ".join(str(r.get(k) or "") for k in ("co", "kto", "dzial_nazwa")).lower()
                or s in admin.DZIENNIK_RODZAJE[r["rodzaj"]].lower()]
    if cnt["bledy"]:
        st.warning(f"Błędy w tym okresie: {cnt['bledy']} – kliknij „⚠️ Błędy”, żeby zobaczyć tylko je.", icon="⚠️")
    if not rows:
        st.caption("Nic w tym okresie.")
        return
    z_kto = any(r.get("kto") for r in rows)              # pole imienia usunięte 16.11 – pustej kolumny nie pokazujemy
    st.dataframe(pd.DataFrame([{"Kiedy": _kiedy(r["kiedy"]), "Rodzaj": admin.DZIENNIK_RODZAJE[r["rodzaj"]],
                                "Dział": r["dzial_nazwa"] or "", "Co": r["co"],
                                **({"Kto": r["kto"] or ""} if z_kto else {})} for r in rows]),
                 hide_index=True, width="stretch", height=C.table_height(len(rows), 22),
                 column_config={"Co": st.column_config.TextColumn(width="large"),
                                "Rodzaj": st.column_config.TextColumn(width="small")})
    st.caption(f"{len(rows)} zdarzeń. Źródła: aktualizacje działów, sprawdzanie aktualności, analizy i czat AI, wysyłki "
               "na Discord, ręczne poprawki (klasyfikacja, „nie licz do ceny”, ceny w cenniku), zmiany ustawień i błędy "
               "odbiornika / wątków w tle (zapisywane od 07.11).")


# ============================== 🔧 Ustawienia ==============================
def _widget(where, p: dict, cur):
    key, lab, hlp = f"ust_{p['klucz']}", p["etykieta"], p["pomoc"] or None
    if p["typ"] == "bool":
        return where.toggle(lab, value=bool(cur), key=key, help=hlp)
    if p["typ"] == "wybor":
        return where.selectbox(lab, p["opcje"], index=p["opcje"].index(cur) if cur in p["opcje"] else 0, key=key,
                               help=hlp)
    if p["typ"] == "str":
        return where.text_input(lab, value=cur or "", key=key, help=hlp).strip()
    if p["typ"] == "float":
        return where.number_input(lab, min_value=float(p["min"]), max_value=float(p["max"]),
                                  value=min(max(float(cur or 0), float(p["min"])), float(p["max"])),
                                  step=float(p["krok"] or 0.1), format="%.2f", key=key, help=hlp)
    return where.number_input(lab, min_value=int(p["min"]), max_value=int(p["max"]),
                              value=min(max(int(cur or 0), int(p["min"])), int(p["max"])), step=1, key=key, help=hlp)


def _reset_widgets() -> None:
    for k in [k for k in st.session_state if str(k).startswith("ust_")]:
        del st.session_state[k]
    st.session_state.pop("adm_ust_plan", None)


def render_ustawienia(local: bool) -> None:
    import yaml
    try:
        cfg = yaml.safe_load(ustawienia.CONFIG.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        st.error(f"Nie da się wczytać config.yaml: {e}")
        return
    st.caption("Najważniejsze ustawienia bota z config.yaml. Zmieniasz, klikasz „Pokaż zmiany”, sprawdzasz różnice "
               "i zapisujesz – działa od razu (bez restartu). Przed zapisem robi się kopia pliku, a zmiana trafia do "
               "historii. Częstotliwości pobierania ustawiasz w menu skryptu Tampermonkey (panel przy lewej krawędzi strony OLX → Ustaw.).")
    sekcje: dict[str, list] = {}
    for p in ustawienia.POLA:
        sekcje.setdefault(p["sekcja"], []).append(p)
    vals = {}
    with st.form("adm_ust_form", border=False):
        for name, pola in sekcje.items():
            with st.expander(name, expanded=False):
                cols = st.columns(2)
                for i, p in enumerate(pola):
                    vals[p["klucz"]] = _widget(cols[i % 2], p, ustawienia.wartosc(cfg, p["klucz"]))
        show = st.form_submit_button("🔍 Pokaż zmiany", disabled=not local, help=None if local else RO_HELP)
    if show:
        st.session_state["adm_ust_plan"] = {k: v for k, v in vals.items() if v != ustawienia.wartosc(cfg, k)}
    changes = st.session_state.get("adm_ust_plan")
    if changes is not None:
        try:
            pl = ustawienia.plan(changes)
        except ValueError as e:
            st.error(str(e))
            return
        if not pl["zmiany"]:
            st.info("Nic się nie zmieniło.")
        else:
            with st.container(border=True):
                st.markdown(f"**Do zapisania: {len(pl['zmiany'])} {'zmiana' if len(pl['zmiany']) == 1 else 'zmiany'}**")
                st.dataframe(pd.DataFrame([{"Ustawienie": ustawienia.POLE[k]["etykieta"], "Klucz": k,
                                            "Teraz": str(o), "Po zapisie": str(v)} for k, o, v in pl["zmiany"]]),
                             hide_index=True, width="stretch")
                with st.expander("Różnice w pliku config.yaml"):
                    st.code(pl["diff"], language="diff")
                for e in pl["bledy"]:
                    st.error(e, icon="⚠️")
                b = st.columns([1, 1, 3])
                if b[0].button("💾 Zapisz", type="primary", disabled=bool(pl["bledy"]) or not local, width="stretch"):
                    try:
                        conn = dbmod.connect(C.DB)
                        try:
                            done = ustawienia.zapisz(changes, _kto(), conn)
                        finally:
                            conn.close()
                        _flash("ok", f"Zapisano {len(done)} zmian w config.yaml (kopia w backup/config/). Wycena "
                                     "uwzględni je przy następnej aktualizacji – albo 🧪 Jakość danych → Przelicz wycenę.")
                    except (ValueError, OSError) as e:
                        _flash("err", f"Nie zapisano: {e}")
                    _reset_widgets()
                    C.ai_spent_today.clear()
                    st.rerun()
                if b[1].button("Anuluj", width="stretch"):
                    _reset_widgets()
                    st.rerun()

    st.markdown("##### Historia zmian")
    with C.connect() as c:
        hist = ustawienia.historia(c, 100)
    if not hist:
        st.caption("Brak zmian zapisanych z panelu.")
    else:
        st.dataframe(pd.DataFrame([{"Kiedy": _kiedy(h["kiedy"]), "Kto": h["kto"] or "–", "Ustawienie": h["etykieta"],
                                    "Było": h["stara"] or "–", "Jest": h["nowa"] or "–", "Kopia sprzed zmiany": h["kopia"]}
                                   for h in hist]), hide_index=True, width="stretch",
                     height=C.table_height(len(hist), 10))
    kop = ustawienia.kopie()
    if kop:
        with st.expander(f"Kopie config.yaml ({len(kop)}) – przywróć wcześniejszą wersję"):
            a = st.columns([3, 1], vertical_alignment="bottom")
            pick = a[0].selectbox("Kopia", [k["plik"] for k in kop], key="adm_ust_kopia",
                                  format_func=lambda f: f"{f} ({next(k['kiedy'] for k in kop if k['plik'] == f):%d.%m %H:%M})")
            if a[1].button("↩️ Przywróć", width="stretch", disabled=not local, help=None if local else RO_HELP):
                try:
                    conn = dbmod.connect(C.DB)
                    try:
                        rows = ustawienia.przywroc(pick, _kto(), conn)
                    finally:
                        conn.close()
                    _flash("ok", f"Przywrócono {pick} ({len(rows)} zmienionych ustawień; obecny plik też ma kopię).")
                except (ValueError, OSError) as e:
                    _flash("err", f"Nie przywrócono: {e}")
                _reset_widgets()
                st.rerun()
            st.caption(f"Zostaje {ustawienia.KOPIE_MAX} ostatnich kopii. Przywrócenie też robi kopię obecnego pliku.")


# ============================== 🗄️ Baza i kopie ==============================
def render_baza(local: bool) -> None:
    m = admin.magazyn(C.DB)
    k = st.columns(4)
    k[0].metric("Baza", f"{m['baza_mb']:,.0f} MB".replace(",", " "))
    k[1].metric("Surowe pobrania", f"{m['raw_mb']:,.0f} MB".replace(",", " "),
                help=f"data/raw: {m['raw_plikow']} plików – odbiornik sam zostawia {C.cfg().get('receiver', {}).get('raw_keep', 12)} "
                     "ostatnich na dział (config: receiver.raw_keep)")
    k[2].metric("Kopie bazy", f"{m['kopie_mb']:,.0f} MB".replace(",", " "), help="backup/baza")
    k[3].metric("Wolne miejsce", "–" if m["wolne_gb"] is None else f"{m['wolne_gb']:.1f} GB".replace(".", ","))

    st.markdown("##### Kopia bazy")
    kop = admin.kopie_bazy()
    a = st.columns([3, 1], vertical_alignment="center")
    a[0].caption(f"Spójna kopia całej bazy (oferty, historia, sprzedaże, decyzje, czat) do backup/baza/ – bezpieczna, "
                 f"nawet gdy odbiornik akurat zapisuje. Trwa kilkanaście sekund i zajmuje ~{m['baza_mb']:,.0f} MB; "
                 f"zostaje {admin.KOPIE_BAZY_MAX} ostatnich kopii.".replace(",", " "))
    need = m["baza_mb"] / 1000 * 1.2
    low = m["wolne_gb"] is not None and m["wolne_gb"] < need + admin.DYSK_MIN_GB
    if a[1].button("💾 Zrób kopię teraz", width="stretch", disabled=not local or low,
                   help=RO_HELP if not local else ("Za mało miejsca na dysku." if low else None)):
        with st.spinner("Kopiuję bazę…"):
            try:
                p = admin.kopia_bazy(C.DB)
                _flash("ok", f"Kopia gotowa: backup/baza/{p.name} ({p.stat().st_size / 1e6:,.0f} MB).".replace(",", " "))
            except Exception as e:      # noqa: BLE001
                _flash("err", f"Kopia się nie udała: {e}")
        st.rerun()
    if kop:
        st.dataframe(pd.DataFrame([{"Plik": x["plik"], "Kiedy": x["kiedy"].strftime("%d.%m.%Y %H:%M"),
                                    "MB": round(x["mb"])} for x in kop]), hide_index=True, width="stretch")
        st.caption("Przywrócenie: zamknij odbiornik i panel, podmień data/olx.db na wybraną kopię (zmień jej nazwę na "
                   "olx.db), uruchom z powrotem. Kopie zawierają dane z ogłoszeń – nie wysyłaj ich nikomu.")
    else:
        st.caption("Nie ma jeszcze żadnej kopii.")

    st.markdown("##### Tabele")
    with C.connect() as c:
        t = admin.tabele(c)
    st.dataframe(pd.DataFrame([{"Tabela": r["tabela"], "Wierszy": r["wierszy"]} for r in t]), hide_index=True,
                 width="stretch", height=C.table_height(len(t), 12))
