"""🗺️ Architektura: schemat blokowy całego systemu, wątki, przepływ danych + lista do zrobienia i pole
samokontroli (docs/kontrola.yaml – uzupełnia je Claude)."""
from pathlib import Path

import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parent.parent
from panel import common as C

C.setup()
C.header("Architektura Radaru OLX", "Jak płyną dane od OLX do panelu i Discorda, co działa w tle, co jest do zrobienia")

DIAGRAM = r"""
flowchart LR
  classDef src fill:#1f3b5c,stroke:#3987e5,color:#EEF1F5,font-size:15px
  classDef rec fill:#3a2f1c,stroke:#eda100,color:#EEF1F5,font-size:15px
  classDef pipe fill:#1d3a2c,stroke:#1baf7a,color:#EEF1F5,font-size:15px
  classDef ai fill:#3b1f3a,stroke:#e87ba4,color:#EEF1F5,font-size:15px
  classDef dc fill:#262650,stroke:#9085e9,color:#EEF1F5,font-size:15px
  classDef db fill:#2c2c2a,stroke:#c3c2b7,color:#EEF1F5,font-size:15px
  classDef panel fill:#3a1f1f,stroke:#e66767,color:#EEF1F5,font-size:15px

  subgraph S1["🌐 1. ŹRÓDŁO – Twoja przeglądarka"]
    direction TB
    OLX["OLX.pl<br/>Dyski · Karty · CPU · RAM · Komputery · Płyty"]:::src
    TM["Tampermonkey pobierz_olx.js v2.3<br/>co 60 min szybko · co 12 h pełny skan<br/>kolejka „sprawdź aktualność”"]:::src
    VISIT["wejście na ogłoszenie<br/>czy jeszcze jest, jaka cena"]:::src
    OLX --> TM
    OLX --> VISIT
  end

  subgraph S2["📥 2. ODBIORNIK (odbiornik.bat)"]
    direction TB
    HTTP["serwer 127.0.0.1:8765<br/>wątek na każde żądanie"]:::rec
    RAW["data/raw – surowe paczki<br/>12 ostatnich na dział"]:::rec
    ODW["/oferta + /odwiedzone<br/>zniknęło → nieaktywne · nowa cena"]:::rec
    W1(["/status: kontakt skryptu<br/>błędy → dziennik"]):::rec
    HTTP --> RAW
    HTTP --> W1
  end

  subgraph S3["⚙️ 3. PRZETWARZANIE (po każdej paczce)"]
    direction TB
    IMP["① import ofert + historia cen"]:::pipe
    EV["② zmiany: nowa · zniknęła · obniżka"]:::pipe
    CLS["③ klasyfikacja: co jest czym<br/>+ ręczne decyzje z panelu (wygrywają)<br/>+ model ML „do serwisu?”"]:::pipe
    EXT["④ cechy z tytułu, opisu i zdjęć"]:::pipe
    WYC["⑤ WYCENA = cena SPRZEDAŻY<br/>rejestr sprzedaży · cennik · koszt z dostawą<br/>bez uszkodzonych i wykluczonych ręcznie"]:::pipe
    AIK["⑥ werdykt agenta · zysk z części PC<br/>· statystyki dzienne"]:::pipe
    IMP --> EV --> CLS --> EXT --> WYC --> AIK
  end

  DB[("🗄️ baza SQLite<br/>data/olx.db")]:::db
  CFG["config.yaml<br/>progi · limity · preferencje"]:::db

  subgraph S4["🤖 4. AGENT AI – DeepSeek (wspólny limit dzienny)"]
    direction TB
    RANK["ranking działu<br/>wg zysku w zł"]:::ai
    TRI["szybka selekcja listy<br/>1 zapytanie · TAK / NIE"]:::ai
    DEEP["pełna analiza po kolei<br/>zdjęcia · kosztorys PC<br/>KUPUJ / NEGOCJUJ / ODPUŚĆ"]:::ai
    CHAT["🤖 Filtracja Agenta – czat<br/>sam przeszukuje bazę (5 narzędzi)<br/>półki cenowe · okazje · ryzyka"]:::ai
    RANK --> TRI --> DEEP
  end

  subgraph S5["💬 5. DISCORD – tylko informacje (📡 RADAR OLX)"]
    direction TB
    D1["#🔄 aktualizacje<br/>co godzinę same liczby"]:::dc
    D2["#📊 tydzień w liczbach<br/>wykres na dział"]:::dc
    D3["#🛠 status systemu<br/>tylko awarie"]:::dc
    D4["#📢 ogłoszenia · #🆕 zmiany<br/>z panelu ⚙️ Administracja"]:::dc
  end

  PANEL["🖥️ PANEL localhost:8501<br/>🤖 Filtracja Agenta · 🆕 Nowe · 🔎 Oferty · 💰 Cennik<br/>📊 Statystyki · ⚙️ Administracja"]:::panel

  TM -->|"paczki JSON"| HTTP
  VISIT -->|"wynik"| ODW
  HTTP --> IMP
  ODW --> DB
  S3 --> DB
  CFG -.-> S3
  AIK -->|"wątek na dział"| RANK
  DEEP -.->|"werdykt"| AIK
  AIK -->|"co godzinę"| D1
  AIK -->|"raz w tygodniu"| D2
  HTTP -->|"awaria"| D3
  DB --> PANEL
  PANEL -->|"pytanie"| CHAT
  CHAT -.->|"tylko odczyt"| DB
  PANEL -.->|"analiza z przycisku"| DEEP
  PANEL -->|"decyzje ręczne · ustawienia"| CFG
  PANEL --> D4
"""

