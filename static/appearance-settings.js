/* Theme selection owns its revision and keeps uncertain commands in tab memory. */
(function(root) {
    'use strict';
    const endpoint='/api/v1/settings/appearance';
    const validRevision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
    const failure=key=>Object.assign(new Error('appearance.'+key),{code:'appearance.'+key});
    const canonical=value=>value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
    const customizationApi=typeof module!=='undefined'&&module.exports?require('./appearance-customization.js'):root.ScriptNekoAppearanceCustomizer;
    const transferApi=typeof module!=='undefined'&&module.exports?require('./appearance-transfer.js'):root.ScriptNekoAppearanceTransfer;
    function createSettings(api, changed=()=>{}, newId=()=>root.crypto.randomUUID()) {
        const state={snapshot:null,busy:false,pending:null,blocked:false};
        function checked(data) {
            if(data?.success!==true||!validRevision(data.revision)||typeof data.selected!=='string'||typeof data.configured!=='string'||
                !Array.isArray(data.templates)||!data.templates.some(t=>t.id===data.selected)||!Array.isArray(data.errors)||
                !customizationApi?.isCustomization(data.customization))throw failure('invalidResponse');
            return data;
        }
        async function load(explicit=false) {
            if(state.busy||(!explicit&&state.snapshot))return null;
            state.busy=true;changed();
            try {
                const data=checked(await api.request(endpoint));
                state.snapshot=data;state.pending=null;state.blocked=false;return data;
            } finally {state.busy=false;changed();}
        }
        async function save(template,customization) {
            if(state.busy)throw failure('wait');
            if(!state.snapshot||state.blocked)throw failure('reloadFirst');
            if(!state.pending)state.pending={revision:state.snapshot.revision,operation_id:newId(),values:{template,...(customization?{customization:JSON.parse(JSON.stringify(customization))}:{})}};
            state.busy=true;changed();
            try {
                const command=state.pending;
                const result=await api.request(endpoint,{method:'POST',json:command});
                if(result?.success!==true||!validRevision(result.revision)||result.operation_id!==command.operation_id||
                    result.selected!==command.values.template||typeof result.replayed!=='boolean'||
                    !customizationApi?.isCustomization(result.customization))throw failure('invalidReceipt');
                if(command.values.customization&&JSON.stringify(canonical(result.customization))!==JSON.stringify(canonical(command.values.customization)))throw failure('invalidReceipt');
                state.snapshot={...state.snapshot,revision:result.revision,selected:result.selected,configured:result.selected,
                    customization:result.customization||command.values.customization||state.snapshot.customization};
                state.pending=null;return result;
            } catch(error) {
                if(error.status&&error.status<500&&!error.uncertain){state.pending=null;state.blocked=[401,403,409].includes(error.status);}
                throw error;
            } finally {state.busy=false;changed();}
        }
        return {state,load,save};
    }
    function mount(window, document, ui) {
        const form=document.getElementById('appearance-form');
        if(!form)return;
        const text=(key,values)=>window.I18N.t('appearance.'+key,values);
        const select=document.getElementById('appearance-select');
        const status=document.getElementById('appearance-status');
        const description=document.getElementById('appearance-description');
        const button=form.querySelector('button[type=submit]');
        const reload=document.getElementById('appearance-reload');
        const previewName=document.getElementById('appearance-preview-name');
        const previewState=document.getElementById('appearance-preview-state');
        const modes=[...document.querySelectorAll('[data-appearance-mode]')];
        const paletteSelect=document.getElementById('appearance-color-preset');
        const section=document.getElementById('settings-appearance');
        const exportButton=section?.querySelector('[data-appearance-export]');
        const importInput=section?.querySelector('[data-appearance-import]');
        const transferStatus=section?.querySelector('[data-appearance-transfer-status]');
        let transfer=null,transferNotice='',transferError=false;
        const transferText=key=>window.I18N.t('appearance.transfer.'+key);
        const paintTransfer=()=>{if(transferStatus)ui.message(transferStatus,transferNotice?transferText(transferNotice):'',transferError);};
        const notifyTransfer=(key,error=false)=>{transferNotice=key;transferError=error;paintTransfer();};
        let notice=()=>'';
        const paintNotice=()=>{status.textContent=notice();};
        const errorText=error=>['invalidResponse','wait','reloadFirst','invalidReceipt'].some(key=>error.code==='appearance.'+key)?window.I18N.t(error.code):error.message;
        const controller=createSettings(window.scriptNekoApi,controls);
        const {state}=controller;
        const customizer=window.ScriptNekoAppearanceCustomizer?.mount(document.getElementById('appearance-customizer'),controls);
        transfer=transferApi.createTransfer(window.scriptNekoApi,controller,controls);
        function controls(){
            if(paletteSelect)paletteSelect.disabled=!state.snapshot||state.busy||!!state.pending||state.blocked||!!transfer?.state.busy;
            const transferring=!!transfer?.state.busy;
            select.disabled=!state.snapshot||state.busy||!!state.pending||state.blocked||transferring;
            button.disabled=!state.snapshot||state.busy||state.blocked||!!customizer?.busy||transferring;
            const key=state.pending?'retry':'save';button.setAttribute('data-i18n','appearance.'+key);button.textContent=text(key);
            reload.disabled=state.busy||!!customizer?.busy||transferring;
            customizer?.lock(!state.snapshot||state.busy||!!state.pending||state.blocked||transferring);
            if(exportButton)exportButton.disabled=!transfer?.available()||!!customizer?.busy;
            if(importInput)importInput.disabled=!transfer?.available()||!!customizer?.busy;
            describe();
        }
        function describe(){
            const selected=state.snapshot?.templates.find(item=>item.id===select.value);
            description.textContent=selected?.id==='neko'&&selected.name==='Neko V3'?window.I18N.t('appearance.nekoDescription'):(selected?.description||'');
            previewName.textContent=selected?.name||'';
            const applied=!!selected&&selected.id===state.snapshot.selected;
            previewState.hidden=!selected;
            previewState.textContent=selected?window.I18N.t('v3.settingsDesign.global.'+(applied?'activeTheme':'selectedTheme')):'';
            previewState.classList.toggle('sn-settings-badge-active',applied);
        }
        function paintModes(){
            const current=document.documentElement.getAttribute('data-theme')==='dark'?'dark':'light';
            modes.forEach(mode=>mode.setAttribute('aria-pressed',String(mode.dataset.appearanceMode===current)));
        }
        modes.forEach(mode=>mode.addEventListener('click',()=>{
            const current=document.documentElement.getAttribute('data-theme')==='dark'?'dark':'light';
            if(mode.dataset.appearanceMode!==current)window.toggleTheme();
            paintModes();
        }));
        new window.MutationObserver(paintModes).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
        paintModes();
        select.addEventListener('change',describe);
        document.getElementById('appearance-customizer')?.addEventListener('input',event=>{if(paletteSelect&&event.target.matches('[data-appearance-color]'))paletteSelect.value='';});
        paletteSelect?.addEventListener('change',()=>{
            if(paletteSelect.disabled||!paletteSelect.value)return;
            const preset=state.snapshot?.presets?.find(row=>row.id===paletteSelect.value);
            if(preset){const draft=customizer.value();draft.palettes=JSON.parse(JSON.stringify(preset.palettes));customizer.stage(draft);}
        });
        async function load(explicit=false){
            try {
                const data=await controller.load(explicit);if(!data)return;
                ui.options(select,data.templates.map(item=>({label:item.name,value:item.id})),data.selected);
                customizer?.load(data.customization);
                if(paletteSelect){ui.options(paletteSelect,[{label:window.I18N.t('appearance.palette.custom'),value:''},...(data.presets||[]).map(row=>({label:row.name,value:row.id}))],(data.presets||[]).find(row=>JSON.stringify(canonical(row.palettes))===JSON.stringify(canonical(data.customization.palettes)))?.id||'');}
                describe();
                notice=()=>[data.configured!==data.selected?text('unavailable'):'',data.errors.length?text('errors',{errors:data.errors.map(error=>`${error.directory}: ${error.error}`).join('; ')}):''].filter(Boolean).join(' ');paintNotice();
            }catch(error){notice=()=>errorText(error);ui.message(status,notice(),true);}
        }
        reload.addEventListener('click',async()=>{
            if(state.busy||customizer?.busy||transfer.state.busy)return;
            if(await window.ScriptNekoDialogs.confirm(text('reloadConfirm')) && !state.busy)return load(true);
        });
        window.loadAppearanceSettings=()=>transfer.state.busy?null:load();
        form.addEventListener('submit',async event=>{
            event.preventDefault();if(state.busy||customizer?.busy||transfer.state.busy)return;
            try {
                const result=await controller.save(select.value,customizer?.value());
                customizer?.commit(result.customization);
                notice=()=>text('saved');paintNotice();
            }catch(error){notice=()=>errorText(error)+' '+text(state.pending?'uncertain':'draftKept');ui.message(status,notice(),true);}
        });
        const currentDraft=()=>({template:select.value,customization:customizer.value()});
        exportButton?.addEventListener('click',async()=>{
            if(!transfer.available()||customizer?.busy)return;
            notifyTransfer('exporting');
            try{
                const result=await transfer.exportDraft(currentDraft());
                const url=window.URL.createObjectURL(result.blob),link=document.createElement('a');
                link.href=url;link.download=result.filename;document.body.append(link);link.click();link.remove();
                window.setTimeout(()=>window.URL.revokeObjectURL(url),30000);
                notifyTransfer('exported');
            }catch(error){notifyTransfer(error.code==='appearance.transfer.tooLarge'?'tooLarge':'exportFailed',true);}
        });
        importInput?.addEventListener('change',async()=>{
            const file=importInput.files?.[0];
            if(!file||!transfer.available()||customizer?.busy){importInput.value='';return;}
            const draft=currentDraft(),saved={template:state.snapshot.selected,customization:state.snapshot.customization};
            const dirty=JSON.stringify(canonical(draft))!==JSON.stringify(canonical(saved));
            try{
                const values=await transfer.importArchive(file,async()=>{
                    if(dirty&&!await window.ScriptNekoDialogs.confirm(transferText('importConfirm')))return false;
                    notifyTransfer('importing');return true;
                });
                if(!values)return;
                select.value=values.template;customizer.stage(values.customization);describe();notice=()=>'';paintNotice();
                notifyTransfer('imported');
            }catch(error){notifyTransfer(error.code==='too_large'||error.code==='appearance.transfer.tooLarge'?'tooLarge':
                error.code==='invalid'||error.code==='appearance.transfer.invalidArchive'?'invalidArchive':'importFailed',true);}
            finally{importInput.value='';controls();}
        });
        document.addEventListener('i18n:changed',()=>{controls();paintNotice();paintModes();paintTransfer();});
        controls();return controller;
    }
    if(typeof module!=='undefined'&&module.exports){module.exports={createSettings,mount};return;}
    mount(window,document,ScriptNekoUI);
})(globalThis);
