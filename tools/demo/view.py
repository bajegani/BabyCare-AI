"""Presentation slots for the opt-in source gallery."""

BUTTON = """
<button id="platesButton" aria-controls="plates" aria-pressed="false">Real Vision Gallery</button>
"""

STYLES = """
#platesButton{margin-right:auto;border:1px solid #126961;color:#105f58;background:#fff}
#platesButton[aria-pressed=true]{background:#126961;color:white}
.stills #clock,.stills #controls,.stills #content,.stills #mode,.stills #connection{display:none}
#platesHead{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
#platesHead mark{background:#d7f0e9;color:#125b54}
#platesLayout{display:grid;grid-template-columns:minmax(0,1fr) minmax(285px,31%);gap:18px;margin:18px 0}
#plateBoard{background:#102637;color:white;min-width:0;padding:12px;border-radius:16px}
#plateBoard .row{padding:10px 0 0;gap:4px}
#plateBoard button,#plateDialog button{background:#244357;color:white;border:1px solid #527386}
#plateBoard button:hover,#plateDialog button:hover{border-color:white}
#plateStage{display:grid;place-items:center;background:#091925;border-radius:9px;height:clamp(320px,56vh,720px);overflow:hidden}
#plateStage img{display:block;width:100%;height:100%;min-height:0;object-fit:contain;cursor:zoom-in}
#plateCount,#plateTiming,#plateScores{font-variant-numeric:tabular-nums}
#plateScores{list-style:none;padding:0;margin:10px 0;max-height:300px;overflow:auto}
#plateScores li{display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid #e0e9ed}
#plateScores span{border-left:6px solid;padding-left:9px}
#plateScores code{font:600 15px monospace}
#plateLegend{display:flex;flex-wrap:wrap;gap:5px;margin:8px 0 14px}
#plateRail{display:flex;gap:8px;overflow-x:auto;padding:5px 4px 10px;scroll-snap-type:x proximity}
#plateRail button{position:relative;flex:0 0 91px;height:74px;padding:2px;background:#102637;border:3px solid transparent;scroll-snap-align:center}
#plateRail button[aria-current=true]{border-color:#08786b;background:white}
#plateRail img{display:block;object-fit:contain;width:100%;height:100%;border-radius:4px}
#plateRail span{position:absolute;bottom:2px;right:2px;border-radius:4px;background:#102637;color:white;padding:2px 6px;font:600 12px monospace}
#plateDialog{padding:12px;background:#102637;border:0;border-radius:14px;color:white;width:96vw;height:95dvh}
#plateDialog::backdrop{background:#061625e6}
#plateDialog[open]{display:flex;flex-direction:column;gap:10px}
#plateZoom{flex:1;overflow:auto;min-height:0}
#plateZoom img{width:100%;height:100%;object-fit:contain;display:block}
#plateZoom.actual img{width:auto;height:auto;max-width:none;margin:auto}
#plateDialog .row{justify-content:center;gap:6px}
#plates button:disabled{opacity:.5;cursor:default}
@media(max-width:850px){#platesLayout{grid-template-columns:minmax(0,1fr)}#plateStage{height:50svh}
#platesButton{flex-grow:1}#plateBoard button{font-size:14px;padding:7px 10px}}
@media(max-width:480px){#plateCount{width:100%;order:-1;text-align:center}#plateBoard{padding:8px}
#plateDialog button{padding:7px 10px;font-size:14px}#plateRail button{flex-basis:76px}}
"""

PANEL = """
<section id="plates" aria-label="Real Vision Gallery" hidden>
  <div id="platesHead">
    <div><div class="tag">Prerecorded stills · Precomputed predictions</div>
    <h1>Real YOLOv5m-OBB V2 inference</h1></div>
    <mark>Checkpoint: best.pt</mark>
  </div>
  <p>Research demonstration only · Unreviewed pseudo-labels. No live monitoring or synthetic audio, pose or speech.</p>
  <div id="platesLayout">
    <div>
      <div id="plateBoard">
        <div id="plateStage" aria-live="polite"></div>
        <div class="row">
          <button id="platePrev">← Previous</button>
          <span id="plateCount" role="status"></span>
          <button id="plateNext">Next →</button>
          <button id="plateFull">Full size</button>
        </div>
      </div>
      <div id="plateRail" role="group" aria-label="Select a photograph"></div>
      <small>Use the left and right arrow keys to browse. Open Full size to inspect the annotations.</small>
    </div>
    <article>
      <h3>Recorded CPU inference</h3>
      <b id="plateTiming"></b>
      <small>Preprocessing through rotated NMS. Excludes image decoding, drawing and display.</small>
      <hr>
      <h3>Eight classes · V2</h3>
      <div id="plateLegend"></div>
      <h2 id="plateTotal">Raw confidence</h2>
      <ul id="plateScores" aria-labelledby="plateTotal"></ul>
      <small>One score per retained box. Confidence is uncalibrated and does not measure accuracy.</small>
    </article>
  </div>
  <small>Photographs are excluded from Apache-2.0. No permission to reuse or redistribute photographs is granted.</small>
</section>
<dialog id="plateDialog" aria-label="Full-size photograph">
  <div class="row"><button id="plateBack" aria-label="Previous photograph">←</button>
  <span id="platePosition"></span><button id="plateForward" aria-label="Next photograph">→</button>
  <button id="plateScale">Actual pixels</button><button id="plateClose">Close</button></div>
  <div id="plateZoom" tabindex="0"></div>
</dialog>
"""