HTML = """
<div id="wrap" style="background:#0B0E13;border:1px solid #262C37;border-radius:16px;padding:12px;overflow:auto">
  <pre class="mermaid">%s</pre>
</div>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
<script>
  mermaid.initialize({startOnLoad: true, theme: "dark", securityLevel: "loose",
                      flowchart: {curve: "basis", htmlLabels: true, useMaxWidth: false, nodeSpacing: 34, rankSpacing: 60},
                      themeVariables: {fontFamily: "Inter, 'Segoe UI', system-ui, sans-serif", fontSize: "16px",
                                       lineColor: "#98A2B3", clusterBkg: "#12161D", clusterBorder: "#343B48"}});
</script>
""" % DIAGRAM

tab1, tab2, tab3, tab4 = st.tabs(["🧩 Schemat systemu", "🧵 Wątki i procesy", "📋 Do zrobienia", "🧠 Samokontrola"])

with tab1:
    st.iframe(HTML, height=980)   # nasz własny, stały HTML (schemat Mermaid)
    st.markdown("""
**Jak czytać schemat (od lewej):**
1. **Źródło** – skrypt w Twojej przeglądarce pobiera ogłoszenia z OLX (szybko co godzinę, pełny skan co 12 h),
   sprawdza kolejkę „czy jeszcze aktualne” i – gdy wejdziesz w ogłoszenie – od razu sprawdza, czy jeszcze jest.
2. **Odbiornik** – lokalny serwer zapisuje paczki i uruchamia przetwarzanie; zapamiętuje kontakt skryptu i błędy
   (widać je w ⚙️ Administracja → 🩺 Zdrowie i 📜 Dziennik).
3. **Przetwarzanie** – klasyfikacja (co jest czym; ręczne decyzje z panelu wygrywają z regułami), cechy,
   **wycena = po ile to się naprawdę sprzedaje** (rejestr sprzedaży, cennik, koszt z dostawą), zysk z części
   komputerów, statystyki dzienne. Wszystko trafia do bazy SQLite; progi i limity są w config.yaml.
4. **Agent AI** – automat: ranking działu → szybka selekcja → pełne analizy od najbardziej opłacalnych (werdykt
   wraca do wyceny). Na żądanie: **🤖 Filtracja Agenta** – czat, który sam przeszukuje bazę i doradza.
   Oba korzystają ze wspólnego dziennego limitu kosztu AI.
5. **Discord** – tylko informacje, bez ofert: co godzinę liczby z aktualizacji (ile wyłapano opłacalnych),
   tydzień w liczbach, awarie, ogłoszenia i zmiany na stronie. Oferty i analizy agenta są tylko w panelu.
""")

