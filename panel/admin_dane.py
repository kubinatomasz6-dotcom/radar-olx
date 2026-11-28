"""⚙️ Administracja – zakładki 🧪 Jakość danych i 🧹 Klasyfikacja (obliczenia: src/admin.py).

Ręczne decyzje (to nie jest karta / podejrzana / w porządku) i „nie licz do ceny” zapisują się w bazie i wygrywają
z regułami przy każdym przeliczeniu. Działają tylko w panelu na komputerze z bazą (wersja www – tylko odczyt).
"""
import pandas as pd
import streamlit as st

from panel import common as C
from src import admin
from src import db as dbmod

LINK = st.column_config.LinkColumn("OLX", display_text="↗", width=40)
ZL = st.column_config.NumberColumn(format="%.0f zł")
RO_HELP = "Tylko w panelu na komputerze z bazą (ta wersja jest tylko do odczytu)."


def _flash(kind: str, text: str) -> None:
    st.session_state["adm_msg"] = (kind, text)


def _kiedy(s) -> str:
    d = admin.parse_ts(s)
    return pd.Timestamp(d).tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M") if d else "–"


def _write(fn, ok_text: str) -> None:
    """Zapis w bazie (osobne połączenie z zapisem) + odświeżenie danych panelu."""
    try:
        conn = dbmod.connect(C.DB)
        try:
            fn(conn)
        finally:
            conn.close()
    except Exception as e:      # noqa: BLE001 – baza zajęta / tylko do odczytu
        _flash("err", f"Nie zapisano ({e.__class__.__name__}: {e}).")
    else:
        _flash("ok", ok_text)
    _clear()
    C.invalidate()
    st.rerun()


@st.cache_data(ttl=60, max_entries=30, show_spinner=False)
def _q(name: str, *args):
    with C.connect() as c:
        return getattr(admin, name)(c, *args)


def _clear() -> None:
    _q.clear()


def _kto() -> str:
    return (st.session_state.get("ja") or "").strip()


