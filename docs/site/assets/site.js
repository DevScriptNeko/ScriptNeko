/* SPDX-License-Identifier: GPL-3.0-only */
(()=>{'use strict';
// Preserve the regular relative link for hosted and script-free readers.
if(location.protocol==='file:'){
 for(const link of document.querySelectorAll('a[download][data-sample]')){
  const bytes=Uint8Array.from(atob(link.dataset.sample),char=>char.charCodeAt(0));
  link.href=URL.createObjectURL(new Blob([bytes],{type:'application/json'}));
 }
}
const root=document.documentElement,themeButton=document.getElementById('theme-toggle');
function syncTheme(){const dark=root.dataset.theme==='dark';themeButton.setAttribute('aria-pressed',String(dark));themeButton.setAttribute('aria-label',`Switch to ${dark?'light':'dark'} theme`);}
syncTheme();themeButton.addEventListener('click',()=>{root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';try{localStorage.setItem('scriptneko.docs.theme',root.dataset.theme);}catch{}syncTheme();});
const menu=document.querySelector('.mobile-menu'),scrim=document.querySelector('.nav-scrim');
const reading=document.querySelector('.reading-layout'),sidebar=document.querySelector('.sidebar');
function closeMenu(){reading.inert=false;document.body.classList.remove('menu-open');menu.setAttribute('aria-expanded','false');scrim.hidden=true;}
menu.addEventListener('click',()=>{const open=menu.getAttribute('aria-expanded')!=='true';document.body.classList.toggle('menu-open',open);menu.setAttribute('aria-expanded',String(open));scrim.hidden=!open;reading.inert=open;if(open)requestAnimationFrame(()=>sidebar.querySelector('a[aria-current=page],a')?.focus());});scrim.addEventListener('click',()=>{closeMenu();menu.focus();});document.querySelectorAll('.sidebar a').forEach(a=>a.addEventListener('click',closeMenu));
addEventListener('resize',()=>{if(innerWidth>760)closeMenu();},{passive:true});
const toc=document.querySelector('.page-toc details');if(innerWidth<=1100)toc.open=false;
const dialog=document.getElementById('search-dialog'),input=document.getElementById('search-input'),results=document.getElementById('search-results'),count=document.getElementById('search-count');
const index=JSON.parse(document.getElementById('search-index').textContent),base=document.body.dataset.base;let opener=null;
const fold=s=>s.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function openSearch(source){closeMenu();opener=source||document.activeElement;if(!dialog.open)dialog.showModal();input.focus();}
function closeSearch(){dialog.close();if(opener instanceof HTMLElement)opener.focus();}
document.querySelector('[data-search-open]').addEventListener('click',event=>openSearch(event.currentTarget));document.querySelector('[data-search-close]').addEventListener('click',closeSearch);dialog.addEventListener('click',event=>{if(event.target===dialog){const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)closeSearch();}});
document.addEventListener('keydown',event=>{if(event.key==='Tab'&&document.body.classList.contains('menu-open')){const available=[menu,...sidebar.querySelectorAll('a,summary')].filter(node=>node.getClientRects().length);const at=available.indexOf(document.activeElement),next=event.shiftKey?(at<=0?available.length-1:at-1):(at+1)%available.length;event.preventDefault();available[next]?.focus();}const editing=event.target instanceof HTMLElement&&event.target.matches('input,textarea,[contenteditable=true]');if((event.key==='/'&&!editing)||((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k')){event.preventDefault();openSearch();}if(event.key==='Escape'&&document.body.classList.contains('menu-open')){closeMenu();menu.focus();}});
// Match user questions only to sections actually present in this edition.
const guideIntents=[
 ['features/game-detection.html#scan-your-game',
  ['vn scan','scan vn folder','try vn formats','without a profile','no profile','scan a game','unverified game','game detection']],
 ['features/game-detection.html#read-the-scan-results',
  ['detected','unverified','skipped','use detected files','scan results']],
 ['features/game-detection.html#check-an-xp3-archive',
  ['xp3','kirikiri','kiri kiri','xp3 archive','xp3 index']],
 ['features/export-and-patch.html#add-a-language-in-renpy',
  ['renpy','ren py','renpy language','add a language in ren py','add a language in renpy','switch languages','language selector']],
 ['features/screen-ocr.html#start-translating',
  ['ocr','screen ocr','translate on screen','capture dialogue','select dialogue','ocr overlay']],
 ['features/screen-ocr.html#install-tesseract-and-add-a-language',
  ['tesseract','install tesseract','get installer','add language','add ocr language','ocr languages','ocr models']],
 ['features/screen-ocr.html#read-japanese-text',
  ['vertical japanese','ignore furigana','furigana','japanese ocr']],
 ['features/screen-ocr.html#add-a-choice-area',
  ['add area','next area','save layout','load saved areas','ocr choices']],
 ['features/screen-ocr.html#try-a-recording-without-a-game',
  ['sample recording','ocr sample','moon archive ocr']],
 ['features/screen-ocr.html#continue-in-scriptneko-and-share-a-zip',
  ['ocr json','import recording','ocr player patch','use ocr format']],
 ['features/screen-ocr.html#play-a-translation',
  ['snocr','translation snocr','ocr player','scriptnekoocr exe','play with subtitles']],
 ['features/luna-and-overlay.html#record-directly-from-luna',
  ['record from luna','connect to luna','luna recording','luna overlay','luna websocket']],
 ['getting-started/first-project.html#choose-the-right-source',
  ['i have a folder','i have a folder or files','game folder','import a game folder','import a folder','choose a folder','manually','manual import','folder or files']],
 ['getting-started/first-project.html#choose-files-or-a-zip',
  ['import zip','import a zip','import files','files or zip','add files','upload a file']],
 ['features/luna-and-overlay.html#connect-a-local-luna-installation',
  ['luna','lunatranslator','luna translator','connect luna','install luna','luna setup']],
 ['features/luna-and-overlay.html#choose-an-overlay',
  ['overlay','native overlay','browser overlay','open overlay']],
 ['features/luna-and-overlay.html#optional-one-click-luna-launcher',
  ['luna launcher','luna shortcut','luna bat']],
 ['administration/settings.html#translation-and-providers',
  ['api key','api keys','ai key','set api key','add api key','set up ai','set up an api key','configure providers','configure ai','enter my api key','add my api key','set my api key']],
 ['getting-started/first-translation.html',
  ['translate a game','translate my game','translate your game','start translating','first translation','steam','steam library','translate a steam game','quick start']],
 ['features/import-json.html',
  ['json','json example','json sample','import json','translate a file','translate json','sample file','moon archive']],
 ['getting-started/first-project.html#invite-translators-through-cloudflare',
  ['cloudflare','cloudflare quick tunnel','cloudflare link','quick tunnel','invite translators','invite a friend','create an editing link']],
 ['getting-started/first-project.html#share-an-existing-project',
  ['share','share a project','share project','share link','project link']],
 ['getting-started/shared-project.html',
  ['open a shared project','shared project','sign in','log in','login','project invitation','join a project']],
 ['getting-started/game-compatibility.html#my-game-is-not-listed',
  ['game not listed','my game is missing','my game isn t listed','missing game','game not found','unsupported game','my game is not supported','game not supported']],
 ['features/export-and-patch.html#download-files',
  ['export files','download translated files','download my files','export translations','download translations']],
 ['features/export-and-patch.html#create-a-patch-for-players',
  ['create patch','create a patch','make a patch','make patch','build a patch','build an installer','create an installer','generate patch','generate a patch','export patch','patch for players']],
 ['getting-started/find-your-task.html#choose-the-right-output',
  ['patch','share a translation','share my translation','share translation','send my translation','give someone my translation','share a patch']],
 ['features/export-and-patch.html#apply-translation-to-your-game',
  ['apply','apply translation','apply my translation','run game','run the game','launch game','launch the game','start game','start the game','play game','play the game','play my game','play my translation','play my translated game','play translated game','test my translation','apply changes','game executable','choose exe','back up a game','play in my language']],
 ['features/export-and-patch.html#install-a-player-patch',
  ['install patch','install a patch','install the patch','patch installer','install translation','apply a patch','apply patch','i have a patch','install a translation','install a player patch','install the translation','scriptnekopatcher exe']],
 ['features/export-and-patch.html#remove-a-player-patch',
  ['remove patch','remove a patch','uninstall patch','uninstall a patch','restore original files','restore my game','undo patch','undo a patch']],
 ['features/collaboration.html#human-chat',
  ['chat','chat with a teammate','talk to a teammate','message a teammate','send a message','send message','team chat','human chat','chat with a translator','message a translator','chat with my team','direct message','project chat']],
 ['features/ai-assistant.html',
  ['ai chat','ask ai','assistant chat','project assistant']],
 ['operations/quick-fixes.html#the-game-still-shows-the-original-text',
  ['game still in english','game still in japanese','translation not showing','translation is not showing','translation missing in game','game still shows original text']],
 ['administration/users-and-sharing.html#forgotten-administrator-password',
  ['reset admin password','forgot password','forgot my password','forgot admin password']],
 ['reference/api.html#resolve-a-409-conflict',
  ['409','409 conflict','conflict 409','revision conflict','save conflict','http 409','http 409 conflict','error 409','api 409']],
 ['reference/api.html#edit-one-dialogue',
  ['updateentry','edit a dialogue','edit one entry','update an entry','update entry']]
];
const intentLinks=new Map(guideIntents.flatMap(([link,phrases])=>phrases.map(phrase=>[phrase,link])));
const tokenPattern=/[\p{L}\p{M}\p{N}_]+/gu;
const words=text=>fold(text).match(tokenPattern)||[];
function searchField(text){
 const tokens=words(text);
 return {text,phrase:tokens.join(' '),tokens:new Set(tokens)};
}
function prepareSearch(pages){
 return pages.map(page=>{
  const sections=[{title:'',id:'',offset:0},...page.headings].map((h,i)=>{
   const text=page.text.slice(h.offset,page.headings[i]?.offset).trim();
   const operations=(h.operations||[]).map(([name,verb,path,codes])=>{
    const route=verb+' '+path;
    return {name:fold(name),route:fold(route),path:fold(path),field:searchField(
     (name?name+' · ':'')+route+(codes?' · HTTP '+codes:''))};
   });
   return {id:h.id,heading:searchField(h.title),body:searchField(text),operations};
  });
  return {page,title:searchField(page.title),sections};
 });
}
const hasPhrase=(field,phrase)=>(' '+field.phrase+' ').includes(' '+phrase+' ');
function rankGuides(guides,query){
 const phrase=words(query).join(' ').replace(/^(?:(?:how|where) (?:do|can|should) i|how to|where to) /,'');
 if(!phrase)return [];
 const terms=phrase.split(' '),intent=intentLinks.get(phrase),exact=fold(query.trim());
 const httpCode=phrase.match(/^(?:(?:http|error|api) )?([1-5]\d\d)$/)?.[1];
 const matches=[];
 for(const {page,title,sections} of guides){
  let best=null;
  function offer(score,section,field=section.body){
   if(!best||score>best.score)best={score,page,anchor:section.id,heading:section.heading.text,text:field.text,terms};
  }
  if(title.phrase===phrase)offer(120,sections[0]);
  else if(hasPhrase(title,phrase))offer(88,sections[0]);
  else if(terms.every(t=>title.tokens.has(t)))offer(70,sections[0]);
  for(const section of sections){
   const {id,heading,body,operations}=section;
   if(intent===page.url+(id?'#'+id:''))offer(125,section);
   if(heading.phrase===phrase)offer(120,section);
   else if(httpCode&&page.url==='reference/api.html'&&heading.tokens.has(httpCode))offer(105,section);
   else if(hasPhrase(heading,phrase))offer(90+1/heading.tokens.size,section);
   else if(terms.every(t=>heading.tokens.has(t)))offer(75,section);
   else if(httpCode&&page.url==='reference/api.html'&&body.tokens.has(httpCode))offer(65,section);
   else if(terms.every(t=>body.tokens.has(t)))offer(hasPhrase(body,phrase)?60:40,section);
   else if(terms.every(t=>heading.tokens.has(t)||body.tokens.has(t)||title.tokens.has(t)))offer(20,section);
   for(const op of operations){
    if(op.name===exact||op.route===exact||op.path===exact)offer(110,section,op.field);
    else if(terms.every(t=>op.field.tokens.has(t)))offer(hasPhrase(op.field,phrase)?55:35,section,op.field);
   }
  }
  if(best)matches.push(best);
 }
 return matches.sort((a,b)=>b.score-a.score||a.page.title.localeCompare(b.page.title,'en'));
}
function highlight(node,text,terms){
 let start=0;
 for(const match of text.matchAll(tokenPattern)){
  if(!terms.includes(fold(match[0])))continue;
  node.append(document.createTextNode(text.slice(start,match.index)));
  const mark=document.createElement('mark');mark.textContent=match[0];node.append(mark);
  start=match.index+match[0].length;
 }
 node.append(document.createTextNode(text.slice(start)));
}
function excerpt(text,terms){
 let start=0;
 for(const token of text.matchAll(tokenPattern)){
  if(terms.includes(fold(token[0]))){start=Math.max(0,token.index-45);break;}
 }
 return (start?'…':'')+text.slice(start,start+180)+(text.length>start+180?'…':'');
}
let preparedSearch;
function search(){
 results.replaceChildren();
 if(!words(input.value).length){count.textContent='Type a word to search all guides.';return;}
 preparedSearch??=prepareSearch(index);
 const matches=rankGuides(preparedSearch,input.value);
 count.textContent=matches.length?matches.length+' matching '+(matches.length===1?'guide':'guides'):'No matching guides. Try another word.';
 for(const {page,anchor,heading,text,terms} of matches){
  const li=document.createElement('li'),link=document.createElement('a'),group=document.createElement('small'),title=document.createElement('strong'),snippet=document.createElement('p');
  link.href=base+page.url+(anchor?'#'+anchor:'');
  group.textContent=page.section;
  highlight(title,page.title+(heading?' → '+heading:''),terms);
  const prefix=(heading||page.title)+' #';
  const details=text.startsWith(prefix)?text.slice(prefix.length).trim():text;
  highlight(snippet,excerpt(details,terms),terms);
  link.append(group,title,snippet);li.append(link);results.append(li);
 }
}
input.addEventListener('input',search);
// The native search field otherwise consumes Escape to clear a nonempty query.
input.addEventListener('keydown',event=>{if(event.key==='Escape'&&!event.isComposing){event.preventDefault();closeSearch();return;}if(event.key==='ArrowDown'){event.preventDefault();results.querySelector('a')?.focus();}else if(event.key==='Enter'){results.querySelector('a')?.click();}});results.addEventListener('keydown',event=>{if(!['ArrowDown','ArrowUp'].includes(event.key))return;const links=[...results.querySelectorAll('a')],current=links.indexOf(document.activeElement);event.preventDefault();if(current===0&&event.key==='ArrowUp')input.focus();else links[Math.max(0,Math.min(links.length-1,current+(event.key==='ArrowDown'?1:-1)))]?.focus();});
const status=document.querySelector('.copy-status');let timer;
async function copy(text){try{if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText(text);else{const helper=document.createElement('textarea');helper.value=text;helper.className='copy-helper';const previous=document.activeElement;helper.setAttribute('aria-hidden','true');document.body.append(helper);helper.select();const ok=document.execCommand('copy');helper.remove();if(previous instanceof HTMLElement)previous.focus({preventScroll:true});if(!ok)throw Error('copy');}status.textContent='Copied to clipboard';}catch{status.textContent='Select the code and copy it manually';}clearTimeout(timer);timer=setTimeout(()=>status.textContent='',2500);}
document.querySelectorAll('.prose pre').forEach(pre=>{const code=pre.querySelector('code');if(!code)return;const button=document.createElement('button');button.type='button';button.className='copy-code';button.textContent='Copy';button.setAttribute('aria-label','Copy code block');button.addEventListener('click',()=>copy(code.textContent));pre.prepend(button);});
// Keep long references scannable while preserving every per-symbol deep link.
const tocList = toc.querySelector('ol');
if (tocList.querySelectorAll('.toc-level-3').length > 32) {
 const groups = new Map();
 let parent, nested;
 for (const row of [...tocList.children]) {
  const link = row.querySelector('a');
  if (row.classList.contains('toc-level-2')) {
   parent = row;
   nested = null;
  } else if (parent) {
   if (!nested) {
    const group = document.createElement('details');
    const label = document.createElement('summary');
    label.textContent = 'Show topics';
    nested = document.createElement('ol');
    group.className = 'topic-list';
    group.append(label, nested);
    parent.append(group);
   }
   nested.append(row);
   groups.set(link.hash, nested.parentElement);
  }
 }
 for(const group of new Set(groups.values())){
  const label=group.querySelector('summary');
  const update=()=>{ label.textContent=(group.open?'Hide':'Show')+' topics ('+group.querySelectorAll('li').length+')'; };
  group.addEventListener('toggle',update);
  update();
 }
 const revealTopic=()=>{
  const heading=document.getElementById(decodeURIComponentSafe(location.hash.slice(1)));
  if (!heading) return;
  let section = heading;
  while (section && !/^H[23]$/.test(section.tagName)) section=section.previousElementSibling;
  const group = section && groups.get('#'+section.id);
  if (group) group.open=true;
 };
 function decodeURIComponentSafe(fragment){try{return decodeURIComponent(fragment)}catch{return ''}}
 revealTopic();
 window.addEventListener('hashchange',revealTopic);
}
const anchors=[...document.querySelectorAll('.page-toc a[href^="#"]')];if('IntersectionObserver'in window){const observer=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){anchors.forEach(a=>{if(a.hash==='#'+entry.target.id)a.setAttribute('aria-current','true');else a.removeAttribute('aria-current');});}},{rootMargin:'-90px 0px -70% 0px'});document.querySelectorAll('.prose h2,.prose h3').forEach(h=>observer.observe(h));}
})();

/* Local game list. All titles and compatibility flags are in the HTML. */
(() => {
  const games = document.getElementById('game-list');
  if (!games) return;
  const input = games.querySelector('input[type="search"]');
  const video = games.querySelector('#game-video');
  const status = games.querySelector('#game-count');
  const empty = games.querySelector('.game-empty');
  const filters = [...games.querySelectorAll('[data-scope]')];
  const fold = value => value.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^\p{L}\p{N}]+/gu, '');
  const rows = [...games.querySelectorAll('tbody tr')].map(row => ({
    row, title: fold(row.querySelector('strong').textContent), id: row.id.slice(6)
  }));
  let scope = 'all';
  function refresh() {
    const query = fold(input.value.trim().replace(/^(?:steam\s*)?app\s*id\s*:?\s*(?=\d)/i, ''));
    let total = 0;
    for (const {row, title, id} of rows) {
      row.hidden = (scope !== 'all' && row.dataset.state !== scope)
        || (video.checked && row.dataset.video !== '1')
        || !(title.includes(query) || id.includes(query));
      if (!row.hidden) total++;
    }
    status.textContent = total + (total === 1 ? ' game' : ' games');
    empty.hidden = total !== 0;
    for (const filter of filters) filter.setAttribute('aria-pressed', String(filter.dataset.scope === scope));
  }
  input.addEventListener('input', refresh);
  video.addEventListener('change', refresh);
  filters.forEach(button => button.addEventListener('click', () => {
    scope = button.dataset.scope;
    refresh();
  }));
  empty.querySelector('button').addEventListener('click', () => {
    input.value = '';
    video.checked = false;
    scope = 'all';
    refresh();
    input.focus();
  });
  window.addEventListener('hashchange', () => {
    if (!/^#steam-[0-9]+$/.test(location.hash)) return;
    const target = document.getElementById(location.hash.slice(1));
    if (target && target.hidden) {
      input.value = '';
      video.checked = false;
      scope = 'all';
      refresh();
      target.scrollIntoView();
    }
  });
  games.querySelector('.game-tools').hidden = false;
  refresh();
})();
;(() => {
  function revealLinkedSetup() {
    const target = document.getElementById(location.hash.slice(1))
    if (target?.matches('details.setup-extra')) target.open = true
  }
  revealLinkedSetup()
  window.addEventListener('hashchange', revealLinkedSetup)
})()
