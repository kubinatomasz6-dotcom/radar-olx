"""JEDNORAZOWE (historia): zbudowało deploy/OLX_BOT_chmura_szablon.js v3.0 z pobieranie/OLX_BOT_v2.3_WKLEJ_DO_TAMPERMONKEY.js.
Od v3.1 (28.11, nowy wygląd menu) szablon edytujemy BEZPOŚREDNIO – nie uruchamiaj tego, bo nadpisze zmiany.

Różnica: zamiast odbiornika na tym komputerze skrypt rozmawia z prywatnym repo GitHub (radar-dane):
  - paczki ofert (szybka aktualizacja, kawałki pełnego skanu, koniec skanu) -> spakowane (gzip) jako pliki w release
    „skrzynka”; po wysłaniu budzi automat (GitHub Actions w repo z kodem), który przelicza bazę,
  - stan (kiedy był ostatni pełny skan działu, ile ofert w bazie) <- plik stan.json, który zapisuje automat – dzięki
    temu kilka osób nie robi pełnych skanów jednocześnie,
  - sprawdzanie pojedynczych ogłoszeń wyłączone (OLX i tak odpowiada 403).
Placeholdery __REPO_DANE__, __REPO_KOD__, __TOKEN__ wypełnia src/chmura.skrypt() (strona 🔄 Update) – token tylko dla
zespołu, NIE w publicznym repo.

    python deploy/zrob_szablon_chmura.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "pobieranie" / "OLX_BOT_v2.3_WKLEJ_DO_TAMPERMONKEY.js"
OUT = ROOT / "deploy" / "OLX_BOT_chmura_szablon.js"

CHMURA_JS = r"""    // ---------- komunikacja z CHMURĄ (v3.0): prywatne repo GitHub zamiast odbiornika na tym komputerze ----------
    const CHM = { repo: '__REPO_DANE__', kod: '__REPO_KOD__', token: '__TOKEN__' };
    const GH_API = 'https://api.github.com', GH_UP = 'https://uploads.github.com';
    let relId = null;
    function gh(method, url, data, headers, timeoutMs) {
      return new Promise(resolve => {
        try {
          GM_xmlhttpRequest({
            method, url, data, timeout: timeoutMs || 120000,
            headers: { 'Authorization': 'Bearer ' + CHM.token, 'Accept': 'application/vnd.github+json',
                       'X-GitHub-Api-Version': '2022-11-28', ...(headers || {}) },
            onload: r => resolve({ status: r.status, text: r.responseText }),
            onerror: () => resolve({ status: 0, text: '' }), ontimeout: () => resolve({ status: 0, text: '' }),
          });
        } catch (e) { resolve({ status: 0, text: String(e) }); }
      });
    }
    async function skrzynka() {
      if (relId) return relId;
      let r = await gh('GET', `${GH_API}/repos/${CHM.repo}/releases/tags/skrzynka`);
      if (r.status === 404) r = await gh('POST', `${GH_API}/repos/${CHM.repo}/releases`,
        JSON.stringify({ tag_name: 'skrzynka', name: 'Skrzynka (paczki od skryptów)', body: 'Przetwarza automat.' }),
        { 'Content-Type': 'application/json' });
      try { relId = JSON.parse(r.text).id; } catch (e) { relId = null; }
      return relId;
    }
    async function wyslijPaczke(nazwa, obj) {
      const id = await skrzynka();
      if (!id) return { error: 'chmura: brak dostępu do repozytorium (zły klucz w skrypcie?)' };
      const blob = await new Response(new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
      for (let proba = 1; proba <= 3; proba++) {
        const r = await gh('POST', `${GH_UP}/repos/${CHM.repo}/releases/${id}/assets?name=${encodeURIComponent(nazwa)}`, blob,
                           { 'Content-Type': 'application/gzip' }, 15 * 60e3);
        if (r.status === 201) return { ok: true };
        if (r.status === 401 || r.status === 403 || r.status === 404) return { error: `chmura: odmowa dostępu (HTTP ${r.status}) – sprawdź klucz` };
        await sleep(5000 * proba);
      }
      return { error: 'chmura: nie udało się wysłać paczki (internet?)' };
    }
    function obudzAutomat() {         // automat przeliczy bazę od razu (inaczej najpóźniej po pół godzinie)
      gh('POST', `${GH_API}/repos/${CHM.kod}/actions/workflows/chmura.yml/dispatches`, JSON.stringify({ ref: 'main' }),
         { 'Content-Type': 'application/json' });
    }
    const losowe = () => Math.random().toString(36).slice(2, 8);
    const CZESCI = {};
    async function post(path, body) {
      if (path === '/import-part') {                    // szybka aktualizacja (w częściach) -> jedna paczka
        const st = CZESCI[body.id] || (CZESCI[body.id] = { meta: null, ads: {} });
        if (body.meta) st.meta = body.meta;
        st.ads[body.part] = body.ads || [];
        if (Object.keys(st.ads).length < body.parts || !st.meta) return { ok: true };
        delete CZESCI[body.id];
        const ads = [].concat(...Array.from({ length: body.parts }, (_, i) => st.ads[i]));
        const r = await wyslijPaczke(`dump_${st.meta.profil}_${st.meta.mode}_${Date.now()}_${losowe()}.json.gz`, { ...st.meta, ads });
        if (r.ok) obudzAutomat();
        return r.ok ? { ok: true, przyjeto: true, ofert_w_pliku: ads.length } : r;
      }
      if (path === '/scan-chunk') {                     // kawałek pełnego skanu
        if (!(body.ads || []).length) return { ok: true };
        return wyslijPaczke(`skan_${body.scan_id}_cz${Date.now()}_${losowe()}.json.gz`, { ads: body.ads });
      }
      if (path === '/scan-finish') {                    // koniec skanu: automat składa kawałki
        const r = await wyslijPaczke(`skan_${body.scan_id}_koniec.json.gz`, { meta: body.meta });
        if (r.ok) obudzAutomat();
        return r.ok ? { ok: true, przyjeto: true } : r;
      }
      return { ok: true };
    }
    function rx(method, path) {
      if (path.startsWith('/scan-info')) return Promise.resolve({ ok: true, zapisane: 1 });   // kawałki są w chmurze
      if (path.startsWith('/check-queue')) return Promise.resolve({ ids: [], w_kolejce: 0 });
      if (path.startsWith('/oferta')) return Promise.resolve({ id: null });
      return Promise.resolve({ ok: true });
    }
    async function refreshReceiver() {
      const r = await gh('GET', `${GH_API}/repos/${CHM.repo}/contents/stan.json`, null,
                         { 'Accept': 'application/vnd.github.raw+json' }, 15000);
      if (r.status === 200 || r.status === 404) {
        let j = {};
        try { j = r.status === 200 ? JSON.parse(r.text) : {}; } catch (e) { j = {}; }
        receiver = { ok: true, at: now(), discord: null, publish: true, pelne: j.pelne || {}, baza: j.baza || {},
                     w_toku: [], aktualnosc: {}, ostatnia: j.ostatnia || {} };
      } else receiver = { ...receiver, ok: false, at: now() };
      return receiver;
    }
"""


def main() -> Path:
    s = SRC.read_text(encoding="utf-8")
    a = s.index("    // ---------- komunikacja z odbiornikiem ----------")
    b = s.index("    async function lastFullByProfile() {")
    s = s[:a] + CHMURA_JS + s[b:]
    reps = [
        ("// @version      2.3", "// @version      3.0"),
        ("// @connect      127.0.0.1\n",
         "// @connect      api.github.com\n// @connect      uploads.github.com\n// @connect      objects.githubusercontent.com\n"),
        ("'nie odpowiada – uruchom odbiornik.bat'", "'brak połączenia z chmurą – sprawdź internet'"),
        ("i wysyła je do bota na tym komputerze.", "i wysyła je do Radaru OLX w chmurze (GitHub)."),
        ("  receiver: 'http://127.0.0.1:8765',", "  receiver: 'chmura (prywatne repo GitHub)',"),
    ]
    for x, y in reps:
        assert s.count(x) == 1, x
        s = s.replace(x, y)
    if "function sleep" not in s and "const sleep" not in s:
        s = s.replace(CHMURA_JS, CHMURA_JS.replace("    const losowe", "    const sleep = ms => new Promise(r => setTimeout(r, ms));\n    const losowe"))
    OUT.write_text(s, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(main())
