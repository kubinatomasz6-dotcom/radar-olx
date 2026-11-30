"""Galeria zdjęć oferty (Podgląd): duże zdjęcie z rozmytym tłem, strzałki, licznik, miniatury, klawiatura i przesuwanie
palcem; klik = pełny ekran nad całym panelem (lightbox w dokumencie strony – ramka st.iframe jest same-origin) z
powiększeniem kliknięciem i przesuwaniem. Bez zewnętrznych bibliotek.

Użycie: st.iframe(galeria.html(urls_duze, urls_male, urls_pelne, tytul, ciemny))   (wysokość dopasowuje się sama)
"""
from __future__ import annotations

import json

_JASNY = {"bg": "#F3F5F8", "line": "#E3E7EE", "ink": "#0F172A", "muted": "#4B5363", "acc": "#2A58D6",
          "btn": "rgba(255,255,255,.92)", "btnink": "#0F172A"}
_CIEMNY = {"bg": "#161B22", "line": "#2A3140", "ink": "#E6EAF2", "muted": "#A9B2C1", "acc": "#6E9BFF",
           "btn": "rgba(22,27,34,.88)", "btnink": "#E6EAF2"}

_SZABLON = r"""<!doctype html><html><head><meta charset="utf-8"><style>
:root{--bg:__bg__;--line:__line__;--ink:__ink__;--muted:__muted__;--acc:__acc__;--btn:__btn__;--btnink:__btnink__}
*{box-sizing:border-box}html,body{margin:0;padding:0;background:transparent;font-family:Inter,system-ui,-apple-system,
"Segoe UI",Roboto,sans-serif;color:var(--ink)}
.g{display:flex;flex-direction:column;gap:10px;user-select:none;-webkit-user-select:none}
.st{position:relative;aspect-ratio:4/3;border-radius:18px;overflow:hidden;background:var(--bg);
  border:1px solid var(--line);cursor:zoom-in;outline:none}
.st:focus-visible{box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 45%,transparent)}
.bd{position:absolute;inset:-24px;background-size:cover;background-position:center;filter:blur(22px) saturate(1.15);
  opacity:.45;transform:scale(1.08);transition:background-image .25s}
.im{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;transition:opacity .22s ease;opacity:0}
.im.on{opacity:1}
.ar{position:absolute;top:50%;transform:translateY(-50%);width:42px;height:42px;border-radius:50%;border:0;
  background:var(--btn);color:var(--btnink);box-shadow:0 4px 14px rgba(0,0,0,.18);cursor:pointer;display:flex;
  align-items:center;justify-content:center;opacity:0;transition:opacity .18s,transform .18s;z-index:2}
.ar svg{width:20px;height:20px}.ar.l{left:12px}.ar.r{right:12px}
.st:hover .ar,.st:focus-within .ar{opacity:1}.ar:hover{transform:translateY(-50%) scale(1.06)}
.pill{position:absolute;z-index:2;padding:5px 10px;border-radius:999px;background:rgba(10,12,16,.62);color:#fff;
  font-size:12px;font-weight:600;letter-spacing:.02em;backdrop-filter:blur(6px)}
.cnt{left:12px;bottom:12px}.hint{right:12px;bottom:12px;opacity:0;transition:opacity .18s;display:flex;gap:6px;
  align-items:center}.st:hover .hint{opacity:1}
.fs{position:absolute;top:12px;right:12px;z-index:2;width:38px;height:38px;border-radius:12px;border:0;cursor:pointer;
  background:var(--btn);color:var(--btnink);box-shadow:0 4px 14px rgba(0,0,0,.18);display:flex;align-items:center;
  justify-content:center}.fs svg{width:18px;height:18px}
.th{display:flex;gap:8px;overflow-x:auto;padding:2px 2px 6px;scroll-snap-type:x proximity;scrollbar-width:thin}
.t{flex:0 0 auto;width:76px;height:57px;border-radius:11px;overflow:hidden;border:2px solid transparent;padding:0;
  cursor:pointer;background:var(--bg);opacity:.62;transition:opacity .15s,border-color .15s,transform .15s;
  scroll-snap-align:center}
.t img{width:100%;height:100%;object-fit:cover;display:block}.t:hover{opacity:.95}
.t.on{opacity:1;border-color:var(--acc)}
.brak{aspect-ratio:4/3;border-radius:18px;background:var(--bg);border:1px dashed var(--line);display:flex;
  flex-direction:column;gap:8px;align-items:center;justify-content:center;color:var(--muted);font-size:14px}
@media (hover:none){.ar{opacity:1}.hint{display:none}}
</style></head><body>
<div class="g" id="g"></div>
<script>
(function(){
var D=__DANE__;var g=document.getElementById('g');var n=D.duze.length,i=0;
var ic={l:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>',
r:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l6-6-6-6"/></svg>',
fs:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3"/></svg>',
zm:'<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6"/></svg>'};
if(!n){g.innerHTML='<div class="brak"><div style="font-size:30px">📷</div>Brak zdjęć w ogłoszeniu</div>';return;}
var h='<div class="st" id="st" tabindex="0" aria-label="Zdjęcia oferty – strzałki zmieniają zdjęcie, Enter powiększa">'
+'<div class="bd" id="bd"></div><img class="im on" id="im" alt="">'
+(n>1?'<button class="ar l" id="pv" aria-label="Poprzednie">'+ic.l+'</button><button class="ar r" id="nx" aria-label="Następne">'+ic.r+'</button>':'')
+'<button class="fs" id="fs" aria-label="Pełny ekran" title="Pełny ekran">'+ic.fs+'</button>'
+'<span class="pill cnt" id="cnt"></span><span class="pill hint">'+ic.zm+'kliknij, aby powiększyć</span></div>';
if(n>1){h+='<div class="th" id="th">';for(var k=0;k<n;k++){h+='<button class="t" data-i="'+k+'" aria-label="Zdjęcie '+(k+1)+'"><img loading="lazy" src="'+D.male[k]+'" alt=""></button>';}h+='</div>';}
g.innerHTML=h;
var st=document.getElementById('st'),im=document.getElementById('im'),bd=document.getElementById('bd'),cnt=document.getElementById('cnt'),th=document.getElementById('th');
var cache={};function pre(k){k=(k+n)%n;if(!cache[k]){var x=new Image();x.src=D.duze[k];cache[k]=x;}}
function show(k,anim){i=(k+n)%n;var src=D.duze[i];
 if(anim){im.classList.remove('on');setTimeout(function(){im.src=src;},90);}else{im.src=src;}
 bd.style.backgroundImage='url("'+src+'")';cnt.textContent=(i+1)+' / '+n;
 if(th){var ts=th.querySelectorAll('.t');for(var q=0;q<ts.length;q++){ts[q].classList.toggle('on',q===i);}
  var a=ts[i];if(a){th.scrollTo({left:a.offsetLeft-th.clientWidth/2+a.clientWidth/2,behavior:'smooth'});}}
 pre(i+1);pre(i-1);}
im.onload=function(){im.classList.add('on');};
function go(d){if(n>1)show(i+d,true);}
if(n>1){document.getElementById('pv').onclick=function(e){e.stopPropagation();go(-1);};
 document.getElementById('nx').onclick=function(e){e.stopPropagation();go(1);};
 th.addEventListener('click',function(e){var b=e.target.closest('.t');if(b){show(+b.dataset.i,true);}});}
document.getElementById('fs').onclick=function(e){e.stopPropagation();lb(i);};
st.addEventListener('click',function(){lb(i);});
st.addEventListener('keydown',function(e){if(e.key==='ArrowLeft'){go(-1);e.preventDefault();}
 else if(e.key==='ArrowRight'){go(1);e.preventDefault();}else if(e.key==='Enter'||e.key===' '){lb(i);e.preventDefault();}});
var x0=null;st.addEventListener('touchstart',function(e){x0=e.touches[0].clientX;},{passive:true});
st.addEventListener('touchend',function(e){if(x0===null)return;var dx=e.changedTouches[0].clientX-x0;x0=null;
 if(Math.abs(dx)>40){go(dx<0?1:-1);}},{passive:true});
show(0,false);

/* ---------- pełny ekran nad całym panelem (dokument strony; zapas: nowa karta) ---------- */
function lb(start){var P;try{P=window.parent.document;if(!P||!P.body)throw 0;}catch(err){window.open(D.pelne[start],'_blank','noopener');return;}
 var old=P.getElementById('radar-lb');if(old)old.remove();
 var css='#radar-lb{position:fixed;inset:0;z-index:2147483000;background:rgba(6,8,12,.94);display:flex;flex-direction:column;'
 +'font-family:Inter,system-ui,sans-serif;color:#fff;animation:rlbIn .18s ease}'
 +'@keyframes rlbIn{from{opacity:0}to{opacity:1}}'
 +'#radar-lb .top{display:flex;align-items:center;gap:12px;padding:14px 18px;font-size:14px}'
 +'#radar-lb .ti{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:.85}'
 +'#radar-lb .b{border:0;border-radius:12px;background:rgba(255,255,255,.12);color:#fff;height:40px;min-width:40px;'
 +'padding:0 12px;cursor:pointer;font-size:14px;display:flex;align-items:center;gap:6px;text-decoration:none}'
 +'#radar-lb .b:hover{background:rgba(255,255,255,.22)}'
 +'#radar-lb .stg{flex:1;position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;cursor:zoom-in}'
 +'#radar-lb .stg.z{cursor:grab}#radar-lb .stg img{max-width:94vw;max-height:100%;object-fit:contain;transition:transform .2s ease;'
 +'will-change:transform;user-select:none;-webkit-user-drag:none}'
 +'#radar-lb .ar{position:absolute;top:50%;transform:translateY(-50%);width:52px;height:52px;border-radius:50%;border:0;'
 +'background:rgba(255,255,255,.14);color:#fff;font-size:26px;cursor:pointer;z-index:3}'
 +'#radar-lb .ar:hover{background:rgba(255,255,255,.26)}#radar-lb .ar.l{left:18px}#radar-lb .ar.r{right:18px}'
 +'#radar-lb .ths{display:flex;gap:8px;justify-content:center;padding:12px 16px 18px;overflow-x:auto}'
 +'#radar-lb .ths img{width:64px;height:48px;object-fit:cover;border-radius:9px;opacity:.5;cursor:pointer;border:2px solid transparent}'
 +'#radar-lb .ths img.on{opacity:1;border-color:#fff}'
 +'@media (max-width:640px){#radar-lb .ar{width:42px;height:42px;font-size:22px}#radar-lb .ths img{width:52px;height:39px}}';
 var w=P.createElement('div');w.id='radar-lb';w.setAttribute('role','dialog');w.setAttribute('aria-label','Zdjęcia oferty');
 var thumbs='';for(var k=0;k<n;k++){thumbs+='<img data-i="'+k+'" src="'+D.male[k]+'" alt="">';}
 w.innerHTML='<style>'+css+'</style><div class="top"><span class="ti"></span><span class="c"></span>'
 +'<a class="b o" target="_blank" rel="noopener" title="Oryginał w nowej karcie">Oryginał ↗</a>'
 +'<button class="b x" aria-label="Zamknij (Esc)" title="Zamknij (Esc)">✕</button></div>'
 +'<div class="stg"><img alt=""></div>'+(n>1?'<button class="ar l" aria-label="Poprzednie">‹</button><button class="ar r" aria-label="Następne">›</button>':'')
 +(n>1?'<div class="ths">'+thumbs+'</div>':'');
 P.body.appendChild(w);var ov=P.body.style.overflow;P.body.style.overflow='hidden';
 w.querySelector('.ti').textContent=D.tytul;
 var j=start,z=false,stg=w.querySelector('.stg'),img=stg.querySelector('img'),c=w.querySelector('.c'),o=w.querySelector('.o');
 function set(k){j=(k+n)%n;z=false;stg.classList.remove('z');img.style.transform='';img.src=D.pelne[j];
  c.textContent=(j+1)+' / '+n;o.href=D.pelne[j];
  var ts=w.querySelectorAll('.ths img');for(var q=0;q<ts.length;q++){ts[q].classList.toggle('on',q===j);}
  var a=ts[j];if(a&&a.scrollIntoView){a.scrollIntoView({block:'nearest',inline:'center'});}}
 function close(){w.remove();P.body.style.overflow=ov;P.removeEventListener('keydown',key,true);show(j,false);try{st.focus();}catch(e){}}
 function key(e){if(e.key==='Escape'){close();e.preventDefault();e.stopPropagation();}
  else if(e.key==='ArrowLeft'&&n>1){set(j-1);e.preventDefault();e.stopPropagation();}
  else if(e.key==='ArrowRight'&&n>1){set(j+1);e.preventDefault();e.stopPropagation();}}
 P.addEventListener('keydown',key,true);
 w.querySelector('.x').onclick=close;
 if(n>1){w.querySelector('.ar.l').onclick=function(){set(j-1);};w.querySelector('.ar.r').onclick=function(){set(j+1);};
  w.querySelector('.ths').addEventListener('click',function(e){if(e.target.dataset&&e.target.dataset.i!==undefined)set(+e.target.dataset.i);});}
 stg.addEventListener('click',function(e){if(e.target!==img){close();return;}
  if(!z){var r=img.getBoundingClientRect();img.style.transformOrigin=((e.clientX-r.left)/r.width*100)+'% '+((e.clientY-r.top)/r.height*100)+'%';
   img.style.transform='scale(2.2)';z=true;stg.classList.add('z');}else{img.style.transform='';z=false;stg.classList.remove('z');}});
 stg.addEventListener('mousemove',function(e){if(!z)return;var r=stg.getBoundingClientRect();
  img.style.transformOrigin=((e.clientX-r.left)/r.width*100)+'% '+((e.clientY-r.top)/r.height*100)+'%';});
 var tx=null;stg.addEventListener('touchstart',function(e){tx=e.touches.length===1?e.touches[0].clientX:null;},{passive:true});
 stg.addEventListener('touchend',function(e){if(tx===null||z)return;var dx=e.changedTouches[0].clientX-tx;tx=null;
  if(Math.abs(dx)>50&&n>1){set(dx<0?j+1:j-1);}},{passive:true});
 set(start);}
})();
</script></body></html>"""


def html(duze: list[str], male: list[str], pelne: list[str], tytul: str = "", ciemny: bool = False) -> str:
    """Gotowy dokument galerii (dla st.iframe). Listy adresów muszą mieć tę samą długość."""
    kol = _CIEMNY if ciemny else _JASNY
    dane = json.dumps({"duze": duze, "male": male, "pelne": pelne, "tytul": tytul or ""}, ensure_ascii=False)
    dane = dane.replace("</", "<\\/")                   # tytuł / adres nie zamknie znacznika script
    out = _SZABLON.replace("__DANE__", dane)
    for k, v in kol.items():
        out = out.replace(f"__{k}__", v)
    return out
