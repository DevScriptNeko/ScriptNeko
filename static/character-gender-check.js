/* Fictional character suggestions. Only the existing character draft owner writes. */
(function(root){
    'use strict';
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const integer=value=>Number.isSafeInteger(value)&&value>=0;
    const states=['queued','running','completed','failed','cancelled','uncertain'];
    function validCheck(value,pid,cid){
        if(!value||!id(value.id)||value.project_id!==pid||value.character_id!==cid
            ||!id(value.character_id)||!states.includes(value.state)||!integer(value.sample_count)||value.sample_count>30
            ||!integer(value.calls_used)||value.calls_used>1||!integer(value.tokens_used)
            ||typeof value.character_hash!=='string'||!/^[a-f0-9]{64}$/.test(value.character_hash)
            ||typeof value.configuration_revision!=='string'||!/^[a-f0-9]{64}$/.test(value.configuration_revision))return false;
        const result=value.result;if(result===null)return true;
        const hints={male:'M',female:'F',nonbinary:'N',unknown:null};
        return !!result&&Object.hasOwn(hints,result.gender)&&result.suggested_hint===hints[result.gender]
            &&typeof result.reason==='string'&&Array.from(result.reason).length<=600
            &&Array.isArray(result.evidence)&&result.evidence.length<=3&&result.evidence.every(item=>
                typeof item.reason==='string'&&Array.from(item.reason).length<=200&&typeof item.source==='string'
                &&item.source.length<=1024&&integer(item.entry_id)&&item.entry_id>0&&id(item.document_id));
    }
    async function preflightSuggestion({api,projectId,revision,cached}){
        const conflict=()=>Object.assign(new Error('stale'),{code:'conflict'});
        if(!id(projectId)||!validCheck(cached,projectId,cached?.character_id))throw conflict();
        const expected={id:cached.id,character:cached.character_id,revision:cached.configuration_revision,
            characterHash:cached.character_hash,result:JSON.stringify(cached.result)};
        const reply=await api.request('/api/v1/projects/'+encodeURIComponent(projectId)+'/characters/ai-gender-checks/'+expected.id),fresh=reply?.check;
        if(!validCheck(fresh,projectId,expected.character)||fresh.id!==expected.id||fresh.state!=='completed'
            ||fresh.configuration_revision!==revision||fresh.configuration_revision!==expected.revision
            ||fresh.character_hash!==expected.characterHash||fresh.stale!==false||!fresh.result?.suggested_hint
            ||JSON.stringify(fresh.result)!==expected.result)throw conflict();
        return fresh;
    }
    function createRunner({api,projectId,revision,onCheck,onError,onBusy,isCurrent=()=>true,wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)),randomId=()=>root.crypto.randomUUID().replaceAll('-','')}){
        const path='/api/v1/projects/'+encodeURIComponent(projectId)+'/characters/ai-gender-checks',attempts=new Map();
        let busy=false,stopped=false,active=null;
        async function cancel(){stopped=true;if(active){try{const reply=await api.request(path+'/'+active.id+'/cancel',{method:'POST',json:{}});if(validCheck(reply?.check,projectId,active.character_id)&&reply.check.id===active.id)onCheck(reply.check);}catch(_){} }}
        return Object.freeze({cancel,get busy(){return busy;},async run(ids,{provider,model,sampleLimit,confirmCost}){
            if(busy)return;
            if(!Array.isArray(ids)||!ids.length||ids.length>20||new Set(ids).size!==ids.length||!ids.every(id))throw new Error('selection');
            busy=true;stopped=false;onBusy(true);
            try{
                for(const cid of ids){
                    if(stopped||!isCurrent()){await cancel();break;}
                    try{
                        let body=attempts.get(cid);
                        if(!body){body={operation_id:randomId(),character_id:cid,configuration_revision:revision,provider,model,confirm_cost:confirmCost,sample_limit:sampleLimit};attempts.set(cid,body);}
                        let reply=await api.request(path,{method:'POST',json:body});
                        let check=reply?.check;
                        if(!validCheck(check,projectId,cid)||check.configuration_revision!==revision)throw new Error('response');
                        active=check;
                        if(stopped||!isCurrent()){await cancel();break;}
                        onCheck(check);
                        while(['queued','running'].includes(check.state)&&!stopped){
                            await wait(500);if(stopped||!isCurrent()){await cancel();break;}
                            reply=await api.request(path+'/'+check.id);
                            check=reply?.check;
                            if(!validCheck(check,projectId,cid)||check.id!==active.id||check.configuration_revision!==revision)throw new Error('response');
                            active=check;onCheck(check);
                        }
                        if(['failed','uncertain'].includes(check.state)){stopped=true;break;}
                    }catch(error){onError(error,cid);stopped=true;break;}
                    finally{active=null;}
                }
            }finally{busy=false;onBusy(false);}
        }});
    }
    function text(key,values={}){return root.I18N.t(key,values);}
    function label(node,key,values={}){node.setAttribute('data-i18n',key);if(Object.keys(values).length)node.setAttribute('data-i18n-values',JSON.stringify(values));node.textContent=text(key,values);return node;}
    function node(tag,className,value){const result=document.createElement(tag);if(className)result.className=className;if(value!==undefined)result.textContent=value;return result;}
    function button(key,className='btn-editor'){const result=label(node('button',className),key);result.type='button';return result;}
    async function open(options){
        if(!id(options.projectId)||typeof options.revision!=='string'||!Array.isArray(options.characters))throw new Error('character snapshot');
        const previous=document.activeElement,characters=options.characters.map(row=>structuredClone(row)),selected=new Set(options.initialIds||[]),checks=new Map(),applied=new Set();
        const api=options.api||root.scriptNekoApi||root.ScriptNekoApi;
        if(!api?.request)throw new Error('api');
        let disposed=false,settings=null,runner=null,provider='',model='';
        const overlay=node('div','modal-overlay active sn-gender-overlay'),panel=node('section','modal sn-gender-panel');
        panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');panel.setAttribute('aria-labelledby','sn-gender-title');
        const heading=node('header','sn-gender-head'),title=label(node('h2'),'v3.characterGender.title');title.id='sn-gender-title';
        const close=button('common.close');heading.append(title,close);panel.append(heading);
        const body=node('div','sn-gender-body');body.append(label(node('p','form-help'),'v3.characterGender.help'));
        const status=node('p','form-help');status.setAttribute('role','status');status.setAttribute('aria-live','polite');label(status,'common.loading');body.append(status);
        const selection=node('div','sn-gender-selection'),search=node('input','form-input');search.type='search';search.placeholder=text('v3.characters.databaseSearch');search.setAttribute('aria-label',text('v3.characters.databaseSearch'));
        const list=node('div','sn-gender-character-list');selection.append(search,list);body.append(selection);
        function renderSelection(){
            list.replaceChildren();
            for(const char of characters.filter(row=>row.name.toLocaleLowerCase().includes(search.value.toLocaleLowerCase())).slice(0,100)){
                const wrapper=node('label','sn-gender-choice'),input=node('input');input.type='checkbox';input.checked=selected.has(char.id);input.disabled=runner?.busy===true;
                input.onchange=()=>{if(input.checked){if(selected.size>=20){input.checked=false;label(status,'v3.characterGender.batchLimit');return;}selected.add(char.id);}else selected.delete(char.id);};
                wrapper.append(input,node('span',null,char.name.slice(0,200)));
                const check=checks.get(char.id);
                if(check){const key=check.result?{male:'v3.config.male',female:'v3.config.female',nonbinary:'v3.characterGender.nonbinary',unknown:'v3.characterGender.unknown'}[check.result.gender]:'aiTeam.state.'+check.state;wrapper.append(label(node('small','sn-gender-choice-result'),key));}
                list.append(wrapper);
            }
        }
        search.oninput=renderSelection;renderSelection();
        const controls=node('div','sn-gender-options');
        function control(key,input){const wrapper=node('label','sn-settings-field');wrapper.append(label(node('span'),key),input);controls.append(wrapper);return input;}
        const sampleCount=control('v3.characterGender.sampleCount',node('input','form-input'));sampleCount.type='number';sampleCount.min='1';sampleCount.max='30';sampleCount.value='30';
        body.append(controls);
        const consentWrap=node('label','sn-gender-consent'),consent=node('input');consent.type='checkbox';consentWrap.append(consent,label(node('span'),'v3.characterGender.consent'));body.append(consentWrap);
        body.append(label(node('p','form-help'),'v3.characterGender.cancelHelp'));
        const results=node('div','sn-gender-results');body.append(results);panel.append(body);
        const footer=node('footer','sn-gender-footer'),start=button('v3.characterGender.start','btn-editor btn-editor-primary'),cancel=button('common.cancel');cancel.disabled=true;start.disabled=true;
        footer.append(cancel,start);panel.append(footer);overlay.append(panel);document.body.append(overlay);
        const current=()=>!disposed&&(!options.isCurrent||options.isCurrent());
        function draw(check){
            if(!current())return;
            checks.set(check.character_id,check);renderSelection();results.replaceChildren();
            for(const [cid,item] of checks){
                const char=characters.find(row=>row.id===cid),card=node('article','sn-gender-result');
                card.append(node('h3',null,char?.name.slice(0,200)||''),label(node('span','form-help'),'aiTeam.state.'+item.state));
                card.append(label(node('p','form-help'),'v3.characterGender.sampleSummary',{count:item.sample_count,calls:item.calls_used,tokens:item.usage_known===false?'—':item.tokens_used}));
                if(item.usage_known===false)card.append(label(node('p','form-help'),'aiAssistant.unknownUsage'));
                if(item.mapping==='exact_name_unlinked')card.append(label(node('p','form-help'),'v3.characterGender.unlinked'));
                const result=item.result;
                if(result){
                    const genderKey={male:'v3.config.male',female:'v3.config.female',nonbinary:'v3.characterGender.nonbinary',unknown:'v3.characterGender.unknown'}[result.gender];
                    const classification=node('p','sn-gender-classification');classification.append(label(node('span'),'v3.characterGender.suggestion'),label(node('strong'),genderKey));card.append(classification);
                    card.append(result.reason_code==='no_dialogues'?label(node('p'),'v3.characterGender.noDialogues'):node('p',null,result.reason));
                    for(const evidence of result.evidence){const detail=node('details','sn-gender-evidence'),summary=node('summary',null,evidence.reason);detail.append(summary,node('blockquote',null,evidence.source+(evidence.truncated?'…':'')));card.append(detail);}
                    if(item.stale)card.append(label(node('p','form-help'),'v3.characterGender.stale'));
                    const apply=button('v3.characterGender.apply');apply.disabled=item.stale||!result.suggested_hint||applied.has(cid);
                    apply.onclick=async()=>{
                        if(!current()||apply.disabled)return;
                        apply.disabled=true;
                        try{
                            const fresh=await preflightSuggestion({api,projectId:options.projectId,revision:options.revision,cached:item});
                            if(!current())return;
                            const actual=options.getCharacter?.(cid);
                            if(!actual||JSON.stringify(actual)!==JSON.stringify(char)||options.onApply(cid,fresh.result.suggested_hint,fresh)!==true){label(status,'v3.characterGender.stale');return;}
                            applied.add(cid);label(status,'v3.characterGender.applyHelp');
                        }catch(error){if(current()){label(status,error?.code==='conflict'?'v3.characterGender.stale':'v3.characterGender.requestFailed');if(error?.code!=='conflict')apply.disabled=false;}}
                    };card.append(apply);
                }else if(['failed','uncertain'].includes(item.state))card.append(label(node('p','form-help'),item.state==='uncertain'?'support.pending':'v3.characterGender.requestFailed'));
                results.append(card);
            }
        }
        async function closeDialog(){
            if(disposed)return;disposed=true;await runner?.cancel();overlay.remove();document.removeEventListener('keydown',keyboard,true);if(previous?.isConnected)previous.focus();
        }
        function keyboard(event){
            if(event.key==='Escape'){event.preventDefault();event.stopPropagation();void closeDialog();}
            else if(event.key==='Tab'){
                const focusable=[...panel.querySelectorAll('button,input,select,summary')].filter(item=>!item.disabled&&!item.hidden&&item.offsetParent!==null);
                const first=focusable[0],last=focusable[focusable.length-1];
                if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
            }
        }
        document.addEventListener('keydown',keyboard,true);close.onclick=()=>void closeDialog();cancel.onclick=()=>void runner?.cancel();close.focus();
        try{
            settings=await api.request('/api/v1/projects/'+encodeURIComponent(options.projectId)+'/characters/ai-gender-checks/config');
            if(!current())return;
            if(settings.configuration_revision!==options.revision){label(status,'v3.characterGender.stale');return;}
            const explicit=Object.hasOwn(options,'initialProvider'),requested=options.initialProvider;
            provider=explicit?requested:settings.default_provider;
            const choice=settings.providers.find(item=>item.id===provider);
            model=choice?.model_default||'';start.disabled=!choice;
            if(!choice){
                provider='';label(status,'v3.characterGender.configure');
                if(options.onConfigureProvider){
                    status.classList.add('sn-gender-provider-warning');
                    const configure=node('button','btn btn-secondary',text('wizard.feedback.returnAI'));
                    configure.type='button';
                    configure.onclick=async()=>{await closeDialog();await options.onConfigureProvider();};
                    status.after(configure);
                }
            }else status.textContent='';
            consentWrap.hidden=!choice || settings.cost_approved===true;consent.checked=settings.cost_approved===true;
            runner=createRunner({api,projectId:options.projectId,revision:options.revision,isCurrent:current,onCheck(check){if(settings){settings.cost_approved=true;consentWrap.hidden=true;}draw(check);},
                onError(error){if(current())label(status,error?.uncertain?'support.pending':'v3.characterGender.requestFailed');},
                onBusy(busy){start.disabled=busy||!provider;cancel.disabled=!busy;sampleCount.disabled=busy;renderSelection();}});
            start.onclick=()=>{
                if(!current()||runner.busy)return;
                const ids=[...selected],limit=Number(sampleCount.value);
                if(!ids.length){label(status,'v3.characterGender.selectCharacters');return;}
                if(ids.length>20){label(status,'v3.characterGender.batchLimit');return;}
                if(!Number.isSafeInteger(limit)||limit<1||limit>30){sampleCount.reportValidity();return;}
                if(!consent.checked){consent.focus();return;}
                void runner.run(ids,{provider,model,sampleLimit:limit,confirmCost:true});
            };
        }catch(_){if(current())label(status,'v3.characterGender.requestFailed');}
    }
    const exported=Object.freeze({open,createRunner,validCheck,preflightSuggestion});
    if(typeof module!=='undefined'&&module.exports)module.exports=exported;
    root.ScriptNekoCharacterGender=exported;
})(typeof window==='undefined'?globalThis:window);
