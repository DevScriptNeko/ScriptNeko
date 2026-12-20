/* Explicit tag commands own their receipts. Dialogue translation keeps its own revision. */
(function(root) {
    'use strict';
    const colors=['#a78bfa','#60a5fa','#34d399','#fbbf24','#fb7185','#94a3b8'];
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is number} */
    const count=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {unknown} value @returns {value is import('../docs/dialogue-tags').Tag} */
    const tag=value=>object(value)&&id(value.id)&&typeof value.name==='string'&&value.name.length<=80&&typeof value.color==='string'&&colors.includes(value.color)&&count(value.revision);
    /** @param {unknown} value @returns {value is import('../docs/dialogue-tags').TagState} */
    const state=value=>object(value)&&value.success===true&&count(value.revision)&&count(value.entry_revision)&&Array.isArray(value.tags)&&value.tags.length<=20&&value.tags.every(tag)&&typeof value.can_edit==='boolean';
    /** @param {unknown} value @returns {value is import('../docs/dialogue-tags').TagEntry} */
    const entry=value=>object(value)&&count(value.id)&&value.id>0&&typeof value.document_id==='string'&&typeof value.file_key==='string'&&typeof value.unit_id==='string'&&(value.source_text===null||typeof value.source_text==='string')&&(value.target_text===null||typeof value.target_text==='string');

    /** @param {{api:import('../docs/dialogue-tags').TagAPI,storage:import('../docs/dialogue-tags').TagPorts['storage'],key:string,scope:string}} ports */
    function createClient({api,storage,key,scope}) {
        let working=false;
        /** @param {unknown} value @returns {value is import('../docs/dialogue-tags').TagCommand} */
        function allowed(value) {
            if(!object(value)||!object(value.json)||!id(value.json.operation_id)||typeof value.path!=='string'||!value.path.startsWith(scope+'/'))return false;
            const suffix=value.path.slice(scope.length);
            return value.method==='POST'&&suffix==='/dialogue-tags'||value.method==='PATCH'&&/^\/dialogue-tags\/[a-f0-9]{32}$/.test(suffix)
                ||value.method==='PUT'&&/^\/documents\/(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\/entries\/[1-9]\d*\/tags$/.test(suffix);
        }
        function pending() {
            const raw=storage.getItem(key);if(raw===null)return null;
            if(raw.length>8192)throw new Error('Invalid pending tag command');
            let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid pending tag command');}
            if(!allowed(value))throw new Error('Invalid pending tag command');return value;
        }
        /** @param {import('../docs/dialogue-tags').TagCommand} [command] */
        async function run(command) {
            if(working)throw new Error('Tag command already in progress');
            const saved=pending();if(saved&&command)throw new Error('Resolve the pending tag command first');
            const value=saved||command;if(!allowed(value))throw new Error('Invalid tag command');
            const encoded=JSON.stringify(value);if(encoded.length>8192)throw new Error('Tag command too large');
            storage.setItem(key,encoded);working=true;
            try {
                const result=await api.request(value.path,{method:value.method,json:value.json});
                if(!object(result)||result.success!==true)throw new Error('Invalid tag response');
                storage.removeItem(key);return result;
            } catch(error) {
                if(object(error)&&error.uncertain===false)storage.removeItem(key);
                throw error;
            } finally {working=false;}
        }
        return Object.freeze({pending,run,busy:()=>working});
    }

    /** @param {import('../docs/dialogue-tags').TagPorts} ports @returns {import('../docs/dialogue-tags').TagController} */
    function create(ports) {
        const {document,window:view,projectId,api,t}=ports;
        const scope='/api/v1/projects/'+encodeURIComponent(projectId);
        const client=createClient({api,storage:ports.storage,key:ports.storageKey,scope});
        /** @type {import('../docs/dialogue-tags').TagSelection|null} */let selected=null;
        /** @type {import('../docs/dialogue-tags').TagState|null} */let shown=null;
        /** @type {import('../docs/dialogue-tags').Tag|null} */let browsing=null;
        let generation=0,pickerRead=0,browserRead=0,entryRead=0,active=true,disposed=false,pickerOffset=0,browserOffset=0,entryOffset=0;
        /** @type {Set<string>} */let chosen=new Set();
        /** @type {Array<()=>void>} */const cleanups=[];
        /** @param {string} name */const element=name=>{const node=document.getElementById(name);if(!node)throw new Error('Missing tag control: '+name);return node;};
        const picker=/** @type {HTMLDialogElement} */(element('dialogue-tag-picker'));
        const browser=/** @type {HTMLDialogElement} */(element('dialogue-tag-browser'));
        const menu=element('dialogue-tag-action-menu');
        /** @param {string} name */const input=name=>/** @type {HTMLInputElement} */(element(name));
        /** @param {string} name */const button=name=>/** @type {HTMLButtonElement} */(element(name));
        /** @param {string} name @param {string} key */function message(name,key){element(name).textContent=key?t(key):'';}
        /** @param {EventTarget} target @param {string} event @param {(event:Event)=>void} handler @param {boolean} [capture] */function listen(target,event,handler,capture=false){target.addEventListener(event,handler,capture);cleanups.push(()=>target.removeEventListener(event,handler,capture));}
        const menuOpen=()=>menu.matches(':popover-open');
        /** @param {boolean} [restoreFocus] */function closeMenu(restoreFocus=false){
            if(!menuOpen())return;
            menu.hidePopover();button('dialogue-tag-menu-trigger').setAttribute('aria-expanded','false');
            if(restoreFocus)button('dialogue-tag-menu-trigger').focus({preventScroll:true});
        }
        function positionMenu(){
            if(!menuOpen())return;
            const anchor=button('dialogue-tag-menu-trigger').getBoundingClientRect(),bounds=menu.getBoundingClientRect();
            const viewport=view.visualViewport,left=viewport?.offsetLeft||0,top=viewport?.offsetTop||0;
            const width=viewport?.width||view.innerWidth,height=viewport?.height||view.innerHeight;
            const y=anchor.bottom+6+bounds.height<=top+height-12?anchor.bottom+6:anchor.top-bounds.height-6;
            menu.style.left=Math.max(left+12,Math.min(anchor.right-bounds.width,left+width-bounds.width-12))+'px';
            menu.style.top=Math.max(top+12,Math.min(y,top+height-bounds.height-12))+'px';
        }
        /** @param {boolean} [last] */function openMenu(last=false){
            if(!active||disposed||!selected)return;
            input('tag-highlight-chk').setAttribute('aria-checked',String(input('tag-highlight-chk').checked));
            if(!menuOpen())menu.showPopover();
            button('dialogue-tag-menu-trigger').setAttribute('aria-expanded','true');positionMenu();
            const items=Array.from(menu.querySelectorAll('button:not(:disabled),input'));
            /** @type {HTMLElement|undefined} */(last?items.at(-1):items[0])?.focus({preventScroll:true});
        }
        /** @param {unknown} error */function failure(error) {
            const code=object(error)&&typeof error.code==='string'?error.code:'';
            return code==='conflict'||code==='operation_conflict'?'dialogueTags.conflict':code==='locked'?'dialogueTags.locked':'dialogueTags.error';
        }
        function pendingUI() {
            let pending=true;try{pending=!!client.pending();}catch{}
            button('dialogue-tag-retry').hidden=!pending;button('dialogue-tag-retry').disabled=client.busy();
            button('dialogue-tag-edit').disabled=!shown?.can_edit||pending||client.busy();
            button('dialogue-tag-apply').disabled=!shown?.can_edit||pending||client.busy();
            /** @type {HTMLButtonElement} */(element('dialogue-tag-create').querySelector('button')).disabled=pending||client.busy();
        }
        function paint() {
            const chips=element('dialogue-tag-chips');chips.replaceChildren();
            const header=element('dialogue-tag-header-chips');header.replaceChildren();
            header.hidden=!active||disposed||!selected||!shown?.tags.length;
            const countNode=element('dialogue-tag-count');countNode.textContent=String(shown?.tags.length||0);countNode.hidden=!shown?.tags.length;
            if(!header.hidden)for(const item of shown?.tags||[]) {
                const badge=document.createElement('span');badge.className='sn-dialogue-header-tag';badge.textContent=item.name;
                badge.setAttribute('role','listitem');badge.style.setProperty('--tag-color',item.color);
                badge.title=item.name;header.append(badge);
            }
            for(const item of (shown?.tags||[]).slice(0,5)) {
                const node=document.createElement('button');node.type='button';node.className='sn-dialogue-tag-chip';node.textContent=item.name;
                node.setAttribute('role','menuitem');node.tabIndex=-1;
                node.style.setProperty('--tag-color',item.color);node.title=t('dialogueTags.origin.'+(item.source||'browser'));
                node.onclick=()=>{closeMenu(true);void browse(item);};chips.append(node);
            }
            if(shown&&shown.tags.length>5){const node=document.createElement('span');node.textContent='+'+String(shown.tags.length-5);chips.append(node);}
            pendingUI();
        }
        /** @param {import('../docs/dialogue-tags').TagSelection|null} value */
        async function show(value) {
            selected=value?{...value}:null;shown=null;const epoch=++generation;
            pickerRead++;closeMenu();if(picker.open)picker.close();element('dialogue-tags').hidden=!selected||!active;
            paint();if(!value||!active||disposed)return;
            message('dialogue-tags-message','');
            try {
                const result=await api.request(scope+'/documents/'+encodeURIComponent(value.document_id)+'/entries/'+value.id+'/tags');
                if(epoch!==generation||!active||disposed)return;
                if(!state(result))throw new Error('Invalid tag state');shown=result;paint();
            }catch(error){if(epoch===generation&&active&&!disposed)message('dialogue-tags-message',failure(error));}
        }
        /** @param {'picker'|'browser'} target @param {boolean} [more] */
        async function loadCatalog(target,more=false) {
            const isPicker=target==='picker',epoch=isPicker?++pickerRead:++browserRead;
            const search=isPicker?'dialogue-tag-search':'dialogue-tag-browser-search';
            const list=element(isPicker?'dialogue-tag-options':'dialogue-tag-browser-list');
            const offset=more?(isPicker?pickerOffset:browserOffset):0;
            const query=new URLSearchParams({q:input(search).value,limit:'100',offset:String(offset)});
            try {
                const result=await api.request(scope+'/dialogue-tags?'+query);
                if(disposed||!active||epoch!==(isPicker?pickerRead:browserRead))return;
                if(!object(result)||!Array.isArray(result.tags)||!result.tags.every(tag)||!count(result.total))throw new Error('Invalid tag catalogue');
                if(!more)list.replaceChildren();
                for(const item of result.tags) {
                    if(isPicker) {
                        const row=document.createElement('label');row.className='sn-tag-option';
                        const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.checked=chosen.has(item.id);
                        const label=document.createElement('span');label.textContent=item.name;label.style.setProperty('--tag-color',item.color);
                        const countNode=document.createElement('small');countNode.textContent=String(item.entry_count||0);
                        checkbox.onchange=()=>{if(checkbox.checked){if(chosen.size>=20){checkbox.checked=false;message('dialogue-tag-picker-message','dialogueTags.limit');return;}chosen.add(item.id);}else chosen.delete(item.id);};
                        row.append(checkbox,label,countNode);list.append(row);
                    } else {
                        const row=document.createElement('button');row.type='button';row.className='sn-tag-option';
                        row.classList.toggle('is-active',browsing?.id===item.id);row.textContent=item.name+' · '+String(item.entry_count||0);
                        row.onclick=()=>{browsing=item;void loadEntries();void loadCatalog('browser');};list.append(row);
                    }
                }
                const next=offset+result.tags.length;
                if(isPicker)pickerOffset=next;else browserOffset=next;
                button(isPicker?'dialogue-tag-more':'dialogue-tag-browser-more').hidden=next>=result.total;
                if(!result.tags.length){const empty=document.createElement('p');empty.textContent=t('dialogueTags.empty');list.append(empty);}
            }catch(error){message(isPicker?'dialogue-tag-picker-message':'dialogue-tag-browser-message',failure(error));}
        }
        async function openPicker() {
            if(!shown?.can_edit||client.pending()||client.busy())return;
            chosen=new Set(shown.tags.map(item=>item.id));
            input('dialogue-tag-search').value='';message('dialogue-tag-picker-message','');picker.showModal();await loadCatalog('picker');
        }
        async function apply() {
            const current=selected,revision=shown?.revision,epoch=generation;
            if(!current||revision===undefined||!shown?.can_edit||client.busy())return;
            const command={path:scope+'/documents/'+encodeURIComponent(current.document_id)+'/entries/'+current.id+'/tags',
                method:/** @type {'PUT'} */('PUT'),json:{tag_ids:[...chosen].sort(),expected_revision:revision,operation_id:ports.operationId()}};
            try {
                const response=await client.run(command);
                if(epoch===generation&&state(response)){shown=response;paint();picker.close();message('dialogue-tags-message','dialogueTags.saved');}
            }catch(error){message('dialogue-tag-picker-message',failure(error));}finally{pendingUI();}
        }
        async function add() {
            const name=input('dialogue-tag-name').value.trim();if(!name||client.busy())return;
            const epoch=generation;
            try {
                const response=await client.run({path:scope+'/dialogue-tags',method:'POST',json:{name,
                    color:/** @type {HTMLSelectElement} */(element('dialogue-tag-color')).value,operation_id:ports.operationId()}});
                if(!object(response)||!tag(response.tag))throw new Error('Invalid tag response');
                if(epoch!==generation||disposed||!active)return;
                if(chosen.size<20)chosen.add(response.tag.id);input('dialogue-tag-name').value='';await loadCatalog('picker');
            }catch(error){message('dialogue-tag-picker-message',failure(error));}finally{pendingUI();}
        }
        /** @param {boolean} [more] */async function loadEntries(more=false) {
            if(!browsing)return;const selectedTag=browsing,epoch=++entryRead;
            element('dialogue-tag-browser-selected').textContent=selectedTag.name;
            const offset=more?entryOffset:0;
            try {
                const result=await api.request(scope+'/dialogue-tags/'+selectedTag.id+'/entries?'+new URLSearchParams({q:input('dialogue-tag-entry-search').value,limit:'25',offset:String(offset)}));
                if(disposed||!active||epoch!==entryRead)return;
                if(!object(result)||!Array.isArray(result.entries)||!result.entries.every(entry)||!count(result.total))throw new Error('Invalid tagged entries');
                const list=element('dialogue-tag-entries');if(!more)list.replaceChildren();
                for(const item of result.entries){const row=document.createElement('button');row.type='button';row.className='sn-tag-entry';
                    const title=document.createElement('strong');title.textContent=item.file_key+' · '+item.unit_id;
                    const source=document.createElement('span');source.textContent=(item.source_text||'').slice(0,250);
                    const translated=document.createElement('small');translated.textContent=(item.target_text||'').slice(0,250);
                    row.append(title,source,translated);row.onclick=()=>{browser.close();void ports.openEntry(item);};list.append(row);}
                entryOffset=offset+result.entries.length;button('dialogue-tag-entry-more').hidden=entryOffset>=result.total;
                if(!result.entries.length){const empty=document.createElement('p');empty.textContent=t('dialogueTags.noEntries');list.append(empty);}
                message('dialogue-tag-browser-message','');
            }catch(error){if(epoch===entryRead)message('dialogue-tag-browser-message',failure(error));}
        }
        /** @param {import('../docs/dialogue-tags').Tag} [item] */async function browse(item) {
            if(!active||disposed)return;browsing=item||null;input('dialogue-tag-browser-search').value='';input('dialogue-tag-entry-search').value='';
            element('dialogue-tag-entries').replaceChildren();element('dialogue-tag-browser-selected').textContent=item?.name||t('dialogueTags.choose');
            browser.showModal();await loadCatalog('browser');if(item)await loadEntries();
        }
        async function retry() {
            try{await client.run();message('dialogue-tags-message','dialogueTags.saved');await show(selected);}
            catch(error){message('dialogue-tags-message',failure(error));}finally{pendingUI();}
        }
        async function refresh() {
            if(client.busy()||disposed||!active)return;
            // A catalogue notification must not close a form or replace its
            // optimistic base while the person is choosing labels.
            if(picker.open) {await loadCatalog('picker');return;}
            await show(selected);
        }
        /** @param {string} name @param {()=>void} action */function debounce(name,action) {
            let timer=0;listen(input(name),'input',()=>{view.clearTimeout(timer);timer=view.setTimeout(action,250);});cleanups.push(()=>view.clearTimeout(timer));
        }
        listen(button('dialogue-tag-menu-trigger'),'click',()=>{if(menuOpen())closeMenu(true);else openMenu();});
        listen(button('dialogue-tag-menu-trigger'),'keydown',event=>{if(event instanceof view.KeyboardEvent&&['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();openMenu(event.key==='ArrowUp');}});
        listen(menu,'toggle',()=>{button('dialogue-tag-menu-trigger').setAttribute('aria-expanded',String(menuOpen()));});
        listen(menu,'keydown',event=>{
            if(!(event instanceof view.KeyboardEvent))return;
            if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeMenu(true);return;}
            if(event.key==='Tab'){closeMenu(true);return;}
            if(['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();event.stopPropagation();return;}
            if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;
            event.preventDefault();const items=Array.from(menu.querySelectorAll('button:not(:disabled),input'));
            const current=items.indexOf(/** @type {Element} */(document.activeElement));
            const next=event.key==='Home'?0:event.key==='End'?items.length-1:(current+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;
            /** @type {HTMLElement|undefined} */(items[next])?.focus({preventScroll:true});
        });
        listen(input('tag-highlight-chk'),'change',()=>{input('tag-highlight-chk').setAttribute('aria-checked',String(input('tag-highlight-chk').checked));});
        listen(view,'resize',positionMenu);listen(document,'scroll',positionMenu,true);
        if(view.visualViewport){listen(view.visualViewport,'resize',positionMenu);listen(view.visualViewport,'scroll',positionMenu);}
        listen(document,'pointerdown',event=>{if(menuOpen()&&event.target instanceof view.Node&&!menu.contains(event.target)&&!button('dialogue-tag-menu-trigger').contains(event.target))closeMenu();},true);
        listen(document,'keydown',event=>{if(menuOpen()&&event instanceof view.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();closeMenu(true);}},true);
        listen(document,'focusin',event=>{if(menuOpen()&&event.target instanceof view.Node&&!menu.contains(event.target)&&event.target!==button('dialogue-tag-menu-trigger'))closeMenu();});
        listen(button('dialogue-tag-edit'),'click',()=>{closeMenu(true);void openPicker();});listen(button('dialogue-tag-browse'),'click',()=>{closeMenu(true);void browse();});
        listen(button('dialogue-tag-apply'),'click',()=>{void apply();});listen(button('dialogue-tag-retry'),'click',()=>{void retry();});
        listen(element('dialogue-tag-create'),'submit',event=>{event.preventDefault();void add();});
        listen(button('dialogue-tag-more'),'click',()=>{void loadCatalog('picker',true);});listen(button('dialogue-tag-browser-more'),'click',()=>{void loadCatalog('browser',true);});
        listen(button('dialogue-tag-entry-more'),'click',()=>{void loadEntries(true);});
        debounce('dialogue-tag-search',()=>{void loadCatalog('picker');});debounce('dialogue-tag-browser-search',()=>{void loadCatalog('browser');});debounce('dialogue-tag-entry-search',()=>{void loadEntries();});
        listen(document,'i18n:changed',()=>{paint();});
        function suspend(){active=false;shown=null;generation++;pickerRead++;browserRead++;entryRead++;closeMenu();if(picker.open)picker.close();if(browser.open)browser.close();element('dialogue-tags').hidden=true;paint();}
        return Object.freeze({show,refresh,browse:()=>browse(),suspend,
            resume(){if(!disposed){active=true;void show(selected);}},dispose(){disposed=true;suspend();for(const cleanup of cleanups)cleanup();}});
    }
    if(typeof module!=='undefined')module.exports={create,createClient};
    else Object.assign(root,{ScriptNekoDialogueTags:Object.freeze({create,createClient})});
})(globalThis);