CONTROLS = """
(()=>{
  const plates=/*PLATES*/;
  const panel=el('plates'), dialog=el('plateDialog'), zoom=el('plateZoom');
  const stage=el('plateStage'), rail=el('plateRail'), button=el('platesButton');
  let active=0, resume=false, serial=0;
  const num=i=>String(i+1).padStart(2,'0');
  function fitPhoto(){
    zoom.classList.remove('actual');
    zoom.scrollTo(0,0);
    el('plateScale').textContent='Actual pixels';
  }
  function enlarge(){
    if(el('plateFull').disabled) return;
    fitPhoto();
    const photo=stage.firstElementChild.cloneNode();
    photo.onerror=()=>zoom.replaceChildren(node('span','Photograph unavailable'));
    zoom.replaceChildren(photo);
    if(!dialog.open) dialog.showModal();
  }
  function show(next){
    const revision=++serial;
    active=(next+plates.length)%plates.length;
    const [path,cpu,scores]=plates[active];
    const label=num(active)+' / '+plates.length;
    el('plateCount').textContent=label;
    el('platePosition').textContent=label;
    el('plateFull').disabled=true;
    el('plateTiming').textContent='—';
    el('plateTotal').textContent='Raw confidence';
    el('plateScores').replaceChildren();
    stage.replaceChildren(node('span','Loading photograph…'));
    zoom.replaceChildren();
    [...rail.children].forEach((item,i)=>item.setAttribute('aria-current',String(i===active)));
    const thumb=rail.children[active];
    rail.scrollLeft=thumb.offsetLeft-rail.firstElementChild.offsetLeft-(rail.clientWidth-thumb.offsetWidth)/2;
    const photo=new Image();
    photo.alt='Annotated best.pt still '+num(active)+' with oriented bounding boxes';
    photo.onload=()=>{
      if(revision!==serial) return;
      stage.replaceChildren(photo);
      el('plateFull').disabled=false;
      el('plateTiming').textContent=cpu.toFixed(3)+' ms';
      el('plateTotal').textContent='Raw confidence · '+scores.length+' boxes';
      list('plateScores',scores.map(([id,value])=>{
        const row=node('li',''), name=node('span',palette[id][0]);
        name.style.borderColor=palette[id][1];
        row.append(name,node('code',value.toFixed(3)));
        return row;
      }));
      if(dialog.open) enlarge();
    };
    photo.onerror=()=>{
      if(revision!==serial) return;
      stage.replaceChildren(node('span','Photograph unavailable'));
      if(dialog.open) dialog.close();
    };
    photo.onclick=enlarge;
    photo.src=path;
  }
  function enter(){
    if(!panel.hidden) return;
    resume=playing;
    if(playing) el('play').click();
    document.body.classList.add('stills');
    document.title='BabyCare-AI · Real Vision Gallery · best.pt';
    panel.hidden=false;
    button.setAttribute('aria-pressed','true');
    for(const id of ['careButton','engineeringButton']) el(id).setAttribute('aria-pressed','false');
    const flag=node('mark','Real stills · best.pt');
    flag.id='plateBadge';
    document.querySelector('header .wrap').append(flag);
    list('plateLegend',palette.map(([name,color])=>{
      const key=node('span',name,'key');
      key.style.color=color;
      return key;
    }));
    rail.replaceChildren(...plates.map(([path],i)=>{
      const item=node('button',''), preview=new Image();
      item.setAttribute('aria-label','View photograph '+num(i));
      item.onclick=()=>show(i);
      preview.alt='';
      preview.loading='lazy';
      preview.onerror=()=>preview.remove();
      preview.src=path;
      item.append(preview,node('span',num(i)));
      return item;
    }));
    show(active);
  }
  function exit(){
    if(panel.hidden) return;
    ++serial;
    if(dialog.open) dialog.close();
    panel.hidden=true;
    el('plateBadge').remove();
    button.setAttribute('aria-pressed','false');
    document.body.classList.remove('stills');
    for(const box of [stage,zoom,rail,el('plateScores')]) box.replaceChildren();
    if(resume&&!playing) el('play').click();
  }
  button.onclick=enter;
  for(const id of ['careButton','engineeringButton']) el(id).addEventListener('click',exit);
  el('platePrev').onclick=el('plateBack').onclick=()=>show(active-1);
  el('plateNext').onclick=el('plateForward').onclick=()=>show(active+1);
  el('plateFull').onclick=enlarge;
  el('plateClose').onclick=()=>dialog.close();
  dialog.onclose=()=>zoom.replaceChildren();
  el('plateScale').onclick=()=>{
    if(zoom.classList.toggle('actual')) el('plateScale').textContent='Fit image';
    else fitPhoto();
  };
  document.addEventListener('keydown',e=>{
    if(panel.hidden||e.altKey||e.ctrlKey||e.metaKey) return;
    if(e.key==='Escape'&&!dialog.open) el(technical?'engineeringButton':'careButton').click();
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault();
      show(active+(e.key==='ArrowLeft'?-1:1));
    }
  });
})();
"""
