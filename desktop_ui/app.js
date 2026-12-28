'use strict';
const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const bytes=n=>n==null?'tamanho desconhecido':n<1048576?(n/1024).toFixed(0)+' KB':(n/1048576).toFixed(1)+' MB';
const status={pending:'Pendente',down:'Baixando',ok:'Concluído',skip:'Ignorado',fail:'Falhou'};
const typeName={img:'Imagem',vid:'Vídeo',audio:'Áudio',arq:'Arquivo'};
const S={items:[],queue:[],remaining:0,sel:new Set(),generation:-1,catalogRevision:-1,catalogComplete:true,autoSelectNew:true,pg:0,fp:0,kind:'*',tab:'novo',pick:false,state:'idle',scan:{},logs:[],history:[],recover:[],frames:[],frame:0,video:null,videoToken:0,catalogBusy:false,cookieBusy:false,thumbs:new Map(),thumbPending:new Map(),galleryToken:0};
let api, timer, videoTimer;
function toast(message){$('#toast').textContent=message;$('#toast').style.display='block';clearTimeout(timer);timer=setTimeout(()=>$('#toast').style.display='none',5000)}
async function call(method,...args){try{return await api[method](...args)}catch(e){toast(e.message||String(e));return null}}
const paths={download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',home:'m3 10 9-7 9 7v11h-6v-8H9v8H3z',photo:'M3 3h18v18H3z M3 17l6-6 4 4 3-3 5 5M8 7h.01',queue:'M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01',history:'M3 11a9 9 0 1 1 3 8M3 4v7h7M12 7v5l3 2',settings:'M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',link:'m9 15 6-6M8 17l-2 2a4 4 0 0 1-5-5l5-5a4 4 0 0 1 5 0M16 7l2-2a4 4 0 0 1 5 5l-5 5a4 4 0 0 1-5 0',clipboard:'M9 4H5v17h14V4h-4M9 2h6v5H9z',sliders:'M4 4v16M12 4v16M20 4v16M1 8h6M9 16h6M17 8h6','chevron-down':'m6 9 6 6 6-6','chevron-left':'m15 6-6 6 6 6','chevron-right':'m9 6 6 6-6 6',search:'M21 21l-6-6M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',list:'M9 5h12M9 12h12M9 19h12M3 5h.01M3 12h.01M3 19h.01',pause:'M8 5v14M16 5v14',play:'m8 4 12 8-12 8z',more:'M5 12h.01M12 12h.01M19 12h.01',check:'m5 12 4 4L19 6',filter:'M3 5h18l-7 8v6l-4 2v-8z'};
const icon=name=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]||paths.photo}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el=>{if(el.tagName==='I')el.outerHTML=icon(el.dataset.icon);else el.innerHTML=icon(el.dataset.icon)});
function tab(name){const gallery=name==='gallery';if(gallery){S.pick=true;name='novo'}else if(name==='home'){S.pick=false;name='novo'}S.tab=name;['novo','down','hist','diag','settings'].forEach(k=>$('#t-'+k).hidden=k!==name);document.querySelectorAll('.nv').forEach(b=>b.classList.toggle('on',b.dataset.tab===(name==='novo'?(S.pick?'gallery':'home'):name)));$('#v-home').hidden=S.pick;$('#v-pick').hidden=!S.pick;if(gallery)renderGallery();if(name==='down')renderQueue();if(name==='hist')renderHistory()}
$('#nav').innerHTML=[['home','home','Início'],['gallery','photo','Galeria'],['down','queue','Fila'],['hist','history','Histórico']].map(([k,i,n])=>`<button class="nv" data-tab="${k}" title="${n}" aria-label="${n}">${icon(i)}<span>${n}</span>${k==='down'?'<b class="n" id="queue-count" hidden></b>':''}</button>`).join('');
$('#nav').onclick=e=>{const b=e.target.closest('[data-tab]');if(b)tab(b.dataset.tab)};
$('#settings-nav').onclick=()=>tab('settings');$('#diagnostic-link').onclick=()=>tab('diag');$('#history-link').onclick=()=>tab('hist');$('#gallery-start').onclick=()=>{tab('home');$('#url').focus()};
$('#paste-link').onclick=async()=>{try{$('#url').value=await navigator.clipboard.readText()}catch(e){$('#url').focus();toast('Pressione Ctrl+V para colar o link.')}};
$('#filter-toggle').onclick=()=>{const open=$('#filter-panel').hidden;$('#filter-panel').hidden=!open;$('#filter-toggle').setAttribute('aria-expanded',String(open))};
for(const mode of ['grid','list'])$('#view-'+mode).onclick=()=>{$('#gal').classList.toggle('list',mode==='list');for(const k of ['grid','list'])$('#view-'+k).classList.toggle('on',k===mode)};
$('#extra-type').onchange=()=>{S.kind=$('#extra-type').value;S.pg=0;renderGallery()};
const config=()=>({url:$('#url').value,cookies:$('#ckn').value,destination:$('#dst').value,all_pages:$('#sa').checked,separate_posts:$('#sp').checked,flat:$('#pu').checked,dry_run:$('#so').checked,workers:+$('#c1').value,connections:+$('#c2').value,retries:+$('#c4').value,max_pages:+$('#pl').value,delay:+$('#c3').value,rate:+$('#c5').value,include:$('#inc').value,exclude:$('#exc').value,recovery:$('#rs').checked,theme:$('#th').checked?'light':'dark'});
function fill(c){for(const [id,key] of Object.entries({url:'url',ckn:'cookies',dst:'destination',c1:'workers',c2:'connections',c3:'delay',c4:'retries',c5:'rate',pl:'max_pages',inc:'include',exc:'exclude'})){if(c[key]!=null)$('#'+id).value=c[key]}for(const [id,key] of Object.entries({sa:'all_pages',sp:'separate_posts',pu:'flat',so:'dry_run',rs:'recovery'})){if(c[key]!=null)$('#'+id).checked=c[key]}$('#pl').disabled=$('#sa').checked;document.documentElement.dataset.theme=c.theme||'dark';$('#th').checked=c.theme==='light'}
$('#th').onchange=()=>{const theme=$('#th').checked?'light':'dark';document.documentElement.dataset.theme=theme;if(api)call('set_theme',theme)};
$('#adv').onclick=()=>{const open=$('#pa').hidden;$('#pa').hidden=!open;$('#adv').setAttribute('aria-expanded',String(open))};
$('#sa').onchange=()=>$('#pl').disabled=$('#sa').checked;
$('#sp').onchange=()=>{if($('#sp').checked)$('#pu').checked=false};$('#pu').onchange=()=>{if($('#pu').checked)$('#sp').checked=false};
function cookieButtons(){
 const disabled=busy()||S.cookieBusy;
 $('#ckb').disabled=S.cookieBusy;
 $('#ck-login').disabled=disabled;
 $('#ck-verify').disabled=disabled||!$('#ckn').value;
}
function showCookieStatus(info){
 if(!info)return;
 if(info.path)$('#ckn').value=info.path;
 const date=value=>new Date(value).toLocaleString('pt-BR');
 const details=[];
 if(info.expires){
  if(!('login' in info.expires))details.push('O site não informou uma data de expiração para o login.');
  for(const [key,label] of [['login','Cookie de login'],['protection','Proteção do site']]){
   if(!(key in info.expires))continue;
   const expiry=info.expires[key];
   details.push(expiry
    ? `${label} ${new Date(expiry)<new Date()?'expirou em':'expira em'} ${date(expiry)}.`
    : `${label} sem data fixa de expiração.`);
  }
 }
 const message={
  missing:'Nenhuma sessão selecionada.',
  unchecked:'Sessão carregada. Use Verificar sessão para consultar o site.',
  unreadable:'Sessão indisponível neste perfil. Capture ou importe novamente.',
  valid:'O site confirmou o login',
  signed_out:'O site respondeu como visitante',
  unknown:'Verificação inconclusiva. O app não conseguiu confirmar o login',
 }[info.state];
 if(message)details.push(info.checked_at?`${message} em ${date(info.checked_at)}.`:message);
 $('#ckst').textContent=details.join(' ');
 cookieButtons();
}
async function manageCookies(action){
 if(S.cookieBusy)return;
 S.cookieBusy=true;cookieButtons();
 try{showCookieStatus(await action())}
 finally{S.cookieBusy=false;cookieButtons()}
}
$('#ckb').onclick=()=>manageCookies(async()=>{
 const path=await call('choose','cookies');
 if(path&&await call('update_cookies',path))return call('cookie_status');
});
$('#ck-login').onclick=()=>manageCookies(()=>call('capture_cookies',$('#url').value));
$('#ck-verify').onclick=()=>manageCookies(()=>call('cookie_status',true));
$('#dsb').onclick=async()=>{const path=await call('choose','folder');if(path)$('#dst').value=path};
async function analyze(all){if(await call('analyze',config(),all)) showScanning(all)}
function showScanning(all){S.afterAnalyze=all?'down':'gallery';S.state='scanning';S.scan={};S.openPartial=!all;S.catalogComplete=false;renderHome({state:'scanning',scan:{},scan_progress:{}},0,0,0);setBusy();toast('Capturando páginas e resolvendo links…')}
$('#vz').onclick=()=>analyze(false);$('#an').onclick=()=>analyze(true);$('#up').onclick=()=>analyze(false);
$('#back').onclick=()=>{S.pick=false;tab('novo')};$('#bk').onclick=()=>{S.pick=true;tab('novo');renderGallery()};
function filtered(){const q=$('#sq').value.toLowerCase(),host=$('#fh').value;return S.items.filter(f=>(S.kind==='*'||f.type===S.kind)&&(host==='*'||f.host===host)&&(!q||`${f.name} ${f.post} ${f.host}`.toLowerCase().includes(q)))}
function selection(){const n=S.sel.size;$('#cnt').textContent=n+(n===1?' selecionado':' selecionados');$('#enq').innerHTML=icon('download')+`<span>Baixar ${n} ${n===1?'arquivo':'arquivos'}</span>`;$('#enq').disabled=!n||busy();$('#enqa').textContent=`Baixar todos (${S.items.length})`;$('#enqa').disabled=busy()||!S.items.length||!S.catalogComplete}
function renderGallery(){const list=filtered(),pages=Math.max(1,Math.ceil(list.length/15));S.pg=Math.max(0,Math.min(S.pg,pages-1));const shown=list.slice(S.pg*15,S.pg*15+15),token=++S.galleryToken;
$('#pt1').textContent=S.title||'Galeria';$('#pt2').textContent=`${S.items.length} arquivos${S.posts?' · '+S.posts+' posts':''}${!S.catalogComplete?' · resultados parciais':''}`;$('#res').innerHTML=`<details><summary>Selecionar por publicação</summary><p class="mu sm">A seleção é preservada entre páginas e filtros.</p><div>${[...new Set(S.items.map(f=>f.post))].map(p=>`<button class="pc" data-post="${esc(p)}">${esc(p)}</button>`).join('')}</div></details>`;
$('#gallery-empty').hidden=!!S.items.length;$('#selection-footer').hidden=!S.items.length;
$('#gal').innerHTML=shown.map(f=>`<article class="media-card"><div class="th ${S.sel.has(f.id)?'s':''}" data-id="${f.id}"><button class="ck" role="checkbox" aria-checked="${S.sel.has(f.id)}" aria-label="Selecionar ${esc(f.name)}">${S.sel.has(f.id)?icon('check'):''}</button>${['img','vid'].includes(f.type)?`<button class="preview-hit" data-${f.type==='img'?'image':'video'}="${f.id}" aria-label="Ampliar ${esc(f.name)}"></button>`:''}<span class="placeholder">${icon(f.type==='vid'?'play':'photo')}${['img','vid'].includes(f.type)?'Carregando…':typeName[f.type]}</span>${f.type==='vid'?`<b>${icon('play')}Vídeo</b>`:''}</div><div class="tile-meta"><div class="nm" title="${esc(f.name)}">${esc(f.name)}</div><div class="mu sm">${esc(f.post)} · ${esc(f.host)}</div></div></article>`).join('')||(S.items.length?'<div class="emp">Nenhum resultado para estes filtros.</div>':'');
$('#pgi').textContent=`${S.pg+1} de ${pages}`;$('#pv1').disabled=S.pg===0;$('#pv2').disabled=S.pg>=pages-1;selection();if(S.pick && S.tab==='novo' && !$('#v-pick').hidden)loadThumbs(shown,token)}
async function loadThumbs(list,token){
 const tasks=list.filter(f=>['img','vid'].includes(f.type));
 const generation=S.generation;
 async function worker(){while(tasks.length && token===S.galleryToken){
  const f=tasks.shift();let data=S.thumbs.get(f.id);
  if(data===undefined){
   const key=generation+':'+f.id;
   if(!(S.thumbPending instanceof Map))S.thumbPending=new Map();
   if(!S.thumbPending.has(key))S.thumbPending.set(key,call('preview',f.id,false,false));
   try{data=await S.thumbPending.get(key)}finally{S.thumbPending.delete(key)}
   if(generation!==S.generation)return;
   if(data?.frames?.length)S.thumbs.set(f.id,data);
   while(S.thumbs.size>96)S.thumbs.delete(S.thumbs.keys().next().value);
  }
  if(token!==S.galleryToken)return;
  const tile=$(`#gal [data-id="${f.id}"]`);if(!tile)continue;
  if(data?.frames?.length){const img=document.createElement('img');img.src=data.frames[0];img.alt=f.name;tile.querySelector('.placeholder')?.remove();tile.prepend(img)}
  else{const label=tile.querySelector('.placeholder');if(label){label.textContent=f.type==='vid'?'Capa indisponível':'Prévia indisponível';label.title='Isso não confirma que o arquivo esteja quebrado.'}}
 }}
 await Promise.all([worker(),worker(),worker()]);
}
$('#gal').onclick=e=>{const o=e.target.closest('[data-image]'),v=e.target.closest('[data-video]'),tile=e.target.closest('[data-id]');if(o)return openImage(+o.dataset.image);if(v)return openVideo(+v.dataset.video);if(tile){S.autoSelectNew=false;const id=+tile.dataset.id;S.sel.has(id)?S.sel.delete(id):S.sel.add(id);tile.classList.toggle('s',S.sel.has(id));tile.querySelector('.ck').setAttribute('aria-checked',String(S.sel.has(id)));tile.querySelector('.ck').innerHTML=S.sel.has(id)?icon('check'):'';selection()}};
$('#gal').onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();e.target.click()}};
$('#res').onclick=e=>{const b=e.target.closest('[data-post]');if(b){S.autoSelectNew=false;const list=S.items.filter(f=>f.post===b.dataset.post),clear=list.some(f=>S.sel.has(f.id));list.forEach(f=>clear?S.sel.delete(f.id):S.sel.add(f.id));renderGallery()}};
$('#ft').onclick=e=>{const b=e.target.closest('[data-t]');if(b){S.kind=b.dataset.t;S.pg=0;document.querySelectorAll('#ft button').forEach(x=>x.classList.toggle('on',x===b));renderGallery()}};
$('#sq').oninput=$('#fh').onchange=()=>{S.pg=0;renderGallery()};$('#pv1').onclick=()=>{S.pg--;renderGallery()};$('#pv2').onclick=()=>{S.pg++;renderGallery()};
$('#sv').onclick=()=>{S.autoSelectNew=false;filtered().forEach(f=>S.sel.add(f.id));renderGallery()};$('#dv').onclick=()=>{S.autoSelectNew=false;S.sel.clear();renderGallery()};
async function start(ids){if(await call('download',ids)){S.state='downloading';tab('down');setBusy()}}
$('#enq').onclick=()=>start([...S.sel]);$('#enqa').onclick=()=>start(null);
function busy(){return ['scanning','downloading','paused','cancelling'].includes(S.state)}
function setBusy(){const b=busy();$('#an').disabled=$('#vz').disabled=$('#up').disabled=b;$('#vz').textContent=S.state==='scanning'?'Analisando…':'Analisar link';$('#an').textContent='Baixar tudo';$('#home-pause').disabled=!['downloading','paused'].includes(S.state);$('#home-pause').innerHTML=icon(S.state==='paused'?'play':'pause');$('#home-pause').setAttribute('aria-label',S.state==='paused'?'Continuar':'Pausar');$('#bk').hidden=!S.items.length;$('#bm').disabled=!['downloading','paused'].includes(S.state);$('#bm').textContent=S.state==='paused'?'Continuar':'Pausar';$('#b4').disabled=!b;$('#b5').disabled=b;cookieButtons();selection()}
function renderQueue(){
 $('#dne').hidden=!!S.items.length||busy();
 $('#dn').hidden=!S.items.length&&!busy();
 const queue=$('#qb');
 if(!S.queue.length){
  queue.innerHTML=S.items.length&&!busy()?'<p class="mu sm">Nenhum arquivo na fila.</p>':'';
  return;
 }
 const hidden=S.remaining-S.queue.length;
 queue.innerHTML='<div class="card" style="padding:6px 22px">'+S.queue.map(f=>`<div class="it" data-row="${f.id}"><div class="ic">${f.type==='vid'?'▶':f.type==='audio'?'♪':'▧'}</div><div><div class="nm" title="${esc(f.name)}">${esc(f.name)}</div><div class="mu sm">${esc(f.host)}</div></div><div class="pr"><div class="pb"><i style="width:${f.progress}%"></i></div></div><span class="sm state">${status[f.status]}</span></div>`).join('')+'</div>'+(hidden>0?`<p class="mu sm">Mais ${hidden.toLocaleString('pt-BR')} na fila</p>`:'');
}
function metrics(p){const count=k=>S.items.filter(f=>f.status===k).length,ok=count('ok'),skip=count('skip'),fail=count('fail'),done=ok+skip+fail,total=done+S.remaining;
$('#bp').style.width=(total?done/total*100:0)+'%';$('#d1').textContent=({idle:'Pronto',scanning:'Analisando thread',gallery:'Arquivos disponíveis',downloading:'Baixando',paused:'Pausado — arquivos ativos podem terminar',cancelling:'Cancelando…',cancelled:'Interrompido — andamento preservado',done:'Concluído',partial:'Concluído com pendências',error:'Não foi possível concluir'})[p.state]||p.state;
$('#d2').textContent=`${ok} concluídos · ${skip} ignorados · ${fail} falhas · ${Math.floor(p.elapsed||0)} s`;
$('#bs').innerHTML=[['Concluídos',ok],['Pendentes',S.remaining],['Ignorados',skip],['Falhas',fail]].map(([l,n])=>`<div><span>${l}</span><b>${n}</b></div>`).join('');
$('#bf').hidden=!fail;$('#b5').hidden=!fail&&!(p.retry_pending&&!busy());$('#b5').textContent=p.retry_pending&&!busy()?'Retomar pendências':'Tentar falhas de novo';$('#bf').textContent=`Ver falhas (${fail})`;$('#sv2').textContent=p.saved?'Fila salva para recuperação; conclusões são registradas em disco.':'';renderHome(p,ok,skip,fail);updateLogs();if(!$('#fm').hidden)renderFailures()}
const coverRequests=new Set();
async function ensureCovers(){
 for(let i=0;i<Math.min(4,S.history.length);i++){
  const h=S.history[i];
  S.historyCovers??=new Map();
  if(S.historyCovers.has(h.title)||coverRequests.has(h.title))continue;
  coverRequests.add(h.title);
  const cover=await call('history_cover',i);
  S.historyCovers.set(h.title,cover||null);
  if(cover){S.recentSignature=null;paintHomeCover()}
 }
}
function renderRecents(){
 const entries=S.history.slice(0,4);
 const signature=JSON.stringify(entries.map(h=>[h.title,h.date,!!S.historyCovers?.get(h.title)]));
 if(signature===S.recentSignature)return;
 S.recentSignature=signature;
 $('#recent-grid').innerHTML=entries.map((h,i)=>{
  const cover=S.historyCovers?.get(h.title);
  return `<button class="recent-card" data-history="${i}" title="Abrir pasta de ${esc(h.title)}">${cover?`<img class="recent-cover" src="${cover}" alt="">`:`<div class="recent-placeholder">${icon('photo')}</div>`}<strong>${esc(h.title)}</strong></button>`;
 }).join('')||`<div class="recent-empty">${icon('history')}Seus downloads concluídos aparecerão aqui.</div>`;
}
function homeCover(){
 return [...S.thumbs.values()].find(v=>v?.frames?.length)?.frames[0]||(S.title&&S.historyCovers?.get(S.title))||(!S.title&&S.history[0]&&S.historyCovers?.get(S.history[0].title))||null;
}
function paintHomeCover(){
 const cover=homeCover();
 $('#active-cover').hidden=!cover;$('#active-symbol').hidden=!!cover;
 if(cover){
  if($('#active-cover').getAttribute('src')!==cover)$('#active-cover').src=cover;
  if(S.title){S.historyCovers??=new Map();if(!S.historyCovers.get(S.title)){S.historyCovers.set(S.title,cover);S.recentSignature=null}}
 }
}
function scanDuration(value){const s=Math.max(0,Math.floor(Number(value)||0));return s<60?s+' s':s<3600?Math.floor(s/60)+' min '+s%60+' s':Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min'}
function scanDetails(scan,estimate){
 const lines=[`Links verificados: ${estimate.links_done||0} de ${estimate.links_total||0} descobertos`,`Tempo decorrido: ${scanDuration(estimate.elapsed_seconds)}`];
 if(estimate.active_queries)lines.push(`Consultas em paralelo: ${estimate.active_queries}`);
 if(scan.complete)lines.push('Finalizando e organizando os resultados…');
 else if((estimate.quiet_seconds||0)>=15)lines.push(`Aguardando resposta há ${scanDuration(estimate.quiet_seconds)}. Previsão em atualização.`);
 else if(Number.isFinite(estimate.eta_seconds)){
  const end=new Date(Date.now()+estimate.eta_seconds*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
  lines.push(`Restante: ~${scanDuration(estimate.eta_seconds)} · término estimado às ${end}`);
 }else lines.push(estimate.total_confirmed?'Calculando previsão…':'Previsão disponível quando o total de páginas for confirmado.');
 return lines.join('\n');
}
function renderHome(p,ok,skip,fail){
 const active=['scanning','downloading','paused','cancelling'].includes(p.state),total=S.items.length,done=ok+skip+fail;
 const last=!total&&!active?S.history[0]:null;
 const scanning=p.state==='scanning',scan=scanning?(p.scan||S.scan||{}):{},estimate=p.scan_progress||{};
 const scanPages=scan.pages||0,scanTotal=scan.pages_total||0,scanLast=scan.page_last||0,scanCurrent=scanLast?Math.min(scanLast,Math.max(1,scan.page||scanPages)):(scan.page||scanPages),scanFiles=scan.files||0;
 const scanKnown=scanning&&scanTotal>0;
 const progressTotal=p.transfer_total||total,progressDone=p.transfer_total?p.transfer_done:done;
 const finished=progressDone+fail;
 $('#home-active').hidden=!total&&!active&&!last;
 $('#active-heading').textContent=active?'Em andamento':'Última atividade';
 $('#active-name').textContent=scanning?(scan.title||'Analisando tópico'):S.title||(last?.title||'Nenhum download ainda');
 const lastTotal=last?(last.total||0):0,lastDone=last?(last.status==='done'?lastTotal:(last.completed??0)):0;
 let subtitle;
 if(scanning){
  const found=`${scanFiles} ${scanFiles===1?'arquivo encontrado':'arquivos encontrados'}`;
  if(scan.complete)subtitle='Finalizando a análise…';
  else if(scanCurrent)subtitle=scanLast?`Página ${scanCurrent} de ${scanLast} · ${found}`:`Página ${scanCurrent} · total ainda não confirmado · ${found}`;
  else subtitle='Buscando arquivos e preparando a galeria…';
 }
 else if(last)subtitle=`${lastDone} de ${lastTotal} arquivos`;
 else if(progressTotal)subtitle=`${p.transfer_total?progressDone:finished} de ${progressTotal} arquivos`;
 else subtitle=`${total} arquivos · ${ok+skip} concluídos${fail?' · '+fail+' falhas':''}`;
 $('#active-subtitle').textContent=subtitle;
 $('#catalog-progress').hidden=S.catalogComplete||!S.items.length;
 $('#catalog-progress-title').textContent=scanning?subtitle:'Análise não concluída · catálogo parcial';
 $('#catalog-progress-detail').textContent=scanning?scanDetails(scan,estimate):'Atualize o tópico para concluir a busca antes de baixar.';
 $('#catalog-stop').disabled=!scanning;

 const percent=scanning?(scanKnown?Math.min(98,Math.max(0,estimate.percent||0)):0):last?(lastTotal?Math.min(100,lastDone/lastTotal*100):(last.status==='done'?100:0)):(progressTotal?Math.min(100,progressDone/progressTotal*100):0);
 const indeterminate=scanning&&(!scanKnown||(estimate.quiet_seconds||0)>=15);
 $('#active-bar').parentElement.classList.toggle('indet',indeterminate);$('#active-bar').style.width=indeterminate?'':percent+'%';$('#active-pct').textContent=scanning&&!scanKnown?'…':Math.round(percent)+'%';
 for(const selector of ['#active-estimate','#scan-estimate']){const box=$(selector);box.hidden=!scanning;box.textContent=scanning?scanDetails(scan,estimate):''}
 if(scanning){
  $('#d2').textContent=subtitle;
  $('#bp').parentElement.classList.toggle('indet',indeterminate);$('#bp').style.width=indeterminate?'':percent+'%';
 }else $('#bp').parentElement.classList.remove('indet');
 const now=performance.now(),received=p.transferred||0,rate=S.rateSample&&received>=S.rateSample.bytes?(received-S.rateSample.bytes)/Math.max(.001,(now-S.rateSample.time)/1000):0;S.rateSample={time:now,bytes:received};
 const idleLabel=last&&({done:'Concluído',partial:'Com pendências',cancelled:'Interrompido'}[last.status]||'');
 $('#active-speed').textContent=p.state==='downloading'?(rate?bytes(rate)+'/s':'Calculando…'):p.state==='paused'?'Pausado':p.state==='scanning'?'Analisando…':p.state==='cancelling'?'Cancelando…':idleLabel||({done:'Concluído',partial:'Com pendências',cancelled:'Interrompido',gallery:'Pronto para baixar'})[p.state]||'';
 paintHomeCover();
 $('#queue-count').textContent=S.remaining;$('#queue-count').hidden=!S.remaining;
 renderRecents();ensureCovers();
}
$('#recent-grid').onclick=e=>{const b=e.target.closest('[data-history]');if(b)call('open_folder',+b.dataset.history)};
$('#home-pause').onclick=()=>call('pause_download');$('#active-more').onclick=()=>tab('down');
$('#bm').onclick=()=>call('pause_download');$('#b4').onclick=()=>call('cancel_download');$('#bo').onclick=()=>call('open_folder',null);$('#bd').onclick=()=>$('#bs').hidden=!$('#bs').hidden;$('#act').ontoggle=updateLogs;
function renderFailures(){const list=S.items.filter(f=>f.status==='fail'),pages=Math.max(1,Math.ceil(list.length/20));S.fp=Math.min(S.fp,pages-1);$('#ft2').textContent=`Falhas (${list.length})`;$('#fl').innerHTML=list.slice(S.fp*20,S.fp*20+20).map(f=>`<div class="fc"><div><b>${esc(f.name)}</b><p class="er sm">${esc(f.error)}</p></div><button data-check="${f.id}">Abrir no navegador</button><button data-retry="${f.id}" ${busy()?'disabled':''}>Tentar novamente</button></div>`).join('')||'<p>Nenhuma falha.</p>';$('#fa').disabled=busy()||!list.length;$('#fail-page').textContent=`${S.fp+1} / ${pages}`;$('#fail-prev').disabled=!S.fp;$('#fail-next').disabled=S.fp>=pages-1}
$('#bf').onclick=()=>{$('#fm').hidden=false;renderFailures()};$('#fx').onclick=()=>$('#fm').hidden=true;$('#fail-prev').onclick=()=>{S.fp--;renderFailures()};$('#fail-next').onclick=()=>{S.fp++;renderFailures()};
async function retry(ids){if(await call('retry',ids)){S.state='downloading';setBusy();tab('down')}}
$('#fl').onclick=e=>{const b=e.target.closest('[data-retry]');if(b)retry([+b.dataset.retry]);const link=e.target.closest('[data-check]');if(link)call('open_origin',+link.dataset.check)};$('#fa').onclick=$('#b5').onclick=()=>retry(null);
function renderHistory(){$('#clear-history').disabled=!S.history.length;$('#hb').innerHTML=S.history.map((h,i)=>`<div class="it" style="grid-template-columns:1fr 130px auto"><div><div class="nm">${esc(h.title)}</div><div class="mu sm">${esc(h.date)} · ${h.completed} de ${h.total}${h.simulation?' · simulação':''}</div></div><span class="sm">${({done:'Concluído',partial:'Parcial',cancelled:'Interrompido'})[h.status]||esc(h.status)}</span><button data-history="${i}">Abrir pasta</button></div>`).join('')||'<div class="emp">Nenhuma tarefa concluída ainda.</div>'}
$('#hb').onclick=e=>{const b=e.target.closest('[data-history]');if(b)call('open_folder',+b.dataset.history)};
function updateLogs(){
 const text=S.logs.join('\n')||'Log vazio.';
 for(const [box,shown] of [[$('#lg2'),$('#act').open],[$('#lg'),!$('#lg').hidden]]){
  if(shown && box!==document.activeElement && box.value!==text)box.value=text;
 }
}
$('#ol').onclick=()=>{$('#cl').hidden=$('#lg').hidden=!$('#lg').hidden;updateLogs()};
$('#xr').onclick=async()=>{const text=await call('report',true);if(text){$('#rp').value=text;$('#rp').hidden=false;$('#cp').hidden=false}};
$('#timing-refresh').onclick=async()=>{
 const report=await call('file_timings',false);
 if(!report)return;
 $('#timing-refresh').textContent='Atualizar tempos';
 $('#timing-summary').textContent=report.total
  ? `Exibindo ${report.items.length} de ${report.total} resultados. O CSV inclui todos os resultados e os nomes dos arquivos.`
  : 'Ainda não há tempos registrados para esta fila.';
 const date=value=>new Date(value).toLocaleString('pt-BR');
 const seconds=value=>Number(value).toLocaleString('pt-BR',{maximumFractionDigits:2})+' s';
 const rows=report.items.map(item=>[
  item.name,item.host,status[item.status]||item.status,date(item.started),date(item.finished),
  seconds(item.duration),seconds(item.transfer),item.size==null?'—':bytes(item.size),
  item.speed?bytes(item.speed)+'/s':'—'
 ]);
 $('#timing-list').innerHTML=rows.length
  ? '<table class="timing-table"><thead><tr><th>Arquivo</th><th>Servidor</th><th>Resultado</th><th>Início</th><th>Fim</th><th>Total</th><th>Download</th><th>Tamanho</th><th>Vazão</th></tr></thead><tbody>'+
    rows.map(cells=>'<tr>'+cells.map(cell=>'<td>'+esc(cell)+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
  : '';
};
$('#timing-export').onclick=async()=>{if(await call('file_timings',true))toast('CSV de tempos salvo.')};
document.querySelectorAll('[data-copy-log]').forEach(button=>button.onclick=async()=>{
 updateLogs();
 const box=document.getElementById(button.dataset.copyLog);
 if(!box.value)return;
 if(await call('copy_text',box.value)){toast('Texto copiado.');return}
 box.focus();box.select();toast('Texto selecionado. Pressione Ctrl+C para copiar.');
});
async function openVideo(id,refresh=false){clearInterval(videoTimer);videoTimer=null;const token=++S.videoToken;S.video=id;S.frame=0;S.frames=[];$('#md').hidden=false;$('#mt').textContent=S.items[id].name;$('#pvs').textContent='Carregando prévia…';$('#pr').disabled=true;$('#video-frame').hidden=true;const data=await call('preview',id,true,refresh);if(token!==S.videoToken||$('#md').hidden)return;S.frames=data?.frames||[];$('#pvs').textContent=data?.message||'Prévia indisponível. O download continua disponível.';$('#pr').disabled=S.frames.length<2;$('#pr').textContent='Reproduzir';if(S.frames.length){$('#video-frame').src=S.frames[0];$('#video-frame').hidden=false;$('#md .pl svg').style.display='none';S.thumbs.set(id,{frames:[S.frames[0]]});if(S.pick)renderGallery();if(S.frames.length>1)$('#pr').click()}}
$('#pr').onclick=()=>{if(videoTimer){clearInterval(videoTimer);videoTimer=null;$('#pr').textContent='Reproduzir';return}$('#pr').textContent='Pausar';videoTimer=setInterval(()=>{$('#video-frame').src=S.frames[S.frame++];$('#pvb').style.width=S.frame/S.frames.length*100+'%';if(S.frame>=S.frames.length){clearInterval(videoTimer);videoTimer=null;S.frame=0;$('#pr').textContent='Reproduzir'}},125)};
$('#pa2').onclick=()=>openVideo(S.video,true);$('#mc').onclick=async()=>{S.videoToken++;clearInterval(videoTimer);videoTimer=null;$('#md').hidden=true;S.frames=[];$('#video-frame').removeAttribute('src');await call('stop_preview');if(S.pick)renderGallery()};
function showRecovery(){const r=S.recover[0];$('#rec').hidden=!r;if(r){$('#rt').textContent=r.title;$('#ri').textContent=`${r.count} arquivos na fila · ${r.destination||''}. Arquivos concluídos serão reaproveitados.`}}
$('#rd').onclick=async()=>{if(await call('recover',S.recover[0].id,true)){S.recover.shift();showRecovery()}};
$('#rc').onclick=async()=>{const r=await call('recover',S.recover[0].id,false);if(r){S.recover.shift();$('#rec').hidden=true;fill(r.settings);if(r.scanning){showScanning(r.download);return}await loadCatalog();S.sel=new Set(r.ids||S.items.map(f=>f.id));S.pick=true;tab('novo');renderGallery();if(r.download)await start(r.ids)}};
async function loadCatalog(){
 if(S.catalogBusy)return;S.catalogBusy=true;
 try{
  const first=await call('catalog',0,500);if(!first)return;
  const items=first.items;
  for(let offset=500;offset<first.total;offset+=500){const page=await call('catalog',offset,500);if(!page||page.generation!==first.generation||page.revision!==first.revision)return;items.push(...page.items)}
  const same=S.generation===first.generation,oldIds=new Set(S.items.map(f=>f.id)),oldHost=$('#fh').value;
  if(!same){S.sel.clear();S.autoSelectNew=true;S.thumbs.clear();S.pg=0;$('#sq').value='';S.kind='*';$('#extra-type').value='*';document.querySelectorAll('#ft button').forEach(x=>x.classList.toggle('on',x.dataset.t==='*'))}
  S.items=items;S.generation=first.generation;S.catalogRevision=first.revision;S.catalogComplete=first.complete;S.title=first.title;S.posts=first.posts;
  if(S.autoSelectNew)for(const f of items)if(!oldIds.has(f.id)||!same)S.sel.add(f.id);
  const hosts=[...new Set(items.map(f=>f.host))];$('#fh').innerHTML='<option value="*">Todos os hosts</option>'+hosts.map(h=>`<option value="${esc(h)}">${esc(h)}</option>`).join('');$('#fh').value=same&&hosts.includes(oldHost)?oldHost:'*';
  renderQueue();renderGallery();
 }finally{S.catalogBusy=false}
}
async function poll(){
 try{
  const p=await api.poll(),previous=S.state;
  S.state=p.state;S.scan=p.scan||{};S.logs=p.logs;S.history=p.history;
  if(p.generation!==S.generation||p.catalog_revision!==S.catalogRevision)await loadCatalog();
  if(p.generation===S.generation)for(const row of p.items)if(S.items[row.id])S.items[row.id]=row;
  S.queue=p.queue;S.remaining=p.remaining;
  if(S.tab==='down')renderQueue();metrics(p);setBusy();
  if(S.openPartial&&S.afterAnalyze==='gallery'&&p.state==='scanning'&&S.items.length){S.openPartial=false;S.pick=true;tab('novo');renderGallery()}
  if(p.state==='gallery'&&previous==='scanning'){if(S.openPartial){S.pick=true;tab('novo')}S.openPartial=false;if(S.pick)renderGallery()}
  if(['downloading','error','partial','done','cancelled'].includes(p.state)&&previous==='scanning')tab('down');
  if(p.error&&p.error!==S.error){S.error=p.error;toast(p.error);$('#act').open=true}
  if(S.tab==='hist')renderHistory();
 }catch(e){toast('Falha de comunicação: '+(e.message||e))}finally{setTimeout(poll,600)}
}
window.addEventListener('pywebviewready',async()=>{api=window.pywebview.api;const b=await call('bootstrap');if(!b)return;fill({destination:b.destination,...b.settings});showCookieStatus(b.cookie_status);S.history=b.history;S.recover=b.recovery;showRecovery();tab('novo');poll()});
tab('novo');

let imageToken=0, imageId=null;
async function openImage(id){
 const token=++imageToken;imageId=id;
 $('#image-modal').hidden=false;$('#image-name').textContent=S.items[id].name;
 $('#full-image').hidden=true;$('#full-image').removeAttribute('src');
 $('#image-message').textContent='Carregando imagem…';$('#image-retry').disabled=true;
 $('#image-close').focus();
 const result=await call('image_preview',id);
 if(token!==imageToken)return;
 $('#image-message').textContent=result?.message||'Não foi possível carregar a imagem.';
 $('#image-retry').disabled=false;
 if(result?.image){$('#full-image').src=result.image;$('#full-image').alt=S.items[id].name;$('#full-image').hidden=false}
}
async function closeImage(){imageToken++;$('#image-modal').hidden=true;$('#full-image').removeAttribute('src');await call('stop_preview');if(S.pick)renderGallery();const button=$(`#gal [data-image="${imageId}"]`);button?.focus()}
$('#image-close').onclick=closeImage;
$('#image-retry').onclick=()=>openImage(imageId);
$('#image-modal').onclick=e=>{if(e.target===$('#image-modal'))closeImage()};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#image-modal').hidden)closeImage()});

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#md').hidden)$('#mc').click()});

$('#clear-history').onclick=()=>{$('#clear-history-modal').hidden=false;$('#clear-history-cancel').focus()};
function closeHistoryConfirmation(){$('#clear-history-modal').hidden=true;$('#clear-history').focus()}
$('#clear-history-cancel').onclick=closeHistoryConfirmation;
$('#clear-history-modal').onclick=e=>{if(e.target===$('#clear-history-modal'))closeHistoryConfirmation()};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#clear-history-modal').hidden)closeHistoryConfirmation()});
$('#clear-history-confirm').onclick=async()=>{const button=$('#clear-history-confirm');button.disabled=true;try{if(await call('clear_history')){S.history=[];S.historyCovers?.clear();S.recentSignature=null;coverRequests.clear();renderHistory();renderRecents();closeHistoryConfirmation();toast('Histórico limpo.')}}finally{button.disabled=false}};

$('#catalog-stop').onclick=()=>call('cancel_download');

let coveragePage=null,coverageOffset=0,coverageToken=0;
async function loadCoverage(){
 const token=++coverageToken;const r=await call('coverage_report',coveragePage??0,coverageOffset);
 if(!r||token!==coverageToken||$('#coverage-modal').hidden)return;
 $('#coverage-summary').textContent=r.summary;
 const pages=r.pages.map(p=>p.number);if(!pages.includes(coveragePage)){coveragePage=pages[0]??0;coverageOffset=0;if(pages.length){loadCoverage();return}}
 $('#coverage-page').innerHTML=r.pages.map(p=>`<option value="${p.number}">${p.number===0?'Catálogo recuperado':`Página ${p.number}`} · ${p.posts} publicações${p.status==='read'?' · lida':p.status==='failed_page'?' · falhou':' · pendente'}</option>`).join('');
 $('#coverage-page').value=coveragePage;$('#coverage-page').disabled=!pages.length;
 $('#coverage-text').textContent=r.text||'Nenhuma página registrada ainda.';
 $('#coverage-prev').disabled=coverageOffset===0;$('#coverage-next').disabled=!r.more;
}
$('#coverage-open').onclick=()=>{$('#coverage-modal').hidden=false;coveragePage=null;coverageOffset=0;$('#coverage-close').focus();loadCoverage()};
function closeCoverage(){coverageToken++;$('#coverage-modal').hidden=true;$('#coverage-open').focus()}
$('#coverage-close').onclick=closeCoverage;
$('#coverage-modal').onclick=e=>{if(e.target===$('#coverage-modal'))closeCoverage()};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#coverage-modal').hidden)closeCoverage()});
$('#coverage-refresh').onclick=loadCoverage;
$('#coverage-page').onchange=()=>{coveragePage=Number($('#coverage-page').value);coverageOffset=0;loadCoverage()};
$('#coverage-prev').onclick=()=>{coverageOffset=Math.max(0,coverageOffset-200);loadCoverage()};
$('#coverage-next').onclick=()=>{coverageOffset+=200;loadCoverage()};

$('#coverage-copy').onclick=async()=>{
 const button=$('#coverage-copy'),page=coveragePage??0;button.disabled=true;
 try{const text=await call('coverage_text',page);if(text&&await call('copy_text',text))toast('Página copiada.')}
 finally{button.disabled=false}
};
