(function(root) {
    'use strict';
    const commandError=key=>Object.assign(new Error(key),{messageKey:key});
    function createCommands(api, newId=()=>root.crypto.randomUUID()) {
        const states=new Map();
        const state=key=>{if(!states.has(key))states.set(key,{pending:null,busy:false,blocked:false});return states.get(key);};
        const validRevision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
        function send(key,url,revision,values) {
            const current=state(key);
            if(current.busy)return current.flight;
            if(current.blocked)return Promise.reject(commandError('pluginAdmin.reloadRequired'));
            if(!current.pending) {
                if(!validRevision(revision))return Promise.reject(commandError('pluginAdmin.invalidRevision'));
                current.pending={revision,operation_id:newId(),values:JSON.parse(JSON.stringify(values))};
            }
            current.busy=true;
            current.flight=(async()=>{
                try {
                    const command=current.pending;
                    const result=await api.request(url,{method:'POST',json:command,timeoutMs:120000});
                    if(result?.success!==true||result.operation_id!==command.operation_id||!validRevision(result.revision)||typeof result.replayed!=='boolean'||!Array.isArray(result.warnings))throw commandError('pluginAdmin.invalidReceipt');
                    current.pending=null;return result;
                } catch(error) {
                    if(error.status&&error.status<500&&!error.uncertain){current.pending=null;current.blocked=[401,403,409].includes(error.status);}
                    throw error;
                } finally {current.busy=false;}
            })();
            return current.flight;
        }
        return {state,send,validRevision,busy:()=>[...states.values()].some(s=>s.busy),reset:()=>{if([...states.values()].some(s=>s.busy))return false;states.clear();return true;}};
    }
    const ENGINE_CAPABILITIES=new Set(['formats','archive_codecs','package_codecs','image_codecs','game_profiles']);
    const AI_CAPABILITIES=new Set(['translation','vision','image_edit']);
    const PAGE_SIZE=12;
    const PROFILE_RELEASE_VALUES={platform:new Set(['pc','windows','linux','macos','android','ios','console','other']),
        distribution:new Set(['steam','gog','epic','microsoft_store','itch_io','retail','standalone','other'])};
    function profileMetadata(profile,translate){
        return ['platform','distribution'].map(kind=>{
            const code=PROFILE_RELEASE_VALUES[kind].has(profile?.[kind])?profile[kind]:'unknown';
            return {kind,code,label:translate('gameProfileMetadata.'+kind+'.'+code),title:translate('gameProfileMetadata.'+kind)};
        });
    }
    function pluginCategory(plugin,kind){
        const capabilities=plugin.capabilities||[];
        const engine=capabilities.some(value=>ENGINE_CAPABILITIES.has(value));
        const ai=capabilities.some(value=>AI_CAPABILITIES.has(value));
        return kind==='engines'?engine:kind==='providers'?ai:!engine&&!ai;
    }
    function pluginPage(plugins,{kind='utilities',query='',state='all',page=0}={},name=plugin=>plugin.name){
        const needle=query.trim().toLocaleLowerCase();
        const items=plugins.filter(plugin=>pluginCategory(plugin,kind)
            &&(state==='all'||state==='error'&&!!plugin.error||state==='enabled'&&plugin.enabled||state==='disabled'&&!plugin.enabled)
            &&(!needle||[name(plugin),plugin.id,plugin.description||'',...Object.values(plugin.registrations||{}).flat()].join(' ').toLocaleLowerCase().includes(needle)))
            .sort((a,b)=>String(name(a)).localeCompare(String(name(b)))||a.id.localeCompare(b.id));
        const last=Math.max(0,Math.ceil(items.length/PAGE_SIZE)-1),current=Math.max(0,Math.min(Number.isSafeInteger(page)?page:0,last));
        return {items:items.slice(current*PAGE_SIZE,(current+1)*PAGE_SIZE),total:items.length,page:current,limit:PAGE_SIZE};
    }
    async function profileZip(api,identity,signal) {
        if(typeof identity!=='string'||!/^[a-z][a-z0-9_-]{0,63}:[a-z][a-z0-9_-]{0,63}$/.test(identity))throw commandError('pluginCatalog.profileDownloadInvalid');
        const response=await api.raw('/api/v1/settings/game-profiles/'+encodeURIComponent(identity)+'/source.zip',
            {credentials:'same-origin',redirect:'error',signal});
        if(!response.ok){let data;try{data=await response.json();}catch{}throw new Error(typeof data?.error==='string'?data.error:'pluginCatalog.profileDownloadFailed');}
        const filename=(response.headers.get('Content-Disposition')||'').match(/(?:^|;)\s*filename="?([^";]+)"?(?:;|$)/i)?.[1];
        if(!/^application\/zip(?:;|$)/i.test(response.headers.get('Content-Type')||'')
            ||!filename||!/^profile_shared_[a-f0-9]{24}-[A-Za-z0-9_.+-]{1,100}\.zip$/.test(filename)||!response.body)
            throw commandError('pluginCatalog.profileDownloadInvalid');
        const reader=response.body.getReader(),chunks=[];let size=0;
        try{
            for(;;){const part=await reader.read();if(part.done)break;size+=part.value.byteLength;
                if(size>32*1024*1024)throw commandError('pluginCatalog.profileDownloadInvalid');chunks.push(part.value);}
        }catch(error){try{await reader.cancel();}catch{}throw error;}
        finally{reader.releaseLock();}
        if(!size)throw commandError('pluginCatalog.profileDownloadInvalid');
        return {blob:new Blob(chunks,{type:'application/zip'}),filename};
    }
    if(typeof module!=='undefined'&&module.exports){module.exports={createCommands,pluginCategory,pluginPage,profileMetadata,profileZip,PAGE_SIZE};return;}
    const text=(key,values)=>root.I18N.t(key,values);
    const errorText=error=>error.messageKey?text(error.messageKey):error.message;
    const pluginText=(plugin,key,fallback)=>{const full='plugins.'+plugin.id+'.'+key,value=text(full);return value===full?fallback:value;};
    const list=document.getElementById('plugin-settings-list');
    const translationList=document.getElementById('plugin-translation-list');
    const status=document.getElementById('plugin-settings-status');
    const catalogStatuses=[document.getElementById('plugin-catalog-status'),document.getElementById('translation-providers-status')];
    const dialog=document.getElementById('plugin-config-dialog');
    const forms=document.getElementById('plugin-config-forms');
    const reload=document.getElementById('plugin-settings-reload');
    const providerReload=document.getElementById('translation-providers-reload');
    if(!list||!translationList||!status||!dialog||!forms||!reload||!providerReload||catalogStatuses.some(element=>!element))return;
    const reloadButtons=[reload,providerReload];
    const commands=createCommands(root.scriptNekoApi);
    const bindings=[];
    let loaded=false,loading=false,catalog=[],defaultRevision,activePlugin=null,activeSource='plugins';
    let category='utilities',currentPage=0,providerPage=0,providerQuery='',profileGeneration=0,profileController=null,profileTimer=null;
    const installer=document.querySelector('.sn-plugin-installer');
    if(installer&&root.matchMedia?.('(max-width: 700px)').matches)installer.open=false;
    const search=document.getElementById('plugin-catalog-search'),stateFilter=document.getElementById('plugin-catalog-state');
    const ownerFilter=document.getElementById('plugin-profile-owner'),pager=document.getElementById('plugin-catalog-pager');
    const tabs=[...document.querySelectorAll('[data-plugin-category]')];
    if(!search||!stateFilter||!ownerFilter||!pager||tabs.length!==3)return;
    const views=new Map();
    function node(tag,className=''){
        const element=document.createElement(tag);if(className)element.className=className;return element;
    }
    function label(element,key,fallback='',attribute='textContent'){
        const update=()=>{const value=text(key);element[attribute]=value===key&&fallback?fallback:value;};
        update();bindings.push(update);return element;
    }
    function icon(name){
        const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
        svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
        const use=document.createElementNS('http://www.w3.org/2000/svg','use');
        use.setAttribute('href','#sn-global-'+name);svg.append(use);return svg;
    }
    function anyActionBusy(){return [...views.values()].some(view=>view.actionBusy);}
    function closeConfiguration(){dialog.classList.remove('active');activePlugin=null;}
    function paintDialog(){
        const view=views.get(activePlugin);if(!view)return;
        const heading=document.getElementById('plugin-config-title');
        const hint=document.getElementById('plugin-config-hint')||node('p','sn-plugin-readiness');
        hint.id='plugin-config-hint';hint.textContent=secretState(view.plugin);hint.hidden=!hint.textContent;
        heading.after(hint);
        document.getElementById('plugin-config-title').textContent=pluginText(view.plugin,'name',view.plugin.name);
        document.getElementById('plugin-config-description').textContent=pluginText(view.plugin,'description',view.plugin.description||'');
    }
    function openConfiguration(id,source='plugins'){
        const plugin=catalog.find(item=>item.id===id);if(!plugin||loading)return;
        const view=ensureView(plugin);ensureForm(plugin);activeSource=source;
        activePlugin=id;
        for(const other of views.values())if(other.form)other.form.hidden=other!==view;
        paintDialog();dialog.classList.add('active');view.paint();
        view.readStatus?.();
    }
    document.getElementById('plugin-config-close').addEventListener('click',closeConfiguration);
    dialog.addEventListener('click',event=>{if(event.target===dialog)closeConfiguration();});
    function refreshProviders(){
        const select=document.getElementById('plugin-default'),selected=select.value;
        select.replaceChildren();
        for(const plugin of catalog)if(plugin.enabled&&plugin.capabilities.includes('translation'))select.add(new Option(pluginText(plugin,'name',plugin.name),plugin.id));
        if(selected&&!catalog.some(plugin=>plugin.id===selected&&plugin.enabled&&plugin.capabilities.includes('translation'))){
            const unavailable=new Option(text('pluginAdmin.unavailableProvider',{id:selected}),selected);unavailable.disabled=true;select.add(unavailable);
        }
        select.value=selected;
    }
    function updateDefaultControls(){
        const state=commands.state('@default');
        document.getElementById('plugin-default').disabled=loading||state.busy||!!state.pending||state.blocked;
        const button=document.getElementById('plugin-default-save');button.disabled=loading||state.busy||state.blocked;
        button.textContent=text(state.pending?'pluginAdmin.retryProvider':'pluginAdmin.saveProvider');
        for(const button of reloadButtons)button.disabled=loading||commands.busy()||anyActionBusy();
    }
    function ensureView(plugin){
        if(!views.has(plugin.id))views.set(plugin.id,{plugin,rows:new Set(),form:null,inputs:new Map(),actionBusy:false,readStatus:null,paint(){paintRows(this);updateDefaultControls();}});
        return views.get(plugin.id);
    }
    function paintRows(view){
        const plugin=view.plugin,state=commands.state(plugin.id),pendingSettings=!!state.pending&&Object.hasOwn(state.pending.values,'settings');
        for(const {badge,configure,rowStatus}of view.rows){
            configure.disabled=loading;
            badge.textContent=text(state.pending?'v3.settingsDesign.global.pending':plugin.enabled?'pluginAdmin.enabled':'v3.settingsDesign.global.disabled');
            badge.className='sn-settings-badge sn-plugin-state-button'+(state.pending?' sn-settings-badge-warning':plugin.enabled?' sn-settings-badge-active':'');
            badge.disabled=loading||state.busy||state.blocked||view.actionBusy||pendingSettings;
            badge.setAttribute('aria-pressed',String(plugin.enabled));badge.setAttribute('aria-busy',String(state.busy));
            badge.title=state.pending?text('pluginAdmin.retrySave'):'';
            rowStatus.hidden=!view.message;
            if(view.message)ScriptNekoUI.message(rowStatus,view.message,!!view.messageError);
        }
    }
    function secretState(plugin){
        const secrets=Object.values(plugin.fields||{}).filter(field=>field.type.startsWith('secret'));
        if(!secrets.length)return '';
        return text(secrets.every(field=>field.configured)?'pluginAdmin.keysSaved':'pluginAdmin.keysNeeded');
    }
    function renderPlugin(plugin,group,source='plugins'){
        const view=ensureView(plugin),row=node('div','sn-plugin-row');row.dataset.pluginId=plugin.id;
        const symbol=node('span','sn-plugin-icon');symbol.append(icon(pluginCategory(plugin,'engines')?'code':pluginCategory(plugin,'providers')?'sliders':'plug'));
        const main=node('div','sn-plugin-main'),heading=node('h4'),name=node('span'),version=node('span','sn-plugin-version');
        name.textContent=pluginText(plugin,'name',plugin.name);version.textContent=plugin.version;heading.append(name,version);
        const description=node('p');description.textContent=pluginText(plugin,'description',plugin.description||plugin.name);main.append(heading);
        if(name.textContent!==description.textContent)main.append(description);
        const readiness=secretState(plugin);
        if(readiness){const state=node('p','sn-plugin-readiness');state.textContent=readiness;main.append(state);}
        if(pluginCategory(plugin,'engines')){
            if(description.textContent.length>100){const details=node('details'),summary=node('summary');summary.textContent=text('pluginAdmin.description');details.append(summary,description);main.append(details);}
            const counts=node('div','sn-plugin-registration-counts');
            for(const key of ENGINE_CAPABILITIES){const count=plugin.registrations?.[key]?.length||0;if(!count)continue;
                const item=node('span');item.textContent=text('pluginCatalog.registration.'+key,{count});counts.append(item);}
            if(counts.childElementCount)main.append(counts);
        }
        if(plugin.error){const error=node('p','sn-settings-status');ScriptNekoUI.message(error,plugin.error,true);main.append(error);}
        const rowStatus=node('p','sn-settings-status');rowStatus.hidden=true;rowStatus.setAttribute('role','status');rowStatus.setAttribute('aria-live','polite');main.append(rowStatus);
        const controls=node('div','sn-plugin-controls'),badge=node('button','sn-settings-badge sn-plugin-state-button'),configure=node('button','btn btn-secondary');
        badge.type=configure.type='button';badge.dataset.pluginToggle=plugin.id;configure.dataset.pluginConfigure=plugin.id;
        const configureText=node('span');configureText.textContent=text('v3.settingsDesign.global.configure');configure.append(icon('sliders'),configureText);
        configure.addEventListener('click',()=>openConfiguration(plugin.id,source));
        badge.addEventListener('click',()=>{ensureForm(plugin);const state=commands.state(plugin.id);if(state.pending&&Object.hasOwn(state.pending.values,'settings'))return;return view.commit({enabled:!plugin.enabled});});
        controls.append(badge,configure);row.append(symbol,main,controls);group.append(row);view.rows.add({badge,configure,rowStatus});paintRows(view);
    }
    function modelChoices(fieldBox,input,caption,items){
        if(!Array.isArray(items))return;
        const ids=[...new Set(items.filter(id=>typeof id==='string'&&id.trim()&&id.length<=200))];
        if(!ids.length)return;
        fieldBox.classList.add('sn-plugin-model-field');
        caption.id=input.id+'-caption';
        const group=node('div','sn-plugin-model-choices');
        group.setAttribute('role','group');group.setAttribute('aria-labelledby',caption.id);
        const choices=ids.map(id=>{
            const button=node('button','btn btn-secondary btn-sm');
            button.type='button';button.textContent=id;button.value=id;
            button.addEventListener('click',()=>{
                if(input.disabled||input.value===id)return;
                input.value=id;
                input.dispatchEvent(new Event('input',{bubbles:true}));
                input.dispatchEvent(new Event('change',{bubbles:true}));
            });
            group.append(button);
            return button;
        });
        function reflect(){
            for(const button of choices)button.setAttribute('aria-pressed',String(input.value.trim()===button.value));
        }
        input.addEventListener('input',reflect);reflect();
        fieldBox.append(group);
    }
    function ensureForm(plugin){
        const view=ensureView(plugin);if(view.form)return view;
        const form=node('form','plugin-card sn-plugin-form');form.hidden=true;form.dataset.pluginId=plugin.id;
        const localStatus=node('p','sn-settings-status');localStatus.setAttribute('role','status');localStatus.setAttribute('aria-live','polite');
        const enabledLabel=node('label','sn-plugin-toggle');
        const enabled=node('input');enabled.type='checkbox';enabled.checked=plugin.enabled;
        const enabledCaption=node('span');label(enabledCaption,'pluginAdmin.enabled');enabledLabel.append(enabled,enabledCaption);form.append(enabledLabel);
        const fields=node('div','sn-plugin-fields');const inputs=new Map();
        for(const [key,field]of Object.entries(plugin.fields)){
            const secret=field.type.startsWith('secret');
            const fieldBox=node('div','sn-settings-field'+(secret?' sn-plugin-secret-row':''));
            const fieldLabel=node('label');const caption=node('span');label(caption,'plugins.'+plugin.id+'.settings.'+key+'.label',field.label||key);fieldLabel.append(caption);
            const input=node(field.type==='secret_list'?'textarea':'input',secret?'form-input sn-settings-secret':'form-input');
            input.id='plugin-'+plugin.id+'-'+key;fieldLabel.htmlFor=input.id;
            if(field.min!==undefined)input.min=field.min;if(field.max!==undefined)input.max=field.max;
            if(['integer','number'].includes(field.type))input.step=field.type==='number'?'any':'1';
            input.required=field.type!=='boolean'&&!!field.required&&!(secret&&field.configured);
            if(field.type!=='secret_list')input.type=secret?'password':field.type==='boolean'?'checkbox':['integer','number'].includes(field.type)?'number':'text';
            if(field.type==='boolean')input.checked=!!plugin.values[key];else input.value=secret?'':plugin.values[key]??'';
            if(secret){
                input.autocomplete='new-password';input.spellcheck=false;
                input.placeholder=text(field.configured?'pluginAdmin.secretConfigured':'pluginAdmin.secretPlaceholder');
                const clear=node('button','btn btn-secondary');clear.type='button';label(clear,'pluginAdmin.removeSecret');
                clear.addEventListener('click',()=>{input.value='';input.dataset.clear='true';input.placeholder=text('pluginAdmin.secretWillRemove');});
                clear.hidden=!field.configured;
                fieldBox.append(fieldLabel,input,clear);
            }else if(field.type==='boolean'){
                fieldLabel.className='sn-plugin-toggle';fieldLabel.prepend(input);fieldBox.append(fieldLabel);
            }else fieldBox.append(fieldLabel,input);
            if(key==='model'&&field.type==='string'&&plugin.capabilities.includes('translation')){
                modelChoices(fieldBox,input,caption,field.suggestions);
            }
            fields.append(fieldBox);inputs.set(key,{input,field});
        }
        form.append(fields,localStatus);
        const footer=node('div','sn-settings-actions');
        const save=node('button','btn btn-primary');save.type='submit';save.textContent=text('pluginAdmin.save');footer.append(save);form.append(footer);
        Object.assign(view,{form,inputs,paint,commit});
        function paint(){
            const state=commands.state(plugin.id),locked=loading||state.busy||!!state.pending||state.blocked;
            for(const input of form.querySelectorAll('input,textarea'))input.disabled=locked;
            save.disabled=loading||state.busy||state.blocked||view.actionBusy;
            save.textContent=text(state.pending?'pluginAdmin.retrySave':'pluginAdmin.save');
            for(const button of form.querySelectorAll('button[type=button]'))button.disabled=locked||(button.dataset.pluginAction==='true'&&(!plugin.enabled||view.actionBusy));
            paintRows(view);
            updateDefaultControls();
        }
        async function commit(values){
            const state=commands.state(plugin.id);
            if(loading||state.busy||state.blocked||view.actionBusy)return;
            const sending=commands.send(plugin.id,'/api/v1/settings/plugins/'+encodeURIComponent(plugin.id),plugin.revision,values);
            const submitted=state.pending?.values;
            paint();
            try{
                const result=await sending;plugin.revision=result.revision;
                if(Object.hasOwn(submitted,'enabled'))plugin.enabled=submitted.enabled;
                enabled.checked=plugin.enabled;
                for(const [key,{input,field}]of inputs)if(field.type.startsWith('secret')&&submitted.settings&&Object.hasOwn(submitted.settings,key)){
                    const saved=submitted.settings[key];field.configured=Array.isArray(saved)?saved.length>0:!!saved;
                    input.value='';delete input.dataset.clear;
                    input.placeholder=text(field.configured?'pluginAdmin.secretConfigured':'pluginAdmin.secretPlaceholder');input.required=!!field.required&&!field.configured;
                    if(input.nextElementSibling)input.nextElementSibling.hidden=!field.configured;
                }
                refreshProviders();
                const message=result.warnings.length?text('pluginAdmin.savedWarnings')+result.warnings.join(' '):text('pluginAdmin.savedRefresh');
                view.message=message;view.messageError=false;ScriptNekoUI.message(localStatus,message);renderLists();if(category==='profiles')scheduleProfiles(true);
            }catch(error){
                const current=commands.state(plugin.id);
                const message=errorText(error)+(current.pending?text('pluginAdmin.uncertainSave'):text('pluginAdmin.draftRetained'));
                view.message=message;view.messageError=true;ScriptNekoUI.message(localStatus,message,true);
            }finally{paint();}
        }
        form.addEventListener('submit',event=>{
            event.preventDefault();const settings={};
            for(const [key,{input,field}]of inputs){
                if(field.type.startsWith('secret')&&!input.value&&!input.dataset.clear)continue;
                settings[key]=field.type==='secret_list'?input.value.split('\n').map(value=>value.trim()).filter(Boolean)
                    :field.type==='boolean'?input.checked:['integer','number'].includes(field.type)?Number(input.value):input.value;
            }
            return commit({enabled:enabled.checked,settings});
        });
        if(plugin.error){const error=node('p','sn-settings-status');ScriptNekoUI.message(error,plugin.error,true);form.prepend(error);}
        if(plugin.actions?.length){
            const actionTitle=node('h4','sn-settings-subheading');label(actionTitle,'v3.settingsDesign.global.pluginActions');
            const actions=node('div','sn-plugin-actions');const output=node('p','sn-settings-status');output.setAttribute('role','status');output.setAttribute('aria-live','polite');
            async function run(action){
                const state=commands.state(plugin.id);
                if(loading||view.actionBusy||!form.isConnected||!plugin.enabled||state.busy||state.pending||state.blocked)return;
                view.actionBusy=true;paint();
                try{
                    const {result}=await root.scriptNekoApi.request('/api/v1/plugins/'+encodeURIComponent(plugin.id)+'/actions/'+encodeURIComponent(action.id),{method:'POST',json:{payload:{}},timeoutMs:120000});
                    output.replaceChildren();
                    const labels={stopped:text('pluginAdmin.stopped'),starting:text('pluginAdmin.starting'),running:text('pluginAdmin.running'),error:text('pluginAdmin.error')};
                    output.append(result.message||labels[result.status]||text('pluginAdmin.done'));
                    if(result.error)output.append(': '+result.error);
                    if(result.url){
                        const url=new URL(result.url);
                        if(url.protocol==='https:'){const link=node('a','sn-plugin-public-link');link.href=url.href;link.textContent=url.href;link.target='_blank';link.rel='noopener noreferrer';output.append(link);}
                    }
                }catch(error){ScriptNekoUI.message(output,error.message,true);}
                finally{view.actionBusy=false;paint();}
            }
            for(const action of plugin.actions){
                const button=node('button','btn btn-secondary');button.type='button';button.dataset.pluginAction='true';
                label(button,'plugins.'+plugin.id+'.actions.'+action.id+'.label',action.label||action.id);button.addEventListener('click',()=>run(action));actions.append(button);
            }
            form.insertBefore(actionTitle,footer);form.insertBefore(actions,footer);form.insertBefore(output,footer);
            const statusAction=plugin.actions.find(action=>action.id===plugin.status_action);
            if(statusAction)view.readStatus=()=>run(statusAction);
        }
        forms.append(form);paint();return view;
    }
    const pagerViews=new WeakMap();
    function paintPager(container,total,page,change,busy=false){
        let view=pagerViews.get(container);
        if(!view){
            const count=node('span'),controls=node('div','sn-plugin-page-controls'),previous=node('button','btn btn-secondary'),next=node('button','btn btn-secondary');
            previous.type=next.type='button';previous.dataset.pluginPage='previous';next.dataset.pluginPage='next';
            previous.addEventListener('click',()=>view.change(-1));next.addEventListener('click',()=>view.change(1));
            controls.append(previous,next);container.append(count,controls);view={count,previous,next,change};pagerViews.set(container,view);
        }
        view.change=change;view.previous.textContent=text('pluginCatalog.previous');view.next.textContent=text('pluginCatalog.next');
        view.count.textContent=text('pluginCatalog.range',{start:total?page*PAGE_SIZE+1:0,end:Math.min((page+1)*PAGE_SIZE,total),total});
        view.previous.disabled=busy||page===0;view.next.disabled=busy||(page+1)*PAGE_SIZE>=total;
        container.hidden=!total;container.setAttribute('aria-busy',String(busy));
    }
    const providerToolbar=node('label','sn-plugin-provider-search'),providerSearch=node('input','form-input'),providerCaption=node('span');
    providerToolbar.hidden=true;
    providerSearch.type='search';providerSearch.id='plugin-provider-search';providerSearch.maxLength=200;providerToolbar.htmlFor=providerSearch.id;
    providerToolbar.append(providerCaption,providerSearch);translationList.before(providerToolbar);
    const providerPager=node('div','sn-plugin-catalog-pager');providerPager.id='plugin-provider-pager';providerPager.hidden=true;translationList.after(providerPager);
    providerSearch.addEventListener('input',()=>{providerQuery=providerSearch.value;providerPage=0;renderLists();});
    function renderOwners(){
        const selected=ownerFilter.value;
        ownerFilter.replaceChildren(new Option(text('pluginCatalog.allEngines'),''));
        for(const plugin of catalog.filter(item=>item.registrations?.game_profiles?.length).sort((a,b)=>a.name.localeCompare(b.name)))
            ownerFilter.add(new Option(pluginText(plugin,'name',plugin.name),plugin.id));
        ownerFilter.value=[...ownerFilter.options].some(option=>option.value===selected)?selected:'';
    }
    function emptyList(){
        const empty=node('div','sn-settings-empty'),reset=node('button','btn btn-secondary');
        empty.textContent=text('pluginCatalog.empty');reset.type='button';reset.textContent=text('pluginCatalog.reset');
        reset.addEventListener('click',()=>{search.value='';ownerFilter.value='';stateFilter.value='all';currentPage=0;
            if(category==='profiles')scheduleProfiles(true);else renderLists();search.focus();});
        empty.append(reset);list.append(empty);
    }
    function renderLists(){
        for(const view of views.values())view.rows.clear();
        for(const tab of tabs){
            const kind=tab.dataset.pluginCategory,selected=kind===category;
            tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;
            const count=kind==='profiles'?new Set(catalog.flatMap(plugin=>plugin.registrations?.game_profiles||[])).size:catalog.filter(plugin=>pluginCategory(plugin,kind)).length;
            tab.querySelector('[data-plugin-count]').textContent=String(count);
        }
        document.getElementById('plugin-catalog-panel').setAttribute('aria-labelledby','plugin-category-'+category);
        document.getElementById('plugin-catalog-hint').textContent=text('pluginCatalog.hint.'+category);
        document.getElementById('plugin-profile-owner-field').hidden=category!=='profiles';
        search.placeholder=text(category==='profiles'?'pluginCatalog.searchProfiles':'pluginCatalog.searchPlugins');
        if(category!=='profiles'){
            const page=pluginPage(catalog,{kind:category,query:search.value,state:stateFilter.value,page:currentPage},plugin=>pluginText(plugin,'name',plugin.name));
            currentPage=page.page;list.replaceChildren();
            if(!page.total){emptyList();}
            else{const group=node('div','sn-settings-list');for(const plugin of page.items)renderPlugin(plugin,group);list.append(group);}
            paintPager(pager,page.total,page.page,delta=>{currentPage+=delta;renderLists();});
        }
        const providers=pluginPage(catalog,{kind:'providers',query:providerQuery,page:providerPage},plugin=>pluginText(plugin,'name',plugin.name));
        providerPage=providers.page;translationList.replaceChildren();providerToolbar.hidden=catalog.filter(plugin=>pluginCategory(plugin,'providers')).length<=PAGE_SIZE&&!providerQuery;
        providerCaption.textContent=text('pluginCatalog.searchProviders');providerSearch.placeholder=text('pluginCatalog.searchPlugins');
        if(!providers.total){const empty=node('p','sn-settings-empty');empty.textContent=text(providerQuery?'pluginCatalog.empty':'globalTranslation.noProviders');translationList.append(empty);}
        else{const group=node('div','sn-settings-list');for(const plugin of providers.items)renderPlugin(plugin,group,'providers');translationList.append(group);}
        paintPager(providerPager,providers.total,providers.page,delta=>{providerPage+=delta;renderLists();});
    }
    function cancelProfileRead(){
        profileGeneration++;profileController?.abort();profileController=null;
        if(profileTimer!==null){clearTimeout(profileTimer);profileTimer=null;}
    }
    function paintProfiles(items){
        list.replaceChildren();
        if(!items.length){emptyList();return;}
        const group=node('div','sn-settings-list');
        const scope=node('p','sn-plugin-catalog-hint');scope.textContent=text('pluginCatalog.shareScope');list.append(scope);
        for(const item of items){
            const row=node('div','sn-plugin-row sn-plugin-profile-row');row.dataset.profileId=item.profile_id;
            const symbol=node('span','sn-plugin-icon');symbol.append(icon('file'));
            const main=node('div','sn-plugin-main'),title=node('h4'),name=node('span'),id=node('small');
            name.textContent=item.name||item.profile_id;title.append(name);id.textContent=item.profile_id;main.append(title,id);
            const metadata=node('p');metadata.textContent=[item.engine,item.plugin_name!==item.name?item.plugin_name:''].filter(Boolean).join(' · ');main.append(metadata);
            const release=node('div','sn-profile-release-meta');
            for(const detail of profileMetadata(item,text)){
                const badge=node('span','sn-profile-release-badge');badge.dataset.profileMetadata=detail.kind;
                badge.dataset.metadataValue=detail.code;badge.textContent=detail.label;badge.title=detail.title+': '+detail.label;
                badge.setAttribute('aria-label',badge.title);release.append(badge);
            }
            if(item.edition){const edition=node('span','sn-profile-release-badge sn-profile-edition');edition.textContent=item.edition;release.prepend(edition);}
            main.insertBefore(release,id);
            if(item.catalog_state!=='indexed'){const note=node('p','sn-plugin-profile-note');note.textContent=text(item.catalog_state==='error'?'pluginCatalog.profileError':'pluginCatalog.profileUnindexed');main.append(note);}
            const controls=node('div','sn-plugin-controls'),badge=node('span','sn-settings-badge'),configure=node('button','btn btn-secondary');
            const owner=catalog.find(plugin=>plugin.id===item.plugin_id);
            badge.textContent=text(item.catalog_state==='error'?'pluginCatalog.stateError':item.enabled?'pluginAdmin.enabled':'v3.settingsDesign.global.disabled');
            if(item.enabled&&item.catalog_state!=='error')badge.classList.add('sn-settings-badge-active');
            configure.type='button';configure.dataset.pluginProfileOwner=item.plugin_id;configure.textContent=text('pluginCatalog.configureEngine');configure.disabled=!owner;
            const download=node('button','btn btn-secondary');download.type='button';download.dataset.profileDownload=item.profile_id;
            download.textContent=text('pluginCatalog.downloadProfile');download.disabled=item.catalog_state==='error';
            const outcome=node('p','sn-plugin-profile-note');outcome.setAttribute('role','status');outcome.hidden=true;main.append(outcome);
            download.addEventListener('click',async()=>{
                if(download.disabled)return;download.disabled=true;outcome.hidden=false;outcome.textContent=text('pluginCatalog.profileDownloading');
                const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),60000);
                const cancel=()=>controller.abort();root.addEventListener('pagehide',cancel,{once:true});
                try{
                    const result=await profileZip(root.scriptNekoApi,item.profile_id,controller.signal),url=root.URL.createObjectURL(result.blob);
                    try{const link=node('a');link.href=url;link.download=result.filename;document.body.append(link);link.click();link.remove();}
                    finally{setTimeout(()=>root.URL.revokeObjectURL(url),1000);}
                    outcome.textContent=text('pluginCatalog.profileDownloaded');
                }catch(error){outcome.textContent=error.messageKey?text(error.messageKey):text('pluginCatalog.profileDownloadFailed');}
                finally{clearTimeout(timer);root.removeEventListener('pagehide',cancel);download.disabled=item.catalog_state==='error';}
            });
            configure.addEventListener('click',()=>openConfiguration(item.plugin_id));controls.append(badge,download,configure);row.append(symbol,main,controls);group.append(row);
        }
        list.append(group);
    }
    function scheduleProfiles(immediate=false){
        cancelProfileRead();if(category!=='profiles'||!loaded)return;
        const generation=profileGeneration;
        const run=()=>{profileTimer=null;void fetchProfiles(generation);};
        if(immediate)run();else profileTimer=setTimeout(run,250);
    }
    async function fetchProfiles(generation){
        const controller=new AbortController();profileController=controller;
        const offset=currentPage*PAGE_SIZE,query=new URLSearchParams({q:search.value.trim(),plugin_id:ownerFilter.value,state:stateFilter.value,limit:String(PAGE_SIZE),offset:String(offset)});
        const profileStatus=document.getElementById('plugin-profile-status');
        profileStatus.textContent=text('pluginCatalog.loading');list.setAttribute('aria-busy','true');pager.hidden=true;
        list.replaceChildren();
        try{
            const data=await root.scriptNekoApi.request('/api/v1/settings/game-profiles?'+query,{signal:controller.signal});
            if(generation!==profileGeneration||category!=='profiles')return;
            if(data?.success!==true||!Array.isArray(data.items)||data.items.length>PAGE_SIZE||!Number.isSafeInteger(data.total)||data.total<0||data.limit!==PAGE_SIZE||data.offset!==offset
                ||data.items.some(item=>!item||typeof item.profile_id!=='string'||typeof item.plugin_id!=='string'||typeof item.enabled!=='boolean'||!['indexed','unindexed','error'].includes(item.catalog_state)))
                throw commandError('pluginCatalog.loadFailed');
            if(data.total>0&&offset>=data.total){currentPage=Math.floor((data.total-1)/PAGE_SIZE);scheduleProfiles(true);return;}
            if(!data.total)currentPage=0;
            paintProfiles(data.items);profileStatus.textContent='';
            paintPager(pager,data.total,currentPage,delta=>{currentPage+=delta;scheduleProfiles(true);});
        }catch(error){
            if(generation!==profileGeneration||controller.signal.aborted||category!=='profiles')return;
            profileStatus.textContent=text('pluginCatalog.loadFailed');const retry=node('button','btn btn-secondary');retry.type='button';retry.textContent=text('pluginCatalog.retry');retry.addEventListener('click',()=>scheduleProfiles(true));list.replaceChildren(retry);
        }finally{if(generation===profileGeneration){list.setAttribute('aria-busy','false');profileController=null;}}
    }
    function changeCategory(kind){
        if(category===kind)return;cancelProfileRead();category=kind;currentPage=0;
        document.getElementById('plugin-profile-status').textContent='';list.setAttribute('aria-busy','false');
        renderLists();if(category==='profiles')scheduleProfiles(true);
    }
    for(const tab of tabs){
        tab.addEventListener('click',()=>changeCategory(tab.dataset.pluginCategory));
        tab.addEventListener('keydown',event=>{
            const index=tabs.indexOf(tab);let next;
            if(event.key==='ArrowRight')next=(index+1)%tabs.length;else if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;
            else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;
            event.preventDefault();tabs[next].focus();changeCategory(tabs[next].dataset.pluginCategory);
        });
    }
    search.addEventListener('input',()=>{currentPage=0;if(category==='profiles')scheduleProfiles();else renderLists();});
    for(const filter of [stateFilter,ownerFilter])filter.addEventListener('change',()=>{currentPage=0;if(category==='profiles')scheduleProfiles(true);else renderLists();});
    const packageStatus=document.getElementById('plugin-package-status');
    const packagePreview=document.getElementById('plugin-package-preview');
    const repositoryResults=document.getElementById('plugin-repository-results');
    const packageFile=document.getElementById('plugin-package-file');
    const repositoryUrl=document.getElementById('plugin-repository-url');
    let packageBusy=false,preparedPackage=null,repositoryCatalog=null;
    function packageButton(key,handler,className='btn btn-secondary'){
        const button=node('button',className);button.type='button';button.textContent=text(key);button.addEventListener('click',handler);return button;
    }
    async function packageAction(action){
        if(packageBusy||loading||commands.busy()||anyActionBusy())return;
        packageBusy=true;
        for(const element of document.querySelectorAll('.sn-plugin-installer button,.sn-plugin-installer input,.sn-plugin-installer select'))element.disabled=true;
        ScriptNekoUI.message(packageStatus,text('common.loading'));
        try{await action();}
        catch(error){ScriptNekoUI.message(packageStatus,errorText(error),true);}
        finally{packageBusy=false;for(const element of document.querySelectorAll('.sn-plugin-installer button,.sn-plugin-installer input,.sn-plugin-installer select'))element.disabled=element.dataset.installed==='true';}
    }
    function paintPackage(){
        packagePreview.replaceChildren();packagePreview.hidden=!preparedPackage;if(!preparedPackage)return;
        const plugin=preparedPackage.plugin;
        const heading=node('strong');heading.textContent=plugin.name+' · '+plugin.version;
        const identity=node('p','sn-plugin-catalog-hint');identity.textContent=plugin.id;
        const description=node('p');description.textContent=plugin.description||'';
        const declarations=node('dl');
        for(const [key,value]of [['pluginPackages.capabilities',plugin.capabilities],['pluginPackages.services',plugin.services],['pluginPackages.dependencies',plugin.dependencies]]){
            const term=node('dt'),definition=node('dd');term.textContent=text(key);
            definition.textContent=Array.isArray(value)?value.join(', ')||'—':value&&typeof value==='object'?Object.entries(value).map(([name,version])=>name+' '+version).join(', '):'—';declarations.append(term,definition);
        }
        const warning=node('p','sn-plugin-catalog-hint');warning.textContent=text('pluginPackages.trust');
        const actions=node('div','sn-plugin-installer-actions');
        const install=packageButton('pluginPackages.installDisabled',()=>packageAction(async()=>{
            const result=await root.scriptNekoApi.request('/api/v1/settings/plugin-installations',{method:'POST',json:{preview_id:preparedPackage.preview_id}});
            if(result.enabled!==false||typeof result.plugin_id!=='string')throw new Error(text('pluginAdmin.invalidResponse'));
            const id=result.plugin_id;preparedPackage=null;paintPackage();
            // Preserve any existing configuration drafts and revisions. Only the
            // newly installed declaration is added to the current catalog.
            const fresh=await root.scriptNekoApi.request('/api/v1/settings/plugins');
            const installed=fresh.plugins?.find(plugin=>plugin.id===id);
            if(!installed||!commands.validRevision(installed.revision))throw new Error(text('pluginAdmin.invalidResponse'));
            if(!catalog.some(plugin=>plugin.id===id))catalog.push(installed);
            renderOwners();renderLists();refreshProviders();
            if(repositoryCatalog){for(const item of repositoryCatalog.plugins)if(item.id===id)item.installed=true;paintRepository();}
            ScriptNekoUI.message(packageStatus,text('pluginPackages.installed',{id}));
        }),'btn btn-primary');
        const discard=packageButton('common.cancel',()=>packageAction(async()=>{
            await root.scriptNekoApi.request('/api/v1/settings/plugin-installations/discard',{method:'POST',json:{preview_id:preparedPackage.preview_id}});
            preparedPackage=null;paintPackage();ScriptNekoUI.message(packageStatus,'');
        }));
        actions.append(discard,install);packagePreview.append(heading,identity,description,declarations,warning,actions);
    }
    function paintRepository(){
        repositoryResults.replaceChildren();repositoryResults.hidden=!repositoryCatalog;if(!repositoryCatalog)return;
        if(!repositoryCatalog.plugins.length){repositoryResults.textContent=text('pluginPackages.emptyCatalog');return;}
        const field=node('label','sn-settings-field'),title=node('span'),select=node('select','form-select');title.textContent=text('pluginPackages.choosePackage');
        for(const plugin of repositoryCatalog.plugins){
            const option=new Option(plugin.name+' · '+plugin.version+(plugin.installed?' · '+text('pluginPackages.alreadyInstalled'):''),plugin.id);option.disabled=plugin.installed;select.add(option);
        }
        select.value=repositoryCatalog.plugins.find(plugin=>!plugin.installed)?.id||'';
        field.append(title,select);
        const preview=packageButton('pluginPackages.previewPackage',()=>packageAction(async()=>{
            if(preparedPackage)await root.scriptNekoApi.request('/api/v1/settings/plugin-installations/discard',{method:'POST',json:{preview_id:preparedPackage.preview_id}});
            preparedPackage=null;paintPackage();
            preparedPackage=await root.scriptNekoApi.request('/api/v1/settings/plugin-installations/from-repository',{method:'POST',json:{catalog_id:repositoryCatalog.catalog_id,plugin_id:select.value},timeoutMs:45000});
            paintPackage();ScriptNekoUI.message(packageStatus,text('pluginPackages.ready'));
        }));
        if(!select.value){preview.disabled=true;preview.dataset.installed='true';}
        repositoryResults.append(field,preview);
    }
    if(packageStatus&&packagePreview&&repositoryResults&&packageFile&&repositoryUrl){
        document.getElementById('plugin-repository-load').addEventListener('click',()=>packageAction(async()=>{
            if(!repositoryUrl.checkValidity()||!repositoryUrl.value.trim()){repositoryUrl.reportValidity();throw new Error(text('pluginPackages.invalidUrl'));}
            repositoryCatalog=await root.scriptNekoApi.request('/api/v1/settings/plugin-repositories/preview',{method:'POST',json:{url:repositoryUrl.value.trim()},timeoutMs:45000});
            paintRepository();ScriptNekoUI.message(packageStatus,text('pluginPackages.catalogLoaded',{count:repositoryCatalog.plugins.length}));
        }));
        document.getElementById('plugin-package-upload').addEventListener('click',()=>{if(!packageBusy)packageFile.click();});
        packageFile.addEventListener('change',()=>packageAction(async()=>{
            const file=packageFile.files[0];packageFile.value='';if(!file){ScriptNekoUI.message(packageStatus,'');return;}
            if(!file.name.toLowerCase().endsWith('.zip')||!file.size||file.size>64*1024*1024)throw new Error(text('pluginPackages.invalidZip'));
            if(preparedPackage)await root.scriptNekoApi.request('/api/v1/settings/plugin-installations/discard',{method:'POST',json:{preview_id:preparedPackage.preview_id}});
            preparedPackage=null;paintPackage();
            const body=new FormData();body.append('file',file);
            preparedPackage=await root.scriptNekoApi.request('/api/v1/settings/plugin-installations/preview',{method:'POST',body,timeoutMs:60000});
            packageFile.value='';paintPackage();ScriptNekoUI.message(packageStatus,text('pluginPackages.ready'));
        }));
        document.addEventListener('i18n:changed',()=>{paintRepository();paintPackage();});
    }
    async function load(discardDrafts=false){
        if(loading||commands.busy()||anyActionBusy())return;
        loading=true;for(const view of views.values())view.paint();updateDefaultControls();
        for(const element of catalogStatuses)ScriptNekoUI.message(element,text('common.loading'));
        try{
            const data=await root.scriptNekoApi.request('/api/v1/settings/plugins');
            if(!commands.validRevision(data.default_revision)||!Array.isArray(data.plugins)||data.plugins.some(plugin=>!commands.validRevision(plugin.revision)))throw new Error(text('pluginAdmin.invalidResponse'));
            if(discardDrafts)commands.reset();
            cancelProfileRead();
            closeConfiguration();catalog=data.plugins;defaultRevision=data.default_revision;loaded=true;
            list.replaceChildren();translationList.replaceChildren();forms.replaceChildren();views.clear();bindings.length=0;
            renderOwners();renderLists();if(category==='profiles')scheduleProfiles(true);
            const select=document.getElementById('plugin-default');select.replaceChildren(new Option('',data.default_provider));select.value=data.default_provider;refreshProviders();
            status.textContent='';
            for(const element of catalogStatuses)ScriptNekoUI.message(element,data.errors.map(error=>error.directory+': '+error.error).join('\n'),data.errors.length>0);
        }catch(error){for(const element of catalogStatuses)ScriptNekoUI.message(element,errorText(error),true);}
        finally{loading=false;for(const view of views.values())view.paint();updateDefaultControls();}
    }
    for(const button of reloadButtons)button.addEventListener('click',async()=>{
        if(loading||commands.busy()||anyActionBusy())return;
        if(await root.ScriptNekoDialogs.confirm(text('pluginAdmin.reloadConfirm')) && !loading && !commands.busy() && !anyActionBusy())return load(true);
    });
    document.getElementById('plugin-default-save').addEventListener('click',async()=>{
        if(loading||commands.state('@default').busy)return;
        const sending=commands.send('@default','/api/v1/settings/translation-provider',defaultRevision,{provider:document.getElementById('plugin-default').value});updateDefaultControls();
        try{const result=await sending;defaultRevision=result.revision;ScriptNekoUI.message(status,text('pluginAdmin.providerSaved'));}
        catch(error){ScriptNekoUI.message(status,errorText(error)+(commands.state('@default').pending?text('pluginAdmin.uncertainProvider'):text('pluginAdmin.reloadHint')),true);}
        finally{updateDefaultControls();}
    });
    document.addEventListener('i18n:changed',()=>{
        for(const button of reloadButtons)button.textContent=text('pluginAdmin.reload');bindings.forEach(update=>update());paintDialog();refreshProviders();renderOwners();renderLists();if(category==='profiles')scheduleProfiles(true);
        for(const view of views.values()){
            view.paint();
            for(const {input,field}of view.inputs.values())if(field.type.startsWith('secret'))input.placeholder=text(input.dataset.clear?'pluginAdmin.secretWillRemove':field.configured?'pluginAdmin.secretConfigured':'pluginAdmin.secretPlaceholder');
        }
        updateDefaultControls();
    });
    root.loadPluginSettings=()=>{if(!loaded)return load();};
    setInterval(()=>{
        const view=views.get(activePlugin);
        const parent=activeSource==='providers'?'settings-translation':'settings-plugins';
        const providerPanel=document.getElementById('settings-translation-providers');
        if(!document.hidden&&dialog.classList.contains('active')&&document.getElementById(parent)?.classList.contains('active')&&(activeSource!=='providers'||!providerPanel.hidden))view?.readStatus?.();
    },2000);
    root.openPluginSettings=()=>{openSettings();switchSettingsTab({currentTarget:document.getElementById('settings-plugins-tab')},'plugins');};
    root.openTranslationSettings=()=>{openSettings();switchSettingsTab({currentTarget:document.getElementById('settings-tab-translation')},'translation');switchTranslationSettingsTab({currentTarget:document.getElementById('translation-tab-providers')},'providers');};
    const openFromHash=()=>{if(location.hash==='#plugins')root.openPluginSettings();};
    root.addEventListener('hashchange',openFromHash);
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',openFromHash);else openFromHash();
})(globalThis);
