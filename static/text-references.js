/* One project-scoped picker and renderer. Stored graphics references are always $UUID. */
(function(root){
    'use strict';
    const ID=/^[a-f0-9]{32}$/;
    let sequence=0;
    /** @param {unknown} value @param {string} projectId */
    function graphicsChange(value,projectId){if(!value||typeof value!=='object'||Array.isArray(value))return false;const detail=/** @type {Record<string,unknown>} */(value);return ID.test(projectId)&&detail.project_id===projectId&&typeof detail.enabled==='boolean'&&typeof detail.revision==='string'&&/^[a-f0-9]{64}$/.test(detail.revision);}
    /** Canonical syntax shared with portable project import. Code examples remain literal.
     * @param {string} value @returns {Array<{id:string;start:number;end:number}>} */
    function graphicTokens(value){
        /** @type {Array<[number,number]>} */const fences=[];
        /** @type {{character:string;length:number;start:number}|null} */let open=null;
        for(const line of value.matchAll(/[^\r\n]*(?:\r\n|\r|\n|$)/g)){
            const match=line[0].match(/^ {0,3}(`{3,}|~{3,})([^\r\n]*)(?:\r\n|\r|\n)?$/);if(!match)continue;
            const run=match[1],index=line.index||0;
            if(open){if(run[0]===open.character&&run.length>=open.length&&/^[ \t]*$/.test(match[2])){fences.push([open.start,index+line[0].length]);open=null;}}
            else open={character:run[0],length:run.length,start:index};
        }
        if(open)fences.push([open.start,value.length]);
        const ranges=[...fences];let segmentStart=0;
        for(const [boundary,end] of [...fences,[value.length,value.length]]){
            const segment=value.slice(segmentStart,boundary),runs=Array.from(segment.matchAll(/`+/g));
            for(let index=0;index<runs.length;index++){
                const run=runs[index],position=run.index||0;let slashes=0;for(let cursor=position-1;cursor>=0&&segment[cursor]==='\\';cursor--)slashes++;
                if(slashes%2)continue;
                const closing=runs.findIndex((candidate,offset)=>offset>index&&candidate[0].length===run[0].length);
                if(closing<0)continue;
                ranges.push([segmentStart+position,segmentStart+(runs[closing].index||0)+runs[closing][0].length]);index=closing;
            }
            segmentStart=end;
        }
        const tokens=[];
        for(const match of value.matchAll(/(?<![\\\p{L}\p{N}_$])\$([a-f0-9]{32})(?![A-Za-z0-9_])/gu)){
            const start=match.index||0;if(!ranges.some(([from,to])=>start>=from&&start<to))tokens.push({id:match[1],start,end:start+match[0].length});
        }
        return tokens;
    }
    /** @param {import('../docs/text-references').ReferencePorts} ports @returns {import('../docs/text-references').TextReferences} */
    function create(ports){
        const {document,window,projectId}=ports;
        let alive=true,authorityStale=false;
        const validProject=ID.test(projectId);
        /** @type {Set<()=>void>} */const cleanups=new Set(),closers=new Set();
        /** @type {Set<AbortController>} */const reads=new Set();
        /** @type {Map<HTMLElement,()=>boolean>} */const trackedBodies=new Map();
        /** @type {Array<{ids:string[];resolve:(rows:import('../docs/text-references').GraphicReference[])=>void;reject:(error:unknown)=>void}>} */let pendingLookups=[];
        let lookupScheduled=false,navigationRequest=0;
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */const text=(key,values)=>ports.t(key,values);
        const enabled=()=>alive&&!authorityStale&&validProject&&ports.enabled();
        /** @param {string} query @param {AbortSignal} signal */
        async function query(query,signal){
            if(!enabled())return {references:/** @type {import('../docs/text-references').GraphicReference[]} */([]),has_more:false};
            const raw=await ports.api.request('/api/v1/projects/'+projectId+'/graphics/references?'+query,{signal});
            const result=/** @type {Record<string,unknown>} */(raw);
            if(!result||result.success!==true||result.project_id!==projectId||!Array.isArray(result.references)||result.references.length>50||typeof result.has_more!=='boolean')throw Error('Invalid scoped graphics references');
            const references=/** @type {import('../docs/text-references').GraphicReference[]} */(result.references);
            if(references.some(item=>!item||!ID.test(item.id)||typeof item.name!=='string'||typeof item.archived!=='boolean')||new Set(references.map(item=>item.id)).size!==references.length)throw Error('Invalid graphic reference identity');
            return {references,has_more:result.has_more};
        }
        // A render of many comments is one read burst. Merge names within that
        // microtask, at most 50 identities per request and two concurrent reads.
        // There is no persistent/TTL cache; navigation always authorizes afresh.
        async function flushLookups(){lookupScheduled=false;const requests=pendingLookups;pendingLookups=[];
            if(!enabled()){for(const pending of requests)pending.resolve([]);return;}
            const identities=Array.from(new Set(requests.flatMap(pending=>pending.ids)));
            /** @type {Map<string,import('../docs/text-references').GraphicReference>} */const found=new Map();
            try{for(let index=0;index<identities.length;index+=100){await Promise.all([identities.slice(index,index+50),identities.slice(index+50,index+100)].filter(chunk=>chunk.length).map(async ids=>{
                        const controller=new window.AbortController();reads.add(controller);try{const result=await query(new URLSearchParams({ids:ids.join(',')}).toString(),controller.signal);for(const row of result.references)found.set(row.id,row);}finally{reads.delete(controller);}
                    }));}
                for(const pending of requests)pending.resolve(pending.ids.flatMap(id=>{const row=found.get(id);return row?[row]:[];}));
            }catch(error){for(const pending of requests)pending.reject(error);}
        }
        /** @param {string[]} ids @returns {Promise<import('../docs/text-references').GraphicReference[]>} */
        function lookup(ids){return new Promise((resolve,reject)=>{pendingLookups.push({ids,resolve,reject});if(!lookupScheduled){lookupScheduled=true;window.queueMicrotask(()=>void flushLookups());}});}
        /** @param {HTMLElement} container @param {HTMLTextAreaElement} input @param {HTMLButtonElement} trigger @param {'mention'|'graphic'} kind @param {()=>void} beforeOpen */
        function picker(container,input,trigger,kind,beforeOpen){
            const panel=document.createElement('div'),search=document.createElement('input'),list=document.createElement('div'),status=document.createElement('p');
            const caption=kind==='mention'?'v3.tasks.mentionSomeone':'references.graphics',searchKey=kind==='mention'?'v3.tasks.mentionSearch':'references.searchGraphics';
            panel.className='sn-post-mention-picker';panel.dataset.referencePicker=kind;if(kind==='mention')panel.dataset.mentionPanel='';else panel.dataset.graphicPanel='';
            panel.id='sn-reference-picker-'+(++sequence);panel.setAttribute('popover','manual');panel.setAttribute('role','dialog');panel.setAttribute('aria-label',text(caption));
            search.type='search';search.className='sn-post-mention-search';if(kind==='mention')search.dataset.mentionSearch='';else search.dataset.graphicSearch='';
            search.placeholder=text(searchKey);search.setAttribute('aria-label',text(searchKey));search.setAttribute('role','combobox');search.setAttribute('aria-autocomplete','list');search.setAttribute('aria-expanded','false');
            list.className='sn-post-mention-list';list.id=panel.id+'-list';list.setAttribute('role','listbox');list.setAttribute('aria-label',text(caption));search.setAttribute('aria-controls',list.id);
            if(kind==='mention')list.dataset.mentionList='';else list.dataset.graphicList='';
            status.className='sn-post-mention-empty';status.setAttribute('role','status');panel.append(search,list,status);container.append(panel);
            trigger.setAttribute('aria-label',text(caption));trigger.title=text(caption);trigger.setAttribute('aria-controls',panel.id);trigger.setAttribute('aria-haspopup','dialog');trigger.setAttribute('aria-expanded','false');
            let disposed=false,start=0,end=0,fromTyping=false,composing=false,active=0,request=0,timer=0;
            /** @type {AbortController|null} */let read=null;
            /** @type {Array<{id:string;label:string;token:string}>} */let matches=[];
            /** @type {HTMLButtonElement[]} */let options=[];
            /** @type {Array<()=>void>} */const listeners=[];
            /** @type {Array<()=>void>} */let openListeners=[];
            /** @param {EventTarget} target @param {string} type @param {(event:Event)=>void} action @param {boolean} [capture] */
            const listen=(target,type,action,capture=false)=>{target.addEventListener(type,action,capture);listeners.push(()=>target.removeEventListener(type,action,capture));};
            /** @param {EventTarget} target @param {string} type @param {(event:Event)=>void} action @param {boolean} [capture] */
            const listenOpen=(target,type,action,capture=false)=>{target.addEventListener(type,action,capture);openListeners.push(()=>target.removeEventListener(type,action,capture));};
            const isOpen=()=>panel.matches(':popover-open');
            const cancelRead=()=>{++request;window.clearTimeout(timer);timer=0;read?.abort();if(read)reads.delete(read);read=null;};
            const close=()=>{cancelRead();for(const off of openListeners)off();openListeners=[];if(isOpen())panel.hidePopover();trigger.setAttribute('aria-expanded','false');search.setAttribute('aria-expanded','false');search.removeAttribute('aria-activedescendant');};
            closers.add(close);
            const position=()=>{if(!isOpen())return;const viewport=window.visualViewport,left=(viewport?.offsetLeft||0)+8,top=(viewport?.offsetTop||0)+8,width=viewport?.width||window.innerWidth,height=viewport?.height||window.innerHeight;
                panel.style.width=Math.max(0,Math.min(300,width-16))+'px';panel.style.maxHeight=Math.max(0,Math.min(350,height-16))+'px';panel.style.right=panel.style.bottom='auto';
                const anchor=trigger.getBoundingClientRect(),bounds=panel.getBoundingClientRect(),bottom=top+height-16,below=anchor.bottom+6,above=anchor.top-bounds.height-6;
                panel.style.left=Math.max(left,Math.min(anchor.left,left+width-16-bounds.width))+'px';panel.style.top=Math.max(top,Math.min(below+bounds.height<=bottom?below:above>=top?above:below,bottom-bounds.height))+'px';};
            /** @param {number} index @param {boolean} [scroll] */const select=(index,scroll=false)=>{active=options.length?(index+options.length)%options.length:0;options.forEach((item,offset)=>item.setAttribute('aria-selected',String(offset===active)));if(options[active]){search.setAttribute('aria-activedescendant',options[active].id);if(scroll)options[active].scrollIntoView({block:'nearest'});}else search.removeAttribute('aria-activedescendant');};
            /** @param {{id:string;label:string;token:string}[]} rows @param {boolean} more */
            const render=(rows,more)=>{matches=rows;options=[];list.replaceChildren();for(const row of rows){const option=document.createElement('button');option.type='button';option.className='sn-post-mention-option';option.textContent=row.label;option.dataset.referenceOption=row.id;if(kind==='mention')option.dataset.mentionUser=row.id;else option.dataset.graphicOption=row.id;option.id=list.id+'-'+row.id;option.setAttribute('role','option');option.tabIndex=-1;list.append(option);options.push(option);}status.textContent=more?text(kind==='mention'?'v3.tasks.mentionRefine':'references.refineGraphics',{count:50}):!rows.length?text(kind==='mention'?'v3.tasks.mentionNoMatches':'references.noGraphics'):'';status.hidden=!status.textContent;select(0);position();};
            const paint=()=>{cancelRead();const value=search.value.trim().slice(0,200),needle=value.toLocaleLowerCase();
                if(kind==='mention'){const rows=ports.users().filter(user=>Number.isSafeInteger(user.id)&&user.id>0&&typeof user.username==='string'&&user.username.length>0).map(user=>({id:String(user.id),label:user.username,token:/^[\p{L}\p{N}_]+$/u.test(user.username)&&user.username.toLocaleLowerCase()!=='all'?'@'+user.username:'@'+JSON.stringify(user.username)}));rows.push({id:'all',label:text('v3.tasks.mentionEveryone'),token:'@all'});const filtered=rows.filter(row=>row.label.toLocaleLowerCase().includes(needle));render(filtered.slice(0,50),filtered.length>50);return;}
                if(!enabled()){close();return;}render([],false);status.hidden=false;status.textContent=text('references.loading');const ticket=request;
                timer=window.setTimeout(()=>{timer=0;const controller=new window.AbortController();read=controller;reads.add(controller);
                    void query(new URLSearchParams({q:value,limit:'10'}).toString(),controller.signal).then(result=>{if(!disposed&&alive&&request===ticket&&isOpen()&&enabled())render(result.references.map(row=>({id:row.id,label:row.name,token:'$'+row.id})),result.has_more);}).catch(()=>{if(!disposed&&alive&&request===ticket&&isOpen()){render([],false);status.hidden=false;status.textContent=text('references.unavailable');}}).finally(()=>{reads.delete(controller);if(read===controller)read=null;});
                },160);
            };
            /** @param {{token:string}} match */const insert=match=>{if(input.disabled||input.readOnly||trigger.disabled||kind==='graphic'&&!enabled())return;if(fromTyping&&(input.selectionStart!==end||input.selectionEnd!==end)){close();return;}const prefix=start>0&&/[\p{L}\p{N}_@$\\]/u.test(input.value[start-1])?' ':'';input.setRangeText(prefix+match.token+' ',start,end,'end');start=end=input.selectionEnd;close();input.dispatchEvent(new window.Event('input',{bubbles:true}));input.focus({preventScroll:true});};
            /** @param {boolean} focus */const open=focus=>{if(disposed||input.disabled||input.readOnly||trigger.disabled||kind==='graphic'&&!enabled())return;if(!isOpen()){beforeOpen();for(const dismiss of closers)if(dismiss!==close)dismiss();panel.showPopover();
                    listenOpen(document,'pointerdown',event=>{if(event.target instanceof window.Node&&!panel.contains(event.target)&&!trigger.contains(event.target)&&event.target!==input)close();},true);
                    listenOpen(document,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close();input.focus({preventScroll:true});}},true);
                    listenOpen(document,'scroll',event=>{if(event.target instanceof window.Node&&panel.contains(event.target))return;if(panel.contains(document.activeElement)||document.activeElement===input)position();else close();},true);
                    listenOpen(window,'resize',position);if(window.visualViewport){listenOpen(window.visualViewport,'resize',position);listenOpen(window.visualViewport,'scroll',position);}}
                trigger.setAttribute('aria-expanded','true');search.setAttribute('aria-expanded','true');paint();if(focus)search.focus({preventScroll:true});};
            listen(trigger,'click',()=>{if(isOpen()){close();input.focus({preventScroll:true});return;}start=input.selectionStart;end=input.selectionEnd;fromTyping=false;search.value='';open(true);});
            listen(search,'input',paint);listen(list,'click',event=>{const option=event.target instanceof window.Element?event.target.closest('[data-reference-option]'):null;if(!(option instanceof window.HTMLElement))return;const match=matches.find(row=>row.id===option.dataset.referenceOption);if(match)insert(match);});
            /** @param {Event} event */const keys=event=>{if(!isOpen()||!(event instanceof window.KeyboardEvent)||composing||event.isComposing||event.keyCode===229)return;if(event.currentTarget===input&&['ArrowLeft','ArrowRight','Home','End','PageUp','PageDown'].includes(event.key)){close();return;}if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();select(active+(event.key==='ArrowDown'?1:-1),true);}else if(event.key==='Enter'&&matches[active]){event.preventDefault();insert(matches[active]);}else if(event.key==='Tab')close();};
            listen(search,'keydown',keys);listen(input,'keydown',keys);
            const refreshToken=()=>{if(input.selectionStart!==input.selectionEnd){if(fromTyping)close();return;}const cursor=input.selectionEnd,match=input.value.slice(0,cursor).match(kind==='mention'?/(?:^|[^\p{L}\p{N}_@$\\])@([\p{L}\p{N}_-]*)$/u:/(?:^|[^\p{L}\p{N}_@$\\])\$([\p{L}\p{N}_-]*)$/u);if(!match){close();return;}start=cursor-match[1].length-1;end=cursor;fromTyping=true;search.value=match[1];open(false);};
            listen(input,'compositionstart',()=>{composing=true;close();});listen(input,'compositionend',()=>{composing=false;refreshToken();});listen(input,'input',event=>{if(composing||event instanceof window.InputEvent&&event.isComposing){close();return;}refreshToken();});
            listen(document,'selectionchange',()=>{if(fromTyping&&isOpen()&&document.activeElement===input&&(input.selectionStart!==end||input.selectionEnd!==end))close();});listen(input,'click',close);
            const dispose=()=>{if(disposed)return;disposed=true;close();for(const off of listeners)off();closers.delete(close);panel.remove();cleanups.delete(dispose);};cleanups.add(dispose);return {close,dispose};
        }
        /** @param {Parameters<import('../docs/text-references').TextReferences['mountComposer']>[0]} options */
        function mountComposer(options){const {container,input}=options;
            /** @type {HTMLButtonElement[]} */const created=[];
            /** @param {string} kind @param {string} glyph */const trigger=(kind,glyph)=>{const button=document.createElement('button');button.type='button';button.className='btn-editor sn-post-tool sn-post-icon-tool';if(kind==='graphic')button.classList.remove('sn-post-icon-tool');button.textContent=glyph;button.dataset.referenceTrigger=kind;container.append(button);created.push(button);return button;};
            const mention=options.mentionTrigger||trigger('mention','@'),graphic=options.graphicTrigger||trigger('graphic',text('references.graphics'));
            const update=()=>{graphic.hidden=!enabled();if(!enabled())for(const close of closers)close();};update();
            const first=picker(container,input,mention,'mention',options.beforeOpen||(()=>{})),second=picker(container,input,graphic,'graphic',options.beforeOpen||(()=>{}));
            /** @param {Event} event */const updateLater=event=>{if(event instanceof window.CustomEvent&&(graphicsChange(event.detail,projectId)||(event.type==='module-access:stale'&&event.detail?.project_id===projectId)))window.queueMicrotask(()=>{if(alive)update();});};document.addEventListener('project:graphics-enabled-changed',updateLater);document.addEventListener('module-access:stale',updateLater);
            const dispose=()=>{first.dispose();second.dispose();document.removeEventListener('project:graphics-enabled-changed',updateLater);document.removeEventListener('module-access:stale',updateLater);for(const node of created)node.remove();cleanups.delete(dispose);};cleanups.add(dispose);return {close(){first.close();second.close();},dispose};
        }
        /** @param {HTMLElement} container @param {{current?:()=>boolean}} [options] */
        async function enhance(container,{current=()=>true}={}){
            for(const [body,isCurrent] of trackedBodies)if(!body.isConnected||!isCurrent())trackedBodies.delete(body);
            if(!alive)return;trackedBodies.set(container,current);if(!enabled()||!current())return;
            const walker=document.createTreeWalker(container,window.NodeFilter.SHOW_TEXT);
            /** @type {Array<{node:Text;text:string;matches:Array<{id:string;start:number;end:number}>}>} */const nodes=[];const ids=new Set();
            const tokens=graphicTokens(container.textContent||'');let base=0;
            for(let node=walker.nextNode();node;node=walker.nextNode()){if(!(node instanceof window.Text))continue;const offset=base;base+=node.data.length;if(node.parentElement?.closest('a,button,code,pre,textarea,[data-graphic-ref],[data-graphic-candidate]'))continue;
                const matches=tokens.filter(token=>token.start>=offset&&token.end<=base).map(token=>({...token,start:token.start-offset,end:token.end-offset}));if(!matches.length)continue;nodes.push({node,text:node.data,matches});for(const match of matches)if(ids.size<50)ids.add(match.id);}
            if(!ids.size)return;
            try{const result=await lookup(/** @type {string[]} */(Array.from(ids)));if(!enabled()||!current()||!container.isConnected)return;const found=new Map(result.map(row=>[row.id,row]));
                for(const row of nodes){if(!container.contains(row.node)||!row.node.parentNode||row.node.data!==row.text)continue;const fragment=document.createDocumentFragment();let offset=0;for(const match of row.matches){fragment.append(document.createTextNode(row.text.slice(offset,match.start)));const reference=found.get(match.id),raw=row.text.slice(match.start,match.end);if(reference){const link=document.createElement('a');link.className='dlg-ref-link';link.dataset.graphicRef=reference.id;link.dataset.graphicReferenceProject=projectId;link.dataset.graphicReferenceRaw=raw;link.textContent='$ '+reference.name;link.title=raw;const destination=new URL(window.location.href);destination.hash=new URLSearchParams({tab:'graphics',graphic:reference.id}).toString();link.href=destination.href;fragment.append(link);}else fragment.append(document.createTextNode(raw));offset=match.end;}fragment.append(document.createTextNode(row.text.slice(offset)));row.node.replaceWith(fragment);}
            }catch{/* Failed/unauthorized lookups stay harmless literal text. */}
        }
        /** @param {HTMLElement} container */function bind(container){
            /** @param {Event} event */const click=event=>{const target=event.target instanceof window.Element?event.target.closest('[data-graphic-ref]'):null;if(!(target instanceof window.HTMLAnchorElement)||!container.contains(target)||target.dataset.graphicReferenceProject!==projectId)return;if(event instanceof window.MouseEvent&&(event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||event.button!==0))return;event.preventDefault();const id=target.dataset.graphicRef||'';if(!enabled()||!ID.test(id))return;const controller=new window.AbortController(),ticket=++navigationRequest,sourceUrl=window.location.href;reads.add(controller);
                void query(new URLSearchParams({ids:id}).toString(),controller.signal).then(result=>{if(!enabled()||!target.isConnected||ticket!==navigationRequest||window.location.href!==sourceUrl)return;if(!result.references.some(item=>item.id===id)){target.replaceWith(document.createTextNode(target.dataset.graphicReferenceRaw||'$'+id));return;}const destination=new URL(window.location.href);destination.hash=new URLSearchParams({tab:'graphics',graphic:id}).toString();window.history.pushState(null,'',destination);document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'graphics',history:false}}));window.dispatchEvent(new window.PopStateEvent('popstate'));}).catch(()=>{if(target.isConnected&&ticket===navigationRequest)target.replaceWith(document.createTextNode(target.dataset.graphicReferenceRaw||'$'+id));}).finally(()=>reads.delete(controller));
            };
            container.addEventListener('click',click);const dispose=()=>{container.removeEventListener('click',click);cleanups.delete(dispose);};cleanups.add(dispose);return dispose;
        }
        function disableGraphics(){for(const close of closers)close();for(const controller of reads)controller.abort();for(const body of trackedBodies.keys())for(const link of body.querySelectorAll('[data-graphic-ref]'))if(link instanceof window.HTMLElement&&link.dataset.graphicReferenceProject===projectId)link.replaceWith(document.createTextNode(link.dataset.graphicReferenceRaw||''));}
        /** @param {Event} event */const changed=event=>{
            if(!alive||authorityStale||!(event instanceof window.CustomEvent)||!graphicsChange(event.detail,projectId))return;
            if(!event.detail.enabled)disableGraphics();
            else window.queueMicrotask(()=>{for(const [body,current] of [...trackedBodies])if(body.isConnected&&current())void enhance(body,{current});else trackedBodies.delete(body);});
        };
        /** @param {Event} event */const stale=event=>{if(!alive||!(event instanceof window.CustomEvent)||event.detail?.project_id!==projectId)return;authorityStale=true;disableGraphics();};
        document.addEventListener('project:graphics-enabled-changed',changed);document.addEventListener('module-access:stale',stale);cleanups.add(()=>{document.removeEventListener('project:graphics-enabled-changed',changed);document.removeEventListener('module-access:stale',stale);});
        return Object.freeze({mountComposer,enhance,bind,close(){for(const close of closers)close();},dispose(){if(!alive)return;alive=false;for(const controller of reads)controller.abort();reads.clear();trackedBodies.clear();for(const dispose of [...cleanups])dispose();}});
    }
    /** @param {Parameters<import('../docs/text-references').TextReferenceModule['createEditor']>[0]} ports */
    function createEditor(ports){const {document,window}=ports;let config=/** @type {Record<string,unknown>} */({});try{config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap')?.textContent||'{}');}catch{}let graphics=config.GRAPHICS_ENABLED===true;
        const locale=/** @type {Window & typeof globalThis & import('../docs/workspace-i18n').WorkspaceI18nRuntime} */(window);
        const controller=create({document,window,projectId:typeof config.PROJECT_ID==='string'?config.PROJECT_ID:'',api:/** @type {import('../docs/text-references').ReferenceApi} */(/** @type {unknown} */(window.scriptNekoApi)),enabled:()=>graphics&&config.isLoggedIn===true&&!config.guestLinkOnly,users:ports.users||(()=>[]),t:(key,values)=>locale.I18N.t(key,values)});
        let authorityStale=false;
        /** @param {Event} event */const changed=event=>{if(!authorityStale&&event instanceof window.CustomEvent&&graphicsChange(event.detail,typeof config.PROJECT_ID==='string'?config.PROJECT_ID:''))graphics=event.detail.enabled;};
        /** @param {Event} event */const stale=event=>{if(event instanceof window.CustomEvent&&event.detail?.project_id===config.PROJECT_ID){authorityStale=true;graphics=false;}};document.addEventListener('project:graphics-enabled-changed',changed);document.addEventListener('module-access:stale',stale);
        return Object.freeze({...controller,dispose(){authorityStale=true;document.removeEventListener('project:graphics-enabled-changed',changed);document.removeEventListener('module-access:stale',stale);controller.dispose();}});
    }
    Object.assign(root,{ScriptNekoTextReferences:Object.freeze({create,createEditor,graphicTokens})});
})(globalThis);