# ============================== 🧪 Jakość danych ==============================
def render_jakosc(local: bool) -> None:
    jq = _q("jakosc")
    st.dataframe(pd.DataFrame([{
        "Dział": r["dzial"], "Aktywne": r["aktywne"],
        "Bez wyceny": f"{r['bez_wyceny']} ({100 * r['bez_wyceny'] / max(1, r['aktywne']):.0f}%)",
        "Podejrzanie tanie": r["podejrzane"],
        "Sprzedane": r["sprzedane"],
        "Liczone do ceny": f"{r['do_ceny']} ({100 * r['do_ceny'] / max(1, r['sprzedane']):.0f}%)",
        "Wygasłe": r["wygasle"],
        "Sprzedane : wygasłe": f"{r['sprzedane'] / r['wygasle']:.1f} : 1".replace(".", ",") if r["wygasle"] else "–",
    } for r in jq]), hide_index=True, width="stretch")
    st.caption(f"Bez wyceny: dyski bez pojemności/typu, komputery bez rozpoznanego procesora, reszta bez modelu w cenniku. "
               f"Podejrzanie tanie: ponad {-admin.PODEJRZANIE_TANIO}% poniżej wartości – agent je pomija; przejrzyj je "
               "w 🧹 Klasyfikacja. Sprzedaże niewliczone do ceny: uszkodzone, kilka sztuk, nierozpoznane itp.")
    rc = st.columns([3, 1], vertical_alignment="center")
    rc[0].caption("Poprawki (wykluczenia, decyzje ręczne) wchodzą do wyceny przy następnej aktualizacji. Żeby od razu – "
                  "przelicz wycenę (ok. 10 s).")
    if rc[1].button("🔄 Przelicz wycenę teraz", width="stretch", disabled=not local, help=None if local else RO_HELP):
        with st.spinner("Przeliczam wycenę, rejestr sprzedaży i cennik…"):
            _write(admin.przelicz_wycene, "Wycena przeliczona.")

    st.markdown("##### Odstające sprzedaże")
    prof = st.segmented_control("Dział (sprzedaże)", ["wszystkie", *admin.ORDER], default="wszystkie", key="adm_odst_p",
                                format_func=lambda p: "Wszystkie" if p == "wszystkie" else C.dzial(p),
                                label_visibility="collapsed") or "wszystkie"
    odst = _q("sprzedaze_odstajace", None if prof == "wszystkie" else prof)
    if not odst:
        st.caption("Brak – każda sprzedaż z ostatnich 90 dni mieści się w ×2 od mediany swojej pozycji.")
    else:
        view = pd.DataFrame([{"Pozycja": r["pozycja"], "Tytuł": r["tytul"], "Cena": r["cena"], "Mediana": r["mediana"],
                              "Odchylenie": (f"×{r['x']:.1f}" if r["x"] >= 1 else f"÷{1 / r['x']:.1f}").replace(".", ","),
                              "Sprzedaży": r["n"], "Kiedy": _kiedy(r["kiedy"]), "OLX": r["url"]} for r in odst])
        ev = st.dataframe(view, hide_index=True, width="stretch", height=C.table_height(len(view), 10),
                          on_select="rerun", selection_mode="multi-row", key="adm_odst",
                          column_config={"Cena": ZL, "Mediana": ZL, "OLX": LINK,
                                         "Tytuł": st.column_config.TextColumn(width="large")})
        sel = [odst[i] for i in ev.selection.rows]
        st.caption(f"{len(odst)} sprzedaży co najmniej 2× tańszych albo droższych od mediany pozycji (ostatnie 90 dni). "
                   "Zwykle to coś innego (zestaw, zła pozycja, literówka w cenie) – zaznacz i wyklucz z ceny.")
        if st.button(f"🚫 Nie licz do ceny ({len(sel)})", disabled=not (local and sel), help=None if local else RO_HELP):
            _write(lambda c: [admin.wyklucz(c, r["id"], _kto(), f"odstająca sprzedaż ({r['pozycja']})") for r in sel],
                   f"Wykluczono z ceny: {len(sel)}. Wycena zmieni się po przeliczeniu (przycisk wyżej) albo aktualizacji.")

    wyk = _q("wykluczone")
    if wyk:
        with st.expander(f"🚫 Wykluczone z ceny ręcznie ({len(wyk)})"):
            v = pd.DataFrame([{"Tytuł": r["tytul"], "Cena": r["cena"], "Dlaczego": r["powod"], "Kto": r["kto"] or "–",
                               "Kiedy": _kiedy(r["kiedy"]), "OLX": r["url"]} for r in wyk])
            ev = st.dataframe(v, hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
                              key="adm_wyk", column_config={"Cena": ZL, "OLX": LINK})
            sel = [wyk[i] for i in ev.selection.rows]
            if st.button(f"↩️ Przywróć do ceny ({len(sel)})", disabled=not (local and sel)):
                _write(lambda c: [admin.przywroc(c, r["id"]) for r in sel], f"Przywrócono: {len(sel)}.")

    st.markdown("##### Oferty bez wyceny")
    p = st.segmented_control("Dział (bez wyceny)", admin.ORDER, default="karty_graficzne", key="adm_bw_p",
                             format_func=lambda x: f"{C.dzial(x)} "
                             f"({next((r['bez_wyceny'] for r in jq if r['profile'] == x), 0)})",
                             label_visibility="collapsed") or "karty_graficzne"
    bw = _q("bez_wyceny", p)
    if bw:
        st.dataframe(pd.DataFrame([{"Tytuł": r["tytul"], "Cena": r["cena"], "Dlaczego": r["powod"],
                                    "Rozpoznany model": r["model"] or "–", "OLX": r["url"]} for r in bw]),
                     hide_index=True, width="stretch", height=C.table_height(len(bw), 12),
                     column_config={"Cena": ZL, "OLX": LINK, "Tytuł": st.column_config.TextColumn(width="large")})
        st.caption("Od najdroższych. Powtarzające się nierozpoznane modele to kandydaci do katalogu – wypisz kilka "
                   "przykładów i zgłoś do poprawy reguł. Sprawdzisz tytuł w 🧹 Klasyfikacja → 🧪 Piaskownica.")
    else:
        st.caption("Wszystkie oferty tego działu mają wycenę.")

    hc = _q("historia_cen")
    st.markdown("##### Ręczne ceny w cenniku")
    if not hc:
        st.caption("Nikt jeszcze nie ustalał ceny ręcznie (💰 Cennik → pozycja → „Ustal cenę”).")
    else:
        st.dataframe(pd.DataFrame([{"Pozycja": r["nazwa"], "Cena": r["cena"], "Kto": r["kto"] or "–",
                                    "Notatka": r["notatka"] or "", "Kiedy": _kiedy(r["kiedy"])} for r in hc]),
                     hide_index=True, width="stretch", column_config={"Cena": ZL})


