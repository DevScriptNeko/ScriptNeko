/* Existing editor preferences and small controls, with one resource owner. */
(function(root){
    'use strict';
    /** @param {import('../docs/editor-preferences.d.ts').PreferencePorts} ports */
    function create({document,readPreference,writePreference,readGlobal,writeGlobal,
        createLifetime,t,spelling,targetLocale,spellcheckOverlay,refreshTags,refreshCounters,markCommentsSeen}) {
        const life=createLifetime();
        let fontSize=18,mounted=false,userMenuOpen=false;
        let focusRequested=false;
        let filesCollapsed=false,resourcesCollapsed=false;
        let spellingBusy=false,guestSpelling=false;
        /** @type {boolean|null} */let spellingRequested=null;
        const compactFiles=document.defaultView?.matchMedia('(max-width: 1024px)');
        /** @type {(()=>void)|null} */let toastTimer=null;
        /** @param {string} id */ const byId=id=>document.getElementById(id);
        function revealResourceTab(){
            if(!life.current())return;
            const tab=document.querySelector('.v2-tab-bar .v2-tab.active');
            const bar=tab?.closest('.v2-tab-bar');
            if(!(bar instanceof HTMLElement)||!tab)return;
            const viewport=bar.getBoundingClientRect(),selected=tab.getBoundingClientRect();
            if(!viewport.width||!selected.width)return;
            const left=viewport.left+bar.clientLeft,right=left+bar.clientWidth;
            if(selected.left<left)bar.scrollLeft+=selected.left-left;
            else if(selected.right>right)bar.scrollLeft+=selected.right-right;
        }
        const spellcheckEnabled=()=>spelling?spelling.state()?.values.enabled??false:guestSpelling;
        const spellcheckLanguage=()=>spelling?.state()?.values.language||targetLocale;
        const tagHighlightEnabled=()=>readGlobal('gtr_tag_highlight')!=='0';
        /** Collapsing changes presentation only: the selected resource, drafts
         * and searches remain mounted. On mobile the files drawer owns visibility.
         * @param {'files'|'resources'} name @param {boolean} collapsed */
        function applyPanelCollapse(name,collapsed){
            const panel=byId('v3-editor-panel'),button=byId(`editor-${name}-collapse`);
            const content=byId(`editor-${name}-content`);
            if(!panel||!button||!content)return;
            const effective=collapsed&&(name!=='files'||!compactFiles?.matches);
            const focusRegion=name==='files'?byId('editor-files'):content;
            if(effective&&document.activeElement!==button&&focusRegion?.contains(document.activeElement)){
                button.focus({preventScroll:true});
            }
            panel.classList.toggle(`sn-${name}-collapsed`,effective);
            content.hidden=effective;
            button.setAttribute('aria-expanded',String(!effective));
            const key=`editor.${name}${effective?'Expand':'Collapse'}`;
            button.dataset.i18nAriaLabel=key;button.dataset.i18nTitle=key;
            button.setAttribute('aria-label',t(key));button.title=t(key);
            if(name==='resources'&&!effective)revealResourceTab();
        }
        function applyPanelCollapses(){
            applyPanelCollapse('files',filesCollapsed);
            applyPanelCollapse('resources',resourcesCollapsed);
        }
        /** @param {'files'|'resources'} name */
        function togglePanelCollapse(name){
            if(!life.current())return;
            if(name==='files')filesCollapsed=!filesCollapsed;
            else resourcesCollapsed=!resourcesCollapsed;
            const collapsed=name==='files'?filesCollapsed:resourcesCollapsed;
            writePreference(`editor_${name}_collapsed`,collapsed?'1':'0');
            applyPanelCollapse(name,collapsed);
        }
        function applySpelling(){
            if(!life.current())return;
            const enabled=spellcheckEnabled(),language=spellcheckLanguage();
            const target=/** @type {HTMLTextAreaElement|null} */(byId('tgt-ta'));
            if(target){target.spellcheck=enabled;target.lang=language;}
            for(const id of ['settings-spellcheck-toggle','editor-options-spellcheck']){
                const checkbox=/** @type {HTMLInputElement|null} */(byId(id));
                if(checkbox){checkbox.checked=spellingRequested??enabled;checkbox.disabled=spellingBusy||!!spelling&&!spelling.state();}
            }
            spellcheckOverlay(enabled,language);
        }
        /** @param {boolean} enabled */
        function toggleSpellcheck(enabled){
            if(!life.current()||spellingBusy)return;
            if(!spelling){guestSpelling=enabled;applySpelling();return;}
            spellingBusy=true;spellingRequested=enabled;applySpelling();
            const current=life.ticket();
            void spelling.setEnabled(enabled).catch(error=>{
                if(current())toast(error instanceof Error?error.message:t('common.error'),'err');
            }).finally(()=>{spellingBusy=false;spellingRequested=null;applySpelling();});
        }
        function loadSpelling(){
            applySpelling();
            if(!spelling)return;
            const current=life.ticket();
            void spelling.load().then(()=>{if(current())applySpelling();},error=>{
                if(current()){applySpelling();toast(error instanceof Error?error.message:t('common.error'),'err');}
            });
        }
        /** @param {number} delta */
        function changeFontSize(delta){
            fontSize=Math.max(11,Math.min(22,fontSize+delta));
            document.documentElement.style.setProperty('--ed-font-size',fontSize+'px');
            const output=byId('editor-options-font');if(output)output.textContent=fontSize+' px';
            writePreference('editor_fontsize',String(fontSize));
        }
        /** @param {string} value */
        function setCharacterLimit(value){writePreference('gtr_char_limit',value);refreshCounters();}
        function applyFocus(){
            const button=byId('btn-focus-mode');
            const enabled=focusRequested&&(document.body.dataset.v3Scope!=='project'||document.body.dataset.v3Tab==='editor');
            const before=document.activeElement,wasEnabled=document.body.classList.contains('focus-mode');
            document.body.classList.toggle('focus-mode',enabled);
            button?.classList.toggle('active',enabled);
            if(button){
                const key=enabled?'editor.exitFocus':'editor.focusMode';
                delete button.dataset.i18n;
                const label=button.querySelector('.sn-focus-label');
                if(label){label.setAttribute('data-i18n',key);label.textContent=t(key);}
                button.dataset.i18nAriaLabel=key;button.dataset.i18nTitle=key;
                button.setAttribute('aria-label',t(key));button.title=t(key);
                button.setAttribute('aria-pressed',String(enabled));
            }
            revealResourceTab();
            if(enabled===wasEnabled)return;
            document.dispatchEvent(new CustomEvent('editor:focus-changed',{detail:{enabled}}));
            // Enabling focus hides its launcher/nav; the drawer owner has now
            // released inert. Keep focus in the editable view, not a hidden link.
            // WebKit does not focus a button on pointer activation. Its previous
            // tab control can therefore become hidden without being the launcher.
            const hiddenBefore=before instanceof HTMLElement&&before!==document.body&&!before.getClientRects().length;
            const target=enabled&&(before===button||byId('v3-sidebar')?.contains(before)||hiddenBefore)?byId('tgt-ta')
                :!enabled&&before===byId('focus-exit-btn')?button:null;
            if(target&&target.getClientRects().length&&!target.closest('[hidden],[inert]')&&
                (document.activeElement===before||document.activeElement===document.body))target.focus({preventScroll:true});
        }
        /** @param {boolean} enabled */
        function setFocus(enabled){focusRequested=enabled;writePreference('editor_focus',enabled?'1':'0');applyFocus();}
        function toggleFocusMode(){
            if(!life.current())return;
            const before=document.activeElement;
            setFocus(!focusRequested);
            // An explicit activation owns the destination even when pointer
            // clicks do not focus buttons. Automatic preference restoration does
            // not steal focus from another visible field.
            const target=focusRequested&&document.body.classList.contains('focus-mode')?byId('tgt-ta')
                :!focusRequested?byId('btn-focus-mode'):null;
            if(target&&target.getClientRects().length&&!target.closest('[hidden],[inert]')&&
                (document.activeElement===before||document.activeElement===document.body))target.focus({preventScroll:true});
        }
        function closeUserMenu(){userMenuOpen=false;const menu=byId('user-dropdown');if(menu)menu.style.display='none';}
        function toggleUserMenu(){if(!life.current())return;userMenuOpen=!userMenuOpen;const menu=byId('user-dropdown');if(menu)menu.style.display=userMenuOpen?'block':'none';}
        /** Only available resource tabs can replace the user's current choice.
         * Entry publication and presentation changes never call this owner.
         * @param {string} name @param {boolean} remember */
        function selectResourceTab(name,remember){
            if(!life.current())return;
            const tab=byId(`v2-tab-${name}`),pane=byId(`v2-pane-${name}`);
            if(!tab?.classList.contains('v2-tab')||!pane?.classList.contains('v2-tab-pane')||
                tab.closest('[hidden]')||tab.getAttribute('aria-disabled')==='true'||
                /** @type {HTMLButtonElement} */(tab).disabled)return;
            document.querySelectorAll('.v2-tab, .v2-tab-pane').forEach(el=>{el.classList.remove('active');if(el.classList.contains('v2-tab'))el.setAttribute('aria-selected','false');});
            tab.classList.add('active');pane.classList.add('active');tab.setAttribute('aria-selected','true');
            revealResourceTab();
            if(remember)writePreference('editor_resource_tab',name);
            if(name==='comments')void markCommentsSeen();
        }
        /** @param {string} name */
        function switchTab(name){selectResourceTab(name,true);}
        /** @param {boolean} enabled */
        function setTagHighlight(enabled){
            writeGlobal('gtr_tag_highlight',enabled?'1':'0');
            const checkbox=/** @type {HTMLInputElement|null} */(byId('tag-highlight-chk'));
            if(checkbox)checkbox.checked=enabled;
            const option=/** @type {HTMLInputElement|null} */(byId('editor-options-tags'));
            if(option)option.checked=enabled;
            refreshTags();
        }
        /** @param {string} html */
        function renderTagPills(html){
            if(!tagHighlightEnabled())return html;
            // The input contains escaped source and generated glossary spans.
            // Highlight text nodes only: regex replacement over serialized HTML
            // also rewrites braces/brackets in glossary data-* attributes.
            const template=document.createElement('template');template.innerHTML=html;
            const walker=document.createTreeWalker(template.content,4),nodes=[];
            while(walker.nextNode())nodes.push(walker.currentNode);
            for(const node of nodes){
                const text=node.textContent||'',matches=[...text.matchAll(/\{[^}]*\}|\[[^\]]*\]/g)];
                if(!matches.length)continue;
                const fragment=document.createDocumentFragment();let offset=0;
                for(const match of matches){
                    fragment.append(document.createTextNode(text.slice(offset,match.index)));
                    const tag=document.createElement('span'),assignment=match[0].match(/^\{([^}=]+)=([^}]*)\}$/);
                    if(assignment){
                        tag.className='tag-pill';const key=document.createElement('span');key.className='tag-pill-key';key.textContent=assignment[1]+'=';
                        tag.append(key,document.createTextNode(assignment[2]));
                    }else{tag.className='hl-tag '+(match[0].startsWith('[')?'hl-tag-square':'hl-tag-curly');tag.textContent=match[0];}
                    fragment.append(tag);offset=match.index+match[0].length;
                }
                fragment.append(document.createTextNode(text.slice(offset)));node.parentNode?.replaceChild(fragment,node);
            }
            return template.innerHTML;
        }
        function mount(){
            if(mounted||!life.current())return;
            mounted=true;life.own(()=>{mounted=false;closeUserMenu();});
            if(spelling)life.own(spelling.subscribe(applySpelling));
            const tabBar=document.querySelector('.v2-tab-bar');
            if(tabBar&&typeof root.ResizeObserver==='function'){
                const observer=new root.ResizeObserver(revealResourceTab);
                observer.observe(tabBar);life.own(()=>observer.disconnect());
            }
            life.listen(document,'keydown',event=>{
                const e=/** @type {KeyboardEvent} */(event);
                if(e.key==='Escape'&&!e.defaultPrevented&&document.body.classList.contains('focus-mode')&&!document.querySelector('dialog[open]')){
                    e.preventDefault();setFocus(false);
                }
            });
            life.listen(document,'v3:tab-changed',applyFocus);
            life.listen(document,'i18n:changed',applyFocus);
            life.listen(document,'i18n:changed',applyPanelCollapses);
            if(compactFiles)life.listen(compactFiles,'change',applyPanelCollapses);
            for(const name of /** @type {const} */(['files','resources'])){
                const button=byId(`editor-${name}-collapse`);
                if(button)life.listen(button,'click',()=>togglePanelCollapse(name));
            }
            life.listen(document,'click',event=>{
                if(userMenuOpen&&!byId('user-avatar-wrap')?.contains(/** @type {Node} */(event.target)))closeUserMenu();
            });
        }
        function start(){
            const charLimit=readPreference('gtr_char_limit');
            const charInput=/** @type {HTMLInputElement|null} */(byId('char-limit-input'));
            if(charLimit&&charInput)charInput.value=charLimit;
            const saved=Number(readPreference('editor_fontsize'));
            if(saved>=11&&saved<=22)fontSize=saved;
            document.documentElement.style.setProperty('--ed-font-size',fontSize+'px');
            const output=byId('editor-options-font');if(output)output.textContent=fontSize+' px';
            loadSpelling();
            const selectedTab=readPreference('editor_resource_tab');
            if(selectedTab)selectResourceTab(selectedTab,false);
            filesCollapsed=readPreference('editor_files_collapsed')==='1';
            resourcesCollapsed=readPreference('editor_resources_collapsed')==='1';
            applyPanelCollapses();
            setFocus(readPreference('editor_focus')==='1');
            const checkbox=/** @type {HTMLInputElement|null} */(byId('tag-highlight-chk'));
            if(checkbox)checkbox.checked=tagHighlightEnabled();
            const option=/** @type {HTMLInputElement|null} */(byId('editor-options-tags'));
            if(option)option.checked=tagHighlightEnabled();
            mount();
        }
        /** @param {string} message @param {string} [kind] */
        function toast(message,kind='ok'){
            if(!life.current())return;
            const node=byId('ed-toast');if(!node)return;
            toastTimer?.();node.textContent=message;node.className='show '+kind;
            const delay = Math.min(14000, Math.max(kind==='err' ? 8000 : 4200, String(message).length * 60));
            toastTimer=life.timeout(()=>{toastTimer=null;node.className='';},delay);
        }
        return Object.freeze({start,spellcheckEnabled,spellcheckLanguage,toggleSpellcheck,changeFontSize,setCharacterLimit,toggleFocusMode,
            toggleUserMenu,closeUserMenu,switchTab,tagHighlightEnabled,setTagHighlight,renderTagPills,toast,
            suspend(){life.suspend();},resume(){life.resume();mount();loadSpelling();applyFocus();applyPanelCollapses();},dispose(){life.dispose();}});
    }
    Object.assign(root,{ScriptNekoEditorPreferences:Object.freeze({create})});
})(globalThis);
