/* Account ceilings and project switches have separate revisioned commands. */
(function(root) {
    'use strict';
    const MODULES=Object.freeze(/** @type {import('../docs/module-access-settings').ModuleCode[]} */(['dialogues','tasks','translation','characters','glossary','statistics','graphics','movies','chat','ai_chat','notes']));
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const record=value=>!!value && typeof value==='object' && !Array.isArray(value);
    /** @param {unknown} value @returns {value is import('../docs/module-access-settings').Modules} */
    const modules=value=>record(value) && Object.keys(value).length===MODULES.length && MODULES.every(key=>typeof value[key]==='boolean');
    /** @param {unknown} value @returns {value is number} */
    const revision=value=>typeof value==='number' && Number.isSafeInteger(value) && value>=0;
    /** @param {unknown} value @returns {value is import('../docs/module-access-settings').Command} */
    const command=value=>record(value) && Object.keys(value).length===3 && typeof value.operation_id==='string' && /^[a-f0-9]{32}$/.test(value.operation_id) && revision(value.revision) && modules(value.modules);
    /** @param {import('../docs/module-access-settings').Target} target */
    function targetPath(target) {
        if(target.kind==='account' && typeof target.id==='number' && Number.isSafeInteger(target.id) && target.id>0)return '/api/v1/settings/module-access/accounts/'+target.id;
        if(target.kind==='project' && typeof target.id==='string' && /^[a-f0-9]{32}$/.test(target.id))return '/api/v1/settings/module-access/projects/'+target.id;
        throw new Error('Invalid module access subject');
    }
    /** @param {unknown} value @param {import('../docs/module-access-settings').Target} target @returns {value is import('../docs/module-access-settings').Snapshot} */
    const snapshot=(value,target)=>record(value) && value.success===true && value.kind===target.kind && value.subject_id===target.id && revision(value.revision) && modules(value.modules);
    /** @param {import('../docs/module-access-settings').Ports} ports */
    function createClient({api,storage,key,target}) {
        const path=targetPath(target);let busy=false;
        function pending() {
            const raw=storage.getItem(key);if(raw===null)return null;
            if(raw.length>4096)throw new Error('Invalid module access receipt');
            let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid module access receipt');}
            if(!record(value) || Object.keys(value).length!==3 || value.kind!==target.kind || value.subject_id!==target.id || !command(value.command))throw new Error('Invalid module access receipt');
            return value.command;
        }
        async function load() {
            const value=await api.request(path);if(!snapshot(value,target))throw new Error('Invalid module access response');return value;
        }
        /** @param {import('../docs/module-access-settings').Snapshot} before @param {import('../docs/module-access-settings').Modules} values */
        async function save(before,values) {
            if(busy)throw new Error('Module access save in progress');
            if(!snapshot(before,target))throw new Error('Invalid module access revision');
            const body=pending() || {revision:before.revision,operation_id:api.operationId(),modules:{...values}};
            if(!command(body))throw new Error('Invalid module access command');
            const receipt=JSON.stringify({kind:target.kind,subject_id:target.id,command:body});
            storage.setItem(key,receipt);busy=true;
            try {
                const value=await api.request(path,{method:'PATCH',json:body});
                if(!snapshot(value,target))throw new Error('Invalid module access response');
                if(storage.getItem(key)===receipt)storage.removeItem(key);
                return value;
            }catch(error){
                if(record(error) && error.uncertain===false && storage.getItem(key)===receipt)storage.removeItem(key);
                throw error;
            }finally{busy=false;}
        }
        return Object.freeze({pending,load,save});
    }
    const host=/** @type {import('../docs/module-access-settings').Host} */(/** @type {unknown} */(root));
    /** @type {'accounts'|'projects'} */let scope='accounts';
    /** @type {Map<string,{target:import('../docs/module-access-settings').Target,client:import('../docs/module-access-settings').Client,snapshot:import('../docs/module-access-settings').Snapshot|null,draft:import('../docs/module-access-settings').Modules|null}>} */const subjects=new Map();
    /** @type {Record<'accounts'|'projects',{id:string;label:string;admin?:boolean}[]>} */let catalog={accounts:[],projects:[]};
    let busy=false,generation=0,initialized=false;
    /** @param {string} id */const el=id=>document.getElementById(id);
    /** @param {string} key */const t=key=>host.I18N?.t(key) || key;
    /** @param {string} message */const status=message=>{const node=el('module-access-status');if(node)node.textContent=message;};
    const select=()=>{const node=el('module-access-selection');return node instanceof HTMLSelectElement?node:null;};
    const administrator=()=>scope==='accounts' && catalog.accounts.some(item=>item.id===select()?.value && item.admin);
    function refreshLabels() {
        for(const [id,key] of [['module-access-selection-label',scope==='accounts'?'moduleAccess.account':'moduleAccess.project'],['module-access-explanation',administrator()?'moduleAccess.adminHint':scope==='accounts'?'moduleAccess.accountHint':'moduleAccess.projectHint']]){
            const node=el(id);if(node){node.dataset.i18n=key;node.textContent=t(key);}
        }
    }
    function current() {
        const value=select()?.value;if(!value)return null;
        const id=scope==='accounts'?Number(value):value;
        const key=scope+':'+value;let state=subjects.get(key);
        if(!state){
            const target=/** @type {import('../docs/module-access-settings').Target} */(scope==='accounts'?{kind:'account',id}:{kind:'project',id});
            const browserScope=host.ScriptNekoBrowserScope.account(document);
            state={target,client:createClient({api:host.scriptNekoApi,storage:sessionStorage,key:host.ScriptNekoBrowserScope.key([...browserScope,scope,value],'module-access',1),target}),snapshot:null,draft:null};subjects.set(key,state);
        }
        return state;
    }
    function controls() {
        let state=null,pending=null,invalid=false;try{state=current();pending=state?.client.pending();}catch{invalid=true;}
        const grid=el('module-access-grid');if(grid instanceof HTMLFieldSetElement)grid.disabled=busy || !state?.snapshot || !!pending || invalid || administrator();
        const selection=select();if(selection)selection.disabled=busy || !catalog[scope].length;
        document.querySelectorAll('[data-module-access-scope]').forEach(node=>{if(node instanceof HTMLButtonElement){node.disabled=busy;node.setAttribute('aria-pressed',String(node.dataset.moduleAccessScope===scope));}});
        const save=el('module-access-save');if(save instanceof HTMLButtonElement){save.disabled=busy || !state?.snapshot || invalid || administrator();save.dataset.i18n=pending?'moduleAccess.retry':'settings.save';save.textContent=t(save.dataset.i18n);}
        const reload=el('module-access-reload');if(reload instanceof HTMLButtonElement)reload.disabled=busy || !!pending || invalid;
    }
    /** @param {import('../docs/module-access-settings').Modules|null} values */
    function showModules(values) {
        document.querySelectorAll('[data-module-access]').forEach(node=>{if(node instanceof HTMLInputElement){const code=/** @type {import('../docs/module-access-settings').ModuleCode} */(node.dataset.moduleAccess);node.checked=!!values?.[code];}});
    }
    async function loadSelected(force=false) {
        const request=++generation;let state;try{state=current();}catch{status(t('moduleAccess.receiptInvalid'));controls();return;}
        if(!state){showModules(null);status(t('moduleAccess.empty'));controls();return;}
        let pending;try{pending=state.client.pending();}catch{status(t('moduleAccess.receiptInvalid'));controls();return;}
        busy=true;controls();status(t('common.loading'));
        try {
            const dirty=state.snapshot && state.draft && MODULES.some(code=>state.draft?.[code]!==state.snapshot?.modules[code]);
            if(force || !state.snapshot || (!dirty && !pending))state.snapshot=await state.client.load();
            if(request!==generation)return;
            if(force || !dirty || !state.draft)state.draft={...state.snapshot.modules};
            showModules(pending?.modules || state.draft);
            refreshLabels();
            status(pending?t('moduleAccess.pending'):dirty && !force?t('moduleAccess.unsaved'):force?t('moduleAccess.loaded'):'');
        }catch{if(request===generation){state.snapshot=null;showModules(null);status(t('moduleAccess.unavailable'));}}
        finally{if(request===generation){busy=false;controls();}}
    }
    /** @param {'accounts'|'projects'} next */
    function populate(next) {
        const previous=select()?.value;scope=next;
        const selection=select();if(!selection)return;
        selection.replaceChildren(...catalog[scope].map(item=>new Option(item.label,item.id)));
        if(catalog[scope].some(item=>item.id===previous))selection.value=previous || '';
        refreshLabels();
    }
    /** @param {'accounts'|'projects'} kind */
    async function list(kind) {
        const result=[];let offset=0;
        while(true){
            const page=await host.scriptNekoApi.request('/api/v1/'+(kind==='accounts'?'users':'projects')+'?limit=100&offset='+offset);
            if(!record(page) || !Array.isArray(page.items) || typeof page.total!=='number' || !Number.isSafeInteger(page.total) || page.total<0 || page.items.length>100 || offset>100000)throw new Error('Invalid module access catalog');
            for(const item of page.items){
                if(!record(item))throw new Error('Invalid module access catalog');
                const valid=kind==='accounts'?typeof item.id==='number' && Number.isSafeInteger(item.id) && item.id>0:typeof item.id==='string' && /^[a-f0-9]{32}$/.test(item.id);
                const label=kind==='accounts'?item.username:item.name;
                if(!valid || typeof label!=='string')throw new Error('Invalid module access catalog');
                result.push({id:String(item.id),label,...(kind==='accounts'?{admin:item.role==='admin'}:{})});
            }
            offset+=page.items.length;if(offset>=page.total)return result;
            if(!page.items.length)throw new Error('Incomplete module access catalog');
        }
    }
    async function load() {
        if(!el('module-access-settings') || busy)return;
        busy=true;controls();status(t('common.loading'));
        try {
            const [accounts,projects]=await Promise.all([list('accounts'),list('projects')]);catalog={accounts,projects};
            populate(scope);initialized=true;busy=false;await loadSelected();
        }catch{busy=false;status(t('moduleAccess.unavailable'));controls();}
    }
    /** @param {Event} event */
    async function save(event) {
        event.preventDefault();if(busy || administrator())return;let state;try{state=current();}catch{status(t('moduleAccess.receiptInvalid'));return;}
        if(!state?.snapshot || !state.draft)return;
        busy=true;controls();status(t('moduleAccess.saving'));
        try {
            state.snapshot=await state.client.save(state.snapshot,state.draft);state.draft={...state.snapshot.modules};
            showModules(state.draft);status(t('moduleAccess.saved'));
            root.dispatchEvent(new CustomEvent('module-access:changed',{detail:{kind:state.target.kind,subject_id:state.target.id}}));
        }catch(error){
            let pending=null;try{pending=state.client.pending();}catch{status(t('moduleAccess.receiptInvalid'));return;}
            if(pending){showModules(pending.modules);status(t('moduleAccess.pending'));}
            else {
                state.snapshot=null;state.draft=null;
                try{state.snapshot=await state.client.load();state.draft={...state.snapshot.modules};showModules(state.draft);}catch{showModules(null);}
                status(t(record(error) && (error.code==='revision_conflict' || error.status===409)?'moduleAccess.conflict':'moduleAccess.unavailable'));
            }
        }finally{busy=false;controls();}
    }
    if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',()=>{
        el('module-access-form')?.addEventListener('submit',save);
        document.addEventListener('i18n:changed',()=>{refreshLabels();controls();});
        el('module-access-reload')?.addEventListener('click',()=>initialized?loadSelected(true):load());
        select()?.addEventListener('change',()=>loadSelected());
        document.querySelectorAll('[data-module-access-scope]').forEach(node=>node.addEventListener('click',()=>{if(busy || !(node instanceof HTMLElement))return;const next=node.dataset.moduleAccessScope;if(next!=='accounts' && next!=='projects')return;populate(next);loadSelected();}));
        document.querySelectorAll('[data-module-access]').forEach(node=>node.addEventListener('change',()=>{if(!(node instanceof HTMLInputElement) || busy)return;const state=current(),code=/** @type {import('../docs/module-access-settings').ModuleCode} */(node.dataset.moduleAccess);if(state?.draft){state.draft[code]=node.checked;status(t('moduleAccess.unsaved'));}}));
    });
    host.ScriptNekoModuleAccessSettings=Object.freeze({load,createClient,MODULES});
    if(typeof module!=='undefined' && module.exports)module.exports={createClient,MODULES};
})(globalThis);
