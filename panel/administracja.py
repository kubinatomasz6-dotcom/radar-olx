"""⚙️ Administracja – dla osoby, która opiekuje się botem (obliczenia: src/admin.py).

🩺 Zdrowie systemu · 📜 Dziennik · 💸 AI i koszty · 📣 Discord · 🧪 Jakość danych · 🧹 Klasyfikacja · 🔧 Ustawienia
· 🗄️ Baza i kopie · 🧠 Model ML (Dev). Jakość i klasyfikacja: panel/admin_dane.py; dziennik, ustawienia, baza:
panel/admin_system.py. Akcje (limit AI, test API, Discord, decyzje ręczne, ustawienia, kopie) działają tylko w panelu
na komputerze z bazą – w wersji tylko do odczytu są wyłączone.
"""
import json
import os
import shutil
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from panel import admin_dane, admin_system
from panel import common as C
from panel import widok as W
from src import db as dbmod
from src import admin, discord_info, llm, online, powiadomienia

C.setup()
C.header("Strefa testowa", "Narzędzia poza codzienną pracą: agent, update danych, stare widoki, "
         "zdrowie systemu, koszty AI, jakość danych")
_l = st.columns(4)
_l[0].page_link("panel/agent.py", label="Zapytaj agenta", icon=":material/forum:")
_l[1].page_link("panel/update.py", label="Update danych", icon=":material/sync:")

LOCAL = os.access(C.DB, os.W_OK) and os.access(C.DB.parent, os.W_OK)    # wersja www: baza tylko do odczytu
RO_HELP = "Tylko w panelu na komputerze z bazą (ta wersja jest tylko do odczytu)."


def pl(x, n: int = 2) -> str:
    return f"{x:,.{n}f}".replace(",", " ").replace(".", ",")


def kiedy(d) -> str:
    if d is None or (isinstance(d, float) and pd.isna(d)):
        return "–"
    return pd.Timestamp(d).tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M")


@st.cache_data(ttl=15, show_spinner=False)
def rx_status() -> dict | None:
    """Odbiornik /status (None = nie odpowiada). ?panel=1 – nasze pytanie nie liczy się jako kontakt skryptu."""
    port = int((C.cfg().get("receiver") or {}).get("port", 8765))
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status?panel=1", timeout=2) as r:
            return json.loads(r.read() or b"{}")
    except Exception:          # noqa: BLE001
        return None


@st.cache_data(ttl=120, show_spinner=False)
def digest_preview() -> dict:
    with C.connect() as c:
        return admin.digest_podglad(c)


def flash(kind: str, text: str) -> None:
    st.session_state["adm_msg"] = (kind, text)


msg = st.session_state.pop("adm_msg", None)
if msg:
    if msg[0] == "ok":
        st.success(msg[1], icon="✅")
    else:
        st.error(msg[1], icon="⚠️")

now = datetime.now(timezone.utc)
ok_ai, why_ai = llm.available()
limit = admin.ai_limit()
spent = C.ai_spent_today() or 0.0
kanaly = admin.discord_kanaly()

t_zdr, t_dz, t_ai, t_dc, t_jak, t_kl, t_ust, t_baza, t_dev = st.tabs([
    "🩺 Zdrowie systemu", "📜 Dziennik", "💸 AI i koszty", "📣 Discord", "🧪 Jakość danych", "🧹 Klasyfikacja",
    "🔧 Ustawienia", "🗄️ Baza i kopie", "🧠 Model ML (Dev)"], key="adm_tab", on_change="rerun")
# Z-5.1 (GL-10): on_change="rerun" -> Streamlit zna otwartą zakładkę (`.open`); pozostałe nic nie liczą (było ~9 naraz).
# `.open is not False`: None = bez śledzenia stanu (np. stary Streamlit) – wtedy liczymy jak dawniej

