/* Portable packages: chunked bytes, durable operation IDs and streamed progress. */
(function(root) {
    'use strict';
    const PART_SIZE=8*1024*1024, terminal=new Set(['completed','failed','expired']);
    const endpoint=id=>'/api/v1/project-packages/operations/'+encodeURIComponent(id);
    function create({document,window,element,api,t,confirm}) {
        const node=name=>element.querySelector('[data-package-'+name+']');
        let operation=null, file=null, busy=false, source=null, retry=null, uploadPosition=0, revoked=false;
        let frozenStart=null, frozenApply=null, lastPreview=null, disposed=false, messageKey='', previewLoading=false;
        let extensionBusy=false, extensionGeneration=0;
        let aiOffset=0, aiTotal=0, aiLoading=false;
        const listeners=[];
        function listen(target,event,callback){target?.addEventListener(event,callback);listeners.push(()=>target?.removeEventListener(event,callback));}
        function closeWatch(){source?.close();source=null;}
        function status(key){
            const changed=messageKey!==key;
            messageKey=key;
            const panel=node('operation');
            panel.hidden=false;
            const failed=/\.(?:uncertain|connection|forbidden|failed|expired|invalidFile)$/.test(key);
            panel.toggleAttribute('data-warning',failed);
            node('hint').hidden=key!=='packages.state.uploading';
            node('progress').hidden=failed||key==='packages.discarded';
            if(key==='packages.state.exporting'||key==='packages.state.importing')node('progress').removeAttribute('value');
            node('status').textContent=t(key);
            if(changed)window.requestAnimationFrame(()=>{
                if(!disposed&&messageKey===key&&!panel.hidden)panel.scrollIntoView({block:'nearest'});
            });
        }
        // Keep the correct action first on a narrow screen, including direct entry from Projects.
        if(!element.dataset.projectId){
            listen(document,'click',event=>{
                if(event.target?.closest?.('.sn-project-import')){
                    element.dataset.importFirst='true';
                    window.requestAnimationFrame(()=>node('file').closest('section').scrollIntoView({block:'nearest'}));
                }else if(event.target?.closest?.('[data-global-settings-tab]'))delete element.dataset.importFirst;
            },true);
        }
        function controls(){
            const active=revoked || busy || !!retry || !!operation && !terminal.has(operation.status);
            node('export').disabled=active || !projectId();node('upload').disabled=active || !file;
            node('file').disabled=active;const selection=node('selection');if(selection)selection.textContent=file?.name||'';node('project') && (node('project').disabled=active);
            node('chat').disabled=active;node('ai').disabled=active;
            node('apply').disabled=revoked || busy || previewLoading || !!retry || operation?.status!=='preview';
            node('name').disabled=revoked || busy || !!frozenApply || operation?.status!=='preview';
            node('people').querySelectorAll('select').forEach(select=>{select.disabled=revoked || busy || !!frozenApply || operation?.status!=='preview';});
            node('retry').hidden=!retry;node('refresh').hidden=!operation || busy;
            node('discard').hidden=!operation;node('discard').disabled=revoked || busy || !['uploading','preview','completed','failed'].includes(operation?.status);node('refresh').disabled=revoked;
            node('extension-list').querySelectorAll('button').forEach(button=>{button.disabled=active || extensionBusy;});
            if(node('ai-history')){node('ai-previous').disabled=revoked || aiLoading || !aiOffset;node('ai-next').disabled=revoked || aiLoading || aiOffset+25>=aiTotal;}
            element.setAttribute('aria-busy',String(busy));
        }
        function projectId(){return element.dataset.projectId || node('project')?.value || '';}
        function clearDownload(){
            node('download').hidden=true;
            node('download').removeAttribute('href');
            node('receipt').hidden=true;
            node('receipt').replaceChildren();
        }
        function matchesExport(){
            const result=operation?.result;
            return operation?.kind==='export' && operation.status==='completed' && result?.project_id===projectId()
                && result.options?.chat===node('chat').checked && result.options?.ai_history===node('ai').checked;
        }
        function showExport(){
            clearDownload();
            if(disposed || revoked)return;
            node('operation').hidden=!matchesExport();
            if(node('operation').hidden)return;
            const {project_name,created_at,options}=operation.result;
            const answer=value=>t(value?'v3.tasks.historyYes':'v3.tasks.historyNo');
            const receipt=node('receipt');
            receipt.append(t('packages.project')+' · '+project_name,document.createElement('br'),
                t('packages.includeChat')+' · '+answer(options.chat),document.createElement('br'),
                t('packages.includeAi')+' · '+answer(options.ai_history),document.createElement('br'),
                new Date(created_at).toLocaleString()+' · '+operation.id);
            receipt.hidden=false;
            safeLink(node('download'),endpoint(operation.id)+'/content');
        }
        function checked(result){
            const value=result?.operation || result;
            if(!value || typeof value.id!=='string' || !/^[A-Za-z0-9_-]{16,128}$/.test(value.id) ||
                !['uploading','validating','preview','importing','completed','failed','expired','queued','exporting'].includes(value.status) ||
                !Number.isSafeInteger(value.revision))throw new Error('Invalid operation');
            return value;
        }
        function safeLink(link,url){
            if(typeof url!=='string')return;
            const target=new URL(url,window.location.href);
            if(target.origin!==window.location.origin)return;
            link.href=target.href;link.hidden=false;
        }
        function warnings(values){
            const list=node('warnings');list.replaceChildren();
            for(const item of values || []){const li=document.createElement('li');const code=typeof item==='string'?item:item?.code;const key=typeof code==='string'?'packages.warning.'+code:'';const text=key?t(key):'';li.textContent=(text && text!==key?text:t('packages.warning.generic'))+(typeof item?.name==='string'?' '+item.name:'');list.append(li);}
            list.hidden=!list.children.length;
        }
        function accept(result){
            if(revoked)return;
            const value=checked(result);
            if(operation && (operation.id!==value.id || operation.revision>value.revision))return;
            operation=value;node('operation').hidden=false;
            node('progress').value=Math.max(0,Math.min(100,Number(value.progress)||0));
            status('packages.state.'+value.status);
            clearDownload();node('open').hidden=true;
            if(value.status==='preview')void preview(value);
            if(terminal.has(value.status)){
                closeWatch();retry=null;
                if(value.status==='completed' && value.kind==='export')showExport();
                if(value.status==='completed' && value.kind==='import')safeLink(node('open'),value.result?.url);
                warnings(value.result?.warnings || value.summary?.warnings);
            }
            controls();
        }
        async function refresh(){
            if(!operation || disposed)return;
            const id=operation.id;
            try{
                const result=await api.request(endpoint(id));
                if(!disposed && operation?.id===id)accept(result);
            }catch{if(!disposed && operation?.id===id)status('packages.connection');}
        }
        function watch(){
            closeWatch();if(!operation || terminal.has(operation.status) || operation.status==='preview' || disposed)return;
            const id=operation.id;
            if(window.EventSource){
                source=new window.EventSource(endpoint(id)+'/events',{withCredentials:true});
                source.addEventListener('progress',event=>{if(disposed || revoked || operation?.id!==id)return;try{accept(JSON.parse(event.data));}catch{status('packages.connection');}});
                source.addEventListener('revoked',()=>{if(disposed || operation?.id!==id)return;revoked=true;busy=false;retry=null;closeWatch();clearDownload();node('open').hidden=true;status('packages.forbidden');controls();});
                source.addEventListener('error',()=>{if(operation?.id===id && !terminal.has(operation.status))status('packages.connection');});
            } else status('packages.manualProgress');
        }
        async function pages(path){
            const rows=[];let offset=0,total=Infinity;
            while(offset<total){const result=await api.request(path+'?limit=100&offset='+offset);if(!Array.isArray(result.items))throw new Error('Invalid listing');rows.push(...result.items);total=result.total;offset+=result.items.length;if(!result.items.length)break;}
            return rows;
        }
        async function loadProjects(){
            if(!node('project'))return;
            try{const rows=await pages('/api/v1/projects');const select=node('project');select.replaceChildren();
                for(const project of rows){const option=document.createElement('option');option.value=project.id;option.textContent=project.name || project.folder;select.append(option);}
                element.toggleAttribute('data-no-projects',!rows.length);
                if(!rows.length){const option=document.createElement('option');option.value='';option.textContent=t('packages.noProjects');select.append(option);}controls();void loadExtensions();
            }catch{status('packages.failed');}
        }
        async function loadExtensions(){
            const id=projectId(),generation=++extensionGeneration;if(!id)return;
            try{
                const result=await api.request('/api/v1/projects/'+encodeURIComponent(id)+'/packages/extensions');
                if(disposed || id!==projectId() || generation!==extensionGeneration)return;
                const list=node('extension-list');list.replaceChildren();
                const rows=Array.isArray(result.items)?result.items:[];node('extensions').hidden=!rows.length;
                for(const item of rows){
                    const row=document.createElement('div');row.className='sn-package-person';const label=document.createElement('span');label.textContent=item.plugin_id+' · '+t('packages.extensionState.'+item.status);row.append(label);
                    if(item.status==='inactive' || item.status==='pending'){
                        const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';button.textContent=t('packages.activateExtension');
                        button.addEventListener('click',()=>void activateExtension(id,item.plugin_id));row.append(button);
                    }
                    list.append(row);
                }
                controls();
            }catch{if(generation===extensionGeneration){node('extensions').hidden=false;node('extension-status').textContent=t('packages.failed');}}
        }
        async function activateExtension(id,plugin){
            if(revoked || busy || extensionBusy || id!==projectId())return;
            if(!await confirm(t('packages.activateConfirm')+' '+plugin))return;
            if(revoked || busy || extensionBusy || id!==projectId() || operation && !terminal.has(operation.status))return;
            extensionBusy=true;controls();
            try{
                const result=await api.request('/api/v1/projects/'+encodeURIComponent(id)+'/packages/extensions',{method:'POST',json:{plugin_ids:[plugin]}});
                node('extension-status').textContent=t(result.warnings?.length?'packages.extensionReview':'packages.extensionSaved');
                await loadExtensions();
            }catch{node('extension-status').textContent=t('packages.failed');}
            finally{extensionBusy=false;controls();}
        }
        async function loadAIHistory(offset=0){
            if(!node('ai-history') || revoked || aiLoading)return;
            aiLoading=true;controls();const id=element.dataset.projectId;
            try{
                const result=await api.request('/api/v1/projects/'+encodeURIComponent(id)+'/packages/ai-history?limit=25&offset='+offset);
                if(disposed || revoked)return;
                const list=node('ai-list');list.replaceChildren();const rows=Array.isArray(result.items)?result.items:[];
                aiOffset=offset;aiTotal=Number(result.total)||0;node('ai-history').hidden=!aiTotal;
                for(const item of rows){
                    const row=document.createElement('article');row.className='sn-package-ai-row';
                    const job=item.job || {},heading=document.createElement('p');heading.className='sn-package-ai-meta';
                    const date=Number.isFinite(job.created_at)?new Date(job.created_at*1000).toLocaleString(document.documentElement.lang || undefined):'';
                    heading.textContent=[job.file_key,job.provider,date].filter(value=>typeof value==='string' && value).join(' · ');row.append(heading);
                    const count=document.createElement('p');count.textContent=t('packages.aiAttempts')+': '+String(item.attempts);row.append(count);
                    const details=document.createElement('details'),summary=document.createElement('summary'),text=document.createElement('pre');summary.textContent=t('packages.aiDetails');details.append(summary,text);row.append(details);
                    let loaded=false,loading=false;
                    details.addEventListener('toggle',async()=>{
                        if(!details.open || loaded || loading || revoked)return;loading=true;text.textContent=t('common.loading');
                        try{const result=await api.request('/api/v1/projects/'+encodeURIComponent(id)+'/packages/ai-history/'+encodeURIComponent(item.position));if(disposed || revoked)return;const attempts=result.history?.attempts;
                            if(Array.isArray(attempts)){
                                for(const attempt of attempts){
                                    for(const [key,value] of [['aiTeam.request',attempt?.sent?.user],['aiTeam.response',attempt?.response_text]]){
                                        if(typeof value!=='string'||!value.trim())continue;
                                        const title=document.createElement('strong'),content=document.createElement('p');
                                        title.textContent=t(key);content.className='sn-package-transcript';content.textContent=value;
                                        details.append(title,content);
                                    }
                                }
                            }
                            const raw=document.createElement('details'),label=document.createElement('summary');
                            label.textContent='JSON';raw.append(label,text);details.append(raw);
                            text.textContent=JSON.stringify({username:result.username,...result.history},null,2);loaded=true;}
                        catch{text.textContent=t('packages.failed');}finally{loading=false;}
                    });list.append(row);
                }
                node('ai-status').textContent=(aiOffset+1)+'–'+Math.min(aiOffset+25,aiTotal)+' / '+aiTotal;
            }catch{if(!disposed && !revoked){node('ai-history').hidden=false;node('ai-status').textContent=t('packages.failed');}}
            finally{aiLoading=false;controls();}
        }
        async function preview(value){
            if(lastPreview===value.id)return;lastPreview=value.id;closeWatch();previewLoading=true;
            const summary=value.summary || {};node('preview').hidden=false;node('name').value=summary.project?.name || summary.name || '';
            const counts=node('counts');counts.replaceChildren();
            const sections=summary.counts || {};
            for(const [key,count] of [['files',summary.files||0],['dialogues',sections.translator_editor_entries||0],['comments',sections.translator_comments||0],['tasks',sections.translator_tasks||0],['edits',sections.translator_editor_history||0],['recipes',summary.recipes?.length||0],['extensions',summary.extensions?.length||0]]){
                const title=document.createElement('dt'),number=document.createElement('dd');title.textContent=t('packages.count.'+key);number.textContent=String(count);counts.append(title,number);
            }
            warnings(summary.warnings);
            let accounts=[];try{accounts=await pages('/api/v1/users');}catch{ /* Default historical identities need no account mapping. */ }
            if(disposed || operation?.id!==value.id)return;
            const people=node('people');people.replaceChildren();
            for(const person of summary.participants || []){
                const label=document.createElement('label');label.className='sn-package-person';const name=document.createElement('span');name.textContent=person.label;
                const select=document.createElement('select');select.className='form-select';select.dataset.participant=person.id;
                const original=document.createElement('option');original.value='';original.textContent=t('packages.keepHistorical');select.append(original);
                for(const account of accounts){const option=document.createElement('option');option.value=String(account.id);option.textContent=account.username;select.append(option);}
                label.append(name,select);people.append(label);
            }
            previewLoading=false;controls();
        }
        function failed(resume,error){
            const denied=['forbidden','unauthenticated'].includes(error?.code);
            const rejected=error?.uncertain===false && ['invalid','too_large'].includes(error?.code);
            retry=denied || rejected?null:resume;
            if(denied)revoked=true;
            if(rejected){frozenStart=null;frozenApply=null;}
            status(denied?'packages.forbidden':rejected?'packages.failed':'packages.uncertain');busy=false;controls();
        }
        async function startExport(){
            if(busy || !projectId())return;
            frozenStart ||= {path:'/api/v1/projects/'+encodeURIComponent(projectId())+'/packages',json:{operation_id:api.operationId(),include_chat:node('chat').checked,include_ai_history:node('ai').checked}};
            busy=true;retry=null;operation=null;lastPreview=null;closeWatch();node('preview').hidden=true;clearDownload();node('open').hidden=true;status('packages.state.exporting');controls();
            try{accept(await api.request(frozenStart.path,{method:'POST',json:frozenStart.json}));frozenStart=null;busy=false;controls();watch();}
            catch(error){failed(startExport,error);}
        }
        async function startImport(){
            if(busy || !file)return;
            busy=true;retry=null;status('packages.state.uploading');controls();
            try{
                if(!operation || operation.kind!=='import' || terminal.has(operation.status)){
                    frozenStart ||= {path:'/api/v1/project-packages/imports',json:{operation_id:api.operationId(),filename:file.name,size:file.size}};
                    operation=null;lastPreview=null;node('preview').hidden=true;uploadPosition=0;
                    accept(await api.request(frozenStart.path,{method:'POST',json:frozenStart.json}));frozenStart=null;
                }
                const id=operation.id;
                for(;uploadPosition*PART_SIZE<file.size;uploadPosition++){
                    const part=file.slice(uploadPosition*PART_SIZE,Math.min(file.size,(uploadPosition+1)*PART_SIZE));
                    await api.request(endpoint(id)+'/parts/'+uploadPosition,{method:'PUT',body:part,headers:{'Content-Type':'application/octet-stream'},timeoutMs:120000});
                    node('progress').value=Math.round(Math.min(file.size,(uploadPosition+1)*PART_SIZE)/file.size*100);
                }
                accept(await api.request(endpoint(id)+'/validate',{method:'POST',json:{}}));
                busy=false;file=null;node('file').value='';controls();watch();
            }catch(error){failed(startImport,error);}
        }
        async function apply(){
            if(busy || operation?.status!=='preview')return;
            if(!frozenApply){
                const name=node('name').value.trim();if(!name){node('name').focus();return;}
                if(!await confirm(t('packages.confirm')+' '+name))return;
                const actor_map=Object.create(null);for(const select of node('people').querySelectorAll('select'))if(select.value)actor_map[select.dataset.participant]=Number(select.value);
                frozenApply={name,actor_map};
            }
            busy=true;retry=null;status('packages.state.importing');controls();
            try{accept(await api.request(endpoint(operation.id)+'/apply',{method:'POST',json:frozenApply}));frozenApply=null;busy=false;node('preview').hidden=true;controls();watch();}
            catch(error){failed(apply,error);}
        }
        async function discard(){
            if(busy || !operation || !['uploading','preview','completed','failed'].includes(operation.status))return;
            busy=true;controls();
            try{
                await api.request(endpoint(operation.id),{method:'DELETE'});closeWatch();
                operation=null;file=null;retry=null;frozenStart=null;frozenApply=null;lastPreview=null;previewLoading=false;uploadPosition=0;
                node('file').value='';node('preview').hidden=true;clearDownload();node('open').hidden=true;status('packages.discarded');busy=false;controls();
            }catch(error){failed(discard,error);}
        }
        listen(node('file'),'change',()=>{if(busy || retry)return;closeWatch();clearDownload();node('operation').hidden=true;operation=null;frozenStart=null;frozenApply=null;lastPreview=null;previewLoading=false;node('preview').hidden=true;file=node('file').files?.[0]||null;if(file && (file.size<1 || !file.name.toLowerCase().endsWith('.zip'))){file=null;status('packages.invalidFile');}controls();});
        for(const name of ['project','chat','ai'])listen(node(name),'change',()=>{
            if(operation?.kind==='export' && operation.status==='completed')showExport();
        });
        listen(node('download'),'click',event=>{if(!matchesExport() || revoked){event.preventDefault();clearDownload();}});
        listen(node('export'),'click',()=>void startExport());listen(node('upload'),'click',()=>void startImport());
        listen(node('apply'),'click',()=>void apply());listen(node('retry'),'click',()=>{if(retry)void retry();});
        listen(node('refresh'),'click',()=>void refresh());listen(node('project'),'change',controls);
        listen(node('project'),'change',()=>{node('extension-status').textContent='';void loadExtensions();});
        listen(node('discard'),'click',()=>void discard());
        listen(node('ai-previous'),'click',()=>void loadAIHistory(Math.max(0,aiOffset-25)));
        listen(node('ai-next'),'click',()=>void loadAIHistory(aiOffset+25));
        listen(document,'i18n:changed',()=>{if(messageKey)node('status').textContent=t(messageKey);if(matchesExport())showExport();});
        listen(window,'beforeunload',event=>{if(busy && file){event.preventDefault();event.returnValue='';}});
        function dispose(){disposed=true;closeWatch();for(const off of listeners.splice(0))off();}
        controls();void loadProjects();if(element.dataset.projectId){void loadExtensions();void loadAIHistory();}return Object.freeze({startExport,startImport,apply,refresh,discard,dispose});
    }
    function init(){
        if(!root.scriptNekoApi)return;
        root.document.querySelectorAll('[data-project-packages]').forEach(element=>{
            if(element.dataset.mounted)return;element.dataset.mounted='true';
            create({document:root.document,window:root,element,api:root.scriptNekoApi,t:key=>root.I18N.t(key),confirm:message=>root.ScriptNekoDialogs.confirm(message)});
        });
    }
    if(typeof module!=='undefined')module.exports={create,PART_SIZE};
    else{root.ScriptNekoProjectPackages={create,init};const ready=()=>Promise.resolve(root.I18N?.ready).then(init);if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();}
})(globalThis);
