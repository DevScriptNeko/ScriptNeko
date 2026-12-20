/* Paid access is independent of editorial roles and belongs to this membership. */
/** @param {typeof globalThis & {ScriptNekoMemberAIChat?:import('../docs/member-ai-chat').Module}} root */
(function(root) {
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is number} */
    const revision=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    const bounds={daily_tokens:1000000,daily_calls:200,monthly_tokens:10000000};
    /** @param {unknown} value @returns {value is import('../docs/member-ai-chat').MemberLimits} */
    const limits=value=>object(value)&&Object.keys(value).length===3&&Object.entries(bounds).every(([key,max])=>typeof value[key]==='number'&&Number.isSafeInteger(value[key])&&value[key]>=1&&value[key]<=max);
    /** @param {unknown} value @returns {value is import('../docs/member-ai-chat').MemberPermission} */
    const permission=value=>object(value)&&typeof value.allow_ai_chat==='boolean'&&revision(value.ai_chat_revision)&&limits(value.ai_chat_limits);
    /** @param {unknown} value @returns {value is import('../docs/member-ai-chat').GrantCommand} */
    const command=value=>object(value)&&Object.keys(value).length===4&&typeof value.operation_id==='string'&&/^[a-f0-9]{32}$/.test(value.operation_id)&&revision(value.revision)&&typeof value.allow_ai_chat==='boolean'&&limits(value.limits);
    /** @param {Pick<import('../docs/member-ai-chat').Ports,'api'|'path'|'storage'|'key'>} ports */
    function createClient({api,path,storage,key}) {
        const identity=path.match(/^\/api\/v1\/projects\/([a-f0-9]{32})\/members\/([1-9]\d*)\/ai-chat$/);
        if(!identity)throw new Error('Canonical membership required');
        const projectId=identity[1],userId=Number(identity[2]);
        let busy=false;
        function pending() {
            const raw=storage.getItem(key);if(raw===null)return null;if(raw.length>2048)throw new Error('Invalid pending AI permission');
            let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid pending AI permission');}
            if(!object(value)||value.path!==path||!command(value.body))throw new Error('Invalid pending AI permission');return value.body;
        }
        /** @param {import('../docs/member-ai-chat').GrantCommand} [body] */
        async function run(body) {
            if(busy)throw new Error('Permission write in progress');const saved=pending();if(saved&&body)throw new Error('Resolve the pending permission first');
            const value=saved||body;if(!command(value))throw new Error('Invalid AI chat permission');
            storage.setItem(key,JSON.stringify({path,body:value}));busy=true;
            try {
                const result=await api.request(path,{method:'PATCH',json:value});
                if(!object(result)||result.success!==true||!permission(result)||result.project_id!==projectId||result.user_id!==userId||result.ai_chat_revision!==value.revision+1||result.allow_ai_chat!==value.allow_ai_chat||(/** @type {Array<keyof import('../docs/member-ai-chat').MemberLimits>} */(Object.keys(bounds))).some(name=>result.ai_chat_limits[name]!==value.limits[name]))throw new Error('Invalid AI permission acknowledgement');
                storage.removeItem(key);return result;
            }catch(error){if(object(error)&&error.uncertain===false)storage.removeItem(key);throw error;}finally{busy=false;}
        }
        return Object.freeze({pending,run});
    }
    /** @param {import('../docs/member-ai-chat').Ports} ports */
    function create({document,window:view,api,path,storage,key,member,t,onSaved}) {
        if(!permission(member))throw new Error('Missing canonical AI member permission');
        const client=createClient({api,path,storage,key});let saved=member,busy=false;
        /** @template {keyof HTMLElementTagNameMap} K @param {K} name @param {string} [text] */
        const node=(name,text='')=>{const element=document.createElement(name);element.textContent=text;return element;};
        /** @template {keyof HTMLElementTagNameMap} K @param {K} name @param {string} key */
        const translated=(name,key)=>{const element=node(name,t(key));element.dataset.i18n=key;return element;};
        const panel=node('section');panel.className='sn-member-ai';const heading=node('h4');heading.className='sn-member-ai-heading';
        const icon=document.createElementNS('http://www.w3.org/2000/svg','svg'),pathNode=document.createElementNS('http://www.w3.org/2000/svg','path');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');pathNode.setAttribute('d','M21 11a8 8 0 0 1-8 8H6l-4 3 1-7a8 8 0 1 1 18-4');icon.append(pathNode);heading.append(icon,translated('span','v3.config.aiChatEnabled'));
        const label=node('label'),enabled=node('input');label.className='sn-member-ai-access';enabled.type='checkbox';enabled.setAttribute('role','switch');enabled.checked=member.allow_ai_chat;enabled.dataset.aiChatAccess='';label.append(enabled,translated('span','v3.config.aiChatShare'));
        const details=node('details'),summary=translated('summary','v3.config.aiChatLimits');details.append(summary);const fields=node('div');fields.className='sn-member-ai-limits';
        /** @type {Map<keyof import('../docs/member-ai-chat').MemberLimits,HTMLInputElement>} */const inputs=new Map();
        for(const name of /** @type {Array<keyof import('../docs/member-ai-chat').MemberLimits>} */(Object.keys(bounds))){const field=node('label'),input=node('input');input.type='number';input.min='1';input.max=String(bounds[name]);input.step='1';input.value=String(member.ai_chat_limits[name]);input.dataset.aiMemberLimit=name;input.setAttribute('aria-label',t('v3.config.aiChat_'+name));input.setAttribute('data-i18n-aria-label','v3.config.aiChat_'+name);const amount=node('span');amount.className='sn-limit-preview';
            const format=()=>{amount.textContent=input.value.length>3&&Number.isSafeInteger(Number(input.value))?Number(input.value).toLocaleString(document.documentElement.lang||'en'):'';};
            input.addEventListener('input',format);details.addEventListener('toggle',format);format();field.append(translated('span','v3.config.aiChat_'+name),input,amount);fields.append(field);inputs.set(name,input);}
        details.append(fields,translated('small','v3.config.aiChatLimitsHint'));const footer=node('div'),save=translated('button','v3.config.saveAiChat'),message=node('span');footer.className='sn-member-ai-footer';save.type='button';save.className='btn-editor sn-team-ai-save';save.dataset.saveAiChat='';message.setAttribute('role','status');footer.append(save,message);panel.append(heading,label,details,footer);
        function controls(){let pending;try{pending=client.pending();}catch{message.textContent=t('v3.config.aiChatInvalidPending');save.disabled=true;enabled.disabled=true;for(const input of inputs.values())input.disabled=true;return;}
            if(pending){enabled.checked=pending.allow_ai_chat;for(const [name,input] of inputs){input.value=String(pending.limits[name]);input.dispatchEvent(new Event('input'));}}
            enabled.disabled=busy||!!pending;for(const input of inputs.values())input.disabled=busy||!!pending;save.disabled=busy;save.dataset.i18n=pending?'v3.config.retryAiChat':'v3.config.saveAiChat';save.textContent=t(save.dataset.i18n);}
        save.addEventListener('click',async()=>{
            if(busy)return;const values=Object.fromEntries([...inputs].map(([name,input])=>[name,Number(input.value)]));
            if(!limits(values)||[...inputs.values()].some(input=>!input.reportValidity())){message.textContent=t('v3.config.aiChatInvalidLimits');return;}
            busy=true;controls();message.textContent=t('v3.config.savingAccess');
            try {
                saved=await client.run(client.pending()?undefined:{operation_id:api.operationId(),revision:saved.ai_chat_revision,allow_ai_chat:enabled.checked,limits:values});
                message.textContent=t('v3.config.aiChatSaved');await onSaved();
            }catch{message.textContent=t(client.pending()?'v3.config.aiChatUncertain':'v3.config.aiChatFailed');}
            finally{busy=false;if(panel.isConnected)controls();}
        });controls();return panel;
    }
    const exports=Object.freeze({create,createClient});if(typeof module!=='undefined'&&module.exports)module.exports=exports;else /** @type {{ScriptNekoMemberAIChat?:import('../docs/member-ai-chat').Module}} */(root).ScriptNekoMemberAIChat=exports;
})(globalThis);
