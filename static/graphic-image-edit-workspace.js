// @ts-check
(function(root){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>typeof value==='object'&&value!==null&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const identity=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const states=new Set(['queued','running','received','ready','applied','failed','uncertain','cancelled']);
    /** @param {unknown} value @returns {value is import('../docs/graphic-image-edits').ImageEditJob} */
    function validJob(value){return object(value)&&identity(value.id)&&identity(value.project_id)&&identity(value.graphic_id)&&identity(value.version_id)&&identity(value.source_version_id)&&(value.applied_version_id===null||identity(value.applied_version_id))&&typeof value.output_available==='boolean'&&(value.output===null||object(value.output))&&(value.state!=='ready'||object(value.output))&&Number.isSafeInteger(value.graphic_revision)&&typeof value.state==='string'&&states.has(value.state)&&Number.isSafeInteger(value.revision)&&typeof value.reserved_tokens==='number'&&typeof value.tokens_used==='number'&&typeof value.usage_known==='boolean'&&typeof value.provider==='string'&&typeof value.model==='string'&&typeof value.instruction==='string'&&typeof value.preserve_dimensions==='boolean'&&Array.isArray(value.warnings)&&value.warnings.every(item=>typeof item==='string')&&typeof value.created_at==='number';}
    /** @param {import('../docs/graphic-image-edits').GraphicImageEditorPorts} ports */
    function create({document,window:view,api,projectId,storage,storageKey,t,changed}){
        if(!identity(projectId))throw new Error('Canonical image edit project required');
        const base='/api/v1/projects/'+projectId+'/graphics/image-edits';
        /** @param {string} key @param {Record<string,string|number>} [values] */const tr=(key,values)=>t('graphics.imageAI.'+key,values);
        /** @template {keyof HTMLElementTagNameMap} K @param {K} tag @param {string} [className] @param {string} [text] */
        function node(tag,className='',text=''){const result=document.createElement(tag);result.className=className;result.textContent=text;return result;}
        /** @param {string} key @param {string} [className] */function button(key,className='btn-editor'){const result=node('button',className,tr(key));result.type='button';result.dataset.i18n='graphics.imageAI.'+key;return result;}
        /** @param {string} key @param {HTMLElement} control */function label(key,control){const result=node('label','sn-image-ai-field'),copy=node('span','',tr(key));copy.dataset.i18n='graphics.imageAI.'+key;result.append(copy,control);return result;}
        const box=node('dialog','sn-graphics-dialog sn-image-ai-dialog'),head=node('header','sn-image-ai-heading');
        const title=node('h2'),dismiss=button('close'),content=node('div','sn-image-ai-content'),form=node('form','sn-image-ai-form');
        title.id='graphic-image-ai-title';box.setAttribute('aria-labelledby',title.id);head.append(title,dismiss);
        const hint=node('p','sn-image-ai-hint',tr('hint')),provider=node('select'),model=node('input'),instruction=node('textarea');
        hint.dataset.i18n='graphics.imageAI.hint';
        provider.required=true;model.required=true;model.maxLength=200;instruction.required=true;instruction.maxLength=8000;instruction.rows=5;
        instruction.placeholder=tr('instructionPlaceholder');
        instruction.dataset.i18nPlaceholder='graphics.imageAI.instructionPlaceholder';
        const settings=node('div','sn-image-ai-settings');settings.append(label('provider',provider),label('model',model));
        const preserve=node('input'),cost=node('input');preserve.type=cost.type='checkbox';preserve.checked=true;
        const preserveLabel=label('preserveDimensions',preserve),costLabel=label('confirmCost',cost);preserveLabel.classList.add('sn-image-ai-check');costLabel.classList.add('sn-image-ai-check');
        const estimate=button('estimate'),submit=button('start','btn-editor btn-editor-primary'),actions=node('div','sn-image-ai-actions');submit.type='submit';actions.append(estimate,submit);
        const quote=node('p','sn-image-ai-budget'),status=node('p','sn-image-ai-status');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
        form.append(hint,settings,label('instruction',instruction),preserveLabel,quote,costLabel,actions);
        const history=node('section','sn-image-ai-history'),historyTitle=node('h3','',tr('history')),jobsList=node('div','sn-image-ai-jobs'),more=button('more');more.hidden=true;
        historyTitle.dataset.i18n='graphics.imageAI.history';
        history.append(historyTitle,jobsList,more);
        const pendingBox=node('div','sn-image-ai-pending'),retry=button('retry'),pendingText=node('p','',tr('pending'));pendingBox.append(pendingText,retry);pendingBox.hidden=true;
        pendingText.dataset.i18n='graphics.imageAI.pending';
        form.append(status,pendingBox);content.append(form,history);box.append(head,content);document.body.append(box);
        /** @type {import('../docs/graphic-image-edits').ImageEditSelection|null} */let selected=null;
        /** @type {import('../docs/graphic-image-edits').ImageEditConfig|null} */let config=null;
        /** @type {import('../docs/graphic-image-edits').ImageEditJob[]} */let jobs=[];
        /** @type {import('../docs/image-viewport').ImageViewport[]} */let previews=[];
        /** @typedef {{path:string;body:Record<string,unknown>;graphic_id?:string}} ImageCommand */
        /** @type {ImageCommand|null} */let pending=null;
        /** @type {AbortController|null} */let controller=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let timer=null;
        /** @type {Promise<void>|null} */let refreshPromise=null;
        /** @type {AbortController|null} */let quoteController=null;
        let quoteTicket=0,quoteBusy=false;
        let refreshQueued=false;
        let generation=0,disposed=false,busy=false,refreshBusy=false,invalidPending=false,total=0,delay=20000;
        const listeners=/** @type {Array<()=>void>} */([]);
        /** @param {EventTarget} target @param {string} kind @param {EventListener} action */function listen(target,kind,action){target.addEventListener(kind,action);listeners.push(()=>target.removeEventListener(kind,action));}
        /** @param {string} key @param {Record<string,string|number>} [values] */function message(key,values){status.dataset.message=key;status.textContent=key?tr(key,values):'';}
        function controls(){const locked=busy||!!pending||invalidPending;submit.disabled=locked||quoteBusy||!config?.can_start||!config.providers.length||!cost.checked;estimate.disabled=locked||quoteBusy||!config?.can_start||!config.providers.length;provider.disabled=model.disabled=instruction.disabled=preserve.disabled=locked||!config;cost.disabled=locked||quoteBusy||!config?.can_start||!config.providers.length;retry.disabled=busy;pendingBox.hidden=!pending;for(const control of jobsList.querySelectorAll('.sn-image-ai-actions button'))if(control instanceof view.HTMLButtonElement)control.disabled=locked;}
        function invalidateQuote(){quoteTicket++;quoteController?.abort();quoteController=null;quoteBusy=false;quote.textContent='';cost.checked=false;}
        function intentFingerprint(){return JSON.stringify([selected,provider.value,model.value.trim(),instruction.value.trim(),preserve.checked]);}
        /** @param {unknown} error */function failure(error){const code=object(error)?error.code:'';message(['budget','budget_unreconciled','forbidden','conflict','disabled','input','image_unsupported','provider_changed','capacity','too_large','confirmation','not_found'].includes(String(code))?'error.'+code:'error.generic');}
        function restorePending(){pending=null;invalidPending=false;try{const raw=storage.getItem(storageKey);if(!raw)return;if(raw.length>65536)throw new Error();const value=JSON.parse(raw);if(!object(value)||typeof value.path!=='string'||!value.path.startsWith(base)||!object(value.body)||!identity(value.body.operation_id)||!new RegExp('^'+base+'(?:/[a-f0-9]{32}/(?:apply|retire))?$').test(value.path)||value.path!==base&&!identity(value.graphic_id))throw new Error();pending={path:value.path,body:value.body,...(identity(value.graphic_id)?{graphic_id:value.graphic_id}:{})};}catch{invalidPending=true;message('invalidPending');}controls();}
        /** @param {unknown} result @param {ImageCommand} command */
        function confirmed(result,command){
            if(!object(result)||result.success!==true||result.operation_id!==command.body.operation_id)return false;
            if(command.path===base){if(!validJob(result.job)||result.job.project_id!==projectId)return false;const mappings={graphic_id:'graphic_id',version_id:'version_id',provider:'provider',model:'model',instruction:'instruction',preserve_dimensions:'preserve_dimensions',source_version_id:'expected_source_version_id',graphic_revision:'expected_graphic_revision'};return Object.entries(mappings).every(([key,argument])=>/** @type {Record<string,unknown>} */(/** @type {unknown} */(result.job))[key]===command.body[argument]);}
            const parts=command.path.split('/');if(result.job_id!==parts.at(-2)||result.graphic_id!==command.graphic_id)return false;
            if(command.path.endsWith('/retire'))return typeof result.cancel_requested==='boolean';
            const version=result.version;
            return identity(result.version_id)&&object(version)&&version.id===result.version_id&&version.graphic_id===command.graphic_id&&version.project_id===projectId&&version.kind==='localized'&&version.review_state==='draft';
        }
        /** @returns {Record<string,unknown>} */function body(){if(!selected)throw new Error('No selected graphic');const {name,job_id,...evidence}=selected;return {...evidence,operation_id:api.operationId(),provider:provider.value,model:model.value.trim(),instruction:instruction.value.trim(),preserve_dimensions:preserve.checked,confirm_cost:true};}
        /** @param {ImageCommand} command */
        async function execute(command){
            if(busy||invalidPending||pending&&pending!==command)return;
            try{storage.setItem(storageKey,JSON.stringify(command));}catch{message('invalidPending');return;}
            busy=true;pending=command;controls();
            const ticket=generation;
            try{const result=await api.request(command.path,{method:'POST',json:command.body});if(!confirmed(result,command))throw new Error('Unconfirmed image edit operation');storage.removeItem(storageKey);pending=null;if(ticket===generation&&box.open){if(command.path===base){cost.checked=false;quote.textContent='';}message(command.path===base?'started':command.path.endsWith('/apply')?'applied':'retired');if(command.path.endsWith('/apply'))changed();await refresh();}}
            catch(error){if(object(error)&&error.uncertain===false&&['invalid','input','image_unsupported','too_large','capacity','budget','budget_unreconciled','confirmation','conflict'].includes(String(error.code))){storage.removeItem(storageKey);pending=null;}if(ticket===generation&&box.open)failure(error);}
            finally{busy=false;controls();}
        }
        function clearTimer(){if(timer!==null)view.clearTimeout(timer);timer=null;}
        function schedule(){clearTimer();if(!box.open||disposed||document.hidden||!jobs.some(job=>['queued','running','received'].includes(job.state)))return;timer=view.setTimeout(()=>{timer=null;void refresh();delay=Math.min(60000,delay*2);},delay);}
        function disposePreviews(){for(const preview of previews.splice(0))preview.dispose();}
        function renderJobs(){
            if(status.dataset.message==='started'&&!jobs.some(job=>job.state==='queued'))message('');
            disposePreviews();jobsList.replaceChildren();
            if(!jobs.length)jobsList.append(node('p','sn-image-ai-hint',tr('empty')));
            for(const job of jobs){
                const item=node('article','sn-image-ai-job'),heading=node('div','sn-image-ai-job-heading');
                heading.append(node('strong','',tr('state.'+job.state)),node('small','',job.provider+' · '+job.model+' · '+new Date(job.created_at*1000).toLocaleString(document.documentElement.lang||'en')));
                item.append(heading,node('p','sn-image-ai-instruction',job.instruction),node('small','',tr(job.usage_known?'tokensUsed':'tokensReserved',{count:job.usage_known?job.tokens_used:job.reserved_tokens})));
                if(job.error_code)item.append(node('p','sn-image-ai-status',tr('error.'+(job.error_code==='conflict'?'conflict':'generic'))));
                if(job.warnings.length)item.append(node('p','sn-image-ai-hint',tr('normalized')));
                if(['ready','applied'].includes(job.state)&&(job.output||identity(job.applied_version_id))){
                    const viewport=node('div','sn-image-ai-preview'),image=node('img'),toolbar=node('div','sn-image-ai-zoom');image.alt=tr('preview');image.src=job.output?base+'/'+job.id+'/preview':'/api/v1/projects/'+projectId+'/graphics/'+job.graphic_id+'/versions/'+job.applied_version_id+'/preview';viewport.append(image);item.append(viewport,toolbar);
                    previews.push(view.ScriptNekoImageViewport.create({document,window:view,viewport,image,toolbar,t}));
                }
                const actions=node('div','sn-image-ai-actions');
                if(job.state==='ready'&&config?.can_apply){const apply=button('apply','btn-editor btn-editor-primary');apply.disabled=busy||!!pending;apply.addEventListener('click',()=>{void execute({path:base+'/'+job.id+'/apply',graphic_id:job.graphic_id,body:{operation_id:api.operationId(),confirm:true}});});actions.append(apply);}
                if(job.state!=='cancelled'&&!(job.state==='applied'&&job.output===null)){const retire=button(job.state==='running'||job.state==='queued'?'cancel':'retire');retire.disabled=busy||!!pending;retire.addEventListener('click',()=>{void execute({path:base+'/'+job.id+'/retire',graphic_id:job.graphic_id,body:{operation_id:api.operationId(),confirm:true}});});actions.append(retire);}
                item.append(actions);jobsList.append(item);
            }
            more.hidden=jobs.length>=total;schedule();
        }
        /** @param {boolean} [append] */
        async function refresh(append=false){
            if(disposed||!box.open||!selected)return;
            if(refreshPromise){refreshQueued=true;return refreshPromise;}
            refreshBusy=true;more.disabled=true;const ticket=generation,gid=selected.graphic_id;
            const cycle=(async()=>{
                do{
                    refreshQueued=false;
                    try{const requestedCount=append?20:Math.max(20,jobs.length),startOffset=append?jobs.length:0;
                        /** @type {import('../docs/graphic-image-edits').ImageEditJob[]} */let received=[];
                        let pageTotal=0;
                        for(let offset=startOffset;offset<startOffset+requestedCount;offset+=50){
                            const response=await api.request(base+'?graphic_id='+gid+'&limit='+Math.min(50,startOffset+requestedCount-offset)+'&offset='+offset,{signal:controller?.signal});
                            if(ticket!==generation||!box.open)return;if(!object(response)||response.success!==true||!Array.isArray(response.jobs)||!response.jobs.every(validJob)||!response.jobs.every(job=>job.project_id===projectId&&job.graphic_id===gid)||!Number.isSafeInteger(response.total))throw new Error('Invalid image edits');
                            received.push(...response.jobs);pageTotal=Number(response.total);if(offset+response.jobs.length>=pageTotal)break;
                        }
                        jobs=Array.from(new Map((append?[...jobs,...received]:received).map(job=>[job.id,job])).values());total=pageTotal;
                        const requested=selected?.job_id;
                        if(identity(requested)&&!jobs.some(job=>job.id===requested)){const result=await api.request(base+'/'+requested,{signal:controller?.signal});if(ticket!==generation||!box.open)return;if(!object(result)||result.success!==true||!validJob(result.job)||result.job.project_id!==projectId||result.job.graphic_id!==gid)throw new Error('Invalid image edit selection');jobs=[result.job,...jobs];}
                        renderJobs();}
                    catch(error){if(ticket===generation&&box.open)failure(error);}
                    append=false;
                }while(refreshQueued&&ticket===generation&&box.open&&!disposed);
            })();
            refreshPromise=cycle;
            try{await cycle;}finally{if(refreshPromise===cycle){refreshPromise=null;refreshBusy=false;more.disabled=false;schedule();}}
        }
        /** @param {import('../docs/graphic-image-edits').ImageEditSelection} selection */
        async function load(selection){
            close();selected=Object.freeze({...selection});config=null;jobs=[];cost.checked=false;quote.textContent='';delay=20000;generation++;controller=new AbortController();box.showModal();title.textContent=tr('title')+' · '+selected.name;restorePending();renderJobs();controls();dismiss.focus();const ticket=generation;
            try{const result=await api.request(base+'/config',{signal:controller.signal});if(ticket!==generation||!box.open)return;if(!object(result)||result.success!==true||typeof result.can_start!=='boolean'||typeof result.can_apply!=='boolean'||!object(result.budget)||!Array.isArray(result.providers)||!result.providers.every(item=>object(item)&&typeof item.id==='string'&&typeof item.name==='string'&&typeof item.model_default==='string'))throw new Error('Invalid image editor configuration');config=/** @type {import('../docs/graphic-image-edits').ImageEditConfig} */(/** @type {unknown} */(result));provider.replaceChildren();for(const entry of config.providers){const option=node('option','',entry.name);option.value=entry.id;provider.append(option);}model.value=config.providers[0]?.model_default||'';if(!config.can_start)message('denied');else if(!config.providers.length)message('noProvider');controls();await refresh();}
            catch(error){if(ticket===generation&&box.open)failure(error);}
        }
        function close(){generation++;controller?.abort();controller=null;refreshBusy=false;refreshQueued=false;refreshPromise=null;invalidateQuote();clearTimer();disposePreviews();if(box.open)box.close();}
        listen(dismiss,'click',close);listen(box,'close',()=>{if(box.open)return;close();});
        listen(provider,'change',()=>{model.value=config?.providers.find(item=>item.id===provider.value)?.model_default||'';invalidateQuote();controls();});
        listen(form,'input',event=>{if(event.target!==cost)invalidateQuote();controls();});
        listen(form,'submit',event=>{event.preventDefault();if(!cost.checked||!form.reportValidity())return;void execute({path:base,body:body()});});
        listen(estimate,'click',async()=>{if(!form.reportValidity()||busy||pending||quoteBusy)return;invalidateQuote();quoteBusy=true;quoteController=new AbortController();const ticket=generation,estimateTicket=quoteTicket,fingerprint=intentFingerprint();controls();try{const result=await api.request(base+'/quote',{method:'POST',json:body(),signal:quoteController.signal});if(ticket!==generation||estimateTicket!==quoteTicket||fingerprint!==intentFingerprint()||!box.open)return;if(!object(result)||result.success!==true||typeof result.reserved_tokens!=='number'||!object(result.budget))throw new Error('Invalid estimate');const amounts=Object.values(result.budget).map(item=>{if(!object(item)||!object(item.limits)||!object(item.used)||typeof item.limits.daily_tokens!=='number'||typeof item.used.daily_tokens!=='number'||typeof item.limits.monthly_tokens!=='number'||typeof item.used.monthly_tokens!=='number')throw new Error('Invalid budget');return Math.min(item.limits.daily_tokens-item.used.daily_tokens,item.limits.monthly_tokens-item.used.monthly_tokens);});const fmt=new Intl.NumberFormat(document.documentElement.lang||undefined);quote.textContent=tr('quote',{count:fmt.format(result.reserved_tokens),remaining:fmt.format(Math.max(0,Math.min(...amounts)))});}catch(error){if(ticket===generation&&estimateTicket===quoteTicket&&box.open)failure(error);}finally{if(estimateTicket===quoteTicket){quoteBusy=false;quoteController=null;controls();}}});
        listen(retry,'click',()=>{if(pending)void execute(pending);});listen(more,'click',()=>{void refresh(true);});
        listen(view,'graphics:changed',event=>{if(event instanceof view.CustomEvent&&event.detail?.project_id===projectId){delay=20000;void refresh();}});
        listen(document,'visibilitychange',()=>{if(document.hidden)clearTimer();else if(box.open)void refresh();});
        listen(document,'i18n:changed',close);
        return Object.freeze({open:/** @param {import('../docs/graphic-image-edits').ImageEditSelection} selection */selection=>{if(!disposed)void load(selection);},close,dispose(){if(disposed)return;close();disposed=true;for(const off of listeners.splice(0))off();box.remove();}});
    }
    root.ScriptNekoGraphicImageEditor=Object.freeze({create});
})(/** @type {Window & typeof globalThis & {ScriptNekoGraphicImageEditor?:import('../docs/graphic-image-edits').GraphicImageEditorModule}} */(window));
