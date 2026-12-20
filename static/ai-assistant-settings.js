/* The private assistant has its own feature switch. MCP consent is independent. */
(function(root) {
    'use strict';
    const host=/** @type {import('../docs/ai-assistant-settings').Host} */(/** @type {unknown} */(root));
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const record=value=>!!value && typeof value==='object' && !Array.isArray(value);
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant-settings').AiChatDefaults} */
    const defaults=value=>record(value) && Object.keys(value).length===2 && typeof value.provider==='string' && /^(?:[a-z][a-z0-9_-]{0,63})?$/.test(value.provider) && typeof value.model==='string' && value.model.length<=200 && !/[\x00-\x1f]/.test(value.model) && (!value.model || !!value.provider);
    const limitBounds={daily_tokens:[1,1000000000],daily_calls:[1,1000000],monthly_tokens:[1,10000000000],max_output_tokens:[256,8192],account_daily_tokens:[1,1000000000],account_daily_calls:[1,1000000],account_monthly_tokens:[1,10000000000]};
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant-settings').AiChatLimits} */
    function limits(value){
        if(!record(value) || Object.keys(value).length!==7 || !Object.entries(limitBounds).every(([key,[low,high]])=>typeof value[key]==='number' && Number.isSafeInteger(value[key]) && value[key]>=low && value[key]<=high))return false;
        const budget=/** @type {import('../docs/ai-assistant-settings').AiChatLimits} */(/** @type {unknown} */(value));
        return budget.account_daily_tokens<=budget.daily_tokens && budget.account_daily_calls<=budget.daily_calls && budget.account_monthly_tokens<=budget.monthly_tokens;
    }
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant-settings').Snapshot} */
    const snapshot=value=>record(value) && typeof value.revision==='string' && /^[a-f0-9]{64}$/.test(value.revision)
        && record(value.values) && typeof value.values.AI_CHAT_ENABLED==='boolean' && limits(value.values.AI_CHAT_LIMITS) && defaults(value.values.AI_CHAT_DEFAULTS);
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant-settings').Command} */
    const command=value=>record(value) && typeof value.revision==='string' && /^[a-f0-9]{64}$/.test(value.revision) && record(value.values) && typeof value.values.AI_CHAT_ENABLED==='boolean' && limits(value.values.AI_CHAT_LIMITS) && Object.keys(value).length===3
        && [2,3].includes(Object.keys(value.values).length) && (Object.keys(value.values).length===2 || defaults(value.values.AI_CHAT_DEFAULTS)) && typeof value.operation_id==='string' && /^[a-f0-9]{32}$/.test(value.operation_id);
    /** @param {import('../docs/ai-assistant-settings').Ports} ports */
    function createClient({api,storage,key}) {
        let busy=false;
        function pending() {
            const raw=storage.getItem(key);if(raw===null)return null;
            if(raw.length>4096)throw new Error('Invalid AI chat settings receipt');
            let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid AI chat settings receipt');}
            if(!command(value))throw new Error('Invalid AI chat settings receipt');return value;
        }
        async function load() {
            const result=await api.request('/api/v1/settings/global');
            if(!snapshot(result))throw new Error('Invalid AI chat settings response');return result;
        }
        /** @param {import('../docs/ai-assistant-settings').Snapshot} before @param {boolean} enabled @param {import('../docs/ai-assistant-settings').AiChatLimits} budget @param {import('../docs/ai-assistant-settings').AiChatDefaults} [selection] */
        async function save(before,enabled,budget,selection=before.values.AI_CHAT_DEFAULTS) {
            if(busy)throw new Error('AI chat settings command in progress');
            const body=pending() || {revision:before.revision,operation_id:api.operationId(),values:{AI_CHAT_ENABLED:enabled,AI_CHAT_LIMITS:budget,AI_CHAT_DEFAULTS:selection}};
            if(!command(body))throw new Error('Invalid AI chat settings command');
            storage.setItem(key,JSON.stringify(body));busy=true;
            try {
                const result=await api.request('/api/v1/settings/global',{method:'PATCH',json:body});
                if(!snapshot(result))throw new Error('Invalid AI chat settings response');
                storage.removeItem(key);return result;
            }catch(error){
                if(record(error) && error.uncertain===false)storage.removeItem(key);
                throw error;
            }finally{busy=false;}
        }
        return Object.freeze({pending,load,save});
    }
    /** @type {import('../docs/ai-assistant-settings').Snapshot|null} */let saved=null;
    /** @type {import('../docs/ai-assistant-settings').Client|null} */let client=null;
    let busy=false;
    /** @type {import('../docs/ai-assistant').AssistantProvider[]} */let providers=[];
    let providersLoaded=false;
    /** @param {string} id */const el=id=>document.getElementById(id);
    /** @param {string} key */const t=key=>host.I18N?.t(key) || key;
    const input=()=>{const node=el('ai-chat-enabled');return node instanceof HTMLInputElement?node:null;};
    /** @param {string} message */const status=message=>{const node=el('ai-chat-settings-status');if(node)node.textContent=message;};
    function controller() {
        if(client)return client;
        const scope=host.ScriptNekoBrowserScope.account(document);if(!scope)throw new Error('Account required');
        client=createClient({api:host.scriptNekoApi,storage:localStorage,key:host.ScriptNekoBrowserScope.key(scope,'ai-chat-settings',2)});
        return client;
    }
    /** @param {HTMLInputElement} field @param {string[]} [ids] */
    function suggestModels(field,ids){
        if(field.list){field.list.remove();field.removeAttribute('list');}
        if(!Array.isArray(ids)||!ids.length)return;
        const list=document.createElement('datalist');
        list.id=field.id+'-suggestions';
        for(const id of new Set(ids)){
            if(typeof id!=='string'||!id.trim()||id.length>200)continue;
            const option=document.createElement('option');option.value=id;list.append(option);
        }
        if(list.childElementCount){field.after(list);field.setAttribute('list',list.id);}
    }
    /** @param {HTMLSelectElement} select @param {HTMLInputElement} model */
    function updateModel(select,model){
        const selected=providers.find(item=>item.id===select.value);
        model.placeholder=selected?.model_default||t('aiChat.settings.providerModel');
        suggestModels(model,selected?.model_editable?selected.model_suggestions:undefined);
    }
    /** @param {import('../docs/ai-assistant-settings').AiChatDefaults} selection */
    function providerControls(selection) {
        const select=el('ai-chat-default-provider'),model=el('ai-chat-default-model');
        if(!(select instanceof HTMLSelectElement) || !(model instanceof HTMLInputElement))return;
        select.replaceChildren(new Option(t('aiChat.settings.firstProvider'),''));
        for(const provider of providers)select.add(new Option(provider.name||provider.id,provider.id));
        if(selection.provider && !providers.some(item=>item.id===selection.provider)){const missing=new Option(t('aiChat.settings.providerUnavailable')+' · '+selection.provider,selection.provider);missing.disabled=true;select.add(missing);}
        select.value=selection.provider;model.value=selection.model;
        updateModel(select,model);
    }
    function controls() {
        let pending=false;try{pending=!!client?.pending();}catch{pending=true;}
        const toggle=input();if(toggle)toggle.disabled=busy || !saved || pending;
        document.querySelectorAll('[data-ai-chat-limit]').forEach(node=>{if(node instanceof HTMLInputElement)node.disabled=busy || !saved || pending;});
        const provider=el('ai-chat-default-provider'),model=el('ai-chat-default-model');
        if(provider instanceof HTMLSelectElement)provider.disabled=busy || !saved || pending || !providersLoaded;
        if(model instanceof HTMLInputElement)model.disabled=busy || !saved || pending || !providersLoaded || !(provider instanceof HTMLSelectElement) || !provider.value || providers.find(item=>item.id===provider.value)?.model_editable!==true;
        const save=el('ai-chat-settings-save');if(save instanceof HTMLButtonElement){save.disabled=busy || !saved;save.textContent=t(pending?'aiChat.settings.retry':'settings.save');}
        const reload=el('ai-chat-settings-reload');if(reload instanceof HTMLButtonElement)reload.disabled=busy || pending;
    }
    async function load() {
        if(!el('ai-chat-settings-form') || busy)return;
        busy=true;controls();
        try {
            const own=controller();saved=await own.load();const toggle=input(),pending=own.pending();
            if(toggle)toggle.checked=pending?pending.values.AI_CHAT_ENABLED:saved.values.AI_CHAT_ENABLED;
            const values=(pending || saved).values.AI_CHAT_LIMITS;
            for(const key of Object.keys(limitBounds)){const node=el('ai-chat-limit-'+key);if(node instanceof HTMLInputElement)node.value=String(values[/** @type {keyof typeof values} */(key)]);}
            providersLoaded=false;providers=[];
            const providerStatus=el('ai-chat-providers-status');
            try{
                const catalog=await host.scriptNekoApi.request('/api/v1/settings/global/ai-chat/providers');
                if(!record(catalog) || catalog.success!==true || !Array.isArray(catalog.providers) || !catalog.providers.every(item=>record(item)&&typeof item.id==='string'&&typeof item.name==='string'&&typeof item.model_default==='string'&&typeof item.model_editable==='boolean'&&item.output_token_limit===true))throw new Error('Invalid chat providers');
                providers=/** @type {import('../docs/ai-assistant').AssistantProvider[]} */(catalog.providers);providersLoaded=true;
                if(providerStatus)providerStatus.textContent=providers.length?'':t('aiChat.settings.noProviders');
            }catch{if(providerStatus)providerStatus.textContent=t('aiChat.settings.providersUnavailable');}
            providerControls((pending || saved).values.AI_CHAT_DEFAULTS || saved.values.AI_CHAT_DEFAULTS);
            status(pending?t('aiChat.settings.retry'): '');
        }catch{status(t('aiChat.settings.unavailable'));}finally{busy=false;controls();}
    }
    /** @param {Event} event */
    async function save(event) {
        event.preventDefault();const toggle=input();if(busy || !saved || !toggle)return;
        busy=true;controls();
        try {
            const values=Object.fromEntries(Object.keys(limitBounds).map(key=>{const node=el('ai-chat-limit-'+key);return [key,node instanceof HTMLInputElement?Number(node.value):null];}));
            if(!limits(values))throw new Error('Invalid AI chat budgets');
            const provider=el('ai-chat-default-provider'),model=el('ai-chat-default-model');
            const selection=providersLoaded && provider instanceof HTMLSelectElement && model instanceof HTMLInputElement?{provider:provider.value,model:model.value.trim()}:saved.values.AI_CHAT_DEFAULTS;
            if(!defaults(selection))throw new Error('Invalid AI chat selection');
            saved=await controller().save(saved,toggle.checked,values,selection);toggle.checked=saved.values.AI_CHAT_ENABLED;providerControls(saved.values.AI_CHAT_DEFAULTS);
            root.dispatchEvent(new CustomEvent('ai-assistant:enabled',{detail:saved.values.AI_CHAT_ENABLED}));
            status(t('aiChat.settings.saved'));
        }catch{status(t('aiChat.settings.unavailable'));}finally{busy=false;controls();}
    }
    if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',()=>{
        el('ai-chat-settings-form')?.addEventListener('submit',save);
        el('ai-chat-settings-reload')?.addEventListener('click',load);
        el('ai-chat-configure-providers')?.addEventListener('click',()=>host.openTranslationSettings?.());
        el('ai-chat-default-provider')?.addEventListener('change',()=>{const select=el('ai-chat-default-provider'),model=el('ai-chat-default-model');if(select instanceof HTMLSelectElement && model instanceof HTMLInputElement){model.value='';updateModel(select,model);}controls();});
    });
    host.ScriptNekoAiAssistantSettings=Object.freeze({load,createClient});
    if(typeof module!=='undefined' && module.exports)module.exports={createClient};
})(globalThis);
