/* One opener's PiP or this standalone document. Commands stay in Editing/Drafts/EntryEdits. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-editing.d.ts').EditorEntry} Entry */
    /** @typedef {import('../docs/editor-runtime.d.ts').EditorLifetime} Lifetime */
    /** @typedef {{win:Window,life:Lifetime,standalone:boolean,style:HTMLLinkElement|null,control:import('../docs/editor-overlay.d.ts').OverlayWindowControl|null,bound:Readonly<Entry>|null,saveTimer:(()=>void)|null,resizeTimer:(()=>void)|null,geometryMounted:boolean}} Frame */
    /** @typedef {{frame:Frame,id:number,value:string,promise:Promise<boolean>,result?:boolean}} Observation */
    /** @param {import('../docs/editor-overlay.d.ts').OverlayPorts} ports */
    function create(ports) {
        const {document,window,readPreference:lsGet,writePreference:lsSet,t,esc,toast}=ports;
        const lifetime=ports.createLifetime(),defaultTitle=document.title;
        /** @type {Frame|null} */ let frame=null;
        /** @type {Window|null} */ let standalonePopup=null;
        /** @type {Promise<void>|null} */ let opening=null;
        /** @type {(()=>void)|null} */ let autoFocus=null;
        /** @type {(()=>void)|null} */ let autoTimeout=null;
        /** @type {Set<Observation>} */ const outcomes=new Set();
        let disposed=false;
        /** @param {string} key */ const key=key=>'overlay_'+key;
        /** @param {Frame} candidate */ const current=candidate=>lifetime.current()&&frame===candidate&&candidate.life.current()&&!candidate.win.closed;
        /** @param {Document} doc @param {string} id */ const input=(doc,id)=>/** @type {HTMLInputElement} */(doc.getElementById(id));
        /** @param {Document} doc */ const textarea=doc=>/** @type {HTMLTextAreaElement|null} */(doc.getElementById('ov-tgt'));
        function target() {return frame&&current(frame)?textarea(frame.win.document):null;}
        function stopAutostart() {autoFocus?.();autoTimeout?.();autoFocus=autoTimeout=null;if(document.title==='GTR Overlay Launcher')document.title=defaultTitle;}
        function autostart() {
            if(!lifetime.current())return;stopAutostart();document.title='GTR Overlay Launcher';
            // A launcher requesting PiP must focus the explicit browser action,
            // since the editor's quick action now chooses the native desktop.
            ports.showBrowserLauncher();
            const focus=()=>{if(!target())document.getElementById('overlay-toggle-btn')?.focus({preventScroll:true});};
            focus();autoFocus=lifetime.interval(focus,150);
            autoTimeout=lifetime.timeout(()=>{if(!target()){stopAutostart();toast(t('hook.overlayAutoFailed'),'err');}},20000);
        }
        function openStandalone() {
            if(!lifetime.current())return;
            if(standalonePopup&&!standalonePopup.closed){standalonePopup.focus();return;}
            const url=new URL(window.location.href);url.search='';url.searchParams.set('project_id',ports.projectId);url.searchParams.set('standalone_overlay','1');
            const selected=ports.selection().entry;
            if(selected?.file_key){url.searchParams.set('file',selected.file_key);url.searchParams.set('entry',String(selected.id));}
            const width=parseInt(lsGet(key('standalone_outer_width'))||'480',10)||480;
            const height=parseInt(lsGet(key('standalone_outer_height'))||'280',10)||280;
            standalonePopup=window.open(url.toString(),'_blank',`popup=yes,width=${Math.max(280,width)},height=${Math.max(160,height)}`);
            if(standalonePopup)stopAutostart();
            else toast(t('hook.overlayFailed'),'err');
        }
        async function open() {
            if(!lifetime.current())return;
            if(frame&&!frame.win.closed){try{frame.win.focus();}catch{}return;}
            if(opening)return opening;
            if(!ports.supported()){openStandalone();return;}
            const alive=lifetime.ticket();
            const request=(async()=>{
                try {
                    const savedWidth=parseInt(lsGet(key('window_width'))||'460',10),savedHeight=parseInt(lsGet(key('window_height'))||'240',10);
                    const win=await ports.requestPiP({width:Number.isFinite(savedWidth)?Math.max(240,Math.min(1600,savedWidth)):460,
                        height:Number.isFinite(savedHeight)?Math.max(120,Math.min(1000,savedHeight)):240,preferInitialWindowPlacement:false});
                    if(!alive()){try{win.close();}catch{}return;}
                    mount(win,false);stopAutostart();
                } catch {if(alive())toast(t('hook.overlayFailed'),'err');}
            })();
            opening=request;try{await request;}finally{if(opening===request)opening=null;}
        }
        /** @param {Window} win @param {boolean} standalone */
        function mount(win,standalone) {
            if(frame)releaseFrame(frame);
            frame={win,standalone,life:ports.createLifetime(),style:null,control:null,bound:null,saveTimer:null,resizeTimer:null,geometryMounted:false};
            build(frame);bind(frame);applySettings();render();
        }
        function enterStandalone() {
            if(!lifetime.current()||frame?.standalone)return;
            document.body.classList.add('standalone-overlay-mode');mount(window,true);
        }
        /** @param {Frame} own */
        function startControl(own) {
            const active=own.life.ticket();
            own.control=ports.createWindowControl(title=>{if(current(own)&&active())document.title=title;},
                message=>{if(current(own)&&active())status(message);},
                (callback,delay)=>own.life.timeout(callback,delay),token=>token());
            void own.control.start();
        }
        /** @param {Frame} own */
        function rememberGeometry(own) {
            if(!current(own)||own.win.screenX < -10000||own.win.screenY < -10000)return;
            for(const [name,value] of [['screen_x',own.win.screenX],['screen_y',own.win.screenY],['outer_width',own.win.outerWidth],['outer_height',own.win.outerHeight]]) {
                lsSet(key('standalone_'+name),String(Math.round(Number(value))));
            }
        }
        /** @param {Frame} own */
        function geometry(own) {
            if(!own.geometryMounted) {
                /** @param {string} name @param {number} fallback */
                const read=(name,fallback)=>{const number=parseInt(lsGet(key('standalone_'+name))||'',10);return Number.isFinite(number)?number:fallback;};
                try{own.win.resizeTo(Math.max(280,Math.min(1800,read('outer_width',480))),Math.max(160,Math.min(1200,read('outer_height',280))));}catch{}
                const x=read('screen_x',NaN),y=read('screen_y',NaN);if(Number.isFinite(x)&&Number.isFinite(y)){try{own.win.moveTo(x,y);}catch{}}
                own.geometryMounted=true;
            }
            own.life.interval(()=>rememberGeometry(own),500);
        }
        /** @param {Frame} own */
        function rememberSize(own) {
            own.resizeTimer?.();own.resizeTimer=own.life.timeout(()=>{
                own.resizeTimer=null;if(!current(own))return;
                lsSet(key('window_width'),String(Math.round(own.win.innerWidth)));lsSet(key('window_height'),String(Math.round(own.win.innerHeight)));
            },250);
        }
        /** @param {Frame} own @param {EventTarget|null} node @param {string} type @param {EventListener} handler */
        function on(own,node,type,handler) {if(!node)throw new Error('Overlay control is missing');own.life.listen(node,type,event=>{if(current(own))handler(event);});}
        /** @param {Frame} own */
        function bind(own) {
            const doc=own.win.document,bar=/** @type {HTMLElement} */(doc.querySelector('.ov-bar'));
            const localize=()=>{
                doc.documentElement.lang=document.documentElement.lang;
                doc.documentElement.dir=document.documentElement.dir;
                // The host document dispatches i18n:changed after a full apply.
                // A standalone overlay shares that document: translating its
                // body updates labels without broadcasting the same event again.
                ports.translateDocument(doc.body);
            };
            localize();
            const palette=()=>{doc.documentElement.dataset.theme=document.documentElement.dataset.theme||'light';fit();};
            palette();
            const observer=new window.MutationObserver(()=>{if(current(own))palette();});
            observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
            own.life.own(()=>observer.disconnect());
            own.life.listen(document,'i18n:changed',()=>{if(current(own))localize();});
            const settings=/** @type {HTMLElement} */(doc.getElementById('ov-settings')),gear=/** @type {HTMLButtonElement} */(doc.getElementById('ov-gear'));
            const ta=/** @type {HTMLTextAreaElement} */(textarea(doc));
            on(own,doc.getElementById('ov-prev'),'click',()=>ports.previous());on(own,doc.getElementById('ov-next'),'click',()=>ports.next());
            /** @param {boolean} open */ const showSettings=open=>{settings.style.display=open?'block':'none';gear.setAttribute('aria-expanded',String(open));};
            on(own,gear,'click',()=>showSettings(gear.getAttribute('aria-expanded')!=='true'));
            on(own,doc.getElementById('ov-settings-close'),'click',()=>{showSettings(false);gear.focus({preventScroll:true});});
            on(own,doc,'keydown',event=>{const e=/** @type {KeyboardEvent} */(event);
                if(e.key!=='Escape'||doc.querySelector('dialog[open]')||gear.getAttribute('aria-expanded')!=='true')return;
                e.preventDefault();e.stopPropagation();showSettings(false);gear.focus({preventScroll:true});});
            on(own,doc.getElementById('ov-close'),'click',()=>close());
            const persist=()=>{
                for(const [name,id] of [['show_speaker','speaker'],['show_src','src'],['show_nav','nav'],['standalone_frameless','frameless'],['standalone_collapse_header','collapse-header']])lsSet(key(name),input(doc,'ov-set-'+id).checked?'1':'0');
                for(const [name,id] of [['fontsize','fs'],['text_opacity','text-opacity'],['standalone_opacity','opacity']])lsSet(key(name),input(doc,'ov-set-'+id).value);
                applySettings();
            };
            for(const id of ['speaker','src','nav','frameless','collapse-header'])on(own,input(doc,'ov-set-'+id),'change',persist);
            on(own,input(doc,'ov-set-spellcheck'),'change',()=>ports.toggleSpellcheck(input(doc,'ov-set-spellcheck').checked));
            for(const id of ['fs','text-opacity','opacity'])on(own,input(doc,'ov-set-'+id),'input',persist);
            /** @type {{pointerX:number,pointerY:number,windowX:number,windowY:number,id:number}|null} */ let drag=null;
            let lastMove=0;
            const stopDrag=()=>{if(drag){try{bar.releasePointerCapture(drag.id);}catch{}drag=null;}};
            own.life.own(stopDrag);
            on(own,bar,'pointerdown',event=>{const e=/** @type {PointerEvent} */(event);
                if(!doc.body.classList.contains('frameless-window')||/** @type {Element|null} */(e.target)?.closest('button'))return;
                drag={pointerX:e.screenX,pointerY:e.screenY,windowX:own.win.screenX,windowY:own.win.screenY,id:e.pointerId};
                try{bar.setPointerCapture(e.pointerId);}catch{}e.preventDefault();});
            on(own,bar,'pointermove',event=>{const e=/** @type {PointerEvent} */(event);if(!drag||Date.now()-lastMove<35)return;lastMove=Date.now();
                own.control?.move(Math.round(drag.windowX+e.screenX-drag.pointerX),Math.round(drag.windowY+e.screenY-drag.pointerY));});
            on(own,bar,'pointerup',stopDrag);on(own,bar,'pointercancel',stopDrag);
            ta.spellcheck=ports.spellcheckEnabled();
            ta.lang=ports.spellcheckLanguage();
            on(own,ta,'input',()=>{ta.dataset.dirty='1';fit();status(t('hook.overlayEditing'));
                const id=Number(ta.dataset.entryId);if(Number.isSafeInteger(id)&&id>0)ports.prepare(id,ta.value);
                own.saveTimer?.();own.saveTimer=own.life.timeout(()=>{own.saveTimer=null;void commit();},650);});
            // A modal save conflict moves focus out of this field itself.
            // Treating that blur as another intent would reopen the same modal.
            on(own,ta,'blur',()=>{if(!doc.querySelector('dialog[open]'))void commit();});
            on(own,ta,'keydown',event=>{const e=/** @type {KeyboardEvent} */(event);if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();void commit();}});
            on(own,own.win,'resize',()=>rememberSize(own));
            if(own.style)on(own,own.style,'load',()=>fit());
            if(own.standalone){if(ports.localAllowed)startControl(own);geometry(own);}
            else own.life.listen(own.win,'pagehide',()=>{if(frame===own){void commit();releaseFrame(own);frame=null;}});
        }
        function settings() {
            return {src:lsGet(key('show_src'))!=='0',speaker:lsGet(key('show_speaker'))!=='0',nav:lsGet(key('show_nav'))!=='0',
                fontSize:Math.max(10,Math.min(20,parseInt(lsGet(key('fontsize'))||'15',10)||15)),
                opacity:Math.max(40,Math.min(100,parseInt(lsGet(key('standalone_opacity'))||'100',10)||100)),
                textOpacity:Math.max(20,Math.min(100,parseInt(lsGet(key('text_opacity'))||'100',10)||100)),
                frameless:lsGet(key('standalone_frameless'))==='1',collapseHeader:lsGet(key('standalone_collapse_header'))==='1'};
        }
        function applySettings() {
            if(!frame||!current(frame))return;const own=frame,doc=own.win.document,s=settings();
            /** @param {string} id @param {boolean} show */
            const display=(id,show)=>{const el=doc.getElementById(id);if(el)el.style.display=show?'':'none';};
            display('ov-speaker',s.speaker);display('ov-src',s.src);for(const id of ['ov-prev','ov-next','ov-counter'])display(id,s.nav);
            doc.documentElement.style.opacity='1';
            doc.documentElement.style.setProperty('--ov-text-alpha',Math.min(1,(s.textOpacity/100)/(own.standalone&&ports.localAllowed?s.opacity/100:1)).toFixed(3));
            doc.documentElement.style.setProperty('--ov-font-size',s.fontSize+'px');
            for(const [id,value] of [['speaker',s.speaker],['src',s.src],['nav',s.nav],['spellcheck',ports.spellcheckEnabled()],['frameless',s.frameless],['collapse-header',s.collapseHeader]])input(doc,'ov-set-'+id).checked=!!value;
            for(const [id,value] of [['fs',s.fontSize],['text-opacity',s.textOpacity],['opacity',s.opacity]])input(doc,'ov-set-'+id).value=String(value);
            for(const [id,value] of [['fs',s.fontSize+'px'],['text-opacity',s.textOpacity+'%'],['opacity',s.opacity+'%']]){const el=doc.getElementById('ov-set-'+id+'-val');if(el)el.textContent=String(value);}
            doc.querySelectorAll('.ov-standalone-setting').forEach(el=>{/** @type {HTMLElement} */(el).style.display=own.standalone&&ports.localAllowed?'':'none';});
            doc.body.classList.toggle('frameless-window',own.standalone&&ports.localAllowed&&s.frameless);doc.body.classList.toggle('header-collapsed',own.standalone&&ports.localAllowed&&s.collapseHeader);
            if(own.standalone)own.control?.style(s.opacity,s.frameless);fit();
        }
        function fit() {
            const ta=target();if(!ta||!frame)return;ta.style.height='auto';const cs=frame.win.getComputedStyle(ta);
            const border=(parseFloat(cs.borderTopWidth)||0)+(parseFloat(cs.borderBottomWidth)||0);ta.style.height=(ta.scrollHeight+border)+'px';
        }
        /** @param {string} text */ function status(text) {if(frame&&current(frame)){const el=frame.win.document.getElementById('ov-status');if(el)el.textContent=text||'';}}
        function render() {
            if(!frame||!current(frame))return;const own=frame,doc=own.win.document,ta=textarea(doc),selection=ports.selection(),entry=selection.entry;
            if(!ta)return;
            const old=ta.dataset.entryId||'',changed=!!old&&old!==String(entry?.id??'');
            if(changed&&ta.dataset.dirty==='1')void commit();
            own.bound=entry;
            const speaker=doc.getElementById('ov-speaker'),source=doc.getElementById('ov-src');
            if(speaker)speaker.textContent=entry?.speaker||'—';if(source)source.textContent=entry?.source_text||'';
            if(!entry){ta.value='';ta.dataset.entryId='';ta.dataset.dirty='0';status('');return;}
            if(changed||!old||doc.activeElement!==ta||ta.dataset.dirty!=='1') {
                const draft=ports.draftContent(entry.id),value=draft??entry.target_text??'';
                // Unchanged clean values keep caret/selection across remote metadata and resume.
                if(ta.value!==value)ta.value=value;
                ta.dataset.entryId=String(entry.id);ta.dataset.dirty=draft!==null?'1':'0';
            }
            ta.readOnly=!ports.canEdit||!!entry.is_locked;
            const counter=doc.getElementById('ov-counter');if(counter)counter.textContent=(selection.index+1)+' / '+selection.total;
            const previous=/** @type {HTMLButtonElement|null} */(doc.getElementById('ov-prev')),next=/** @type {HTMLButtonElement|null} */(doc.getElementById('ov-next'));
            if(previous)previous.disabled=selection.index<=0;if(next)next.disabled=selection.index>=selection.total-1;
            fit();status('');
        }
        /** @param {Observation} observation */
        function observe(observation) {
            if(observation.result===undefined)return;
            if(!current(observation.frame))return;
            outcomes.delete(observation);const ta=target();
            if(ta?.dataset.entryId!==String(observation.id)||ta.value!==observation.value)return;
            if(observation.result)ta.dataset.dirty='0';status(t(observation.result?'hook.overlaySaved':'hook.overlaySaveFailed'));
        }
        function commit() {
            if(!frame||!current(frame))return Promise.resolve(false);const own=frame,ta=textarea(own.win.document);
            own.saveTimer?.();own.saveTimer=null;
            if(!ta||ta.readOnly)return Promise.resolve(false);
            const id=Number(ta.dataset.entryId);if(!ta.dataset.entryId||ta.dataset.dirty!=='1')return Promise.resolve(true);
            if(!Number.isSafeInteger(id)||id<1)return Promise.resolve(false);
            const value=ta.value,entry=ports.findEntry(id)||(own.bound?.id===id?own.bound:null);
            if(entry&&value===(entry.target_text||'')&&ports.draftContent(id)===null){ta.dataset.dirty='0';status('');return Promise.resolve(true);}
            ports.prepare(id,value);status(t('hook.overlaySaving'));
            /** @type {Observation} */const observation={frame:own,id,value,promise:Promise.resolve(false)};outcomes.add(observation);
            observation.promise=ports.save(id,value,entry,ta.ownerDocument).then(result=>{observation.result=result;observe(observation);return result;},()=>{
                observation.result=false;observe(observation);return false;});return observation.promise;
        }
        function close() {
            if(!frame||!current(frame))return;const own=frame;
            if(target()?.dataset.dirty==='1')void commit();
            own.control?.dispose('close');own.control=null;releaseFrame(own);frame=null;
            try{own.win.close();}catch{}
        }
        /** @param {Frame} own */
        function releaseFrame(own) {
            if(own.standalone)rememberGeometry(own);
            own.control?.dispose();own.control=null;own.life.dispose();own.saveTimer=own.resizeTimer=null;
            for(const observation of outcomes)if(observation.frame===own)outcomes.delete(observation);
        }
        /** @param {boolean} enabled @param {string} language */
        function spellcheck(enabled,language) {const ta=target();if(ta&&frame){ta.spellcheck=enabled;ta.lang=language;input(frame.win.document,'ov-set-spellcheck').checked=enabled;}}
        function suspend() {
            if(!lifetime.current())return;
            if(frame&&current(frame)) {
                if(target()?.dataset.dirty==='1')void commit();
                if(frame.standalone)rememberGeometry(frame);
                frame.control?.dispose();frame.control=null;frame.life.suspend();frame.saveTimer=frame.resizeTimer=null;
            }
            stopAutostart();lifetime.suspend();opening=null;
        }
        function resume() {
            if(disposed||lifetime.current())return;lifetime.resume();
            if(frame&&!frame.win.closed){frame.life.resume();bind(frame);applySettings();render();for(const outcome of outcomes)observe(outcome);}
            else if(frame){releaseFrame(frame);frame=null;}
        }
        function dispose() {
            if(disposed)return;
            if(frame){const own=frame;if(current(own)&&target()?.dataset.dirty==='1')void commit();releaseFrame(own);frame=null;
                if(!own.standalone){try{own.win.close();}catch{}}}
            stopAutostart();lifetime.dispose();opening=null;disposed=true;
        }
        // The existing overlay markup is inserted below without changing its layout.
        /** @param {Frame} own */
        function build(own) {
            const doc=own.win.document;
            doc.documentElement.classList.add('overlay-editor');
            const style = doc.createElement('link');
            style.rel = 'stylesheet';
            // PiP/about:blank documents do not share the editor's URL resolution base.
            style.href = new URL(ports.stylesheet, window.location.href).href;
            // A separate document loads CSS asynchronously; measure the textarea again
            // once its actual font and padding are available.
            own.style=style;
            doc.head.appendChild(style);

            const bar = doc.createElement('div'); bar.className = 'ov-bar';
            bar.innerHTML = '<button id="ov-prev" data-i18n-title="hook.ovPrevious" data-i18n-aria-label="hook.ovPrevious" title="' + esc(t('hook.ovPrevious')) + '" aria-label="' + esc(t('hook.ovPrevious')) + '">‹</button>'
                + '<span class="sp" id="ov-speaker">—</span>'
                + '<span id="ov-counter"></span>'
                + '<button id="ov-next" data-i18n-title="hook.ovNext" data-i18n-aria-label="hook.ovNext" title="' + esc(t('hook.ovNext')) + '" aria-label="' + esc(t('hook.ovNext')) + '">›</button>'
                + '<button id="ov-gear" aria-controls="ov-settings" aria-expanded="false" data-i18n-title="hook.ovSettings" data-i18n-aria-label="hook.ovSettings" title="' + esc(t('hook.ovSettings')) + '" aria-label="' + esc(t('hook.ovSettings')) + '"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M5 4v16M12 4v16M19 4v16M2 8h6m1 8h6m1-10h6"/></svg></button>'
                + '<button id="ov-close" class="ov-close" data-i18n-title="hook.ovCloseWindow" data-i18n-aria-label="hook.ovCloseWindow" title="' + esc(t('hook.ovCloseWindow')) + '" aria-label="' + esc(t('hook.ovCloseWindow')) + '">✕</button>';

            const settings = doc.createElement('div'); settings.className = 'ov-settings'; settings.id = 'ov-settings';
            settings.innerHTML = `
                <header class="ov-settings-heading"><strong data-i18n="hook.ovSettings"></strong><button type="button" id="ov-settings-close" data-i18n-aria-label="common.close">×</button></header>
                <div class="ov-settings-grid"><section class="ov-settings-card"><h3 data-i18n="v3.design.overlay.visibility"></h3>                <label><input type="checkbox" id="ov-set-speaker"><span data-i18n="hook.ovShowSpeaker"></span></label>
                <label><input type="checkbox" id="ov-set-src"><span data-i18n="hook.ovShowSource"></span></label>
                <label><input type="checkbox" id="ov-set-nav"><span data-i18n="hook.ovShowNav"></span></label>
                <label><input type="checkbox" id="ov-set-spellcheck"><span data-i18n="editor.spellCheck"></span></label>
</section><section class="ov-settings-card"><h3 data-i18n="v3.design.overlay.text"></h3>                <label><span class="ov-setting-name" data-i18n="hook.ovFontSize"></span><input type="range" id="ov-set-fs" min="10" max="20" step="1"><span id="ov-set-fs-val" class="ov-setting-value"></span></label>
                <label><span class="ov-setting-name" data-i18n="hook.ovTextOpacity"></span><input type="range" id="ov-set-text-opacity" min="20" max="100" step="5"><span id="ov-set-text-opacity-val" class="ov-setting-value"></span></label></section><section class="ov-settings-card ov-standalone-setting"><h3 data-i18n="v3.design.overlay.window"></h3>                <label class="ov-standalone-setting"><span class="ov-setting-name" data-i18n="hook.ovWindowOpacity"></span><input type="range" id="ov-set-opacity" min="40" max="100" step="5"><span id="ov-set-opacity-val" class="ov-setting-value"></span></label>
                <label class="ov-standalone-setting"><input type="checkbox" id="ov-set-frameless"><span data-i18n="hook.ovHideTitlebar"></span></label>
                <label class="ov-standalone-setting"><input type="checkbox" id="ov-set-collapse-header"><span data-i18n="hook.ovCollapseHeader"></span></label></section></div>`

            const body = doc.createElement('div'); body.className = 'ov-body';
            body.innerHTML = '<div class="ov-src" id="ov-src"></div><textarea id="ov-tgt" spellcheck="false"></textarea>';
            /** @type {HTMLTextAreaElement} */(body.querySelector('#ov-tgt')).lang = ports.spellcheckLanguage();
            /** @type {HTMLTextAreaElement} */(body.querySelector('#ov-tgt')).setAttribute('data-i18n-aria-label', 'editor.translation');
            const status = doc.createElement('div'); status.className = 'ov-status'; status.id = 'ov-status';
            status.setAttribute('role', 'status');
            doc.body.append(bar, settings, body, status);

        }
        return Object.freeze({open,openStandalone,enterStandalone,autostart,target,render,spellcheck,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoEditorOverlay:Object.freeze({create})});
})(globalThis);