# ============================== 🧹 Klasyfikacja ==============================
def _rejected(prof):
    with C.connect() as c:
        q = """SELECT o.id, o.profile, o.title, o.url, o.price, c.kind, c.reason FROM offers o
               JOIN classification c ON c.offer_id = o.id WHERE c.is_target = 0 AND o.active = 1"""
        return pd.read_sql(q + (" AND o.profile = ?" if prof else ""), c, params=(prof,) if prof else None)


def render_klasyfikacja(local: bool) -> None:
    kolejka = _q("do_sprawdzenia", None, 500)
    dec = _q("decyzje")
    widoki = {"spr": f"⚠️ Do sprawdzenia ({len(kolejka)})", "odrz": "🚫 Odrzucone",
              "dec": f"✍️ Ręczne decyzje ({len(dec)})", "pias": "🧪 Piaskownica"}
    w = st.segmented_control("Widok", list(widoki), default="spr", format_func=widoki.get, key="adm_kl_w",
                             label_visibility="collapsed") or "spr"

    if w == "spr":
        cnt = {p: sum(r["profile"] == p for r in kolejka) for p in admin.ORDER}
        p = st.segmented_control("Dział (kolejka)", ["wszystkie", *admin.ORDER], default="wszystkie", key="adm_kl_p",
                                 format_func=lambda x: f"Wszystkie {len(kolejka)}" if x == "wszystkie"
                                 else f"{C.dzial(x)} {cnt[x]}", label_visibility="collapsed") or "wszystkie"
        rows = [r for r in kolejka if p == "wszystkie" or r["profile"] == p]
        st.caption("Właściwe oferty, które mogą nie być tym, za co bot je bierze: podejrzanie tanie albo ze słowem typu "
                   "„tylko chłodzenie”, „pudełko po”. Zaznacz i zdecyduj – decyzja zostaje na stałe i wygrywa z regułami.")
        if not rows:
            st.success("Kolejka pusta.", icon="✅")
            return
        view = pd.DataFrame([{"Dział": C.dzial(r["profile"]), "Tytuł": r["tytul"], "Cena": r["cena"],
                              "Wartość": r["wartosc"], "Dlaczego tutaj": r["dlaczego"], "OLX": r["url"]} for r in rows])
        ev = st.dataframe(view, hide_index=True, width="stretch", height=C.table_height(len(view), 14),
                          on_select="rerun", selection_mode="multi-row", key=f"adm_kl_tab_{p}",
                          column_config={"Cena": ZL, "Wartość": ZL, "OLX": LINK,
                                         "Tytuł": st.column_config.TextColumn(width="large")})
        sel = [rows[i] for i in ev.selection.rows]
        pc = any(r["profile"] == "komputery" for r in sel)
        kinds = {**admin.NIE_CEL, **(admin.NIE_CEL_PC if pc else {})}
        a = st.columns([2, 2, 2, 2], vertical_alignment="bottom")
        kind = a[0].selectbox("Czym to jest?", list(kinds), format_func=kinds.get, key="adm_kl_kind",
                              disabled=not sel)
        names = sorted({admin.TARGET_NAME.get(r["profile"], "oferta działu") for r in sel}) or ["oferta działu"]
        dis = not (local and sel)
        hlp = None if local else RO_HELP
        if a[1].button(f"🚫 To nie jest {'/'.join(names)} ({len(sel)})", disabled=dis, width="stretch", help=hlp):
            _write(lambda c: [admin.decide(c, r["id"], "nie_cel", kind, _kto()) for r in sel],
                   f"Oznaczono {len(sel)} jako „{kinds[kind]}” – zniknęły z ofert, wyceny i odpowiedzi agenta.")
        if a[2].button(f"⚠️ Podejrzana ({len(sel)})", disabled=dis, width="stretch",
                       help=hlp or "Zostaje w ofertach, ale z flagą „podejrzanie tanio”: poza ceną i poza poleceniami "
                                   "agenta (np. oszustwo, za dobra cena)."):
            _write(lambda c: [admin.decide(c, r["id"], "podejrzana", None, _kto()) for r in sel],
                   f"Oznaczono jako podejrzane: {len(sel)}.")
        if a[3].button(f"✅ W porządku ({len(sel)})", disabled=dis, width="stretch",
                       help=hlp or "To naprawdę właściwa oferta – zniknie z kolejki i zostanie jak jest."):
            _write(lambda c: [admin.decide(c, r["id"], "cel", None, _kto()) for r in sel],
                   f"Potwierdzono: {len(sel)} – zniknęły z kolejki.")

    elif w == "odrz":
        prof = C.pick_profile(allow_all=True, where=st)
        o = _rejected(prof)
        rodzaje = [k for k in admin.KIND_LABELS if k in set(o.kind)]
        if not rodzaje:
            st.info("Brak odrzuconych ogłoszeń.")
            return
        rodz = st.segmented_control("Rodzaj", rodzaje, default=rodzaje[0], key="adm_odrz_k",
                                    format_func=lambda k: f"{admin.KIND_LABELS[k]} ({int((o.kind == k).sum())})") \
            or rodzaje[0]
        oo = o[o.kind == rodz].reset_index(drop=True)
        st.caption("Ogłoszenia, które klasyfikacja uznała za niewłaściwe (nie wchodzą do wyceny ani do odpowiedzi agenta). "
                   "Jeśli to jednak właściwa oferta – zaznacz i przywróć.")
        ev = st.dataframe(oo[["title", "url", "price", "reason"]], hide_index=True, width="stretch", height=520,
                          on_select="rerun", selection_mode="multi-row", key=f"adm_odrz_{prof}_{rodz}",
                          column_config={**C.COLS, "reason": "Dlaczego odrzucone"})
        sel = oo.iloc[ev.selection.rows]
        names = sorted({admin.TARGET_NAME.get(p, "oferta działu") for p in sel.profile}) or ["oferta działu"]
        if st.button(f"✅ To jest {'/'.join(names)} – przywróć ({len(sel)})", disabled=not (local and len(sel)),
                     help=None if local else RO_HELP):
            ids = [int(i) for i in sel.id]
            _write(lambda c: [admin.decide(c, i, "cel", None, _kto()) for i in ids],
                   f"Przywrócono {len(ids)} – cechy od razu, wycena przy następnej aktualizacji (albo „Przelicz wycenę”).")

    elif w == "dec":
        if not dec:
            st.caption("Brak ręcznych decyzji.")
            return
        lab = {"cel": "✅ właściwa oferta", "podejrzana": "⚠️ podejrzana"}
        v = pd.DataFrame([{"Dział": C.dzial(r["profile"]) if r["profile"] else "–", "Tytuł": r["tytul"],
                           "Cena": r["cena"], "Decyzja": lab.get(r["decyzja"]) or
                           f"🚫 {admin.KIND_LABELS.get(r['kind'], r['kind'])}", "Kto": r["kto"] or "–",
                           "Kiedy": _kiedy(r["kiedy"]), "OLX": r["url"]} for r in dec])
        ev = st.dataframe(v, hide_index=True, width="stretch", height=C.table_height(len(v), 14), on_select="rerun",
                          selection_mode="multi-row", key="adm_dec", column_config={"Cena": ZL, "OLX": LINK})
        sel = [dec[i] for i in ev.selection.rows]
        if st.button(f"↩️ Cofnij decyzję ({len(sel)})", disabled=not (local and sel), help=None if local else RO_HELP):
            _write(lambda c: [admin.undo_decision(c, r["id"]) for r in sel],
                   f"Cofnięto {len(sel)} – oferty wracają do zwykłych reguł.")

    else:
        _piaskownica()


