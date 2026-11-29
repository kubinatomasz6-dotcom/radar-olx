"""Zakładka 🧑‍💻 Dev w panelu: sieć/model "do serwisu?", etykiety, baza, bot, testy.

Wydzielona z app.py, żeby nie mieszać narzędzi deweloperskich z widokami ofert.
render(DB, connect, clear_cache) – wywoływane z app.py wewnątrz zakładki.
"""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import pandas as pd
import streamlit as st

from . import aktualnosc, ml
from . import db as dbmod

ROOT = Path(__file__).resolve().parent.parent
LEKCJA = Path(r"H:\fold\03_siec_uszkodzenia")


def _pct(x) -> str:
    return f"{x * 100:.1f}%".replace(".", ",") if x is not None else "–"


def _pp(x: float) -> str:
    """Różnica w punktach procentowych po polsku: „+1,2 pp”."""
    return f"{x * 100:+.1f} pp".replace(".", ",").replace("-", "−")


def _liczba(n) -> str:
    """43908 -> „43 908” (spacja niełamiąca)."""
    return f"{int(n):,}".replace(",", " ")


def _dzien(wersja: str) -> str:
    """Wersja modelu „2026-11-28 12:00” -> „28.11 12:00” (oś historii po polsku)."""
    t = pd.to_datetime(wersja, errors="coerce")
    return str(wersja) if pd.isna(t) else f"{t:%d.%m %H:%M}"


def _wykres_linii(df: pd.DataFrame, x: str, x_title: str | None = None) -> None:
    """Wykres liniowy z polskimi liczbami (SD-02): przecinek dziesiętny, ogonki w legendzie."""
    import altair as alt
    long = df.reset_index().melt(id_vars=x, var_name="co", value_name="v")
    st.altair_chart(alt.Chart(long).mark_line(point=True).encode(
        x=alt.X(f"{x}:Q" if pd.api.types.is_numeric_dtype(long[x]) else f"{x}:O", title=x_title,
                sort=None if pd.api.types.is_numeric_dtype(long[x]) else list(dict.fromkeys(long[x])),
                axis=alt.Axis(labelExpr="replace(datum.label, '.', ',')")),
        y=alt.Y("v:Q", title=None, axis=alt.Axis(labelExpr="replace(format(datum.value, '.0%'), '.', ',')")),
        color=alt.Color("co:N", title=None, legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip(f"{x}", title=x_title or x), alt.Tooltip("co:N", title=""),
                 alt.Tooltip("v:Q", title="", format=".1%")]).properties(height=220), width="stretch")


def render(DB: Path, connect, clear_cache) -> None:
    t_net, t_lab, t_db, t_bot, t_test = st.tabs(["🧠 Sieć / model", "🏷️ Etykiety", "🗄️ Baza", "🤖 Bot", "✅ Testy"])
    with t_net:
        _model_tab(DB, connect, clear_cache)
    with t_lab:
        _labels_tab(DB, connect, clear_cache)
    with t_db:
        _db_tab(DB, connect, clear_cache)
    with t_bot:
        _bot_tab(DB, connect)
    with t_test:
        _tests_tab()


# ------------------------------------------------------------------ model
def _metric_row(rep: dict) -> None:
    m, r = rep["test_model"], rep["test_reguly"]
    c = st.columns(4)
    c[0].metric("Precyzja (model)", _pct(m["precyzja"]), delta=f"{_pp(m['precyzja'] - r['precyzja'])} vs reguły",
                help="Ile z oznaczonych jako 'do serwisu' naprawdę jest do serwisu")
    c[1].metric("Czułość (model)", _pct(m["czulosc"]), delta=f"{_pp(m['czulosc'] - r['czulosc'])} vs reguły",
                help="Ile prawdziwie uszkodzonych model złapał")
    c[2].metric("F1 (model)", _pct(m["f1"]), delta=f"{_pp(m['f1'] - r['f1'])} vs reguły")
    c[3].metric("Próg / waga reguły", f"{rep['prog']:.2f} / {rep['waga_reguly']:+.1f}".replace(".", ","),
                help="Próg z walidacji krzyżowej; waga = ile model ufa regułom")