with tab2:
    st.markdown("""
| Wątek / proces | Gdzie | Co robi | Kiedy |
|---|---|---|---|
| Przeglądarka + Tampermonkey v2.3 | `pobieranie/pobierz_olx.js` | pobiera oferty, sprawdza aktualność z kolejki, sprawdza ogłoszenie przy wejściu | co 60 min szybko, co 12 h pełny skan; co minutę pyta odbiornik o stan |
| Serwer HTTP odbiornika | `src/odbiornik.py` (ThreadingHTTPServer) | przyjmuje paczki, `/oferta` + `/odwiedzone`, `/check-queue`, `/status`; błędy → `bledy.jsonl` | wątek na każde żądanie |
| Przetwarzanie | `importer.run_pipeline` | import → zmiany → klasyfikacja (+ ręczne decyzje) → cechy → wycena (+ rejestr sprzedaży, cennik, statystyki) | po każdej paczce |
| Ranking + agent AI | `ranking.pipeline_async` (wątek na dział) | ranking → szybka selekcja → pełne analizy → werdykt do wyceny | po aktualizacji działu; jedna kolejka analiz naraz |
| Discord (informacje) | `discord_info` · `powiadomienia.notify_status` | 🔄 liczby co godzinę, 📊 tydzień w liczbach, 🛠 awarie | po aktualizacji / przy błędzie |
| Panel | `streamlit run app.py` (strony w `panel/`, `panel.bat`) | Filtracja Agenta, nowe na rynku, oferty, cennik, statystyki, administracja (Architektura tylko z linku /architektura) | osobny proces |
| Czat Filtracja Agenta | `src/agent_czat.py` | DeepSeek z narzędziami tylko do odczytu na danych panelu | na pytanie; zwykle 0,01–0,05 $ i do minuty |
| Model ML „do serwisu?” | `src/ml.py` | poprawia flagi uszkodzeń przy klasyfikacji | przy każdej klasyfikacji; trening: ⚙️ Administracja → Model ML |

**Limity i koszty:** pełne analizy `ai.auto_max_na_aktualizacje` (10) na dział, szybka selekcja `ai.selekcja_top`
(20 ofert w jednym zapytaniu), **wspólny dzienny limit** `ai.auto_limit_usd_dzien` (1 $) dla analiz, selekcji,
kosztorysów i czatu. Wszystko zmienisz w ⚙️ Administracja → 🔧 Ustawienia (z historią zmian).

**Gdzie co leży:**

| Plik / folder | Co to |
|---|---|
| `data/olx.db` | baza: oferty, historia cen, sprzedaże, cennik, decyzje ręczne, czat, historia ustawień |
| `data/raw/` | surowe paczki z przeglądarki (12 ostatnich na dział) |
| `data/discord_wyslane.jsonl` · `data/bledy.jsonl` | dziennik wysyłek na Discord i błędów odbiornika |
| `config.yaml` | progi, limity, preferencje (kopie: `backup/config/`) |
| `backup/baza/` | kopie bazy z ⚙️ Administracja → 🗄️ Baza i kopie (5 ostatnich) |
| `docs/zmiany_na_stronie.md` | wpisy o zmianach dla zespołu (idą na #🆕-zmiany-na-stronie) |
| `.env` | klucze (DeepSeek, Discord) – tylko lokalnie, nigdzie nie wklejać |
""")

kontrola_path = ROOT / "docs" / "kontrola.yaml"
try:
    K = yaml.safe_load(kontrola_path.read_text(encoding="utf-8")) or {}
except (OSError, yaml.YAMLError) as e:
    K = {}
    st.error(f"Nie udało się wczytać docs/kontrola.yaml: {e}")

STATUS = {"nowe": "🆕 nowe", "w_toku": "🔄 w toku", "zrobione": "✅ zrobione", "odrzucone": "✖️ odrzucone",
          "zastapione": "↪️ zastąpione"}

with tab3:
    st.caption(f"Plik: docs/kontrola.yaml · aktualizacja: {K.get('zaktualizowano', '?')}")
    st.subheader("📋 Do zrobienia")
    rows = sorted(K.get("do_zrobienia") or [], key=lambda r: (r.get("status") == "zrobione", r.get("priorytet", 9)))
    st.dataframe([{"Priorytet": r.get("priorytet"), "Zadanie": r.get("zadanie"), "Kto": r.get("kto"),
                   "Status": STATUS.get(r.get("status"), r.get("status"))} for r in rows],
                 hide_index=True, width="stretch")
    st.subheader("🔧 Do dopracowania")
    st.dataframe([{"Priorytet": r.get("priorytet"), "Co": r.get("co")}
                  for r in sorted(K.get("do_dopracowania") or [], key=lambda r: r.get("priorytet", 9))],
                 hide_index=True, width="stretch")

with tab4:
    st.caption("Pole samokontroli: Claude notuje tu, co uważa za niezbędne do maksymalnej efektywności systemu, "
               "z uzasadnieniem i propozycją. Na razie tylko lista – wdrażamy po Twojej decyzji.")
    for r in sorted(K.get("samokontrola") or [], key=lambda r: r.get("priorytet", 9)):
        with st.expander(f"P{r.get('priorytet', '?')} · {r.get('tytul')} · {STATUS.get(r.get('status'), r.get('status'))}",
                         expanded=r.get("priorytet") == 1):
            st.markdown(f"**Dlaczego:** {r.get('dlaczego', '')}\n\n**Propozycja:** {r.get('propozycja', '')}")
