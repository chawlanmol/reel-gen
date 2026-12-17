#!/usr/bin/env python3
"""Build the interactive storyboard page from plan.json.

One card per shot with a real frame, and controls to keep/remove, reorder, change length in beats,
speed, motion, look and the transition into the next shot, plus the on-screen title. "Copy plan"
gives back the edited plan as JSON, which is saved over plan.json before rendering.

usage: storyboard.py plan.json --work WORK --out storyboard.html
"""
import argparse, base64, hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import probe, canvas_filter, look_filter, source_stats, dims, brand, load, run, HWDEC

def b64(p): return "data:image/jpeg;base64," + base64.b64encode(open(p, "rb").read()).decode()

def thumb(s, info, beat, work, w, h, name, plan):
    lk = s.get("look", "calm")
    look = look_filter(lk, plan, source_stats(s["file"], float(s.get("in", 0)), info, float(s.get("fx", .5)), float(s.get("fy", .5)))
                       if lk == "reference" else None)
    if info["photo"]: t = 0
    else:
        t = float(s.get("in", 0)) + float(s.get("beats", 1)) * beat * float(s.get("speed", 1)) / 2
        t = min(max(0.0, t), max(0.0, info["duration"] - 0.05))
    key = hashlib.md5(f"{s['file']}|{t:.3f}|{s.get('fx', .5)}|{s.get('fy', .5)}|{look}|{w}".encode()).hexdigest()[:12]
    out = os.path.join(work, "thumbs", f"{name}_{key}.jpg")
    if not os.path.exists(out):
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y"] + ([] if info["photo"] else HWDEC + ["-ss", f"{t:.3f}"]) + \
               ["-i", s["file"], "-frames:v", "1", "-vf", f"{canvas_filter(info, w, h, float(s.get('fx', .5)), float(s.get('fy', .5)))},{look}", "-q:v", "3", out]
        run(args)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan"); ap.add_argument("--work", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    plan = load(a.plan); beat = float(plan.get("beat", 0.857))
    W, H = dims(plan)[:2]
    tw, th = 360, round(360 * H / W / 2) * 2
    os.makedirs(os.path.join(a.work, "thumbs"), exist_ok=True)
    infos, cards = {}, []
    missing = [s for s in plan["shots"] if not os.path.exists(s["file"])]
    for s in missing:
        print(f"skipped {s.get('label', s['id'])}: {s['file']} no longer exists" + (" (it is IN THE REEL)" if s.get("keep", True) else ""))
    plan["shots"] = [s for s in plan["shots"] if os.path.exists(s["file"])]
    for s in plan["shots"]:
        if s["file"] not in infos: infos[s["file"]] = probe(s["file"])
        info = infos[s["file"]]
        p = thumb(s, info, beat, a.work, tw, th, "t", plan)
        c = {k: v for k, v in s.items()}
        c.update(img=b64(p) if os.path.exists(p) else "", src=os.path.basename(s["file"]), photo=info["photo"],
                 srcfps=info["fps"], srcdur=round(info["duration"], 2))
        cards.append(c)
    # title preview on the first kept shot
    first = next((s for s in plan["shots"] if s.get("keep", True)), plan["shots"][0])
    big = thumb(first, infos[first["file"]], beat, a.work, W, H, "big", plan)
    mock = big
    t = plan.get("title") or {}
    if (t.get("line1") or t.get("line2")) and os.path.exists(big):
        import title as T
        from PIL import Image
        ov = T.make(t.get("line1", ""), t.get("line2", ""), t.get("pos", "top"), W, H, brand(plan).get("title"))
        mock = os.path.join(a.work, "thumbs", "mock.jpg")
        Image.alpha_composite(Image.open(big).convert("RGBA"), ov).convert("RGB").resize((W // 2, H // 2)).save(mock, quality=86)
    clean = {k: v for k, v in plan.items() if k != "shots"}
    clean["shots"] = [{k: v for k, v in s.items()} for s in plan["shots"]]
    h = hashlib.md5(json.dumps(clean, sort_keys=True).encode()).hexdigest()[:10]
    data = {k: v for k, v in plan.items() if k != "shots"}; data["shots"] = cards
    html = TEMPLATE.replace("__DATA__", json.dumps(data).replace("</", "<\\/")).replace("__HASH__", h) \
                   .replace("__MOCK__", b64(mock) if os.path.exists(mock) else "") \
                   .replace("__TITLE__", (plan.get("project") or "Reel") + " storyboard") \
                   .replace("__LUT__", "true" if brand(plan).get("lut") else "false") \
                   .replace("__ASPECT__", f"{W}/{H}")
    with open(a.out, "w") as f: f.write(html)
    print(f"wrote {a.out} ({len(html) // 1024} KB, {len(cards)} shots)")

TEMPLATE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<meta name="claude:search" content="An interactive storyboard for a short vertical video reel. Each shot has a real frame with controls to keep or remove it, move it, set its length in beats, speed, motion, colour look and the transition into the next shot, plus the on-screen title. The edited plan is copied back as text. Looks like a soft blush production board with phone-shaped previews.">
<link href="https://fonts.googleapis.com/css2?family=Great+Vibes&family=Poppins:wght@400;600;700&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#141012);--ink:light-dark(#2a1a1c,#f6e9e6);--band:light-dark(#f4d8d2,#33202a);--soft:light-dark(#fbf1ee,#211619);--acc:light-dark(#a8264f,#ff86a8);--line:light-dark(#ead8d3,#3d2a30)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Poppins,system-ui,sans-serif;overflow-x:clip}
.band{padding:clamp(24px,4vw,52px) max(5vw,16px)}.wrap{max-width:1240px;margin:0 auto}
h1,h2{font-weight:700;line-height:1.05;margin:0 0 12px}h1{font-size:clamp(30px,5vw,48px)}h2{font-size:clamp(22px,3vw,30px)}
button,select,input{font:16px Poppins,sans-serif;color:var(--ink)}
button{min-height:44px;padding:0 16px;border-radius:999px;border:2px solid var(--ink);background:transparent;cursor:pointer;font-weight:600}
select,input[type=text],input[type=number]{min-height:44px;border-radius:10px;border:2px solid var(--line);background:var(--bg);padding:0 10px;width:100%}
:focus-visible{outline:3px solid var(--acc);outline-offset:2px}
.cap{font-size:14px;opacity:.78;margin:0}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style></head><body>

<style>
.hero{background:var(--band)}.hero .wrap{display:grid;grid-template-columns:minmax(0,300px) minmax(0,1fr);gap:clamp(18px,4vw,52px);align-items:center}
.phone{border-radius:26px;overflow:hidden;border:6px solid var(--ink);aspect-ratio:__ASPECT__;background:#000}.phone img{width:100%;height:100%;object-fit:cover;display:block}
.script{font-family:"Great Vibes",cursive;font-weight:400;color:var(--acc);font-size:1.3em}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;margin-top:18px}.facts div{border-top:2px solid var(--ink);padding-top:6px}.facts b{display:block;font-size:24px}
@media(max-width:680px){.hero .wrap{grid-template-columns:minmax(0,1fr)}.phone{max-width:240px;margin:0 auto}}
</style>
<section class="band hero"><div class="wrap">
<div class="phone"><img src="__MOCK__" alt="Opening frame with the title"></div>
<div><h1 id="pt"></h1>
<p>Shots were picked and ordered automatically from your footage, cut on the song's beats. Change anything below: keep or remove shots (spares at the end are ready to add back), move them, set each one's length in beats, speed, motion, look, sound and the transition into the next shot. Your edits stay in this browser. When you're happy, press <b>Copy plan</b> at the bottom and paste it into the chat, and the video gets made from exactly this.</p>
<div class="facts"><div><b id="fLen"></b><span class="cap">length</span></div><div><b id="fN"></b><span class="cap">shots in</span></div><div><b id="fBeat"></b><span class="cap">per beat</span></div></div>
</div></div></section>

<style>
.tl{display:flex;height:44px;border-radius:10px;overflow:hidden;border:2px solid var(--ink)}
.tl div{display:grid;place-items:center;font:600 13px Poppins;color:#fff;border-right:1px solid rgba(255,255,255,.45)}
.tl div:nth-child(odd){background:var(--acc)}.tl div:nth-child(even){background:#6b3a48}
.tl .slow{background-image:repeating-linear-gradient(45deg,rgba(255,255,255,.18) 0 6px,transparent 6px 12px)}
.set{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:14px;margin-top:18px}
label.f{display:block;font-size:14px;font-weight:600}
</style>
<section class="band"><div class="wrap">
<h2>Timeline and title</h2>
<p class="cap">Each block is one shot, wider blocks last longer, striped ones are slowed down. Cuts follow the song's real beats; changing seconds per beat switches to a steady grid.</p>
<div class="tl" id="tl" style="margin-top:10px"></div>
<div class="set">
<label class="f">Title, line 1<input type="text" id="l1"></label>
<label class="f">Title, line 2 (script)<input type="text" id="l2"></label>
<label class="f">Title position<select id="pos"><option value="top">Top</option><option value="bottom">Bottom</option></select></label>
<label class="f">Seconds per beat<input type="number" id="beat" step="0.001" min="0.2" max="3"></label>
<label class="f">Quality<select id="quality"><option value="draft">Draft, 1080p (fast)</option><option value="4k">4K, 10-bit (final)</option></select></label>
<label class="f">Film finish<select id="finish"><option value="none">None</option><option value="film">Film (warm, grain, halation)</option><option value="soft">Soft (cafe mocha, bloom)</option><option value="punchy">Punchy (teal-orange)</option><option value="clean">Clean (light grain)</option></select></label>
</div></div></section>

<style>
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:18px}
.card{background:var(--soft);border-radius:16px;padding:10px;display:flex;flex-direction:column;gap:8px}
.card img{width:100%;aspect-ratio:__ASPECT__;object-fit:cover;border-radius:10px;display:block}
.card h3{font-size:16px;margin:0;line-height:1.25}.meta{font-size:13px;opacity:.8}
.num{font-weight:700;color:var(--acc)}.card.off{opacity:.45}.card.off img{filter:grayscale(1)}
.row{display:flex;gap:8px;flex-wrap:wrap}.row button{flex:1}
.ctl{display:grid;grid-template-columns:1fr 1fr;gap:8px}.ctl label{font-size:12px;font-weight:600}
.ctl select{min-height:40px;font-size:15px}
</style>
<section class="band" style="padding-top:0"><div class="wrap">
<h2>Shots</h2>
<div class="grid" id="grid"></div>
</div></section>

<style>
.out{background:var(--band)}pre{background:var(--bg);border-radius:12px;padding:14px;white-space:pre-wrap;font:13px/1.5 ui-monospace,Menlo,monospace;max-height:320px;overflow:auto}
.msg{font-size:14px;color:var(--acc);min-height:1.4em}
</style>
<section class="band out"><div class="wrap">
<h2>Ready? Copy your plan</h2>
<div class="row" style="max-width:560px"><button id="copy" style="background:var(--ink);color:var(--bg)">Copy plan</button><button id="reset">Undo all my changes</button></div>
<p class="msg" id="msg"></p>
<details><summary>Show the plan text</summary><pre id="json"></pre></details>
</div></section>

<script>
{
const P=__DATA__, KEY='reelgen:__HASH__';
const B={beats:[0.25,0.5,0.75,1,1.25,1.5,2,2.5,3,3.5,4,6,8],speed:[0.5,0.6,0.75,0.8,1,1.25,1.5,2],motion:['push-in','push-out','static','pan-left','pan-right'],look:['reference','calm','natural','warm','cool','bw','lut:film-warm','lut:teal-orange','lut:cafe-mocha','lut:bleach'].concat(__LUT__?['brand']:[]),transition:['cut','dissolve','flash','dip','zoom-blur','whip-left','whip-right','whip-up','whip-down','slide-left','slide-right','zoom','blur'],audio:['mute','original'],ramp:['none','slow-mid','ramp-in','ramp-out','hit'],subject:['none','bg-blur','color-pop'],overlay:['none','light-leak','flare','steam','snow','dust','bokeh']};
const $=id=>document.getElementById(id);
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clone=o=>JSON.parse(JSON.stringify(o));
let S;try{S=JSON.parse(localStorage.getItem(KEY)||'null')}catch(e){S=null}
if(!S)S=clone(P);
for(const s of S.shots){delete s.img;s.keep=s.keep!==false;s.beats=+s.beats||1;s.speed=+s.speed||1;s.motion=s.motion||'push-in';s.look=s.look||'calm';s.transition=s.transition||'cut';s.audio=s.audio||'mute';s.ramp=s.ramp||'none';s.subject=s.subject||'none';s.overlay=s.overlay||'none';s.note=s.note||''}
S.title=S.title||{};
const store=()=>{try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}};
const sel=(f,i,v,dis)=>'<select data-f="'+f+'" data-i="'+i+'"'+(dis?' disabled':'')+'>'+(B[f].map(String).includes(String(v))||!v?B[f]:B[f].concat([v]).sort((x,y)=>typeof x==='number'?x-y:0)).map(o=>'<option'+(String(o)===String(v)?' selected':'')+'>'+o+'</option>').join('')+'</select>';
function render(){
  const beat=+S.beat||0.857,k=S.shots.filter(s=>s.keep);let t=0,n=0;const tot=k.reduce((a,s)=>a+s.beats*beat,0);
  $('pt').innerHTML=esc(S.project||'Reel')+' <span class="script">storyboard</span>';
  $('fLen').textContent=tot.toFixed(1)+' s';$('fN').textContent=k.length;$('fBeat').textContent=beat.toFixed(3)+' s';
  $('tl').innerHTML=k.map((s,j)=>'<div class="'+(s.speed<1?'slow':'')+'" style="width:'+(s.beats*beat/tot*100)+'%" title="'+esc(s.label)+'">'+(j+1)+'</div>').join('');
  $('grid').innerHTML=S.shots.map((s,i)=>{let head;if(s.keep){n++;head='<span class="num">'+n+'</span> · '+t.toFixed(2)+'–'+(t+s.beats*beat).toFixed(2)+' s';t+=s.beats*beat}else head='<span class="num">out</span>';
    return '<article class="card'+(s.keep?'':' off')+'"><img src="'+(P.shots.find(p=>p.id===s.id)||{}).img+'" alt="'+esc(s.label)+'" loading="lazy">'+
    '<div class="meta">'+head+'</div><h3>'+esc(s.label||s.id)+'</h3><div class="meta">'+esc(s.src)+(s.photo?' · photo':' · from '+s['in']+' s · '+s.srcfps+' fps')+'</div>'+(s.info?'<div class="meta">'+esc(s.info)+'</div>':'')+
    '<div class="row"><button data-act="keep" data-i="'+i+'" aria-pressed="'+s.keep+'">'+(s.keep?'Keep ✓':'Add back')+'</button><button data-act="up" data-i="'+i+'" aria-label="Move earlier">↑</button><button data-act="down" data-i="'+i+'" aria-label="Move later">↓</button></div>'+
    '<div class="ctl"><label>Beats'+sel('beats',i,s.beats)+'</label><label>Speed'+sel('speed',i,s.speed,s.photo)+'</label><label>Motion'+sel('motion',i,s.motion)+'</label><label>Look'+sel('look',i,s.look)+'</label></div>'+
    '<div class="ctl"><label>Transition into next'+sel('transition',i,s.transition)+'</label><label>Sound'+sel('audio',i,s.audio,s.photo)+'</label></div>'+
    '<div class="ctl"><label>Speed ramp'+sel('ramp',i,typeof s.ramp==='string'?s.ramp:'custom',s.photo)+'</label><label>Subject'+sel('subject',i,s.subject)+'</label><label>Overlay'+sel('overlay',i,s.overlay)+'</label></div>'+
    '<label class="f" style="font-size:12px">Note<input type="text" data-f="note" data-i="'+i+'" value="'+esc(s.note)+'" placeholder="e.g. start later, crop left"></label></article>'}).join('');
  $('json').textContent=exportText();
}
function exportText(){const o=clone(S);o.shots=o.shots.map(s=>{const r={};for(const k of ['id','label','file','in','beats','speed','ramp','motion','motion_amount','look','transition','audio','subject','overlay','keep','note','info','fx','fy','tdur','effect'])if(s[k]!==undefined&&s[k]!==''&&s[k]!=='none'&&s[k]!=='custom')r[k]=s[k];return r});return JSON.stringify(o,null,1)}
function setTitle(){$('l1').value=S.title.line1||'';$('l2').value=S.title.line2||'';$('pos').value=S.title.pos||'top';$('beat').value=S.beat||0.857;$('quality').value=S.quality||'draft';$('finish').value=typeof S.finish==='string'?S.finish:(S.finish?'film':'none')}
$('grid').addEventListener('click',e=>{const b=e.target.closest('button[data-act]');if(!b)return;const i=+b.dataset.i,a=b.dataset.act;
  if(a==='keep')S.shots[i].keep=!S.shots[i].keep;
  if(a==='up'&&i>0)[S.shots[i-1],S.shots[i]]=[S.shots[i],S.shots[i-1]];
  if(a==='down'&&i<S.shots.length-1)[S.shots[i+1],S.shots[i]]=[S.shots[i],S.shots[i+1]];
  store();render()});
$('grid').addEventListener('change',e=>{const el=e.target;if(!el.dataset.f)return;const s=S.shots[+el.dataset.i],f=el.dataset.f;s[f]=(f==='beats'||f==='speed')?+el.value:el.value;store();render()});
$('l1').addEventListener('input',e=>{S.title.line1=e.target.value;store();$('json').textContent=exportText()});
$('l2').addEventListener('input',e=>{S.title.line2=e.target.value;store();$('json').textContent=exportText()});
$('pos').addEventListener('change',e=>{S.title.pos=e.target.value;store();render()});
$('quality').addEventListener('change',e=>{S.quality=e.target.value;store();render()});
$('finish').addEventListener('change',e=>{if(e.target.value==='none')delete S.finish;else S.finish=e.target.value;store();render()});
$('beat').addEventListener('change',e=>{const v=+e.target.value;if(v>=0.2&&v<=3){S.beat=v;delete S.beat_times;store();render()}});
$('copy').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(exportText());$('msg').textContent='Copied. Paste it into the chat.'}catch(e){$('msg').textContent='Copy was blocked here. Open "Show the plan text", select it and copy by hand.';document.querySelector('details').open=true}});
$('reset').addEventListener('click',()=>{S=clone(P);for(const s of S.shots){delete s.img;s.keep=s.keep!==false;s.note=s.note||''}try{localStorage.removeItem(KEY)}catch(e){}setTitle();render();$('msg').textContent='Back to the plan as it was sent.'});
setTitle();render();
}
</script>
</body></html>'''

if __name__ == "__main__":
    main()