def _model_tab(DB, connect, clear_cache) -> None:
    hist = ml.history()
    bundle = ml.load_model()
    if not hist or bundle is None:
        st.warning("Brak wytrenowanego modelu. Kliknij „Przeucz model”.")
    else:
        rep = hist[-1]
        st.markdown(f"**Model w użyciu:** hybryda (reguły + tekst TF-IDF → regresja logistyczna) · wersja **{rep['wersja']}** · "
                    f"nauka {rep['n_nauka']} etykiet ({rep['uszkodzonych_nauka']} do serwisu) · test {rep['n_test']} etykiet")
        _metric_row(rep)
        a, b = st.columns(2)
        with a:
            st.markdown("**Macierz pomyłek na teście**")
            m, r = rep["test_model"], rep["test_reguly"]
            st.dataframe(pd.DataFrame({"model": [m["tp"], m["fp"], m["fn"], m["tn"]], "reguły": [r["tp"], r["fp"], r["fn"], r["tn"]]},
                                      index=["✅ trafione uszkodzone", "❌ fałszywe alarmy", "❌ przeoczone", "✅ trafione sprawne"]),
                         width="stretch")
            st.markdown("**Precyzja / czułość / F1 przy różnych progach** (test)")
            if rep.get("progi"):
                pr = (pd.DataFrame(rep["progi"]).set_index("prog")[["precyzja", "czulosc", "f1"]]
                      .rename(columns={"czulosc": "czułość", "f1": "F1"}))
                _wykres_linii(pr, "prog", "próg")
        with b:
            st.markdown("**Historia treningów (F1 na teście)**")
            if len(hist) > 1:
                _wykres_linii(pd.DataFrame([{"wersja": _dzien(h["wersja"]), "model": h["test_model"]["f1"],
                                             "reguły": h["test_reguly"]["f1"]} for h in hist]).set_index("wersja"),
                              "wersja", "wersja")
            else:
                st.caption("Jeden trening – wykres pojawi się po kolejnym.")
            st.markdown("**Rozkład ocen w bazie** (p = szansa „do serwisu”)")
            try:
                with connect() as c:
                    p = pd.read_sql("SELECT p_serwis FROM ml_scores", c).p_serwis
                bins = pd.cut(p, [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0], include_lowest=True).value_counts().sort_index()
                import altair as alt
                bd = pd.DataFrame({"p": [f"{i.left:.1f}–{i.right:.1f}".replace(".", ",").replace("-0,0", "0,0")
                                         for i in bins.index], "ofert": bins.values})
                st.altair_chart(alt.Chart(bd).mark_bar().encode(
                    x=alt.X("p:N", sort=list(bd.p), title=None, axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("ofert:Q", title=None, axis=alt.Axis(
                        tickCount=4, labelExpr="replace(format(datum.value, ',.0f'), ',', ' ')")),
                    tooltip=[alt.Tooltip("p:N", title="p"), alt.Tooltip("ofert:Q", title="Ofert", format=",.0f")])
                    .properties(height=200), width="stretch")
                st.caption(f"Ocenionych: {_liczba(len(p))} · do serwisu (p ≥ {rep['prog']:.2f}".replace(".", ",")
                           + f"): {_liczba((p >= rep['prog']).sum())}")
            except Exception:          # noqa: BLE001
                st.caption("Brak ocen w bazie.")
        c1, c2 = st.columns(2)
        c1.markdown("**Słowa najmocniej za „do serwisu”**  \n" + ", ".join(rep["slowa_serwis"]))
        c2.markdown("**Słowa najmocniej za „sprawny”**  \n" + ", ".join(rep["slowa_sprawny"]))
        with st.expander(f"Pomyłki modelu na teście ({len(rep['bledy'])})"):
            st.dataframe(pd.DataFrame(rep["bledy"]).assign(
                rodzaj=lambda x: x.prawda.map({1: "przeoczony", 0: "fałszywy alarm"})) if rep["bledy"] else pd.DataFrame(),
                hide_index=True, width="stretch")

    st.divider()
    st.markdown("**Trening**")
    c1, c2, c3 = st.columns([1.2, 1, 2])
    C = c2.select_slider("Regularyzacja C", [0.5, 1.0, 2.0, 4.0, 8.0], value=2.0, key="dev_C",
                         help="Mniejsze C = prostszy model (mniej wkuwania)")
    if c1.button("🔁 Przeucz model (kandydat)", width="stretch", key="dev_train"):
        with st.spinner("Trenuję… (kilka–kilkanaście sekund)"):
            with connect() as c:
                st.session_state.dev_kandydat = ml.train(c, C=C)
    kand = st.session_state.get("dev_kandydat")
    if kand:
        st.markdown(f"**Kandydat {kand['raport']['wersja']}** (jeszcze nie w użyciu):")
        _metric_row(kand["raport"])
        k1, k2 = st.columns(2)
        if k1.button("✅ Wdróż kandydata i przelicz bazę", type="primary", width="stretch", key="dev_deploy"):
            ml.save(kand)
            conn = dbmod.connect(DB)
            from .classify import classify_all
            from .extract import extract_all
            classify_all(conn); extract_all(conn); conn.commit(); conn.close()
            st.session_state.pop("dev_kandydat", None)
            clear_cache()
            st.success("Wdrożono i przeliczono bazę. Odbiornik użyje nowego modelu przy następnej aktualizacji.")
            st.rerun()
        if k2.button("Odrzuć kandydata", width="stretch", key="dev_drop"):
            st.session_state.pop("dev_kandydat", None)
            st.rerun()
    with c3:
        st.caption("Uczy na zbiorze „nauka” (600 + Twoje nowe etykiety), mierzy na „test” (300). Kandydata wdrażasz "
                   "dopiero, gdy wynik jest lepszy.")
    with st.expander("🧪 Sieć neuronowa PyTorch (lekcja 03) – trening i wynik"):
        st.caption(f"Uruchamia {LEKCJA / 'siec.py'} – mini-batche, early stopping, porównanie z regułami i modelem bazowym. "
                   "Do nauki; w bocie działa hybryda (wygrała na teście).")
        if st.button("▶️ Uruchom trening sieci", key="dev_nn"):
            with st.spinner("Trenuję sieć… (do ~2 min)"):
                out = subprocess.run([sys.executable, "siec.py"], cwd=LEKCJA, capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=600)
            st.code((out.stdout or "") + (out.stderr or ""), language="text")


# ------------------------------------------------------------------ etykiety
MODES = ["🤔 Niepewne – do oznaczenia", "⚖️ Model ≠ reguły", "❗ Model ≠ etykieta", "📋 Wszystkie etykiety"]


def _labels_tab(DB, connect, clear_cache) -> None:
    lab = ml.labels()
    df = pd.DataFrame(lab.values()) if lab else pd.DataFrame(columns=["id", "uszkodzony", "zbior", "zrodlo"])
    c = st.columns(4)
    c[0].metric("Etykiet razem", len(df))
    c[1].metric("Nauka / test", f"{(df.zbior == 'nauka').sum()} / {(df.zbior == 'test').sum()}")
    c[2].metric("Do serwisu", int(df.uszkodzony.sum()) if len(df) else 0)
    c[3].metric("Twoich", int(df.zrodlo.astype(str).str.startswith("Ty").sum()) if len(df) else 0)
    mode = st.radio("Pokaż", MODES, horizontal=True, key="dev_lab_mode")
    with connect() as c_:
        try:
            sc = pd.read_sql("""SELECT s.offer_id AS id, s.p_serwis, s.regula, s.decyzja, o.title, o.description, o.condition,
                                       o.url, o.price, o.profile FROM ml_scores s JOIN offers o ON o.id = s.offer_id""", c_)
        except Exception:          # noqa: BLE001
            st.info("Brak ocen modelu – najpierw przeucz model.")
            return
    prog = (ml.history() or [{"prog": 0.5}])[-1]["prog"]
    labeled = set(lab)
    if mode.startswith("🤔"):
        q = sc[~sc.id.isin(labeled)].assign(d=lambda x: (x.p_serwis - prog).abs()).sort_values("d")
        st.caption("Ogłoszenia bez etykiety, przy których model jest najmniej pewny (p blisko progu). Każde Twoje "
                   "kliknięcie uczy model najwięcej właśnie tu (tzw. active learning).")
    elif mode.startswith("⚖️"):
        q = sc[sc.regula != sc.decyzja].sort_values("p_serwis", ascending=False)
        st.caption("Tu model i reguły się nie zgadzają – sprawdź, kto ma rację.")
    elif mode.startswith("❗"):
        lab_df = df.set_index("id")
        q = sc[sc.id.isin(labeled)].copy()
        q = q[q.decyzja != q.id.map(lab_df.uszkodzony)]
        st.caption("Etykieta mówi co innego niż model – albo model się myli, albo etykieta (wtedy popraw).")
    else:
        q = sc[sc.id.isin(labeled)]
    st.caption(f"{len(q)} ogłoszeń w tym widoku")
    if q.empty:
        st.success("Nic do przejrzenia w tym widoku.")
        return
    key = f"dev_lab_i_{MODES.index(mode)}"
    i = min(st.session_state.get(key, 0), len(q) - 1)
    r = q.iloc[i]
    cur = lab.get(int(r.id))
    a, b = st.columns([3, 2])
    with a:
        st.markdown(f"#### {r.title}")
        st.caption(f"{r.profile} · {r.price:.0f} zł · stan OLX: {r.condition or '–'} · [otwórz na OLX]({r.url})")
        st.text_area("Opis", r.description or "", height=260, disabled=True, key=f"dev_desc_{r.id}")
    with b:
        st.metric("Model: szansa „do serwisu”", f"{r.p_serwis * 100:.0f}%", help=f"Próg decyzji: {prog:.2f}")
        st.markdown(f"**Reguły:** {'🛠️ do serwisu' if r.regula else '✅ sprawny'}  \n"
                    f"**Model:** {'🛠️ do serwisu' if r.decyzja else '✅ sprawny'}  \n"
                    f"**Etykieta:** " + ("brak" if not cur else f"{'🛠️ do serwisu' if cur['uszkodzony'] else '✅ sprawny'} "
                                         f"({cur['zrodlo']}, {cur['zbior']})" + (f" – {cur['uwaga']}" if cur.get("uwaga") else "")))
        note = st.text_input("Notatka (opcjonalnie)", key=f"dev_note_{r.id}")

        def put(v):
            ml.save_user_label(int(r.id), v, regula=int(r.regula), uwaga=note)
            st.session_state[key] = i + 1

        x1, x2 = st.columns(2)
        if x1.button("🛠️ Do serwisu", type="primary", width="stretch", key=f"dev_y_{r.id}"):
            put(1); st.rerun()
        if x2.button("✅ Sprawny", width="stretch", key=f"dev_n_{r.id}"):
            put(0); st.rerun()
        y1, y2 = st.columns(2)
        if y1.button("⬅️ Wstecz", width="stretch", key=f"dev_p_{r.id}", disabled=i == 0):
            st.session_state[key] = i - 1; st.rerun()
        if y2.button("Pomiń ➡️", width="stretch", key=f"dev_s_{r.id}"):
            st.session_state[key] = i + 1; st.rerun()
        st.caption(f"{i + 1} z {len(q)}. Etykiety zapisują się do data/etykiety/uzytkownik.jsonl. Po kilkudziesięciu – "
                   "zakładka Sieć → „Przeucz model”.")


# ------------------------------------------------------------------ baza
def _db_tab(DB, connect, clear_cache) -> None:
    size = DB.stat().st_size / 1e6 if DB.exists() else 0
    with connect() as c:
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
        prof = pd.read_sql("SELECT profile AS dział, COUNT(*) AS ofert, SUM(active) AS aktywnych FROM offers GROUP BY 1", c)
        runs = pd.read_sql("SELECT started_at, profile, complete, n_offers, source FROM scrape_runs ORDER BY started_at DESC LIMIT 15", c)
    c1, c2 = st.columns([1, 2])
    with c1:
        st.metric("Rozmiar bazy", f"{size:.1f} MB")
        st.dataframe(pd.DataFrame({"wierszy": counts}), width="stretch")
    with c2:
        st.markdown("**Działy**")
        st.dataframe(prof, hide_index=True, width="stretch")
        st.markdown("**Ostatnie pobrania**")
        st.dataframe(runs, hide_index=True, width="stretch")
    b1, b2 = st.columns(2)
    if b1.button("🔄 Przelicz klasyfikację, model i cechy", width="stretch", key="dev_recalc"):
        with st.spinner("Przeliczam…"):
            conn = dbmod.connect(DB)
            from .classify import classify_all
            from .extract import extract_all
            classify_all(conn); extract_all(conn); conn.commit(); conn.close()
        clear_cache()
        st.success("Przeliczono.")
    if b2.button("🧹 Wyczyść cache panelu", width="stretch", key="dev_cache"):
        clear_cache()
        st.success("Wyczyszczono – dane wczytają się od nowa.")


# ------------------------------------------------------------------ bot
def _bot_tab(DB, connect) -> None:
    port = 8765
    try:
        from .score import load_config
        cfg = load_config()
        port = (cfg.get("receiver") or {}).get("port", 8765)
    except Exception:          # noqa: BLE001
        cfg = {}
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=3) as r:
            status = json.loads(r.read().decode("utf-8"))
        st.success(f"Odbiornik działa (127.0.0.1:{port})")
        st.json(status, expanded=False)
    except Exception:          # noqa: BLE001
        import os
        if os.getenv("RADAR_ONLINE", "").strip() == "1" or os.getenv("GITHUB_REPO_KOD", "").strip():
            st.caption("Dane przychodzą przez chmurę (skrypt v3.x) – odbiornik na komputerze nie jest potrzebny.")
        else:
            st.error(f"Odbiornik nie odpowiada na 127.0.0.1:{port} – uruchom odbiornik.bat")
    with connect() as c:
        try:
            st.markdown("**Sprawdzanie aktualności**")
            st.json(aktualnosc.status(c), expanded=False)
        except Exception:          # noqa: BLE001
            pass
    raw = sorted((ROOT / "data" / "raw").glob("olx_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:12]
    st.markdown("**Ostatnie pliki z pobrań (data/raw)**")
    st.dataframe(pd.DataFrame([{"plik": p.name, "MB": round(p.stat().st_size / 1e6, 1),
                                "zmieniony": pd.Timestamp(p.stat().st_mtime, unit="s", tz="UTC").tz_convert("Europe/Warsaw")
                                .strftime("%Y-%m-%d %H:%M")} for p in raw]), hide_index=True, width="stretch")
    with st.expander("config.yaml"):
        st.code((ROOT / "config.yaml").read_text(encoding="utf-8"), language="yaml")
    st.caption("Dziennik skryptu przeglądarki jest w menu ⚙️ na stronie OLX (Dziennik → Pobierz dziennik).")


# ------------------------------------------------------------------ testy
def _tests_tab() -> None:
    st.caption("Uruchamia wszystkie testy automatyczne bota (pytest).")
    if st.button("▶️ Uruchom testy", key="dev_tests"):
        with st.spinner("Testuję…"):
            out = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=600)
        (st.success if out.returncode == 0 else st.error)(out.stdout.strip().splitlines()[-1] if out.stdout else "brak wyniku")
        st.code(out.stdout[-6000:] + (out.stderr[-2000:] if out.stderr else ""), language="text")
