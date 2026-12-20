/* Account spelling policy shared by settings, the web editor and native clients. */
(function(root){
    'use strict';
    const owners=new WeakMap();
    const Scope=typeof module!=='undefined'?require('./browser-scope.js'):root.ScriptNekoBrowserScope;
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const language=value=>typeof value==='string'&&(value===''||/^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value))&&value.length<=63;
    const revision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
    const values=value=>Store.object(value)&&Object.keys(value).length>0&&Object.keys(value).every(key=>['enabled','language'].includes(key))
        &&(!('enabled' in value)||typeof value.enabled==='boolean')&&(!('language' in value)||language(value.language));
    function create({api,document,t,scope,storage}){
        if(storage===undefined){try{storage=document.defaultView.sessionStorage;}catch{storage=null;}}
        const endpoint='/api/v1/settings/spelling',listeners=new Set();
        const byId=id=>document.getElementById(id);
        const journal=Store.create({storage,scope,key:Scope.key(scope,'spelling-settings',1),validate:record=>Store.object(record)
            &&(!Object.keys(record).length||Object.keys(record).length===1&&'pending' in record&&(record.pending===null||Store.object(record.pending)
                &&Object.keys(record.pending).sort().join(',')==='operation_id,revision,values'&&revision(record.pending.revision)
                &&/^[A-Za-z0-9_-]{16,128}$/.test(record.pending.operation_id)&&values(record.pending.values)))});
        let snapshot=null,pending=journal.records.pending||null,busy=false,dirty=false,draftRevision=null,bound=false,message='',generation=0,readFlight=null;
        const clone=value=>JSON.parse(JSON.stringify(value));
        const freeze=value=>{if(value&&typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;};
        function checked(result){
            const native=result?.native;
            if(!result?.success||!revision(result.revision)||!values(result.values)||Object.keys(result.values).length!==2
                ||!Store.object(native)||typeof native.local!=='boolean'||typeof native.available!=='boolean'
                ||!['windows','other'].includes(native.platform)||!['','remote','platform','unavailable'].includes(native.reason)
                ||!Array.isArray(native.dictionaries)||native.dictionaries.length>500
                ||native.dictionaries.some(item=>!item||!language(item.language)||!item.language||typeof item.name!=='string'||item.name.length>200)
                ||new Set(native.dictionaries.map(item=>item.language.toLowerCase())).size!==native.dictionaries.length){
                throw new Error(t('spellSettings.invalidResponse'));
            }
            return freeze(clone(result));
        }
        function errorText(error){
            if(error?.code==='conflict')return t('spellSettings.conflict');
            if(error?.code==='forbidden'||error?.code==='authentication_required')return t('spellSettings.denied');
            return t('spellSettings.failed');
        }
        function displayLanguage(code){
            try{return new Intl.DisplayNames([document.documentElement.lang||'en'],{type:'language'}).of(code)||code;}catch{return code;}
        }
        function render(){
            if(!bound)return;
            const enabled=byId('spelling-enabled'),picker=byId('spelling-language');
            const current=dirty?{enabled:enabled.checked,language:picker.value}:pending?.values||snapshot?.values||{enabled:false,language:''};
            const selectedLanguage=current.language??snapshot?.values.language??'';
            picker.replaceChildren();
            const add=(value,label)=>{const option=document.createElement('option');option.value=value;option.textContent=label;picker.append(option);};
            add('',t('native.dictionaryProject'));
            for(const item of snapshot?.native.dictionaries||[])add(item.language,displayLanguage(item.language)+' · '+item.language);
            if(selectedLanguage&&![...picker.options].some(option=>option.value.toLowerCase()===selectedLanguage.toLowerCase())){
                add(selectedLanguage,displayLanguage(selectedLanguage)+' · '+selectedLanguage+(snapshot?.native.available?' — '+t('spellSettings.notInstalled'):''));
            }
            picker.value=[...picker.options].find(option=>option.value.toLowerCase()===selectedLanguage.toLowerCase())?.value||'';
            enabled.checked=current.enabled??snapshot?.values.enabled??false;
            enabled.disabled=picker.disabled=!snapshot||busy||!!pending||!journal.durable();
            const save=byId('spelling-save');save.disabled=!snapshot||busy||!journal.durable();
            save.textContent=t(pending?'globalSettings.retrySave':'settings.save');
            byId('spelling-refresh').disabled=busy;
            byId('spelling-reload').disabled=busy;
            byId('spelling-download').disabled=busy||!snapshot?.native.local||snapshot.native.platform!=='windows';
            byId('spelling-native-state').textContent=t(!snapshot?'native.dictionaryLoading':snapshot.native.reason==='remote'?'spellSettings.remote'
                :snapshot.native.reason==='platform'?'spellSettings.platform':snapshot.native.reason==='unavailable'?'native.dictionaryUnavailable'
                :snapshot.native.dictionaries.length?'spellSettings.installed':'native.dictionaryNone');
            const list=byId('spelling-dictionaries');list.replaceChildren();
            for(const item of snapshot?.native.dictionaries||[]){const row=document.createElement('li');row.textContent=displayLanguage(item.language)+' · '+item.language;list.append(row);}
            list.hidden=!list.childElementCount;
            byId('spelling-status').textContent=!journal.durable()?t('spellSettings.storage'):message|| (pending?t('spellSettings.pending'):'');
        }
        function publish(result){
            snapshot=result;
            for(const listener of listeners)listener(snapshot);
            document.dispatchEvent(new CustomEvent('spelling:changed',{detail:snapshot}));
            render();
        }
        function load(){
            if(readFlight)return readFlight;
            const own=++generation;message=t('common.loading');render();
            readFlight=(async()=>{
                try{const result=checked(await api.request(endpoint));if(own===generation){message=dirty&&draftRevision!==result.revision?t('spellSettings.externalChanged'):'';publish(result);}return result;}
                catch(error){if(own===generation){message=errorText(error);render();}throw error;}
                finally{readFlight=null;}
            })();
            return readFlight;
        }
        async function save(next,expectedRevision=snapshot?.revision){
            if(busy)throw new Error(t('spellSettings.busy'));
            if(!snapshot)throw new Error(t('spellSettings.failed'));
            if(!values(next))throw new Error(t('spellSettings.invalidResponse'));
            if(pending&&JSON.stringify(pending.values)!==JSON.stringify(next))throw new Error(t('spellSettings.pending'));
            const command=pending||freeze({revision:expectedRevision,operation_id:api.operationId(),values:clone(next)});
            if(!journal.write({pending:command})){message=t('spellSettings.storage');render();throw new Error(message);}
            pending=command;busy=true;++generation;message=t('spellSettings.saving');render();
            try{
                const result=checked(await api.request(endpoint,{method:'PATCH',json:command}));
                if(!Object.entries(command.values).every(([key,value])=>result.values[key]===value))throw new Error(t('spellSettings.invalidResponse'));
                if(!journal.write({pending:null}))throw new Error(t('spellSettings.storage'));
                ++generation;pending=null;dirty=false;draftRevision=null;message=t('spellSettings.saved');publish(result);
                try{channel?.postMessage({changed:true});}catch{/* Same-tab subscribers already received the authoritative response. */}
                return result;
            }catch(error){message=errorText(error);render();throw new Error(message,{cause:error});}
            finally{busy=false;render();}
        }
        async function reload(){
            if(busy)return;
            busy=true;++generation;render();
            try{
                if((pending||dirty)&&!await root.ScriptNekoDialogs.confirm(t('spellSettings.discard')))return;
                const result=checked(await api.request(endpoint));
                if(!journal.write({pending:null}))throw new Error(t('spellSettings.storage'));
                ++generation;pending=null;dirty=false;draftRevision=null;message='';publish(result);
            }finally{busy=false;render();}
        }
        let channel=null;
        try{if(document.defaultView.BroadcastChannel){channel=new document.defaultView.BroadcastChannel(Scope.key(scope,'spelling-policy',1));
            channel.onmessage=()=>{if(!busy)void load().catch(()=>{});};document.defaultView.addEventListener('pagehide',event=>{if(!event.persisted)channel.close();});}}
        catch{/* Cross-tab notifications are optional; reads still check current revisions. */}
        function bind(){
            if(bound||!byId('settings-spellcheck'))return;
            bound=true;
            for(const id of ['spelling-enabled','spelling-language'])byId(id).addEventListener('change',()=>{if(!dirty)draftRevision=snapshot?.revision;dirty=true;message='';render();});
            byId('spelling-form').addEventListener('submit',event=>{event.preventDefault();void save(pending?.values||{enabled:byId('spelling-enabled').checked,language:byId('spelling-language').value},dirty?draftRevision:snapshot?.revision).catch(()=>{});});
            byId('spelling-refresh').addEventListener('click',()=>void load().catch(()=>{}));
            byId('spelling-reload').addEventListener('click',()=>void reload().catch(error=>{message=errorText(error);render();}));
            byId('spelling-download').addEventListener('click',async()=>{
                if(busy||!snapshot?.native.local||snapshot.native.platform!=='windows')return;
                busy=true;message='';render();
                try{await api.request(endpoint+'/dictionaries/download',{method:'POST',json:{}});message=t('spellSettings.downloadOpened');}
                catch{message=t('native.dictionarySettingsFailed');}finally{busy=false;render();}
            });
            document.addEventListener('i18n:changed',render);render();
        }
        const controller=Object.freeze({load,state:()=>snapshot,save,setEnabled:enabled=>dirty?Promise.reject(new Error(t('spellSettings.unsaved'))):save({enabled}),bind,
            subscribe(listener){listeners.add(listener);return()=>listeners.delete(listener);}});
        return controller;
    }
    function get({api,document,t}){
        if(owners.has(document))return owners.get(document);
        let scope;try{scope=Scope.account(document);}catch{return null;}
        const controller=create({api,document,t,scope});owners.set(document,controller);controller.bind();return controller;
    }
    const api=Object.freeze({get,create});
    if(typeof module!=='undefined')module.exports=api;else root.ScriptNekoSpellingSettings=api;
})(globalThis);
