    // =========================================================================
    //  WSPÓLNE MENU WTYCZEK RADARU (bot OLX i wtyczka Vinted) – deploy/radar_menu.js.
    //  Wklejane w miejsce znacznika __RADAR_MENU__ przez src/chmura.skrypt() (i symulator testów), więc obie
    //  wtyczki wyglądają IDENTYCZNIE. Projekt: Claude Design „Radar – wysuwany panel z lewej (OLX i Vinted)”, 06.12.
    //  Zwinięte: uchwyt przy lewej krawędzi (radar w kolorze stanu). Rozwinięte: panel z lewej na całą wysokość.
    //  Wymaga w zasięgu: now(), get(k, d), set(k, v).
    // =========================================================================
    const esc = s => String(s ?? '').replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
    // Motyw: układ ten sam, kolory wtyczki. Wtyczka ustawia `const RADAR_MOTYW = 'olx'` PRZED tym kodem (06.12: cała
    // wtyczka OLX w palecie OLX – Claude Design „Radar na OLX”, ekran 3); bez tego – ciemny motyw radaru.
    const FONT = "Inter,'Segoe UI',system-ui,-apple-system,sans-serif";
    const MOTYWY = {
      ciemny: { bg: '#12161D', chip: '#1A1F28', tile: '#12161D', line: '#262C37', line2: '#1F242D', text: '#EEF1F5', soft: '#C9D0DA',
                muted: '#98A2B3', acc: '#6E9BFF', ink: '#0B0E13', hi: '#6E9BFF', logo: '#1A1F28', good: '#34D399', bad: '#F87171',
                warn: '#FBBF24', warnTxt: '#FBBF24', spark: '#3A5A9E', badLine: 'rgba(248,113,113,.4)', goodLine: 'rgba(52,211,153,.35)',
                warnBg: 'rgba(251,191,36,.10)', warnLine: 'rgba(251,191,36,.35)', shadow: 'rgba(11,14,19,.30)', shadow2: 'rgba(11,14,19,.35)',
                head: "'Space Grotesk',Inter,'Segoe UI',system-ui,sans-serif", mono: "'JetBrains Mono',ui-monospace,Consolas,monospace", rad: 0,
                vKup: '#34D399', vKupBg: 'rgba(52,211,153,.16)', vKupInk: '#34D399', vNeg: '#FBBF24', vNegBg: 'rgba(251,191,36,.14)',
                vNegInk: '#FBBF24', vOdrBg: 'rgba(248,113,113,.14)' },
      olx: { bg: '#FFFFFF', chip: '#F2F4F5', tile: '#F2F4F5', line: '#D8DFE0', line2: '#E8EDEE', text: '#002F34', soft: '#2B4A4E',
             muted: '#5A7679', acc: '#002F34', ink: '#FFFFFF', hi: '#23E5DB', logo: '#002F34', good: '#0A7F78', bad: '#D93A1B',
             warn: '#FFCE32', warnTxt: '#8A6500', spark: '#23E5DB', badLine: 'rgba(217,58,27,.45)', goodLine: 'rgba(10,127,120,.35)',
             warnBg: '#FFF6D6', warnLine: '#FFCE32', shadow: 'rgba(0,47,52,.18)', shadow2: 'rgba(0,47,52,.22)',
             head: FONT, mono: FONT, rad: 4,
             vKup: '#23E5DB', vKupBg: '#CCF9F6', vKupInk: '#002F34', vNeg: '#FFCE32', vNegBg: '#FFF1C4', vNegInk: '#5C4300', vOdrBg: '#FDE3DD' } };
    const C = { ...MOTYWY[typeof RADAR_MOTYW === 'string' && MOTYWY[RADAR_MOTYW] ? RADAR_MOTYW : 'ciemny'] };
    C.amber = C.acc; C.blue = C.acc;
    const HEAD = C.head, MONO = C.mono;
    // OLX: kanciaste rogi jak na OLX (≤ 4 px), kółka (50%) bez zmian
    const skin = html => C.rad ? html.replace(/border-radius:(\d+)px/g, (m, n) => `border-radius:${Math.min(+n, C.rad)}px`) : html;
    const radar = (color, size = 20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" opacity="0.55"/><path d="M12 12 L18.5 5.5"/><circle cx="16" cy="9" r="1.4" fill="${color}" stroke="none"/></svg>`;
    const ICON = {
      close: '<path d="M6 6l12 12M18 6L6 18"/>', up: '<path d="M6 15l6-6 6 6"/>', down: '<path d="M6 9l6 6 6-6"/>',
      left: '<path d="M15 6l-6 6 6 6"/>', right: '<path d="M9 6l6 6-6 6"/>',
      refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5"/>', pause: '<path d="M9 5v14M15 5v14"/>', play: '<path d="M7 5l12 7-12 7z"/>',
      save: '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
      check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
      ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>' };
    const ic = (name, size = 16, sw = 2.2) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="flex:none">${ICON[name]}</svg>`;

    const hhmm = ms => ms ? new Date(ms).toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' }) : '–';
    const dayTime = ms => {
      if (!ms) return '–';
      const d = new Date(ms), today = new Date();
      return d.toDateString() === today.toDateString() ? hhmm(ms) : d.toLocaleString('pl-PL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    };
    const inMin = ms => { const m = Math.round((ms - now()) / 60e3); return m <= 0 ? 'teraz' : m < 60 ? `za ${m} min` : `za ${Math.floor(m / 60)} h ${m % 60} min`; };
    const dur = ms => { const m = Math.max(0, Math.round(ms / 60e3)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };
    const ago = ms => { const s = Math.round((now() - ms) / 1000); return s < 60 ? `${s} s temu` : `${Math.round(s / 60)} min temu`; };
    const age = ms => { const h = (now() - ms) / 3600e3; return h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} dni`; };
    const nf = n => (n == null ? '–' : Number(n).toLocaleString('pl-PL'));

    // drobne elementy
    const sec = t => `<div style="font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:${C.muted};margin:6px 0 2px">${t}</div>`;
    const card = (inner, extra = '') => `<div style="border:1px solid ${C.line};border-radius:16px;padding:12px 14px;${extra}">${inner}</div>`;
    const stat = (label, value, color = C.text) => `<div style="background:${C.tile};border-radius:12px;padding:10px 12px;min-width:0">` +
      `<div style="font-size:11.5px;color:${C.muted}">${label}</div><div style="font:600 15px ${MONO};color:${color};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px">${value}</div></div>`;
    const statOut = (label, value, color = C.text) => `<div style="background:${C.chip};border-radius:12px;padding:10px 12px;min-width:0">` +
      `<div style="font-size:11.5px;color:${C.muted}">${label}</div><div style="font:600 15px ${MONO};color:${color};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px">${value}</div></div>`;
    const smallBtn = (act, label, data = '', kind = '') => `<button type="button" data-act="${act}" ${data} style="min-height:32px;padding:0 12px;border-radius:10px;font:600 12.5px ${FONT};cursor:pointer;` +
      (kind === 'primary' ? `border:0;background:${C.acc};color:${C.ink}` : kind === 'warn' ? `border:0;background:${C.warn};color:#1A1204` :
       kind === 'danger' ? `border:1px solid ${C.badLine};background:none;color:${C.bad}` : `border:1px solid ${C.line};background:${C.chip};color:${C.text}`) + `">${label}</button>`;
    const evDot = k => k === 'bad' ? C.bad : k === 'warn' ? C.warn : k === 'good' ? C.good : C.muted;
    const spark = arr => {
      if (!arr || arr.length < 2) return '';
      const max = Math.max(1, ...arr.map(x => x.n));
      return `<span title="nowe oferty w ostatnich aktualizacjach" aria-hidden="true" style="display:inline-flex;align-items:flex-end;gap:2px;height:22px">` +
        arr.slice(-12).map(x => `<span style="width:4px;height:${Math.max(3, Math.round(x.n / max * 22))}px;background:${C.spark};border-radius:2px"></span>`).join('') + `</span>`;
    };
    // wiersz dziennika (Stan → „Ostatnie zdarzenia” i zakładka Dziennik)
    const logRow = (e, last, big) => `<div style="display:flex;gap:${big ? 12 : 10}px;padding:${big ? '7px 0' : '6px 4px'};${last ? '' : `border-bottom:1px solid ${C.line2};`}font-size:${big ? 12.5 : 12}px;line-height:1.45">` +
      `<span style="font-family:${MONO};color:${C.muted};flex:none">${dayTime(e.t)}</span><span style="width:6px;height:6px;border-radius:50%;background:${evDot(e.kind)};flex:none;margin-top:${big ? 7 : 6}px"></span>` +
      `<span style="color:${!big && e.kind === 'bad' ? C.bad : C.text};word-break:break-word">${esc(e.msg)}</span></div>`;
    // zakładka Dziennik (wspólna): filtr + lista + pobranie .txt (akcja 'dl')
    const tabLogHtml = (journal, filter) => {
      const j = journal.filter(e => filter === 'all' || (filter === 'bad' ? e.kind === 'bad' || e.kind === 'warn' : e.kind === 'good')).slice(-200).reverse();
      const f = (id, label) => `<button type="button" data-logf="${id}" style="min-height:32px;padding:0 12px;border-radius:99px;font:600 12.5px ${FONT};cursor:pointer;` +
        (filter === id ? `border:0;background:${C.text};color:${C.bg}` : `border:1px solid ${C.line};background:none;color:${C.muted}`) + `">${label}</button>`;
      return `<div style="display:flex;gap:6px;flex-wrap:wrap">${f('all', 'Wszystko')}${f('bad', 'Problemy')}${f('good', 'Wyniki')}<span style="flex:1"></span>${smallBtn('dl', 'Pobierz .txt')}</div>` +
        (j.length ? j.map((e, i) => logRow(e, i === j.length - 1, false)).join('') : `<div style="color:${C.muted}">Brak wpisów.</div>`);
    };
    const pobierzTxt = (journal, nazwa) => {
      const txt = journal.map(x => `${new Date(x.t).toISOString()} ${x.kind ? '[' + x.kind + '] ' : ''}${x.msg}`).join('\n');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([txt], { type: 'text/plain' }));
      a.download = `${nazwa}_${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.txt`;
      document.body.appendChild(a); a.click(); a.remove();
    };

    // o: { nazwa: 'Radar · OLX', krotka: 'OLX', prefix: 'olx', tabs: [[id, etykieta]], body(tab) -> html,
    //      footer() -> [[akcja, etykieta, rodzaj, ikona]], status() -> {dot, text, sub}, progress() -> % | null,
    //      uchwyt() -> {txt, color} (napis pod nazwą na zwiniętym uchwycie), onAction(button, akcja) (async ok),
    //      onTab(tab), onOpen(), zywy(tab) -> czy odświeżać co 2 s (nie przy formularzach) }
    function radarMenu(o) {
      const handle = document.createElement('button');
      handle.type = 'button';
      handle.setAttribute('aria-label', `Wysuń panel ${o.nazwa}`);
      handle.style.cssText = `position:fixed;left:0;top:50%;transform:translateY(-50%);z-index:2147483647;width:60px;padding:12px 0 10px;box-sizing:border-box;` +
        `background:${C.bg};color:${C.text};border:1px solid ${C.line};border-left:0;border-radius:0 ${C.rad ? 8 : 18}px ${C.rad ? 8 : 18}px 0;box-shadow:10px 10px 30px ${C.shadow};` +
        `display:flex;flex-direction:column;align-items:center;gap:10px;cursor:pointer;font:13px/1.45 ${FONT};-webkit-font-smoothing:antialiased`;
      const drawer = document.createElement('aside');
      drawer.setAttribute('role', 'dialog');
      drawer.setAttribute('aria-label', `Menu ${o.nazwa}`);
      drawer.style.cssText = `position:fixed;left:0;top:0;bottom:0;z-index:2147483647;width:420px;max-width:calc(100vw - 24px);box-sizing:border-box;` +
        `background:${C.bg};color:${C.text};border:1px solid ${C.line};border-left:0;border-radius:0 ${C.rad ? 0 : 22}px ${C.rad ? 0 : 22}px 0;box-shadow:24px 0 60px ${C.shadow2};` +
        `display:flex;flex-direction:column;overflow:hidden;font:13px/1.45 ${FONT};-webkit-font-smoothing:antialiased;` +
        'transform:translateX(-105%);visibility:hidden;transition:transform .25s ease,visibility .25s';
      document.body.appendChild(handle);
      document.body.appendChild(drawer);

      let open = false, timer = null;
      let tab = get(o.prefix + '_menu_tab', o.tabs[0][0]);
      if (!o.tabs.some(t => t[0] === tab)) tab = o.tabs[0][0];

      function toggle(v) {
        open = v == null ? !open : v;
        drawer.style.transform = open ? 'translateX(0)' : 'translateX(-105%)';
        drawer.style.visibility = open ? 'visible' : 'hidden';
        handle.style.display = open ? 'none' : 'flex';
        clearInterval(timer);
        if (open) {
          if (o.onOpen) o.onOpen();
          render();
          let n = 0;
          timer = setInterval(() => {
            if (++n % 8 === 0 && o.onOpen) o.onOpen();
            if (!o.zywy || o.zywy(tab)) render();
          }, 2000);
        } else paintBar();
      }

      function paintBar() {
        const st = o.status(), pct = o.progress(), u = o.uchwyt();
        handle.title = `${o.nazwa}: ${st.text}${st.sub ? ' – ' + st.sub : ''}`;
        handle.innerHTML = skin(
          `<span style="width:36px;height:36px;border-radius:50%;background:${C.chip};display:flex;align-items:center;justify-content:center">${radar(st.dot, 20)}</span>` +
          `<span style="font:700 12px ${HEAD};letter-spacing:.04em">${esc(o.krotka)}</span>` +
          (u && u.txt ? `<span style="font:600 12px ${MONO};color:${u.color || C.muted};max-width:56px;text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(u.txt)}</span>` : '') +
          (pct != null ? `<span style="width:4px;height:56px;border-radius:99px;background:${C.line};display:flex;flex-direction:column;justify-content:flex-end;overflow:hidden"><span style="width:4px;height:${pct}%;background:${C.hi};border-radius:99px"></span></span>` : '') +
          `<span style="color:${C.muted};display:flex">${ic('right', 18, 2.2)}</span>`);
      }

      function render() {
        paintBar();
        if (!open) return;
        const st = o.status();
        const tabBtn = ([id, label]) => `<button type="button" data-tab="${id}" ${tab === id ? 'aria-current="page"' : ''} style="min-height:36px;border:0;border-radius:10px;` +
          `background:${tab === id ? C.text : 'transparent'};color:${tab === id ? C.bg : C.muted};font:600 12.5px ${FONT};cursor:pointer">${label}</button>`;
        const btn = ([act, label, kind, icon, off]) => `<button type="button" data-act="${act}" ${off ? 'disabled' : ''} style="min-height:46px;border-radius:14px;font:${kind === 'primary' ? 700 : 600} 14px ${FONT};cursor:${off ? 'default' : 'pointer'};` +
          `display:flex;align-items:center;justify-content:center;gap:7px;opacity:${off ? .5 : 1};` +
          (kind === 'primary' ? `border:0;background:${C.acc};color:${C.ink}` : kind === 'ghost' ? `border:1px solid ${C.line};background:transparent;color:${C.text}` :
           `border:1px solid ${C.line};background:${C.chip};color:${C.text}`) + `">${icon ? ic(icon, 16, 2.2) : ''}${label}</button>`;
        const foot = o.footer();
        const cols = foot.length === 3 ? '1.3fr 1fr 1fr' : foot.length === 2 ? '1.3fr 1fr' : '1fr';
        const scroll = drawer.querySelector('[data-scroll]');
        const keepTop = scroll && tab === drawer.dataset.tab ? scroll.scrollTop : 0;
        drawer.dataset.tab = tab;
        const ver = typeof GM_info !== 'undefined' && GM_info.script ? GM_info.script.version : '';
        drawer.innerHTML = skin(
          `<div style="display:flex;align-items:center;gap:12px;padding:18px 12px 14px 18px">` +
          `<div style="width:40px;height:40px;border-radius:12px;background:${C.logo};display:flex;align-items:center;justify-content:center;flex:none">${radar(C.hi, 24)}</div>` +
          `<div style="flex:1;min-width:0"><div style="display:flex;align-items:center;gap:8px"><span style="font:700 17px ${HEAD};letter-spacing:-.01em">${esc(o.nazwa)}</span>` +
          (ver ? `<span style="font:11px ${MONO};color:${C.muted};border:1px solid ${C.line};border-radius:99px;padding:1px 8px">v${esc(ver)}</span>` : '') + `</div>` +
          `<div style="display:flex;align-items:center;gap:6px;margin-top:3px;font-size:12.5px;color:${C.muted};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">` +
          `<span style="width:8px;height:8px;border-radius:50%;background:${st.dot};box-shadow:0 0 0 3px ${st.dot}2e;flex:none"></span>${esc(st.text)}</div></div>` +
          `<button type="button" data-act="close" aria-label="Schowaj panel" title="Schowaj panel" style="width:44px;height:44px;border:0;border-radius:12px;background:transparent;color:${C.muted};cursor:pointer;display:flex;align-items:center;justify-content:center">${ic('left', 20, 2.2)}</button></div>` +
          `<div role="tablist" style="margin:0 16px;padding:4px;background:${C.chip};border-radius:14px;display:grid;grid-template-columns:repeat(${o.tabs.length},minmax(0,1fr));gap:2px">${o.tabs.map(tabBtn).join('')}</div>` +
          `<div data-scroll style="flex:1;overflow:auto;padding:16px;display:flex;flex-direction:column;gap:12px">${o.body(tab)}</div>` +
          `<div style="display:grid;grid-template-columns:${cols};gap:8px;padding:14px 16px 16px;border-top:1px solid ${C.line}">${foot.map(btn).join('')}</div>`);
        const sc = drawer.querySelector('[data-scroll]'); if (sc) sc.scrollTop = keepTop;
      }

      handle.onclick = () => toggle(true);
      drawer.addEventListener('click', async e => {
        const t = e.target.closest('button'); if (!t || t.disabled) return;
        if (t.dataset.tab) { tab = t.dataset.tab; set(o.prefix + '_menu_tab', tab); if (o.onTab) o.onTab(tab); return render(); }
        if (t.dataset.act === 'close') return toggle(false);
        await o.onAction(t, t.dataset.act);
        render();
      });
      setTimeout(paintBar, 0);
      return { render, paintBar, toggle, tab: () => tab };
    }