def _piaskownica() -> None:
    st.caption("Wklej tytuł (i ewentualnie opis) – zobaczysz, co bot z nim zrobi: czy to właściwa oferta, jaki model "
               "rozpozna i po ile ta pozycja sprzedaje się w cenniku. Nic się nie zapisuje.")
    a = st.columns([1, 3, 1], vertical_alignment="bottom")
    prof = a[0].selectbox("Dział", admin.ORDER, format_func=C.dzial, key="adm_pias_p")
    title = a[1].text_input("Tytuł ogłoszenia", key="adm_pias_t", placeholder="np. MSI GeForce RTX 3060 Ti Gaming X 8GB")
    price = a[2].number_input("Cena [zł]", min_value=0, value=None, step=10, key="adm_pias_c")
    desc = st.text_area("Opis (opcjonalnie)", key="adm_pias_d", height=80)
    if not title.strip():
        return
    with C.connect() as c:
        r = admin.piaskownica(c, title.strip(), prof, desc or "", float(price) if price else None)
    if r["is_target"]:
        st.success(f"**{admin.TARGET_NAME.get(prof, 'właściwa oferta').capitalize()}** ({r['kind']}) · {r['reason']}",
                   icon="✅")
    else:
        st.warning(f"**Nie wejdzie do działu** – rodzaj „{admin.KIND_LABELS.get(r['kind'], r['kind'])}” · {r['reason']}",
                   icon="🚫")
    if r["cechy"]:
        st.markdown("**Rozpoznane:** " + " · ".join(f"{k}: `{v}`" for k, v in r["cechy"].items()))
    if r["flags"]:
        st.markdown("**Flagi:** " + ", ".join(C.FLAG_LABELS.get(f, f) for f in r["flags"]))
    if r["is_target"]:
        if not r["pozycje"]:
            st.info("Brak pozycji w cenniku – bot nie wyceni tej oferty (nierozpoznany model / brak pojemności).")
        else:
            st.dataframe(pd.DataFrame([{"Poziom": x["poziom"], "Pozycja": x["nazwa"], "Cena pozycji": x["cena"],
                                        "Skąd cena": {"sprzedaz": "sprzedaże", "oferty": "oferty (mało sprzedaży)",
                                                      "reczna": "ustalona ręcznie"}.get(x["zrodlo"], "–"),
                                        "Sprzedaży": x["n_sprzedazy"], "Ofert": x["n_ofert"]} for x in r["pozycje"]]),
                         hide_index=True, width="stretch", column_config={"Cena pozycji": ZL})
            best = next((x for x in reversed(r["pozycje"]) if x["cena"]), None)
            if best and price:
                d = (price / best["cena"] - 1) * 100
                st.markdown(f"Cena **{C.zl(price)}** to **{C.pct(d)}** względem pozycji „{best['nazwa']}” "
                            f"({C.zl(best['cena'])}) – orientacyjnie; pełna wycena liczy jeszcze stan, dostawę i "
                            "porównania.")