# ============================== 🩺 Zdrowie systemu ==============================
with t_zdr:
    if t_zdr.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        rx = rx_status()
        try:
            wolne = shutil.disk_usage(C.DB.parent).free / 1e9
        except OSError:
            wolne = None
        with C.connect() as c:
            dz = admin.dzialy(c, now)
            pr = admin.problemy(c, rx, {"ok": ok_ai, "why": why_ai, "spent": spent, "limit": limit},
                                sum(k["ok"] for k in kanaly), wolne, now,
                                chmura=online.wlaczone() or bool(os.getenv("GITHUB_REPO_KOD", "").strip()))

        top = st.columns([5, 1], vertical_alignment="center")
        top[0].caption(f"Stan na {kiedy(now)} · odświeża się przy każdym wejściu (odbiornik co 15 s)")
        if top[1].button("🔄 Odśwież", width="stretch"):
            rx_status.clear()
            st.rerun()
        if not pr:
            st.success("Wszystko działa: odbiornik, skrypt w przeglądarce, dane wszystkich działów, AI i Discord.", icon="✅")
        for p in sorted(pr, key=lambda p: p["poziom"] != "🔴"):
            text = f"**{p['co']}**  \n→ {p['zrob']}"
            if p["poziom"] == "🔴":
                st.error(text, icon="🔴")
            else:
                st.warning(text, icon="🟡")

        k1, k2, k3, k4 = st.columns(4)
        if rx is None:
            k1.metric("Odbiornik", "🔴 nie odpowiada", help="odbiornik.bat na komputerze z botem")
        else:
            last = (rx.get("ostatnia") or {}).get("at")
            k1.metric("Odbiornik", "🟢 działa", help=f"uruchomiony {kiedy(admin.parse_ts(rx.get('od')))} · ostatni import "
                                                    f"{kiedy(admin.parse_ts(last))}")
        kt = admin.parse_ts(((rx or {}).get("kontakt") or {}).get("at"))
        if rx is None:
            k2.metric("Skrypt w przeglądarce", "–", help="Nie wiadomo – odbiornik nie odpowiada.")
        elif kt is None:
            k2.metric("Skrypt w przeglądarce", "⚪ brak kontaktu",
                      help="Od uruchomienia odbiornika skrypt Tampermonkey się nie odezwał – otwórz kartę olx.pl.")
        else:
            cisza = now - kt > timedelta(minutes=admin.SKRYPT_CISZA_MIN)
            k2.metric("Skrypt w przeglądarce", f"{'🟡' if cisza else '🟢'} {admin.ago(kt, now)}",
                      help=f"Ostatnie zapytanie skryptu do odbiornika ({(rx.get('kontakt') or {}).get('co')}). "
                           "Przy otwartej karcie OLX skrypt odzywa się co minutę.")
        try:
            mb = sum(p.stat().st_size for p in C.DB.parent.glob(C.DB.name + "*")) / 1e6
        except OSError:
            mb = 0
        k3.metric("Baza", f"{pl(mb, 0)} MB", help=f"aktywnych ofert: {pl(sum(d['aktywne'] for d in dz), 0)} "
                                                  "(z plikami -wal/-shm)")
        k4.metric("Wolne miejsce", "–" if wolne is None else f"{'🔴 ' if wolne < admin.DYSK_MIN_GB else ''}"
                  f"{pl(wolne, 1)} GB", help="dysk, na którym jest baza")

        st.markdown("##### Świeżość danych")
        st.dataframe(pd.DataFrame([{
            "": d["kolor"], "Dział": d["dzial"], "Ostatnia aktualizacja": f"{kiedy(d['ostatnia'])} ({admin.ago(d['ostatnia'], now)})",
            "Pełny skan": f"{kiedy(d['pelna'])} ({admin.ago(d['pelna'], now)})", "Aktywne": d["aktywne"],
            "Nowe w 24 h": d["nowe_24h"], "Aktualizacji": d["aktualizacji"]} for d in dz]),
            hide_index=True, width="stretch",
            column_config={"": st.column_config.TextColumn(width="small")})
        st.caption(f"🟢 < {admin.SWIEZE_H} h · 🟡 < {admin.STARE_H} h · 🔴 dłużej. Szybka aktualizacja co kilkanaście "
                   "minut, pełny skan (zniknięcia, obniżki) co 12 h – oba robi skrypt przy otwartej karcie OLX.")
        if rx is not None:
            a = rx.get("aktualnosc") or {}
            o = a.get("ostatnie") or {}
            parts = [f"w kolejce **{a.get('w_kolejce', 0)}**"]
            if o:
                parts.append(f"ostatnio {kiedy(admin.parse_ts(o.get('run_ts')))}: sprawdzono {o.get('checked', 0)}, "
                             f"zniknęło {o.get('gone', 0)}, taniej {o.get('cheaper', 0)}")
            for s in rx.get("w_toku") or []:
                parts.append(f"skan w toku: {s.get('zapisane', 0)} ofert (zapis {str(s.get('zmieniony', ''))[11:16]})")
            st.markdown("**Sprawdzanie aktualności:** " + " · ".join(parts))

