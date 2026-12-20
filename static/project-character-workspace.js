/* Character presentation owns source review; configuration retains one durable CAS writer. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/project-character-workspace').SpeakerDiscovery} Discovery */
    /** @typedef {import('../docs/project-character-workspace').MappingView} MappingView */
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value && typeof value==='object' && !Array.isArray(value);
    /** @param {unknown} value @param {number} limit @returns {value is string} */
    const text=(value,limit)=>typeof value==='string' && value.isWellFormed() && Array.from(value).length<=limit;
    /** @param {unknown} value @returns {value is string} */
    const revision=value=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
    /** @param {unknown} value @param {number} maximum @param {number} [minimum] @returns {value is number} */
    const count=(value,maximum,minimum=0)=>typeof value==='number' && Number.isSafeInteger(value) && value>=minimum && value<=maximum;
    /** @param {unknown} value @param {string[]} keys @param {string[]} [optional] */
    const exact=(value,keys,optional=[])=>object(value) && keys.every(key=>Object.hasOwn(value,key)) && Object.keys(value).every(key=>keys.includes(key)||optional.includes(key));
    /** @param {string[]} left @param {string[]} right */
    const sameRecipes=(left,right)=>JSON.stringify(left)===JSON.stringify(right);
    /** Parse a bounded response before displaying it or treating it as a reviewed source snapshot.
     * @param {unknown} value @param {string} projectId @param {string} expectedRevision @param {string[]} recipes
     * @returns {Discovery} */
    function validateDiscovery(value,projectId,expectedRevision,recipes) {
        const fail=()=>{throw Object.assign(new Error('Invalid source speaker inventory.'),{code:'invalid_response'});};
        if(!exact(value,['success','project_id','configuration_revision','source_revision','recipe_names','speakers','files','summary']) || !object(value)
            || value.success!==true || value.project_id!==projectId || value.configuration_revision!==expectedRevision || !revision(value.source_revision)
            || !Array.isArray(value.recipe_names) || !sameRecipes(value.recipe_names,recipes)
            || !Array.isArray(value.speakers) || value.speakers.length>10000 || !Array.isArray(value.files) || value.files.length>5000
            || !exact(value.summary,['files_total','files_parsed','files_failed','dialogues_total','unknown_speaker_dialogues']) || !object(value.summary))return fail();
        const summary=value.summary;
        if(!count(summary.files_total,5000) || !count(summary.files_parsed,5000) || !count(summary.files_failed,5000)
            || !count(summary.dialogues_total,1000000) || !count(summary.unknown_speaker_dialogues,1000000)
            || summary.files_total!==value.files.length || summary.files_total!==summary.files_parsed+summary.files_failed)return fail();
        const files=new Set(),parsed=new Set();let dialogues=0;
        for(const file of value.files){
            if(!exact(file,['file_key','status','recipe_name','count'],['code','recipes']) || !object(file)
                || !text(file.file_key,4096) || !file.file_key || files.has(file.file_key)
                || !['parsed','error'].includes(/** @type {string} */(file.status)) || !count(file.count,100000)
                || (file.recipe_name!==null && (!text(file.recipe_name,256)||!recipes.includes(file.recipe_name)))
                || (file.code!==undefined && !text(file.code,128))
                || (file.recipes!==undefined && (!Array.isArray(file.recipes)||file.recipes.some(name=>!text(name,256)||!recipes.includes(name))))
                || (file.status==='error' && file.count!==0))return fail();
            files.add(file.file_key);if(file.status==='parsed')parsed.add(file.file_key);dialogues+=file.count;
        }
        if(parsed.size!==summary.files_parsed || dialogues!==summary.dialogues_total)return fail();
        const labels=new Set(),ids=new Set();let known=0;
        for(const speaker of value.speakers){
            if(!exact(speaker,['id','speaker','count','file_count','samples']) || !object(speaker) || !revision(speaker.id)
                || !text(speaker.speaker,512) || labels.has(speaker.speaker) || ids.has(speaker.id)
                || !count(speaker.count,1000000,1) || !count(speaker.file_count,summary.files_parsed,1)
                || !Array.isArray(speaker.samples) || speaker.samples.length>3
                || speaker.samples.some(sample=>!exact(sample,['file_key','source']) || !object(sample)
                    || !text(sample.file_key,4096)||!parsed.has(sample.file_key)||!text(sample.source,180)))return fail();
            labels.add(speaker.speaker);ids.add(speaker.id);known+=speaker.count;
        }
        if(known+summary.unknown_speaker_dialogues!==dialogues || new TextEncoder().encode(JSON.stringify(value)).byteLength>2*1024*1024)return fail();
        return /** @type {Discovery} */(/** @type {unknown} */(structuredClone(value)));
    }
    /** @param {import('../docs/project-character-workspace').CharacterWorkspacePorts} ports
     * @returns {import('../docs/project-character-workspace').CharacterWorkspace} */
    function create(ports) {
        const {document,window}=ports;
        const candidate=document.getElementById('v3-characters-workspace');
        if(!candidate)throw new Error('Character workspace unavailable.');
        const scope=candidate;
        /** @template {HTMLElement} T @param {string} id @returns {T} */
        const node=id=>{const value=document.getElementById(id);if(!value || !scope.contains(value))throw new Error('Character workspace control unavailable.');return /** @type {T} */(value);};
        const chooser=/** @type {HTMLSelectElement} */(node('v3-characters-section-select'));
        const scanButton=/** @type {HTMLButtonElement} */(node('v3-character-mapping-scan'));
        const status=node('v3-character-mapping-status'),summary=node('v3-character-mapping-summary');
        const warning=node('v3-character-mapping-warning'),unknown=node('v3-character-mapping-unknown');
        const acknowledge=/** @type {HTMLInputElement} */(node('v3-character-mapping-acknowledge'));
        const mappingHost=node('v3-character-mapping');
        const files=document.createElement('ul');files.className='sn-characters-scan-errors';warning.insertBefore(files,unknown);
        const tablist=scope.querySelector('[role="tablist"]') || scope;
        const tabs=()=>[...tablist.querySelectorAll('[data-characters-tab]')].filter(/** @returns {value is HTMLButtonElement} */value=>value instanceof window.HTMLButtonElement && !value.hidden && !value.disabled);
        const importSlot=scope.querySelector('[data-plugin-slot="characters.import"]');
        const importContainer=scope.querySelector('#v3-characters-imports');
        const savebar=scope.querySelector('.sn-settings-savebar');
        /** @type {Map<HTMLElement,{key:string,tab:HTMLButtonElement,option:HTMLOptionElement,heading:HTMLHeadingElement,observer:MutationObserver}>} */
        const importTabs=new Map();
        /** @type {Array<() => void>} */const cleanups=[];
        let section='list',opened=false,disposed=false,generation=0,reading=false;
        /** @type {AbortController|null} */let controller=null;
        /** @type {Discovery|null} */let discovery=null;
        /** @type {MappingView|null} */let mapping=null;
        /** @type {string[]} */let indexed=[];
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const t=(key,values={})=>/** @type {Window & typeof globalThis & import('../docs/workspace-i18n').WorkspaceI18nRuntime} */(window).I18N.t(key,values);
        const current=()=>opened && !disposed && ports.active();
        /** @param {EventTarget} target @param {string} type @param {EventListener} listener */
        function listen(target,type,listener){target.addEventListener(type,listener);cleanups.push(()=>target.removeEventListener(type,listener));}
        function cancel(){generation++;controller?.abort();controller=null;if(reading){reading=false;ports.onBusy();}}
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        function message(key,values={}){status.textContent=key?t(key,values):'';status.dataset.i18n=key;status.dataset.i18nValues=JSON.stringify(values);}
        /** @param {string} next @param {boolean} [load] */
        function select(next,load=true){
            if(!tabs().some(tab=>tab.dataset.charactersTab===next))return;
            section=next;
            for(const tab of tabs()){const selected=tab.dataset.charactersTab===section;tab.classList.toggle('active',selected);tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;}
            scope.querySelectorAll('[data-characters-section]').forEach(value=>{if(value instanceof window.HTMLElement)value.hidden=value.dataset.charactersSection!==section;});
            const importing=[...importTabs.values()].some(value=>value.key===section);
            if(importContainer instanceof window.HTMLElement)importContainer.hidden=!importing;
            if(savebar instanceof window.HTMLElement)savebar.hidden=importing;
            chooser.value=section;render();
            if(load && section==='mapping' && ports.isAdmin && !reading && (!discovery || discovery.configuration_revision!==ports.revision() || !sameRecipes(discovery.recipe_names,ports.recipes())))void scan();
        }
        /** Keep the existing plugin slot and mounted nodes alive; each importer owns one tab. */
        function syncImportTabs(){
            if(disposed || !importSlot)return;
            for(const [panel,value] of importTabs){
                if(panel.parentElement===importSlot)continue;
                value.observer.disconnect();value.tab.remove();value.option.remove();importTabs.delete(panel);
            }
            for(const panel of importSlot.children){
                if(!(panel instanceof window.HTMLElement) || importTabs.has(panel))continue;
                const id=panel.dataset.pluginId,heading=panel.querySelector(':scope > h3');
                if(!id || !/^[a-z][a-z0-9_-]{0,63}$/.test(id) || !(heading instanceof window.HTMLHeadingElement))continue;
                const key='plugin-'+id;
                if(tabs().some(tab=>tab.dataset.charactersTab===key))continue;
                const tab=document.createElement('button'),option=document.createElement('option');
                tab.type='button';tab.id='v3-characters-tab-'+key;tab.className='settings-tab';tab.dataset.charactersTab=key;
                tab.setAttribute('role','tab');tab.setAttribute('aria-controls','v3-characters-'+key);
                tab.setAttribute('aria-selected','false');tab.tabIndex=-1;
                option.value=key;
                const title=()=>{tab.textContent=heading.textContent;option.textContent=heading.textContent;};
                const observer=new window.MutationObserver(title);observer.observe(heading,{childList:true,characterData:true,subtree:true});title();
                panel.id='v3-characters-'+key;panel.dataset.charactersSection=key;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',tab.id);
                tablist.append(tab);chooser.append(option);importTabs.set(panel,{key,tab,option,heading,observer});
            }
            select(tabs().some(tab=>tab.dataset.charactersTab===section)?section:'list',false);
        }
        function requireReview(){
            document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'characters'}}));
            select('mapping',false);
        }
        function render(){
            if(disposed)return;
            const disabled=!current() || ports.blocked() || reading;
            scanButton.hidden=!ports.isAdmin;scanButton.disabled=disabled || !ports.isAdmin;acknowledge.disabled=disabled || !ports.isAdmin;
            if(discovery){
                summary.textContent=t('wizard.characterMapping.scanSummary',{files:discovery.summary.files_parsed,dialogues:discovery.summary.dialogues_total});
                const failed=discovery.summary.files_failed,unknownCount=discovery.summary.unknown_speaker_dialogues;
                warning.hidden=!failed && !unknownCount;
                const heading=warning.querySelector('p');if(heading)heading.hidden=!failed;
                const label=acknowledge.closest('label');if(label instanceof window.HTMLElement)label.hidden=!failed;
                unknown.hidden=!unknownCount;unknown.textContent=unknownCount?t('wizard.characterMapping.unknownSpeakers',{count:unknownCount}):'';
                files.replaceChildren();
                for(const file of discovery.files.filter(file=>file.status==='error')){const item=document.createElement('li');item.textContent=file.file_key;files.append(item);}
                files.hidden=!failed;
            }else{summary.textContent='';warning.hidden=true;}
            if(section!=='mapping' && !mapping)return;
            const avatars=ports.avatars();
            const characters=ports.characters().map(character=>({...character,...(avatars[character.id]?{portraitUrl:avatars[character.id]}:{})}));
            const speakers=discovery?discovery.speakers.map(speaker=>({name:speaker.speaker,count:speaker.count,samples:speaker.samples.map(sample=>sample.source)})):indexed.map(name=>({name,count:0,samples:[]}));
            const options={characters,speakers,disabled,readOnly:!ports.isAdmin,t:(/** @type {string} */key,/** @type {Readonly<Record<string,string|number>>|undefined} */values)=>t(key==='wizard.characterMapping.charactersTitle'?'v3.characters.charactersTitle':key==='wizard.characterMapping.noCharacters'?'v3.characters.mappingEmpty':key,values)};
            if(mapping)mapping.update(options);
            else mapping=window.ScriptNekoCharacterMapping.mount(mappingHost,{...options,onChange:characters=>{
                if(!current() || ports.blocked() || reading || !ports.isAdmin)return;
                ports.applyCharacters(characters);render();
            }});
        }
        /** @param {boolean} [verify] */
        async function scan(verify=false){
            const available=()=>!disposed && ports.active() && (verify || opened);
            if(!available() || !ports.isAdmin || ports.blocked() || reading)return false;
            const recipes=ports.recipes().slice(),configurationRevision=ports.revision();
            if(!revision(configurationRevision) || !recipes.length){message('wizard.selectTemplateAlert');return false;}
            const previous=discovery,acknowledged=acknowledge.checked,ticket=++generation;
            controller=new window.AbortController();const signal=controller.signal;reading=true;ports.onBusy();message('wizard.characterMapping.loading');render();
            const valid=()=>ticket===generation && available() && !signal.aborted;
            try{
                const response=await ports.read('/api/v1/projects/'+encodeURIComponent(ports.projectId)+'/speaker-discovery',{
                    method:'POST',json:{recipe_names:recipes,expected_revision:configurationRevision},signal,timeoutMs:0});
                if(!valid())return false;
                if(configurationRevision!==ports.revision() || !sameRecipes(recipes,ports.recipes())){message('wizard.characterMapping.changed');requireReview();return false;}
                const inventory=validateDiscovery(response,ports.projectId,configurationRevision,recipes);
                const changed=!!previous && (previous.source_revision!==inventory.source_revision || !sameRecipes(previous.recipe_names,inventory.recipe_names));
                discovery=inventory;acknowledge.checked=!changed && acknowledged;
                message(changed?'wizard.characterMapping.changed':'');render();
                if(verify && changed){requireReview();return false;}
                return true;
            }catch(error){if(valid()){status.textContent=ports.errorText(error);delete status.dataset.i18n;requireReview();}return false;}
            finally{if(ticket===generation){controller=null;reading=false;ports.onBusy();render();}}
        }
        listen(chooser,'change',()=>select(chooser.value));
        listen(tablist,'click',event=>{
            const tab=event.target instanceof window.Element?event.target.closest('[data-characters-tab]'):null;
            if(tab instanceof window.HTMLButtonElement && tabs().includes(tab))select(tab.dataset.charactersTab || 'list');
        });
        listen(scanButton,'click',()=>{void scan();});
        listen(tablist,'keydown',event=>{
            const available=tabs();
            if(!(event instanceof window.KeyboardEvent) || !(event.target instanceof window.HTMLButtonElement) || !available.includes(event.target))return;
            const direction=event.key==='ArrowRight'?1:event.key==='ArrowLeft'?-1:0;
            if(!direction && !['Home','End'].includes(event.key))return;
            event.preventDefault();const index=event.key==='Home'?0:event.key==='End'?available.length-1:(available.indexOf(event.target)+direction+available.length)%available.length;
            const tab=available[index];select(tab.dataset.charactersTab || 'list');tab.focus();
        });
        listen(document,'i18n:changed',()=>render());
        if(importSlot){
            const observer=new window.MutationObserver(syncImportTabs);observer.observe(importSlot,{childList:true});
            cleanups.push(()=>{observer.disconnect();for(const value of importTabs.values()){value.observer.disconnect();value.tab.remove();value.option.remove();}importTabs.clear();});
            syncImportTabs();
        }
        return Object.freeze({
            get busy(){return reading;},
            resume(){if(disposed)return;opened=true;select(section);},
            suspend(){opened=false;cancel();render();},
            render,
            /** @param {string[]} names */
            setSpeakers(names){if(disposed)return;if(!Array.isArray(names) || names.length>10000 || names.some(name=>!text(name,512)))throw new TypeError('Expected source speaker labels.');indexed=[...new Set(names)];render();},
            async beforeSave(){
                if(disposed || !ports.active() || ports.blocked() || reading)return false;
                if(!ports.isAdmin)return true;
                const needsInitialReview=!discovery && ports.requiresReview();
                if(!discovery && !needsInitialReview)return true;
                if(!await scan(true))return false;
                if(needsInitialReview){requireReview();message('v3.characters.needReview');return false;}
                if(!discovery)return false;
                if(discovery.summary.files_failed && !acknowledge.checked){requireReview();message('v3.characters.scanIncomplete');return false;}
                return true;
            },
            reset(){cancel();discovery=null;indexed=[];acknowledge.checked=false;message('');render();},
            dispose(){if(disposed)return;opened=false;disposed=true;cancel();for(const cleanup of cleanups)cleanup();mapping?.destroy();mapping=null;files.remove();}
        });
    }
    root.ScriptNekoProjectCharacterWorkspace=Object.freeze({create});
})(window);
