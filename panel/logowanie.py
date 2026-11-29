"""Ekran PIN (28.11, projekt „Logowanie-PIN” w Claude Design).

Klawiatura działa w całości w przeglądarce (ramka st.iframe z dostępem do strony) – stukanie cyfr nie przeładowuje
Streamlita, więc nic się nie zacina. Po wpisaniu wszystkich cyfr skrypt przechodzi na adres z ?pin=…; sprawdza
serwer (app.py), PIN nie trafia do przeglądarki – ramka zna tylko liczbę cyfr.
"""
from __future__ import annotations

import json

STRONA_CSS = """<style>
[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="stHeader"],
[data-testid="stToolbar"],[data-testid="stDecoration"]{display:none !important}
[data-testid="stApp"]{background:#090C11 !important}
[data-testid="stMainBlockContainer"],.block-container{max-width:none !important;padding:0 !important}
[data-testid="stVerticalBlock"]{gap:0 !important}
.st-key-pinekran iframe{position:fixed !important;inset:0 !important;width:100vw !important;height:100vh !important;
  height:100dvh !important;max-width:none !important;border:0;z-index:999990;display:block}
.st-key-pin_wpis{position:fixed !important;left:-9999px !important;top:0;opacity:0;pointer-events:none}
</style>"""

HTML = r"""<!doctype html><html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap">
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%;background:#090C11;color:#EEF1F5;font-family:Inter,system-ui,sans-serif;overflow:hidden}
.bg{position:fixed;inset:0;pointer-events:none;
  background:radial-gradient(circle at 50% 38%,rgba(59,107,245,.20),transparent 42%),
  repeating-radial-gradient(circle at 50% 38%,transparent 0 119px,rgba(110,155,255,.07) 119px 120px)}
.sweep{position:fixed;left:50%;top:38%;width:1100px;height:1100px;margin:-550px 0 0 -550px;border-radius:50%;
  pointer-events:none;background:conic-gradient(from 0deg,rgba(110,155,255,.16),transparent 18%);
  animation:spin 7s linear infinite;-webkit-mask:radial-gradient(circle,#000 0 60%,transparent 70%)}
@keyframes spin{to{transform:rotate(360deg)}}
main{position:relative;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px;padding:24px}
.logo{width:64px;height:64px;border-radius:20px;display:grid;place-items:center;background:linear-gradient(160deg,#1B2440,#111725);
  border:1px solid rgba(110,155,255,.28);box-shadow:0 10px 40px rgba(59,107,245,.35)}
h1{margin:14px 0 4px;font:700 26px 'Space Grotesk',Inter,sans-serif;letter-spacing:-.02em;text-align:center}
.sub{margin:0;font-size:14px;color:#98A2B3;text-align:center;min-height:20px;transition:color .2s}
.sub.err{color:#F87171;font-weight:600}
.cells{display:flex;gap:12px}
.cell{width:52px;height:60px;border-radius:14px;border:1.5px solid #2A3140;background:rgba(255,255,255,.03);
  display:grid;place-items:center;transition:border-color .15s,background .15s,transform .15s}
.cell i{width:12px;height:12px;border-radius:50%;background:#EEF1F5;transform:scale(0);transition:transform .15s}
.cell.on{border-color:#6E9BFF;background:rgba(110,155,255,.10)}.cell.on i{transform:scale(1)}
.cell.cur{border-color:#6E9BFF;box-shadow:0 0 0 4px rgba(110,155,255,.15)}
.cells.err .cell{border-color:#F87171;background:rgba(248,113,113,.08)}.cells.err i{background:#F87171}
.cells.ok .cell{border-color:#34D399;background:rgba(52,211,153,.10)}.cells.ok i{background:#34D399}
.shake{animation:sh .42s}
@keyframes sh{20%,60%{transform:translateX(-9px)}40%,80%{transform:translateX(9px)}}
.pad{display:grid;grid-template-columns:repeat(3,74px);gap:14px 22px}
.pad button{width:74px;height:74px;border-radius:50%;border:1px solid #232A36;background:rgba(255,255,255,.045);color:#EEF1F5;
  font:500 28px 'Space Grotesk',Inter,sans-serif;cursor:pointer;transition:background .12s,transform .08s,border-color .12s;
  display:grid;place-items:center;touch-action:manipulation}
.pad button:hover{background:rgba(110,155,255,.12);border-color:rgba(110,155,255,.5)}
.pad button:active,.pad button.hit{transform:scale(.92);background:rgba(110,155,255,.26)}
.pad button.ghost{background:transparent;border-color:transparent;color:#98A2B3;font-size:22px}
.pad button:disabled{opacity:.35;cursor:not-allowed}
.foot{font-size:12.5px;color:#98A2B3;text-align:center}   /* PIN-01: 7,6:1 (było #6B7485 – 4,2:1) */
@media (max-height:640px){main{gap:16px}.pad{gap:10px 18px}.pad button{width:64px;height:64px;font-size:24px}}
</style></head><body>
<div class="bg"></div><div class="sweep"></div>
<main>
  <div style="display:flex;flex-direction:column;align-items:center">
    <div class="logo"><svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#6E9BFF" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" opacity=".55"/><path d="M12 12 L18.5 5.5"/><circle cx="16" cy="9" r="1.4" fill="#6E9BFF" stroke="none"/></svg></div>
    <h1>Radar OLX</h1>
    <p class="sub" id="sub">Wpisz kod zespołu</p>
  </div>
  <div class="cells" id="cells"></div>
  <div class="pad" id="pad"></div>
  <div class="foot">Kod wpisujesz tylko raz na tym urządzeniu</div>
</main>
<script>
(function(){
var N=__N__, BLAD=__BLAD__, ZABLOK=__ZABLOK__, v="";
var cells=document.getElementById('cells'), pad=document.getElementById('pad'), sub=document.getElementById('sub');
for(var i=0;i<N;i++){var c=document.createElement('div');c.className='cell';c.appendChild(document.createElement('i'));cells.appendChild(c);}
var keys=['1','2','3','4','5','6','7','8','9','','0','⌫'];
keys.forEach(function(k){var b=document.createElement('button');b.type='button';b.textContent=k;
  if(!k){b.className='ghost';b.disabled=true;b.style.visibility='hidden';}
  else if(k==='⌫'){b.className='ghost';b.setAttribute('aria-label','Cofnij');}
  b.dataset.k=k; if(ZABLOK&&k) b.disabled=true; pad.appendChild(b);});
function draw(){Array.prototype.forEach.call(cells.children,function(c,i){c.classList.toggle('on',i<v.length);c.classList.toggle('cur',i===v.length);});}
function go(){cells.classList.add('ok');sub.classList.remove('err');sub.textContent='Sprawdzam…';
  /* wpis do ukrytego pola Streamlit na stronie (ramka ma dostęp do strony) – bez przeładowania */
  var ok=false;try{var w=window.parent,el=w.document.querySelector('.st-key-pin_wpis input');
    if(el){var set=Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set;
      el.focus();set.call(el,v);el.dispatchEvent(new w.Event('input',{bubbles:true}));
      el.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true}));
      el.blur();ok=true;}}catch(e){}
  setTimeout(function(){if(document.body){v='';cells.classList.remove('ok');draw();sub.textContent=ok?
    'Nie udało się sprawdzić – wpisz jeszcze raz':'Odśwież stronę i wpisz kod jeszcze raz';sub.classList.add('err');}},8000);}
function press(k){if(ZABLOK||cells.classList.contains('ok'))return;
  if(cells.classList.contains('err')){cells.classList.remove('err');}
  if(k==='⌫'){v=v.slice(0,-1);}else if(/^\d$/.test(k)&&v.length<N){v+=k;}
  draw(); if(v.length===N) setTimeout(go,120);}
pad.addEventListener('click',function(e){var b=e.target.closest('button');if(b&&!b.disabled)press(b.dataset.k);});
function key(e){var k=e.key==='Backspace'?'⌫':e.key;if(/^\d$/.test(k)||k==='⌫'){e.preventDefault();press(k);
  var b=pad.querySelector('[data-k="'+k+'"]');if(b){b.classList.add('hit');setTimeout(function(){b.classList.remove('hit')},110);}}}
document.addEventListener('keydown',key);try{window.parent.document.addEventListener('keydown',key);}catch(e){}
if(BLAD){sub.textContent=BLAD;sub.classList.add('err');cells.classList.add('err');cells.classList.add('shake');}
draw();
})();
</script></body></html>"""


def strona(n: int, blad: str = "", zablokowane: bool = False, proba: int = 0) -> str:
    """proba – numer próby, żeby ramka odświeżyła się także przy tym samym komunikacie."""
    return (f"<!-- {proba} -->" + HTML.replace("__N__", str(int(n))).replace("__BLAD__", json.dumps(blad))
            .replace("__ZABLOK__", "true" if zablokowane else "false"))