# ============================== 💸 AI i koszty ==============================
with t_ai:
    if t_ai.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        with C.connect() as c:
            k = pd.DataFrame(admin.ai_koszty(c, 30, now), columns=["dzien", "rodzaj", "ile", "koszt"])
            chat = admin.czat_log(c, 50)
            osoby = admin.czat_osoby(c, 30, now)
        dzis = now.strftime("%Y-%m-%d")
        d7 = (now - timedelta(days=6)).strftime("%Y-%m-%d")
        m = st.columns(4)
        m[0].metric("Dziś", f"{pl(spent, 3)} $", help="Od północy UTC (1:00 zimą) – tak liczy się limit.")
        m[1].metric("7 dni", f"{pl(k[k.dzien >= d7].koszt.sum(), 2)} $")
        m[2].metric("30 dni", f"{pl(k.koszt.sum(), 2)} $")
        m[3].metric("Średnio dziennie", f"{pl(k.groupby('dzien').koszt.sum().mean() if len(k) else 0, 3)} $",
                    help="z dni, w których AI coś liczyło (ostatnie 30)")

        st.markdown("##### Dzienny limit")
        st.progress(min(1.0, spent / limit) if limit > 0 else 1.0,
                    text=f"Dziś {pl(spent, 3)} $ z {pl(limit)} $ ({pl(100 * spent / limit, 0) if limit > 0 else '–'} %)")
        lc = st.columns([1, 1, 3], vertical_alignment="bottom")
        new = lc[0].number_input("Limit [$ dziennie]", min_value=0.0, max_value=admin.LIMIT_MAX_USD, value=min(float(limit), admin.LIMIT_MAX_USD),
                                 step=0.25, format="%.2f", disabled=not LOCAL, help=None if LOCAL else RO_HELP)
        if lc[1].button("💾 Zapisz limit", width="stretch", disabled=not LOCAL or round(new, 2) == round(limit, 2)):
            try:
                conn = dbmod.connect(C.DB)
                try:
                    old = admin.set_ai_limit(new, kto=(st.session_state.get("ja") or "").strip(), conn=conn)
                finally:
                    conn.close()
                flash("ok", f"Dzienny limit AI: {pl(old)} $ → {pl(new)} $ (działa od razu; kopia config.yaml w backup/config/).")
            except (ValueError, OSError) as e:
                flash("err", f"Nie zapisano limitu: {e}")
            C.ai_spent_today.clear()
            st.rerun()
        lc[2].caption("Wspólny dla automatycznych analiz, szybkiej selekcji, kosztorysów i czatu. Po jego wyczerpaniu "
                      "oferty idą bez analizy, a czat czeka do północy UTC. Odpowiedź czatu kosztuje zwykle 0,01–0,05 $.")

        st.markdown("##### Na co idą pieniądze")
        if k.empty:
            st.info("W ostatnich 30 dniach AI nic nie liczyło.")
        else:
            per = []
            for name, unit in admin.AI_RODZAJE.values():
                r = k[k.rodzaj == name]
                if r.empty:
                    continue
                per.append({"Rodzaj": name, "Dziś [$]": r[r.dzien == dzis].koszt.sum(), "7 dni [$]": r[r.dzien >= d7].koszt.sum(),
                            "30 dni [$]": r.koszt.sum(), "Ile (30 dni)": f"{int(r.ile.sum())} {unit}",
                            "Średnio za 1 [$]": r.koszt.sum() / max(1, r.ile.sum())})
            kasa = ("Dziś [$]", "7 dni [$]", "30 dni [$]")          # SD-02: „0,009” z przecinkiem (Styler), sortuje liczbowo
            C.tabela(pd.DataFrame(per), fmt={**{c: (lambda v: pl(v, 3)) for c in kasa}, "Średnio za 1 [$]": lambda v: pl(v, 4)})
            days = pd.date_range(end=pd.Timestamp(dzis), periods=30, freq="D").strftime("%Y-%m-%d")
            daily = k.groupby("dzien").koszt.sum().reindex(days, fill_value=0.0)
            import altair as alt
            st.altair_chart(alt.Chart(pd.DataFrame({"d": pd.to_datetime(daily.index), "k": daily.values}))
                            .mark_bar(color=C.viz()["s1"], cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
                            .encode(x=alt.X("d:T", title=None, axis=W.os_dni(tickCount={"interval": "day", "step": 3})),
                                    y=alt.Y("k:Q", title=None, axis=alt.Axis(
                                        tickCount=4, labelExpr="replace(format(datum.value, '.2f'), '.', ',') + ' $'")),
                                    tooltip=[alt.Tooltip("d:T", title="Dzień", format="%d.%m"),
                                             alt.Tooltip("k:Q", title="Koszt [$]", format=".3f")])
                            .properties(height=220), width="stretch")
            st.caption("Koszt AI dziennie (ostatnie 30 dni, wszystkie rodzaje razem). DeepSeek liczy taniej poza godzinami "
                       "szczytu – tu jest górne oszacowanie.")

        st.markdown("##### Czat – Zapytaj agenta")
        if not chat:
            st.caption("Nikt jeszcze nie pytał agenta.")
        else:
            if osoby:
                st.markdown("Ostatnie 30 dni: " + " · ".join(
                    f"**{o['kto']}** {o['pytan']} pyt. ({pl(o['koszt'], 3)} $)" for o in osoby))
            view = pd.DataFrame([{"Kiedy": kiedy(admin.parse_ts(r["kiedy"])), "Kto": r["kto"], "Pytanie": r["pytanie"],
                                  "Zapytań do danych": r["zapytan"], "Koszt [$]": r["koszt"]} for r in chat])
            ev = C.tabela(view, {"Pytanie": st.column_config.TextColumn(width="large")}, fmt={"Koszt [$]": lambda v: pl(v, 4)},
                          height=C.table_height(len(view), 10), on_select="rerun", selection_mode="single-row",
                          key="adm_czat")
            rows = ev.selection.rows
            if rows:
                r = chat[rows[0]]
                with st.container(border=True):
                    st.markdown(f"**{r['kto']} · {kiedy(admin.parse_ts(r['kiedy']))}:** {r['pytanie']}")
                    st.markdown(r["odpowiedz"] or "_(brak odpowiedzi)_")
                    st.caption(f"model {r['model']} · {pl(r['tokeny'], 0)} tokenów · {pl(r['koszt'], 4)} $")
            else:
                st.caption("Kliknij wiersz, żeby zobaczyć odpowiedź agenta.")

        st.markdown("##### Połączenie z AI")
        s = llm.settings()
        pc = st.columns([3, 1], vertical_alignment="center")
        pc[0].markdown(f"Dostawca **{s['provider']}**, model **{s['model']}** · "
                       + ("🟢 klucz ustawiony" if ok_ai else f"🔴 {why_ai}"))
        if pc[1].button("🔌 Test połączenia", width="stretch", disabled=not (ok_ai and LOCAL),
                        help="Jedno mini-zapytanie (ułamek grosza): czy klucz działa i API odpowiada."
                        if LOCAL else RO_HELP):
            with st.spinner("Pytam API…"):
                try:
                    st.success("API odpowiada – " + llm.ping(timeout=60), icon="✅")
                except Exception as e:      # noqa: BLE001 – pokaż każdy błąd sieci/klucza
                    st.error(f"Błąd: {e}", icon="⚠️")

# ============================== 📣 Discord ==============================
with t_dc:
    if t_dc.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        st.caption("Discord to tablica informacyjna – bez ofert i linków do ogłoszeń. Oferty są tylko w panelu.")
        st.dataframe(pd.DataFrame([{"": "✅" if x["ok"] else "❌", "Kanał": x["kanal"], "Do czego": x["opis"]}
                                   for x in kanaly]), hide_index=True, width="stretch",
                     column_config={"": st.column_config.TextColumn(width="small")})
        if not any(x["ok"] for x in kanaly):
            st.info("Brak kanałów w .env. Załóż je: `python -m src.discord_setup --przebuduj --tak`")
        can_ogl = LOCAL and bool(powiadomienia.webhook_for("ogloszenia"))
        can_zm = LOCAL and bool(powiadomienia.webhook_for("zmiany"))

        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("##### 📢 Nowe ogłoszenie")

            def _send_ogl() -> None:
                t = (st.session_state.get("adm_ogl") or "").strip()
                kto = (st.session_state.get("ja") or "").strip()
                body = f"📢 {t}" + (f"\n— {kto}" if kto else "")
                if t and powiadomienia.send_discord(body, "ogloszenia"):
                    st.session_state["adm_ogl"] = ""
                    flash("ok", "Ogłoszenie wysłane na #📢-ogloszenia.")
                else:
                    flash("err", "Nie wysłano ogłoszenia – sprawdź połączenie i kanał (DISCORD_WEBHOOK_OGLOSZENIA).")

            st.text_area("Treść", key="adm_ogl", max_chars=1800, height=140, disabled=not can_ogl,
                         placeholder="np. W piątek przerwa w aktualizacjach – komputer z botem będzie wyłączony.",
                         help=None if can_ogl else (RO_HELP if not LOCAL else "Brak kanału 📢-ogloszenia w .env."))
            txt = (st.session_state.get("adm_ogl") or "").strip()
            if txt:
                with st.container(border=True):
                    st.caption("Podgląd")
                    kto = (st.session_state.get("ja") or "").strip()
                    st.markdown(f"📢 {txt}" + (f"  \n— {kto}" if kto else ""))
            st.button("Wyślij na #📢-ogloszenia", type="primary", on_click=_send_ogl, disabled=not (can_ogl and txt))

        with right:
            st.markdown("##### 🔄 Najbliższe podsumowanie")
            dp = digest_preview()
            when = "po najbliższej aktualizacji" if dp["ostatnie"] is None or dp["najwczesniej"] <= now else \
                f"po aktualizacji od {kiedy(dp['najwczesniej'])}"
            st.caption(f"Ostatnie wysłane: {kiedy(dp['ostatnie'])} · następne {when} (najwyżej raz na godzinę, tylko gdy coś "
                       "się zmieniło)")
            with st.container(border=True):
                st.markdown(dp["tekst"] or "_Od ostatniego podsumowania nic się nie zmieniło – nic nie pójdzie._")

        st.markdown("##### 🆕 Zmiany na stronie")
        zm = admin.zmiany_status()
        todo = [z for z in zm if not z["wyslane"]]
        zc = st.columns([3, 1], vertical_alignment="center")
        zc[0].caption("Wpisy z docs/zmiany_na_stronie.md – każdy idzie na #🆕-zmiany-na-stronie raz.")
        if zc[1].button(f"Wyślij niewysłane ({len(todo)})", width="stretch", disabled=not (can_zm and todo)):
            n = discord_info.post_changes()
            if n == len(todo):
                flash("ok", f"Wysłano wpisów: {n}.")
            else:
                flash("err", f"Wysłano {n} z {len(todo)} – reszta po następnej próbie.")
            st.rerun()
        for z in zm[:8]:
            with st.expander(("✅ " if z["wyslane"] else "⏳ ") + z["tytul"]):
                st.markdown(z["tresc"])

        st.markdown("##### Ostatnio wysłane")
        log = powiadomienia.sent_log(40)
        if not log:
            st.caption("Dziennik jest pusty – zapisuje wysyłki od 07.11 (wiadomości odbiornika i panelu).")
        else:
            st.dataframe(pd.DataFrame([{"Kiedy": kiedy(admin.parse_ts(x.get("at"))), "Kanał": x.get("kanal"),
                                        "": ("✅" if x.get("ok") else "❌") + (" 🖼️" if x.get("obrazek") else ""),
                                        "Treść": (x.get("tekst") or "").replace("\n", " · ")[:200]} for x in log]),
                         hide_index=True, width="stretch", height=C.table_height(len(log), 12),
                         column_config={"": st.column_config.TextColumn(width="small")})

# ============================== 🧪 Jakość danych · 🧹 Klasyfikacja ==============================
with t_jak:
    if t_jak.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        admin_dane.render_jakosc(LOCAL)

with t_kl:
    if t_kl.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        admin_dane.render_klasyfikacja(LOCAL)

# ============================== 📜 Dziennik · 🔧 Ustawienia · 🗄️ Baza i kopie ==============================
with t_dz:
    if t_dz.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        admin_system.render_dziennik()

with t_ust:
    if t_ust.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        admin_system.render_ustawienia(LOCAL)

with t_baza:
    if t_baza.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        admin_system.render_baza(LOCAL)

with t_dev:
    if t_dev.open is not False:          # Z-5.1: liczymy tylko otwartą zakładkę
        from src import dev_panel
        dev_panel.render(C.DB, C.connect, C.invalidate)
