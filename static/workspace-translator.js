/* A project-scoped AI workspace. Durable queue clients own every mutation receipt. */
/** @param {Window & typeof globalThis & import('../docs/workspace-translator').TranslatorRuntime} root */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/workspace-translator').TranslationJob} Job */
    /** @typedef {import('../docs/workspace-translator').TranslatorSnapshot} Snapshot */
    /** @typedef {import('../docs/workspace-translator').TranslationExchange} Exchange */
    /** @typedef {import('../docs/workspace-translator').TranslationAttempt} Attempt */
    /** @typedef {import('../docs/workspace-translator').TranslationBatch} Batch */
    /** @typedef {import('../docs/workspace-translator').TranslationBatchDetail} BatchDetail */
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is number} */
    const count=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {unknown} value @returns {value is number} */
    const time=value=>typeof value==='number'&&Number.isFinite(value)&&value>=0;
    const states=['queued','running','paused','uncertain','failed','export_pending','completed','cancelled'];
    /** @param {string} state */
    const stateLabel=state=>state==='not_started'?'notStarted':state==='export_pending'?'exportPending':state;
    /** @param {unknown} value @returns {value is Job} */
    const validJob=value=>object(value)&&typeof value.id==='string'&&typeof value.project_id==='string'&&typeof value.file_key==='string'&&
        typeof value.state==='string'&&states.includes(value.state)&&count(value.progress)&&value.progress<=100&&
        count(value.total_units)&&count(value.completed_units)&&value.completed_units<=value.total_units&&typeof value.cancel_requested==='boolean'&&count(value.revision)&&
        (value.error_message===null||typeof value.error_message==='string')&&(value.error_code===null||typeof value.error_code==='string')&&
        (value.document_id===null||typeof value.document_id==='string')&&time(value.created_at)&&time(value.updated_at);
    /** @param {unknown} value @returns {value is Exchange} */
    const validExchange=value=>object(value)&&typeof value.job_id==='string'&&typeof value.attempt_id==='string'&&typeof value.batch_id==='string'&&
        (value.request===null||object(value.request)&&typeof value.request.system==='string'&&typeof value.request.user==='string'&&
            typeof value.request.source_locale==='string'&&typeof value.request.target_locale==='string'&&typeof value.request.provider==='string'&&
            (value.request.model===null||typeof value.request.model==='string')&&object(value.request.settings)&&time(value.request.timeout)&&count(value.request.attempt))&&
        (value.response===null||object(value.response)&&typeof value.response.text==='string'&&count(value.response.tokens))&&
        (value.result===null||object(value.result)&&Object.values(value.result).every(item=>typeof item==='string'))&&
        (value.compacted_at===null||time(value.compacted_at));
    /** @param {unknown} value @returns {value is Attempt} */
    const validAttempt=value=>object(value)&&typeof value.id==='string'&&typeof value.job_id==='string'&&typeof value.file_key==='string'&&
        ['dispatched','received','failed','uncertain'].includes(String(value.state))&&time(value.started_at)&&(value.finished_at===null||time(value.finished_at))&&
        count(value.batch_position)&&count(value.number)&&value.number>0&&typeof value.provider==='string'&&(value.error_code===null||typeof value.error_code==='string');
    /** @param {unknown} value @returns {value is Batch} */
    const validBatch=value=>object(value)&&typeof value.batch_id==='string'&&count(value.batch_number)&&value.batch_number>0&&count(value.batch_position)&&
        typeof value.job_id==='string'&&typeof value.file_key==='string'&&typeof value.provider==='string'&&['sent','saving','translated','error','uncertain'].includes(String(value.state))&&
        count(value.unit_count)&&count(value.attempts_total)&&value.attempts_total>0&&validAttempt(value.latest_attempt)&&value.latest_attempt.job_id===value.job_id&&value.latest_attempt.file_key===value.file_key&&value.latest_attempt.batch_position===value.batch_position;
    /** @param {unknown} value @returns {value is BatchDetail} */
    const validBatchDetail=value=>validBatch(value)&&object(value)&&typeof value.project_id==='string'&&count(value.page)&&value.page>0&&value.per_page===100&&
        (value.compacted_at===null||time(value.compacted_at))&&Array.isArray(value.attempts)&&value.attempts.length<=100&&value.attempts.length<=value.attempts_total&&value.attempts.every(attempt=>validAttempt(attempt)&&attempt.job_id===value.job_id&&attempt.file_key===value.file_key&&attempt.batch_position===value.batch_position)&&
        (value.rows===null||Array.isArray(value.rows)&&value.rows.length===value.unit_count&&value.rows.length<=1000&&value.rows.every(row=>object(row)&&typeof row.unit_id==='string'&&(row.speaker===null||typeof row.speaker==='string')&&(row.character_name===null||typeof row.character_name==='string')&&typeof row.source==='string'&&(row.target===null||typeof row.target==='string')));
    /** @param {import('../docs/workspace-translator').TranslatorPorts} ports
     * @returns {import('../docs/workspace-translator').TranslatorPresenter} */
    function create({document,window:view,projectId,isAdmin,api,t,live}) {
        if(!/^[a-f0-9]{32}$/.test(projectId))throw new Error('Canonical project identity required');
        const panel=document.getElementById('v3-translator-panel');
        if(!panel)throw new Error('Translator panel unavailable');
        /** @param {string} id */
        function element(id) {const node=document.getElementById('v3-translator-'+id);if(!node)throw new Error('Missing translator control: '+id);return node;}
        const status=element('status'),pendingBox=element('pending'),filesBox=element('files');
        const search=/** @type {HTMLInputElement} */(element('search'));
        const filter=/** @type {HTMLSelectElement} */(element('filter'));
        const primary=/** @type {HTMLButtonElement} */(element('primary'));
        const pause=/** @type {HTMLButtonElement} */(element('pause'));
        const projectControls=primary.closest('.v3-translator-project-controls');
        const refreshButton=/** @type {HTMLButtonElement} */(element('refresh'));
        const fileRows=element('file-rows'),empty=element('empty'),logEntries=element('log-entries'),logStatus=element('log-status');
        const selectPage=/** @type {HTMLInputElement} */(element('select-page'));
        const pageSize=/** @type {HTMLSelectElement} */(element('page-size'));
        const logFile=/** @type {HTMLSelectElement} */(element('log-file'));
        const logFilter=/** @type {HTMLSelectElement} */(element('log-filter'));
        const startDialog=/** @type {HTMLDialogElement} */(element('start-dialog'));
        const jobDialog=/** @type {HTMLDialogElement} */(element('job-dialog'));
        const logsPanel=element('logs-panel'),logsOrigin=document.createComment('Inline translation history');
        logsPanel.before(logsOrigin);
        let shownJobFile='';
        /** @type {((value:boolean)=>void)|null} */let settleStart=null;
        /** @type {import('../docs/queue-starts').QueueStartClient|null} */let starts=null;
        /** @type {import('../docs/queue-controls').QueuePauseClient|null} */let pauses=null;
        /** @type {import('../docs/workspace-translator').FileCommandClient|null} */let fileCommands=null;
        /** @type {Snapshot|null} */let snapshot=null;
        /** @type {AbortController|null} */let reader=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let timer=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let hintTimer=null;
        let opened=false,disposed=false,generation=0,reading=false,ready=false,storageProblem=false;
        let liveReady=false,workspaceDirty=false,logsDirty=false,nextWorkspaceAt=0,logRetryAt=0;
        let workspaceBackoff=0,idleStable=false,snapshotFingerprint='';
        const commands=new Set();
        let visibilityGeneration=0,selectionGeneration=0,openingFile='';
        let statusKey='',statusDetail='';
        let page=1,logPage=1,logTotal=0,logsGeneration=0,logsReading=false,bulkBusy=false;
        let displayedLogScope='',readingLogScope='';
        let logFingerprint='',logBackoff=0;
        /** @type {ReadonlyArray<Batch>|null} */let logRecords=null;
        let logFailed=false,logFailure='';
        /** @type {Set<string>} */const expandedBatches=new Set(),expandedTechnical=new Set();
        /** @type {Map<string,string>} */const selectedAttempts=new Map();
        /** @type {Map<string,number>} */const attemptPages=new Map();
        /** @type {Set<string>} */const manuallySelectedAttempts=new Set();
        /** @type {Map<string,{signature:string,value:BatchDetail|null,loading:boolean,failed:boolean,reader:AbortController|null}>} */const batches=new Map();
        /** @type {Map<string,{signature:string,value:Exchange|null,loading:boolean,failed:boolean,reader:AbortController|null}>} */const exchanges=new Map();
        /** @type {WeakMap<Element,{signature:string,value:Exchange|null}>} */const renderedExchanges=new WeakMap();
        /** @type {AbortController|null} */let logReader=null;
        /** @type {Set<string>} */const selectedFiles=new Set(),workingFiles=new Set();
        /** @type {ReadonlyArray<import('../docs/editor-files').EditorFile>} */let visibleFiles=[];
        const listeners=/** @type {Array<()=>void>} */([]);
        /** @type {(() => void) | null} */let positionMenu=null;
        const reposition=()=>positionMenu?.();
        listen(view, 'resize', reposition);
        document.addEventListener('scroll', reposition, true);
        listeners.push(()=>document.removeEventListener('scroll',reposition,true));
        /** @param {EventTarget} target @param {string} name @param {EventListener} handler */
        function listen(target,name,handler) {target.addEventListener(name,handler);listeners.push(()=>target.removeEventListener(name,handler));}
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const text=(key,values)=>t('translator.'+key,values);
        /** @param {HTMLElement} list @param {string} key @param {string} value */
        function detail(list,key,value) {list.append(node('dt','',text(key)),node('dd','',value));}
        function closeTransient() {
            if(startDialog.open)startDialog.close();if(settleStart){settleStart(false);settleStart=null;}
            if(jobDialog.open)jobDialog.close();
        }
        function renderStartDetails() {
            if(!snapshot?.project)return;
            const list=element('start-details');list.replaceChildren();
            detail(list,'heading',snapshot.project.name);detail(list,'provider',snapshot.project.engine);detail(list,'files',String(snapshot.files.length));
        }
        function confirmStart() {
            if(startDialog.open || !snapshot?.project)return Promise.resolve(false);
            renderStartDetails();
            startDialog.showModal();
            return new Promise(resolve=>{settleStart=resolve;});
        }
        function renderJobDetails() {
            if(!snapshot || !shownJobFile)return;
            const job=snapshot.jobs.find(item=>item.file_key===shownJobFile),body=element('job-details');body.replaceChildren();
            const heading=node('h4','',shownJobFile),list=node('dl');body.append(heading,list);
            detail(list,'statusColumn',text(job?stateLabel(job.state):'notStarted'));
            if(job){detail(list,'progressColumn',job.progress+'%');detail(list,'unitsColumn',job.completed_units+' / '+job.total_units);
                detail(list,'updated',new Date(job.updated_at*1000).toLocaleString(document.documentElement.lang||'en'));detail(list,'jobIdentity',job.id);}
            if(job?.error_message)body.append(node('p','v3-translator-file-error',job.error_message));
            const actions=element('job-actions');actions.replaceChildren();
            const file=snapshot.files.find(item=>item.file_key===shownJobFile);if(!file)return;
            const target={project_id:projectId,file_key:file.file_key},attempt=pendingFiles()[fileCommands?.slot(target)||''];
            const action=attempt?'retry':!job?'start':['queued','running'].includes(job.state)?'pause':['paused','export_pending','failed','uncertain'].includes(job.state)?'resume':'open';
            const label=action==='retry'?'retryCommand':action==='pause'?'pauseFile':action==='resume'?job&&['failed','uncertain'].includes(job.state)?'retryFile':'resumeFile':'startFile';
            if(isAdmin&&action!=='open') {
                const control=fileButton(label,file.file_key,action,undefined,'detail');control.className='btn btn-secondary';
                control.disabled=!!file.missing&&!attempt||fileBlocked(file.file_key,attempt);actions.append(control);
            }
            if(isAdmin&&job&&!['completed','cancelled'].includes(job.state)) {
                const cancel=fileButton('cancelFile',file.file_key,'cancel',undefined,'detail');cancel.className='btn btn-danger';cancel.disabled=fileBlocked(file.file_key,undefined);actions.append(cancel);
            }
            const edit=fileButton('openEditor',file.file_key,'open',undefined,'detail');edit.className='btn btn-secondary';
            edit.disabled=!!file.missing||openingFile===file.file_key;actions.append(edit);
        }
        /** @param {string} fileKey */
        function showJobDetails(fileKey) {
            if(!opened || disposed || !snapshot?.files.some(file=>file.file_key===fileKey))return;
            shownJobFile=fileKey;logFile.value=fileKey;logPage=1;logTotal=0;renderJobDetails();
            jobDialog.insertBefore(logsPanel,element('job-actions'));if(!jobDialog.open)jobDialog.showModal();void refreshLogs();
        }
        if(isAdmin) {
            try {
                const scope=root.ScriptNekoBrowserScope.account(document);
                const storage={getItem:(/** @type {string} */key)=>view.sessionStorage.getItem(key),setItem:(/** @type {string} */key,/** @type {string} */value)=>view.sessionStorage.setItem(key,value)};
                starts=root.ScriptNekoQueueStarts.createClient({api,storage,scope,key:root.ScriptNekoBrowserScope.key(scope,'queue-start',1),progress:()=>{if(opened)renderControls();}});
                pauses=root.ScriptNekoQueueControls.createClient({api,storage,scope,key:root.ScriptNekoBrowserScope.key(scope,'queue-pause',1)});
                fileCommands=root.ScriptNekoJobControls.createClient({api,storage,scope,key:root.ScriptNekoBrowserScope.key(scope,'job-controls',1)});
            }catch {storageProblem=true;}
        }
        /** @param {string} key @param {string} [detail] */
        function message(key,detail='') {statusKey=key;statusDetail=detail;if(opened)status.textContent=key?text(key)+(detail?' '+detail:''):detail;}
        function pending() {
            try {return {start:starts?.pending()||null,pause:pauses?.pending()||null};}
            catch {storageProblem=true;return {start:null,pause:null};}
        }
        function pendingFiles() {try{return fileCommands?.pending()||{};}catch{storageProblem=true;return {};}}
        function stopLogs() {++logsGeneration;logReader?.abort();logReader=null;logsReading=false;readingLogScope='';}
        function stopExchanges(clear=false) {
            for(const entry of exchanges.values()){entry.reader?.abort();entry.reader=null;entry.loading=false;}
            for(const entry of batches.values()){entry.reader?.abort();entry.reader=null;entry.loading=false;}
            if(clear){
                exchanges.clear();batches.clear();expandedBatches.clear();expandedTechnical.clear();selectedAttempts.clear();attemptPages.clear();manuallySelectedAttempts.clear();
                for(const disclosure of logEntries.querySelectorAll('details.v3-translator-batch')){
                    (/** @type {HTMLDetailsElement} */(disclosure)).open=false;
                    const body=disclosure.querySelector('.v3-translator-batch-body');if(body)body.replaceChildren();
                }
            }
        }
        function stopSchedule() {
            if(timer!==null)view.clearTimeout(timer);timer=null;
            if(hintTimer!==null)view.clearTimeout(hintTimer);hintTimer=null;
        }
        function stopRead() {++generation;reader?.abort();reader=null;reading=false;stopSchedule();}
        const active=()=>opened&&!disposed&&!document.hidden;
        function reconciliationDelay() {
            if(workspaceBackoff)return workspaceBackoff;
            if(liveReady)return 60000;
            if(snapshot?.jobs.some(job=>['queued','running','export_pending'].includes(job.state)))return 5000;
            return idleStable?60000:30000;
        }
        // Hints only invalidate metadata. One read consumes the flags present at
        // its start; hints arriving in flight remain dirty for the next read.
        function flushReads() {
            if(!active()||reading||logsReading)return;
            const now=Date.now();
            if(workspaceDirty){if(workspaceBackoff&&nextWorkspaceAt>now){schedule();return;}void refresh(true);}
            else if(logsDirty&&isAdmin){if(logRetryAt>now){schedule();return;}void refreshLogs(true);}
            else schedule();
        }
        /** @param {number} [delay] */
        function queueReads(delay=250) {
            if(!active()||reading||logsReading||hintTimer!==null)return;
            if(workspaceDirty&&workspaceBackoff&&nextWorkspaceAt>Date.now()||!workspaceDirty&&logsDirty&&logRetryAt>Date.now())return;
            hintTimer=view.setTimeout(()=>{hintTimer=null;flushReads();},delay);
        }
        /** @param {'logs'|'workspace'} area @param {number} [delay] */
        function invalidate(area,delay=250) {
            if(area==='workspace')workspaceDirty=true;else if(isAdmin)logsDirty=true;
            queueReads(delay);
        }
        function schedule() {
            if(timer!==null)view.clearTimeout(timer);
            timer=null;if(!active())return;
            const deadlines=[nextWorkspaceAt,isAdmin?logRetryAt:0].filter(value=>value>0);
            if(deadlines.length)timer=view.setTimeout(()=>{
                timer=null;const now=Date.now();
                if(nextWorkspaceAt>0&&nextWorkspaceAt<=now){nextWorkspaceAt=0;workspaceDirty=true;}
                if(logRetryAt>0&&logRetryAt<=now){logRetryAt=0;logsDirty=true;}
                flushReads();
            },Math.max(0,Math.min(...deadlines)-Date.now()));
            if(workspaceDirty||logsDirty)queueReads();
        }
        /** @param {string} tag @param {string} [className] @param {string} [value] */
        function node(tag,className='',value='') {const result=document.createElement(tag);result.className=className;result.textContent=value;return result;}
        function renderControls() {
            if(!opened||disposed)return;
            const held=pending(),ownedPause=held.pause?.command.project_id===projectId,ownedStart=held.start?.command.project_id===projectId;
            const replay=ownedPause||ownedStart;
            const elsewhere=(!!held.pause&&!ownedPause)||(!!held.start&&!ownedStart);
            const active=snapshot?.jobs.some(job=>job.state==='queued'||job.state==='running')||false;
            const stopping=snapshot?.jobs.some(job=>job.state==='running'&&job.cancel_requested)||false;
            const paused=snapshot?.project?.status==='paused'||snapshot?.jobs.some(job=>job.state==='paused');
            const savedFiles=pendingFiles(),filePending=Object.values(savedFiles);
            const busy=commands.size>0||workingFiles.size>0||bulkBusy||!!starts?.busy()||!!pauses?.busy();
            element('permissions').hidden=isAdmin;
            filter.closest('label')?.toggleAttribute('hidden',!isAdmin);
            refreshButton.disabled=reading||busy;
            primary.hidden=!isAdmin;
            pause.hidden=!isAdmin||!ownedStart;
            projectControls?.toggleAttribute('hidden',!isAdmin);
            const action=ownedPause?'pause':ownedStart?'start':active?'pause':'start';
            const label=text(ownedPause?'confirmPause':ownedStart?'continue':stopping?'pausing':active?'pause':paused?'resume':'start');
            // Replacing an unchanged icon between pointerdown and pointerup
            // can cancel the click when a background read finishes in WebKit.
            if(primary.dataset.translationAction!==action||primary.textContent!==label) {
                primary.dataset.translationAction=action;
                primary.replaceChildren(icon(action),document.createTextNode(label));
            }
            primary.disabled=busy||storageProblem||elsewhere||filePending.length>0||!replay&&(!ready||stopping||snapshot?.project?.status==='draft');
            pause.disabled=commands.has('pause')||!!pauses?.busy()||!ready||storageProblem||elsewhere||stopping;
            pendingBox.replaceChildren();pendingBox.hidden=!storageProblem&&!held.start&&!held.pause&&!filePending.length;
            if(storageProblem)pendingBox.append(node('p','',text('storage')));
            else if(elsewhere) {
                pendingBox.append(node('p','',text('otherPending')));
                const back=/** @type {HTMLAnchorElement} */(node('a','btn btn-secondary',text('backProjects')));back.href='/';pendingBox.append(back);
            } else if(held.start||held.pause)pendingBox.append(node('p','',text(busy?'working':ownedPause?'pendingPause':'pendingStart')));
            if(filePending.length&&!storageProblem) {
                pendingBox.append(node('p','',text('fileCommandsPending')));
                for(const [slot,attempt] of Object.entries(savedFiles)) {
                    if(attempt.destination.project_id!==projectId)continue;
                    const row=node('div','job-control-pending-row');row.append(node('p','',text(workingFiles.has(attempt.destination.file_key)?'working':'filePending',{file:attempt.destination.file_key})));
                    for(const action of ['retry','discard']) {
                        const button=/** @type {HTMLButtonElement} */(node('button','btn btn-secondary',text(action==='retry'?'retryCommand':'discardCommand')));
                        button.type='button';button.dataset.pendingFileSlot=slot;button.dataset.pendingFileAction=action;
                        button.disabled=workingFiles.has(attempt.destination.file_key)||commands.size>0||bulkBusy;row.append(button);
                    }
                    pendingBox.append(row);
                }
                if(filePending.some(attempt=>attempt.destination.project_id!==projectId)) {
                    const back=/** @type {HTMLAnchorElement} */(node('a','btn btn-secondary',text('backProjects')));back.href='/';pendingBox.append(back);
                }
            }
            element('logs-panel').hidden=!isAdmin;
            element('selection').hidden=!isAdmin||!selectedFiles.size;
            selectPage.closest('th')?.toggleAttribute('hidden',!isAdmin);
        }
        /** @param {string} kind */
        function icon(kind) {
            const paths={file:'M6 3h8l5 5v13H6z M14 3v6h5',saved:'M5 3h14v18H5z M8 7h8 M8 11h8 M8 15h5',
                start:'m8 5 11 7-11 7z',pause:'M8 5v14 M16 5v14',open:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6'};
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
            if(kind==='more'){
                for(const x of [5,12,19]){const dot=document.createElementNS(svg.namespaceURI,'circle');dot.setAttribute('cx',String(x));dot.setAttribute('cy','12');dot.setAttribute('r','1.8');dot.setAttribute('fill','currentColor');dot.setAttribute('stroke','none');svg.append(dot);}
                return svg;
            }
            const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',paths[/** @type {keyof typeof paths} */(kind)]||paths.file);
            path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.8');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');svg.append(path);return svg;
        }
        /** @param {string} label @param {string} file @param {string} action @param {string} [symbol] @param {string} [scope] */
        function fileButton(label,file,action,symbol,scope='row') {
            const button=/** @type {HTMLButtonElement} */(node('button',symbol?'v3-translator-icon-button':'',symbol?'':text(label)));
            button.type='button';button.id='v3-translator-'+scope+'-'+encodeURIComponent(file)+'-'+action;
            button.title=text(label);button.setAttribute('aria-label',text(label));
            if(symbol)button.append(icon(symbol));
            if(action==='open')button.dataset.translationFile=file;
            else if(action==='logs')button.dataset.translationLogs=file;
            else {button.dataset.fileCommand=action;button.dataset.commandFile=file;}
            return button;
        }
        /** @param {string} key @param {import('../docs/workspace-translator').FileAttempt|undefined} retained @param {boolean} [batch] */
        function fileBlocked(key,retained,batch=false) {
            const held=pending(),saved=pendingFiles();
            return storageProblem||!batch&&bulkBusy||workingFiles.size>0||commands.size>0||!retained&&
                (!ready||snapshot?.project?.status==='draft'||!!held.start||!!held.pause||Object.keys(saved).length>0||
                !!snapshot?.jobs.some(job=>job.file_key===key&&job.state==='running'&&job.cancel_requested));
        }
        function renderFiles() {
            if(!opened||disposed||!snapshot)return;
            if(jobDialog.open)renderJobDetails();
            const focused=document.activeElement instanceof view.HTMLElement&&fileRows.contains(document.activeElement)?document.activeElement.id:'';
            const openMenus=new Set([...fileRows.querySelectorAll('details[open]')].map(details=>details.id));
            const jobs=new Map(snapshot.jobs.map(job=>[job.file_key,job])),held=pendingFiles();
            const query=search.value.trim().toLocaleLowerCase(),state=isAdmin?filter.value:'all';
            const matching=snapshot.files.filter(file=>file.file_key.toLocaleLowerCase().includes(query)&&
                (state==='all'||state==='missing'&&file.missing||state===(jobs.get(file.file_key)?.state||'not_started')));
            const size=Number(pageSize.value),pages=Math.max(1,Math.ceil(matching.length/size));page=Math.min(Math.max(1,page),pages);
            visibleFiles=matching.slice((page-1)*size,page*size);
            positionMenu=null;
            fileRows.replaceChildren();
            element('filter-count').textContent=text('fileCount',{shown:matching.length,total:snapshot.files.length});
            empty.hidden=visibleFiles.length>0;empty.textContent=text(snapshot.files.length?'noMatch':'empty');
            for(const file of visibleFiles) {
                const job=jobs.get(file.file_key),row=node('tr','v3-translator-file');row.dataset.fileKey=file.file_key;if(job)row.dataset.jobId=job.id;
                /** @param {string} label */
                const cell=label=>{const result=node('td');result.dataset.label=text(label);row.append(result);return result;};
                const selection=cell('selectFile');selection.hidden=!isAdmin;
                const checkLabel=node('label','v3-translator-check'),check=document.createElement('input');check.type='checkbox';
                check.id='v3-translator-row-'+encodeURIComponent(file.file_key)+'-select';check.dataset.selectFile=file.file_key;check.checked=selectedFiles.has(file.file_key);
                check.disabled=!!file.missing||bulkBusy;check.setAttribute('aria-label',text('selectFile',{file:file.file_key}));checkLabel.append(check);selection.append(checkLabel);
                const fileCell=cell('fileColumn'),heading=node('h3','',file.file_key),name=node('div','v3-translator-file-name');heading.title=file.file_key;name.append(icon('file'),heading);fileCell.append(name);
                if(job?.error_message)fileCell.append(node('p','v3-translator-file-error',job.error_message));
                const statusCell=cell('statusColumn'),fileState=file.missing?'missing':isAdmin?job?.state||'not_started':file.pipeline_status;
                const badge=node('span','v3-translator-state',text(stateLabel(fileState)));badge.dataset.state=fileState;statusCell.append(badge);
                if(isAdmin&&!file.missing)statusCell.append(node('span','v3-translator-unit-kind',text('aiKind')));
                if(job?.state==='running'&&job.cancel_requested)statusCell.append(node('span','v3-translator-unit-kind',text('pausing')));
                const progressCell=cell('progressColumn'),bar=node('div','v3-translator-progress-value'),progress=document.createElement('progress');
                const percent=job?job.progress:file.entry_count?Math.round(100*file.translated_count/file.entry_count):0;
                progress.max=100;progress.value=percent;progress.setAttribute('aria-label',text(job?'aiKind':'savedKind'));bar.append(progress,node('span','',percent+'%'));progressCell.append(bar,node('span','v3-translator-unit-kind',text(job?'aiKind':'savedKind')));
                const unitCell=cell('unitsColumn');unitCell.append(node('span','',(job?.completed_units??file.translated_count)+' / '+(job?.total_units??file.entry_count)),node('span','v3-translator-unit-kind',text(job?'aiKind':'savedKind')));
                const saved=node('span','sr-only',text('saved')+': '+text('unitCount',{done:file.translated_count,total:file.entry_count}));unitCell.append(saved);
                if(job)unitCell.append(node('span','sr-only',text('aiProgress',{done:job.completed_units,total:job.total_units,percent:job.progress})));
                const updated=cell('updatedColumn');if(job){const stamp=document.createElement('time'),delta=(job.updated_at*1000-Date.now())/1000;stamp.dateTime=new Date(job.updated_at*1000).toISOString();stamp.title=new Date(job.updated_at*1000).toLocaleString();
                    const unit=Math.abs(delta)<60?'second':Math.abs(delta)<3600?'minute':Math.abs(delta)<86400?'hour':'day',divisor={second:1,minute:60,hour:3600,day:86400}[unit];
                    stamp.textContent=new Intl.RelativeTimeFormat(document.documentElement.lang||'en',{numeric:'auto',style:'short'}).format(Math.round(delta/divisor),unit);updated.append(stamp);}else updated.textContent=text('noUpdate');
                const actions=cell('actionsColumn'),controls=node('div','v3-translator-row-actions');
                const target={project_id:projectId,file_key:file.file_key},attempt=held[fileCommands?.slot(target)||''];
                const action=attempt?'retry':!job?'start':['queued','running'].includes(job.state)?'pause':['paused','export_pending','failed','uncertain'].includes(job.state)?'resume':'open';
                const label=action==='retry'?'retryCommand':action==='pause'?'pauseFile':action==='resume'?job&&['failed','uncertain'].includes(job.state)?'retryFile':'resumeFile':action==='start'?'startFile':'openEditor';
                const main=fileButton(isAdmin?label:'openEditor',file.file_key,isAdmin?action:'open',action==='open'||!isAdmin?'open':action==='pause'?'pause':'start');
                main.disabled=action==='open'||!isAdmin?!!file.missing||openingFile===file.file_key:!!file.missing&&!attempt||fileBlocked(file.file_key,attempt);controls.append(main);
                const details=document.createElement('details');details.className='v3-translator-more';details.id='v3-translator-row-'+encodeURIComponent(file.file_key)+'-menu';details.open=openMenus.has(details.id);
                const trigger=node('summary');trigger.id=details.id+'-trigger';trigger.append(icon('more'));trigger.setAttribute('aria-label',text('actionsFor',{file:file.file_key}));details.append(trigger);
                const menu=node('div','v3-translator-more-menu');
                if(isAdmin){const logs=fileButton('viewHistory',file.file_key,'logs');menu.append(logs);}
                if(action!=='open'&&isAdmin){const edit=fileButton('openEditor',file.file_key,'open');edit.disabled=!!file.missing||openingFile===file.file_key;menu.append(edit);}
                if(isAdmin&&job) {
                    if(['completed','cancelled','failed','uncertain'].includes(job.state)) {const restart=fileButton('restartFile',file.file_key,'reset');restart.disabled=!!file.missing||fileBlocked(file.file_key,undefined);menu.append(restart);}
                    if(!['completed','cancelled'].includes(job.state)){const cancel=fileButton('cancelFile',file.file_key,'cancel');cancel.disabled=fileBlocked(file.file_key,undefined);menu.append(cancel);}
                }
                if(menu.childElementCount){
                    details.append(menu);controls.append(details);
                    // The scrolling rows must never clip an action menu. Position the popover
                    // in the top layer while retaining the details element as its keyboard trigger.
                    if(typeof menu.showPopover==='function'){
                        menu.popover='auto';
                        const place=()=>{
                            if(!details.open||!details.isConnected)return;
                            if(!menu.matches(':popover-open'))menu.showPopover();
                            const anchor=trigger.getBoundingClientRect(),width=menu.offsetWidth,height=menu.offsetHeight;
                            menu.style.left=Math.max(8,Math.min(anchor.right-width,view.innerWidth-width-8))+'px';
                            menu.style.top=Math.max(8,anchor.bottom+height+8<view.innerHeight?anchor.bottom+4:anchor.top-height-4)+'px';
                        };
                        details.addEventListener('toggle',()=>{
                            if(!details.isConnected)return;
                            if(details.open){positionMenu=place;place();}
                            else {
                                if(positionMenu===place)positionMenu=null;
                                if(menu.matches(':popover-open'))menu.hidePopover();
                            }
                        });
                        menu.addEventListener('toggle',()=>{if(!menu.matches(':popover-open'))details.open=false;});
                    }
                }
                actions.append(controls);fileRows.append(row);
            }
            const eligible=visibleFiles.filter(file=>!file.missing);selectPage.checked=eligible.length>0&&eligible.every(file=>selectedFiles.has(file.file_key));
            selectPage.indeterminate=eligible.some(file=>selectedFiles.has(file.file_key))&&!selectPage.checked;selectPage.disabled=!eligible.length||bulkBusy;
            element('selected-count').textContent=text('selectedCount',{count:selectedFiles.size});
            element('selection').hidden=!isAdmin||!selectedFiles.size;
            for(const action of ['start','pause']) {const button=/** @type {HTMLButtonElement} */(element('selected-'+action));button.disabled=!selectedFiles.size||bulkBusy||fileBlocked('',undefined);}
            element('page-label').textContent=text('pageLabel',{page,pages});
            (/** @type {HTMLButtonElement} */(element('page-prev'))).disabled=page<=1;(/** @type {HTMLButtonElement} */(element('page-next'))).disabled=page>=pages;
            syncLogFiles();
            if(focused)document.getElementById(focused)?.focus({preventScroll:true});
        }
        function syncLogFiles() {
            if(!isAdmin||!snapshot)return;
            const chosen=logFile.value;logFile.replaceChildren();
            const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent=text('allLogFiles');logFile.append(placeholder);
            for(const file of snapshot.files){const option=document.createElement('option');option.value=file.file_key;option.textContent=file.file_key;logFile.append(option);}
            const next=snapshot.files.some(file=>file.file_key===chosen)?chosen:'';
            logFile.value=next;
            if(chosen!==next){logPage=1;void refreshLogs();}
        }
        /** @param {boolean} [automatic] */
        async function refresh(automatic=false) {
            if(!active())return;
            if(!automatic){workspaceBackoff=0;nextWorkspaceAt=0;}
            if(reading||logsReading){workspaceDirty=true;return;}
            workspaceDirty=false;if(hintTimer!==null)view.clearTimeout(hintTimer);hintTimer=null;
            stopRead();const token=generation;reader=new AbortController();const signal=reader.signal;reading=true;filesBox.setAttribute('aria-busy','true');renderControls();
            const current=()=>opened&&!disposed&&token===generation&&!signal.aborted;
            try {
                const path='/api/v1/projects/'+projectId;
                const catalog=await api.request(path+'/files',{signal});
                if(!current())return;
                if(!object(catalog)||catalog.success!==true||catalog.project_id!==projectId||!Array.isArray(catalog.files)||catalog.files.some(file=>
                    !object(file)||typeof file.file_key!=='string'||!count(file.entry_count)||!count(file.translated_count)||file.translated_count>file.entry_count||typeof file.pipeline_status!=='string'))throw new Error(text('invalidResponse'));
                if(new Set(catalog.files.map(file=>file.file_key)).size!==catalog.files.length)throw new Error(text('invalidResponse'));
                /** @type {Snapshot['project']} */let project=null;
                /** @type {Job[]} */const jobs=[];
                if(isAdmin) {
                    const metadata=await api.request(path,{signal});
                    if(!current())return;
                    if(!object(metadata)||metadata.id!==projectId||typeof metadata.name!=='string'||typeof metadata.engine!=='string'||!['active','paused','draft'].includes(String(metadata.status)))throw new Error(text('invalidResponse'));
                    project=/** @type {Snapshot['project']} */(metadata);
                    for(let page=1;page<=1000;page++) {
                        const result=await api.request('/api/v1/jobs?'+new URLSearchParams({project_id:projectId,page:String(page),per_page:'100'}),{signal});
                        if(!current())return;
                        if(!object(result)||!Array.isArray(result.items)||!count(result.total)||result.page!==page||result.per_page!==100||result.items.some(job=>!validJob(job)||job.project_id!==projectId))throw new Error(text('invalidResponse'));
                        jobs.push(.../** @type {Job[]} */(result.items));
                        if(jobs.length>=result.total)break;
                        if(!result.items.length||page===1000)throw new Error(text('invalidResponse'));
                    }
                    if(new Set(jobs.map(job=>job.id)).size!==jobs.length)throw new Error(text('refreshChanged'));
                }
                if(!current())return;
                // The canonical reader orders newest insertions first. Preserve
                // that first job even for historical document-less duplicates.
                const latest=new Map();for(const job of jobs)if(!latest.has(job.file_key))latest.set(job.file_key,job);
                snapshot={files:/** @type {Snapshot['files']} */(catalog.files),jobs:[...latest.values()],project};ready=true;workspaceBackoff=0;
                const fingerprint=JSON.stringify(snapshot);idleStable=fingerprint===snapshotFingerprint;snapshotFingerprint=fingerprint;
                for(const key of selectedFiles)if(!snapshot.files.some(file=>file.file_key===key&&!file.missing))selectedFiles.delete(key);
                if(project?.status==='draft')message('draft');
                else if(['readFailed','draft'].includes(statusKey))message('');
                renderFiles();
            }catch(error) {if(current()){ready=false;workspaceBackoff=Math.min((workspaceBackoff||2500)*2,60000);message('readFailed',error instanceof Error?error.message:'');}}
            finally {if(current()){
                reader=null;reading=false;nextWorkspaceAt=Date.now()+reconciliationDelay();filesBox.setAttribute('aria-busy','false');renderControls();renderFiles();
                // A workspace reconciliation includes the feed. Consume pending
                // log hints here, rather than issuing a parallel duplicate GET.
                await refreshLogs(true);if(current())schedule();
            }}
        }
        /** Metadata may only follow a matching durable pause ACK. A retained
         * command always takes precedence over new metadata or scope changes. */
        async function command(action='start') {
            if(!isAdmin||storageProblem||!starts||!pauses||disposed)return;
            const held=pending();
            if(storageProblem){renderControls();return;}
            if(Object.keys(pendingFiles()).length||workingFiles.size||bulkBusy){message('fileCommandsPending');renderControls();return;}
            if((held.pause&&held.pause.command.project_id!==projectId)||(held.start&&held.start.command.project_id!==projectId)){message('otherPending');renderControls();return;}
            const kind=action==='pause'||held.pause?'pause':'start';
            const replay=kind==='pause'?!!held.pause:!!held.start;
            if(!replay&&(!ready||snapshot?.project?.status==='draft'||snapshot?.jobs.some(job=>job.state==='running'&&job.cancel_requested)))return;
            if(commands.has('pause')||kind==='start'&&commands.size>0)return;
            if(kind==='start'&&!replay) {
                const owner=visibilityGeneration,provider=snapshot?.project?.engine;
                if(!await confirmStart() || !opened || disposed || owner!==visibilityGeneration || !ready ||
                    commands.size || snapshot?.project?.engine!==provider || snapshot?.project?.status==='draft')return;
                const freshHeld=pending();
                if(storageProblem||freshHeld.start||freshHeld.pause||Object.keys(pendingFiles()).length||workingFiles.size||bulkBusy)return;
            }
            commands.add(kind);message('working');renderControls();
            try {
                if(kind==='pause') {
                    if(held.start)starts.suspend();
                    const receipt=await pauses.run(projectId);
                    if(receipt.project_id!==projectId)throw new Error(text('invalidResponse'));
                    await api.request('/api/v1/projects/'+projectId+'/status',{method:'PATCH',json:{status:'paused'}});
                } else {
                    if(!held.start&&snapshot?.project?.status==='paused')await api.request('/api/v1/projects/'+projectId+'/status',{method:'PATCH',json:{status:'active'}});
                    const run=starts.run(projectId);renderControls();await run;
                }
                message('confirmed');
            }catch(error) {message('commandFailed',error instanceof Error?error.message:'');}
            finally {commands.delete(kind);if(opened&&!disposed){renderControls();await refresh();}}
        }
        /** @param {string} fileKey @param {string} action @param {boolean} [batch] @returns {Promise<boolean>} */
        async function commandFile(fileKey,action,batch=false) {
            if(!isAdmin||!fileCommands||storageProblem||disposed||!opened)return false;
            const target={project_id:projectId,file_key:fileKey},slot=fileCommands.slot(target),held=pendingFiles()[slot];
            if(!['start','pause','resume','reset','cancel','retry'].includes(action)||action==='retry'&&!held)return false;
            if(workingFiles.has(fileKey)||commands.size||bulkBusy&&!batch)return false;
            if(!held&&fileBlocked(fileKey,undefined,batch))return false;
            const owner=visibilityGeneration,current=()=>opened&&!disposed&&owner===visibilityGeneration;
            workingFiles.add(fileKey);renderControls();renderFiles();
            try {
                /** @type {import('../docs/workspace-translator').FileCommand|undefined} */let next;
                if(!held) {
                    const result=await api.request('/api/v1/projects/'+projectId+'/translation-job?'+new URLSearchParams({file_key:fileKey}));
                    if(!current())return false;
                    if(!object(result)||result.success!==true||result.project_id!==projectId||result.file_key!==fileKey||!(result.job===null||validJob(result.job)&&result.job.project_id===projectId&&result.job.file_key===fileKey))throw new Error(text('invalidResponse'));
                    const job=/** @type {Job|null} */(result.job);
                    if(job?.state==='running'&&job.cancel_requested)return false;
                    if(action==='pause'&&(!job||['completed','cancelled'].includes(job.state)))return true;
                    if(action==='start'&&job&&['queued','running'].includes(job.state))return true;
                    if(action==='cancel'&&(!await root.ScriptNekoDialogs.confirm(text('cancelConfirm',{file:fileKey}),{tone:'danger'})||!current()))return false;
                    const reset=action==='reset'||action==='start'&&!!job&&['completed','cancelled'].includes(job.state);
                    const costs=reset||!!job&&['failed','uncertain'].includes(job.state)&&['start','resume'].includes(action);
                    if(costs&&(!await root.ScriptNekoDialogs.confirm(text('costConfirm',{file:fileKey}),{tone:'warning'})||!current()))return false;
                    if(!job||reset) {
                        if(!['start','resume','reset'].includes(action))return false;
                        next={project_id:projectId,file_key:fileKey,previous_job_id:job?.id??null,revision:job?.revision??null,
                            operation_id:api.operationId(),action:job?'reset':'create',confirm_retry:!!job};
                    } else next={job_id:job.id,revision:job.revision,operation_id:api.operationId(),action:action==='start'?'resume':/** @type {'pause'|'resume'|'cancel'} */(action),confirm_retry:costs};
                }
                if(!current())return false;
                await fileCommands.run(target,next,fileKey);message('confirmed');return true;
            }catch(error){message('commandFailed',error instanceof Error?error.message:'');return false;}
            finally {workingFiles.delete(fileKey);if(current()){renderControls();await refresh();}}
        }
        /** @param {string} action */
        async function commandSelected(action) {
            if(bulkBusy||!selectedFiles.size||fileBlocked('',undefined))return;
            const files=[...selectedFiles],owner=visibilityGeneration;let done=0;bulkBusy=true;renderControls();renderFiles();
            try {
                for(const file of files) {
                    if(!opened||disposed||owner!==visibilityGeneration)break;
                    if(!await commandFile(file,action,true))break;
                    selectedFiles.delete(file);++done;
                }
                if(opened&&owner===visibilityGeneration)message('',text('bulkResult',{done,total:files.length}));
            }finally{bulkBusy=false;if(opened){renderControls();renderFiles();}}
        }
        async function refreshLogs(silent=false) {
            if(!active()||!isAdmin)return;
            const selected=logFile.value,selectedPage=logPage,selectedFilter=logFilter.value;
            const scope=JSON.stringify([selected,selectedPage,selectedFilter]);
            if(reading||logsReading&&readingLogScope===scope){logsDirty=true;return;}
            logsDirty=false;logRetryAt=0;if(hintTimer!==null)view.clearTimeout(hintTimer);hintTimer=null;
            stopLogs();const token=logsGeneration;
            const current=()=>opened&&!disposed&&token===logsGeneration;
            if(!silent){logFailed=false;logFailure='';}
            if(displayedLogScope!==scope){stopExchanges(true);logRecords=null;logFingerprint='';logEntries.replaceChildren();}
            logReader=new AbortController();const signal=logReader.signal;logsReading=true;readingLogScope=scope;logEntries.setAttribute('aria-busy','true');renderLogControls();
            try {
                const query=new URLSearchParams({page:String(selectedPage),per_page:'20',filter:selectedFilter});
                if(selected)query.set('file_key',selected);
                const result=await api.request('/api/v1/projects/'+projectId+'/translation-batches?'+query,{signal});
                if(!current())return;
                if(!object(result)||result.project_id!==projectId||result.file_key!==(selected||null)||result.page!==selectedPage||result.per_page!==20||result.filter!==selectedFilter||!count(result.total)||!Array.isArray(result.items)||result.items.length>20||result.items.some(item=>!validBatch(item)||selected!==''&&item.file_key!==selected))throw new Error(text('invalidResponse'));
                const records=/** @type {Batch[]} */(result.items);
                if(new Set(records.map(item=>item.batch_id)).size!==records.length)throw new Error(text('invalidResponse'));
                logTotal=result.total;const pages=Math.max(1,Math.ceil(logTotal/20));
                if(selectedPage>pages){logPage=pages;void refreshLogs();return;}
                const fingerprint=JSON.stringify(records);
                displayedLogScope=scope;logRecords=records;logBackoff=0;logFailed=false;logFailure='';
                if(logFingerprint!==fingerprint){logFingerprint=fingerprint;renderLogEntries();}
            }catch(error){if(current()){logFailed=true;logFailure=error instanceof Error?error.message:'';logBackoff=Math.min((logBackoff||2500)*2,60000);logRetryAt=Date.now()+logBackoff;}}
            finally{if(current()){logReader=null;logsReading=false;readingLogScope='';logEntries.setAttribute('aria-busy','false');renderLogControls();schedule();}}
        }
        function renderLogEntries() {
            if(logRecords===null)return;
            const scrollTop=logEntries.scrollTop;
            const existing=new Map([...logEntries.children].filter(child=>child instanceof view.HTMLElement&&child.dataset.batchId).map(child=>[/** @type {HTMLElement} */(child).dataset.batchId,child]));
            const retained=new Set(logRecords.map(item=>item.batch_id));
            let position=logEntries.firstElementChild;
            for(const [id,entry] of batches)if(!retained.has(id)){entry.reader?.abort();batches.delete(id);expandedBatches.delete(id);expandedTechnical.delete(id);selectedAttempts.delete(id);attemptPages.delete(id);manuallySelectedAttempts.delete(id);}
            for(const item of logRecords) {
                const row=/** @type {HTMLElement} */(existing.get(item.batch_id)||node('article','v3-translator-log-entry v3-translator-batch-entry'));row.dataset.batchId=item.batch_id;row.dataset.state=item.state;
                let disclosure=/** @type {HTMLDetailsElement|null} */(row.querySelector('.v3-translator-batch'));
                if(!disclosure){
                    disclosure=document.createElement('details');disclosure.className='v3-translator-batch';
                    const summary=node('summary','v3-translator-batch-toggle'),state=node('span','v3-translator-batch-state'),meta=node('span','v3-translator-batch-meta');state.dataset.batchState='';meta.append(node('span','v3-translator-batch-source'),node('time'));summary.append(node('span','v3-translator-batch-title'),state,meta);
                    disclosure.append(summary,node('div','v3-translator-batch-body'));
                    disclosure.addEventListener('toggle',()=>{
                        if(!disclosure?.isConnected)return;
                        if(disclosure.open){expandedBatches.add(item.batch_id);const current=logRecords?.find(record=>record.batch_id===item.batch_id);if(current)void loadBatch(current);}
                        else {expandedBatches.delete(item.batch_id);expandedTechnical.delete(item.batch_id);const technical=/** @type {HTMLDetailsElement|null} */(row.querySelector('.v3-translator-batch-technical'));if(technical)technical.open=false;}
                    });row.append(disclosure);
                }
                const title=disclosure.querySelector('.v3-translator-batch-title'),state=disclosure.querySelector('[data-batch-state]');
                if(title)title.textContent=text('batchTitle',{number:item.batch_number});if(state)state.textContent=text('batchState'+item.state[0].toUpperCase()+item.state.slice(1));
                const file=disclosure.querySelector('.v3-translator-batch-source'),stamp=disclosure.querySelector('time');
                if(file instanceof view.HTMLElement){file.textContent=item.file_key;file.title=item.file_key;}
                if(stamp){const date=new Date(item.latest_attempt.started_at*1000);if(Number.isFinite(date.getTime())){stamp.dateTime=date.toISOString();stamp.textContent=date.toLocaleString(document.documentElement.lang||'en',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});}else{stamp.removeAttribute('datetime');stamp.textContent='';}}
                disclosure.open=expandedBatches.has(item.batch_id);if(row!==position)logEntries.insertBefore(row,position);position=row.nextElementSibling;
                if(disclosure.open){renderBatch(item);void loadBatch(item);}
            }
            for(const child of [...logEntries.children])if(!(child instanceof view.HTMLElement)||!child.dataset.batchId||!retained.has(child.dataset.batchId))child.remove();
            const visibleAttempts=new Set([...batches.values()].flatMap(entry=>entry.value?.attempts.map(attempt=>attempt.id)||[]));for(const [id,entry] of exchanges)if(!visibleAttempts.has(id)){entry.reader?.abort();exchanges.delete(id);}
            if(!logRecords.length)logEntries.append(node('p','v3-translator-empty',text('noBatches')));
            logEntries.scrollTop=scrollTop;
        }
        /** @param {Batch} item */
        function batchSignature(item){return JSON.stringify([item.state,item.attempts_total,item.latest_attempt.id,item.latest_attempt.state,item.latest_attempt.finished_at]);}
        /** @param {Batch} item @param {boolean} [force] */
        async function loadBatch(item,force=false){
            if(!opened||disposed||!isAdmin||document.hidden)return;
            const page=Math.min(attemptPages.get(item.batch_id)||1,Math.max(1,Math.ceil(item.attempts_total/100)));attemptPages.set(item.batch_id,page);
            const signature=batchSignature(item)+':'+page,previous=batches.get(item.batch_id);if(!force&&previous?.signature===signature&&(previous.loading||previous.value||previous.failed))return;
            previous?.reader?.abort();const controller=new AbortController(),entry={signature,value:previous?.value??null,loading:true,failed:false,reader:/** @type {AbortController|null} */(controller)};
            batches.set(item.batch_id,entry);renderBatch(item);
            try{
                const result=await api.request('/api/v1/jobs/'+encodeURIComponent(item.job_id)+'/batches/'+encodeURIComponent(item.batch_id)+'?'+new URLSearchParams({page:String(page),per_page:'100'}),{signal:controller.signal});
                if(controller.signal.aborted||disposed||!opened||batches.get(item.batch_id)!==entry)return;
                if(!validBatchDetail(result)||result.project_id!==projectId||result.job_id!==item.job_id||result.batch_id!==item.batch_id||result.batch_number!==item.batch_number||result.page!==page||
                    result.rows!==null&&new Set(result.rows.map(row=>row.unit_id)).size!==result.rows.length||new Set(result.attempts.map(attempt=>attempt.id)).size!==result.attempts.length)throw new Error(text('invalidResponse'));
                entry.value=result;
            }catch{if(!controller.signal.aborted&&batches.get(item.batch_id)===entry)entry.failed=true;}
            finally{if(batches.get(item.batch_id)===entry){entry.loading=false;entry.reader=null;if(opened&&!disposed)renderBatch(item);}}
        }
        /** @param {string} id */
        function batchNode(id){return [...logEntries.children].find(child=>child instanceof view.HTMLElement&&child.dataset.batchId===id);}
        /** @param {Batch} item */
        function renderBatch(item){
            const row=batchNode(item.batch_id),body=row?.querySelector('.v3-translator-batch-body');if(!body)return;
            const entry=batches.get(item.batch_id);body.setAttribute('aria-busy',String(!!entry?.loading));
            let status=body.querySelector('.v3-translator-batch-notice');if(!status){status=node('p','v3-translator-exchange-notice v3-translator-batch-notice');body.append(status);}
            status.textContent=entry?.failed?text('batchReadFailed'):entry?.loading&&!entry.value?text('batchLoading'):'';status.toggleAttribute('hidden',!status.textContent);
            let retry=/** @type {HTMLButtonElement|null} */(body.querySelector('[data-batch-retry]'));if(!retry){retry=/** @type {HTMLButtonElement} */(node('button','btn btn-secondary',text('exchangeRetry')));retry.type='button';retry.dataset.batchRetry=item.batch_id;body.append(retry);}retry.hidden=!entry?.failed;retry.textContent=text('exchangeRetry');
            const value=entry?.value;if(!value)return;
            if(value.rows===null){status.textContent=text('exchangeCompacted');status.removeAttribute('hidden');body.querySelector('[data-batch-translations]')?.remove();body.querySelector('.v3-translator-batch-technical')?.remove();return;}
            let table=/** @type {HTMLTableElement|null} */(body.querySelector('[data-batch-translations]'));
            if(!table){
                table=document.createElement('table');table.className='v3-translator-batch-table';table.dataset.batchTranslations='';
                const caption=document.createElement('caption');caption.className='v3-translator-batch-file';caption.textContent=item.file_key;
                const head=document.createElement('thead'),headRow=document.createElement('tr');for(const key of ['batchSpeaker','batchSource','batchTarget']){const th=document.createElement('th');th.scope='col';th.dataset.batchColumn=key;headRow.append(th);}head.append(headRow);table.append(caption,head,document.createElement('tbody'));body.append(table);
            }
            for(const heading of table.querySelectorAll('th'))heading.textContent=text(heading.dataset.batchColumn||'');
            const tbody=table.tBodies[0],rows=new Map([...tbody.rows].map(row=>[row.dataset.rowId,row]));let position=tbody.firstElementChild;
            for(const record of value.rows){
                const tr=rows.get(record.unit_id)||document.createElement('tr');tr.dataset.rowId=record.unit_id;
                if(!tr.cells.length)for(const key of ['speaker','source','target']){const cell=document.createElement('td');cell.dataset.tableCol=key;tr.append(cell);}
                const labels=['batchSpeaker','batchSource','batchTarget'],cells=[record.character_name||record.speaker||text('batchNarrator'),record.source,record.target??text(value.state==='sent'?'batchWaiting':value.state==='saving'?'batchSaving':value.state==='uncertain'?'batchUnconfirmed':'batchNoTranslation')];
                for(let index=0;index<3;index++){const cell=tr.cells[index];cell.dataset.label=text(labels[index]);if(cell.textContent!==cells[index])cell.textContent=cells[index];}
                tr.cells[2].classList.toggle('v3-translator-batch-placeholder',record.target===null);if(tr!==position)tbody.insertBefore(tr,position);position=tr.nextElementSibling;
            }
            const retained=new Set(value.rows.map(record=>record.unit_id));for(const tr of [...tbody.rows])if(!retained.has(tr.dataset.rowId||''))tr.remove();
            let technical=/** @type {HTMLDetailsElement|null} */(body.querySelector('.v3-translator-batch-technical'));
            if(!technical){
                technical=document.createElement('details');technical.className='v3-translator-batch-technical v3-translator-exchange';technical.append(node('summary','v3-translator-exchange-toggle',text('batchTechnical')));
                const label=node('label','v3-translator-batch-attempt-label'),select=document.createElement('select');select.dataset.batchAttempt=item.batch_id;label.append(node('span','',text('batchAttempt')),select);
                const pager=node('div','v3-translator-batch-attempt-pagination'),counter=node('span');counter.dataset.batchAttemptPagination='';
                for(const action of ['previous','next']){const button=/** @type {HTMLButtonElement} */(node('button','btn btn-secondary',action==='previous'?'‹':'›'));button.type='button';button.dataset.batchAttemptPage=action;button.dataset.batchId=item.batch_id;pager.append(button);}pager.insertBefore(counter,pager.lastElementChild);
                technical.append(label,pager,node('p','v3-translator-batch-attempt-meta'),node('div','v3-translator-exchange-body'));body.append(technical);
                technical.addEventListener('toggle',()=>{if(!technical?.isConnected)return;if(technical.open){expandedTechnical.add(item.batch_id);const current=logRecords?.find(batch=>batch.batch_id===item.batch_id);if(current)renderBatch(current);}else expandedTechnical.delete(item.batch_id);});
            }
            const technicalSummary=technical.querySelector('summary'),attemptLabel=technical.querySelector('label span');if(technicalSummary)technicalSummary.textContent=text('batchTechnical');if(attemptLabel)attemptLabel.textContent=text('batchAttempt');technical.open=expandedTechnical.has(item.batch_id);
            const select=/** @type {HTMLSelectElement} */(technical.querySelector('select')),chosen=selectedAttempts.get(item.batch_id);
            const defaultAttempt=value.attempts.find(attempt=>attempt.id===value.latest_attempt.id)||value.attempts[0]||value.latest_attempt;
            const selected=manuallySelectedAttempts.has(item.batch_id)?value.attempts.find(attempt=>attempt.id===chosen)||defaultAttempt:defaultAttempt;selectedAttempts.set(item.batch_id,selected.id);
            const options=value.attempts.map(attempt=>({id:attempt.id,label:text('batchAttemptOption',{number:attempt.number,status:text('attempt'+attempt.state[0].toUpperCase()+attempt.state.slice(1))})})),optionsSignature=JSON.stringify(options);
            if(select.dataset.optionsSignature!==optionsSignature){select.replaceChildren();for(const item of options){const option=document.createElement('option');option.value=item.id;option.textContent=item.label;select.append(option);}select.dataset.optionsSignature=optionsSignature;}select.value=selected.id;
            const pages=Math.max(1,Math.ceil(value.attempts_total/100)),pager=technical.querySelector('.v3-translator-batch-attempt-pagination'),counter=technical.querySelector('[data-batch-attempt-pagination]');if(pager)pager.toggleAttribute('hidden',pages<=1);if(counter)counter.textContent=text('pageLabel',{page:value.page,pages});
            for(const control of technical.querySelectorAll('button[data-batch-attempt-page]')){const button=/** @type {HTMLButtonElement} */(control);button.disabled=!!entry?.loading||(button.dataset.batchAttemptPage==='previous'?value.page<=1:value.page>=pages);button.setAttribute('aria-label',text(button.dataset.batchAttemptPage==='previous'?'previousPage':'nextPage'));}
            const metadata=technical.querySelector('.v3-translator-batch-attempt-meta');if(metadata)metadata.textContent=text('attemptIdentity',{id:selected.id})+' · '+new Date(selected.started_at*1000).toLocaleString(document.documentElement.lang||'en');
            const exchangeBody=/** @type {HTMLElement} */(technical.querySelector('.v3-translator-exchange-body'));exchangeBody.dataset.attemptId=selected.id;
            if(technical.open){renderExchange(selected);void loadExchange(selected);}
        }
        /** @param {string} id */
        function findAttempt(id){for(const entry of batches.values()){const attempt=entry.value?.attempts.find(item=>item.id===id);if(attempt)return attempt;}return null;}
        /** @param {Attempt} item */
        function exchangeSignature(item){return item.state+':'+String(item.finished_at);}
        /** @param {Attempt} item @param {boolean} [force] */
        async function loadExchange(item,force=false){
            if(!opened||disposed||!isAdmin||document.hidden)return;
            const signature=exchangeSignature(item),previous=exchanges.get(item.id);
            if(!force&&previous?.signature===signature&&(previous.loading||previous.value||previous.failed))return;
            previous?.reader?.abort();const controller=new AbortController(),entry={signature,value:/** @type {Exchange|null} */(null),loading:true,failed:false,reader:/** @type {AbortController|null} */(controller)};
            exchanges.set(item.id,entry);renderExchange(item);
            try{
                const result=await api.request('/api/v1/jobs/'+encodeURIComponent(item.job_id)+'/attempts/'+encodeURIComponent(item.id),{signal:controller.signal});
                if(controller.signal.aborted||disposed||!opened||exchanges.get(item.id)!==entry)return;
                if(!validExchange(result)||result.job_id!==item.job_id||result.attempt_id!==item.id)throw new Error(text('invalidResponse'));
                entry.value=result;
            }catch{if(!controller.signal.aborted&&exchanges.get(item.id)===entry)entry.failed=true;}
            finally{if(exchanges.get(item.id)===entry){entry.loading=false;entry.reader=null;if(opened&&!disposed)renderExchange(item);}}
        }
        /** @param {HTMLElement} section @param {string} key @param {string} label @param {string} value */
        function exchangeBlock(section,key,label,value){
            const block=node('div','v3-translator-exchange-block'),heading=node('div','v3-translator-exchange-block-heading');
            const copy=/** @type {HTMLButtonElement} */(node('button','btn btn-secondary v3-translator-exchange-copy',text('exchangeCopy')));copy.type='button';copy.dataset.exchangeCopy=key;copy.setAttribute('aria-label',text('exchangeCopyLabel',{label}));
            const code=node('pre','v3-translator-exchange-code',value);code.dataset.exchangeBlock=key;
            heading.append(node('h5','',label),copy);block.append(heading,code);section.append(block);
        }
        /** @param {Attempt} item */
        function renderExchange(item){
            const body=[...logEntries.querySelectorAll('.v3-translator-exchange-body[data-attempt-id]')].find(element=>element instanceof view.HTMLElement&&element.dataset.attemptId===item.id);if(!body)return;
            const entry=exchanges.get(item.id),value=entry?.value??null,signature=JSON.stringify([item.id,entry?.signature,item.state,!!entry?.loading,!!entry?.failed,document.documentElement.lang]);
            const rendered=renderedExchanges.get(body);if(rendered?.signature===signature&&rendered.value===value)return;
            renderedExchanges.set(body,{signature,value});body.replaceChildren();body.setAttribute('aria-busy',String(!!entry?.loading));
            if(!entry||entry.loading){body.append(node('p','v3-translator-exchange-notice',text('exchangeLoading')));return;}
            if(entry.failed||!entry.value){
                const retry=/** @type {HTMLButtonElement} */(node('button','btn btn-secondary',text('exchangeRetry')));retry.type='button';retry.dataset.exchangeRetry=item.id;
                body.append(node('p','v3-translator-exchange-notice',text('exchangeReadFailed')),retry);return;
            }
            const exchange=entry.value;
            if(exchange.compacted_at!==null){body.append(node('p','v3-translator-exchange-notice',text('exchangeCompacted')));return;}
            const request=node('section','v3-translator-exchange-section');request.dataset.exchangeSection='request';request.append(node('h4','',text('exchangeRequest')));
            if(exchange.request){
                const payload=exchange.request;request.append(node('p','v3-translator-exchange-meta',[payload.provider,payload.model,payload.source_locale+' → '+payload.target_locale].filter(Boolean).join(' · ')));
                exchangeBlock(request,'system',text('exchangeSystem'),payload.system);
                exchangeBlock(request,'user',text('exchangeUser'),payload.user);
                exchangeBlock(request,'parameters',text('exchangeParameters'),JSON.stringify({settings:payload.settings,timeout:payload.timeout,attempt:payload.attempt},null,2));
            }else request.append(node('p','v3-translator-exchange-notice',text('exchangeRequestUnavailable')));
            body.append(request);
            const response=node('section','v3-translator-exchange-section');response.dataset.exchangeSection='response';response.append(node('h4','',text('exchangeResponse')));
            if(exchange.response){exchangeBlock(response,'raw',text('exchangeRaw'),exchange.response.text);if(exchange.response.tokens>0)response.append(node('p','v3-translator-exchange-meta',text('exchangeTokens',{tokens:exchange.response.tokens})));}
            else response.append(node('p','v3-translator-exchange-notice',text(item.state==='dispatched'?'exchangeWaiting':item.state==='received'?'exchangeRawUnavailable':'exchangeNoResponse')));
            body.append(response);
            if(exchange.result){const parsed=node('section','v3-translator-exchange-section');parsed.dataset.exchangeSection='result';parsed.append(node('h4','',text('exchangeParsed')));exchangeBlock(parsed,'parsed',text('exchangeTranslations'),JSON.stringify(exchange.result,null,2));body.append(parsed);}
        }
        listen(logEntries,'click',event=>{
            const target=event.target instanceof view.Element?event.target.closest('button'):null;if(!(target instanceof view.HTMLButtonElement))return;
            if(target.disabled)return;
            const direction=target.dataset.batchAttemptPage;if(direction){const id=target.dataset.batchId||'',item=logRecords?.find(record=>record.batch_id===id),value=batches.get(id)?.value;if(item&&value){attemptPages.set(id,value.page+(direction==='previous'?-1:1));manuallySelectedAttempts.delete(id);void loadBatch(item,true);}return;}
            const batchId=target.dataset.batchRetry;if(batchId){const item=logRecords?.find(record=>record.batch_id===batchId);if(item)void loadBatch(item,true);return;}
            const id=target.dataset.exchangeRetry;
            if(id){const item=findAttempt(id);if(item)void loadExchange(item,true);return;}
            if(!target.dataset.exchangeCopy)return;
            const code=target.closest('.v3-translator-exchange-block')?.querySelector('pre');if(!code)return;
            target.disabled=true;
            void (async()=>{try{await view.navigator.clipboard.writeText(code.textContent||'');target.textContent=text('exchangeCopied');}catch{target.textContent=text('exchangeCopyFailed');}finally{target.disabled=false;view.setTimeout(()=>{if(target.isConnected)target.textContent=text('exchangeCopy');},2000);}})();
        });
        listen(logEntries,'change',event=>{
            const target=event.target;if(!(target instanceof view.HTMLSelectElement)||!target.dataset.batchAttempt)return;
            const id=target.dataset.batchAttempt,item=logRecords?.find(record=>record.batch_id===id),entry=batches.get(id);if(!item||!entry?.value?.attempts.some(attempt=>attempt.id===target.value))return;
            selectedAttempts.set(id,target.value);manuallySelectedAttempts.add(id);renderBatch(item);
        });
        function renderLogControls() {
            logStatus.textContent=logFailed?text('logReadFailed')+(logFailure?' '+logFailure:''):'';
            const pages=Math.max(1,Math.ceil(logTotal/20));element('log-page').textContent=text('pageLabel',{page:logPage,pages});
            (/** @type {HTMLButtonElement} */(element('log-prev'))).disabled=logsReading||logPage<=1;
            (/** @type {HTMLButtonElement} */(element('log-next'))).disabled=logsReading||logPage>=pages;
            (/** @type {HTMLButtonElement} */(element('logs-refresh'))).disabled=logsReading;
        }
        listen(primary,'click',()=>{void command(primary.dataset.translationAction);});
        listen(pause,'click',()=>{void command('pause');});
        listen(refreshButton,'click',()=>{void refresh();});
        listen(search,'input',()=>{page=1;renderFiles();});listen(filter,'change',()=>{page=1;renderFiles();});
        listen(pageSize,'change',()=>{page=1;renderFiles();});
        listen(element('page-prev'),'click',()=>{--page;renderFiles();});listen(element('page-next'),'click',()=>{++page;renderFiles();});
        listen(selectPage,'change',()=>{for(const file of visibleFiles)if(!file.missing){if(selectPage.checked)selectedFiles.add(file.file_key);else selectedFiles.delete(file.file_key);}renderFiles();});
        listen(fileRows,'change',event=>{const input=event.target;if(input instanceof view.HTMLInputElement&&input.dataset.selectFile){if(input.checked)selectedFiles.add(input.dataset.selectFile);else selectedFiles.delete(input.dataset.selectFile);renderFiles();}});
        listen(element('selection-clear'),'click',()=>{selectedFiles.clear();renderFiles();});
        listen(element('selected-start'),'click',()=>{void commandSelected('start');});listen(element('selected-pause'),'click',()=>{void commandSelected('pause');});
        listen(element('logs-refresh'),'click',()=>{void refreshLogs();});
        listen(logFile,'change',()=>{logPage=1;logTotal=0;void refreshLogs();});listen(logFilter,'change',()=>{logPage=1;logTotal=0;void refreshLogs();});
        listen(element('log-prev'),'click',()=>{--logPage;void refreshLogs();});listen(element('log-next'),'click',()=>{++logPage;void refreshLogs();});
        listen(pendingBox,'click',async event=>{
            const button=event.target instanceof view.Element?event.target.closest('button[data-pending-file-slot]'):null;
            if(!(button instanceof view.HTMLButtonElement)||button.disabled||!fileCommands)return;
            const slot=button.dataset.pendingFileSlot||'',attempt=pendingFiles()[slot];if(!attempt||attempt.destination.project_id!==projectId)return;
            if(button.dataset.pendingFileAction==='retry')void commandFile(attempt.destination.file_key,'retry');
            else {
                const owner=visibilityGeneration,attempt=pendingFiles()[slot];
                if(await root.ScriptNekoDialogs.confirm(text('discardConfirm'),{tone:'warning'}) && opened && !disposed && owner===visibilityGeneration && pendingFiles()[slot]?.command.operation_id===attempt?.command.operation_id){try{fileCommands.discard(slot);void refresh();}catch{storageProblem=true;}renderControls();}
            }
        });
        /** @param {Event} event */
        function rowCommand(event) {
            const button=event.target instanceof view.Element?event.target.closest('button'):null;
            if(!(button instanceof view.HTMLButtonElement)||button.disabled)return;
            if(button.dataset.fileCommand&&button.dataset.commandFile)void commandFile(button.dataset.commandFile,button.dataset.fileCommand);
            if(button.dataset.translationLogs)showJobDetails(button.dataset.translationLogs);
        }
        listen(fileRows,'click',rowCommand);listen(jobDialog,'click',rowCommand);
        /** @param {Event} event */
        async function openFile(event) {
            const button=event.target instanceof view.Element?event.target.closest('button[data-translation-file]'):null;
            if(!(button instanceof view.HTMLButtonElement)||button.disabled||!opened||disposed)return;
            const fileKey=button.dataset.translationFile;
            if(!fileKey)return;
            const owner=visibilityGeneration,request=++selectionGeneration;
            const current=()=>opened&&!disposed&&owner===visibilityGeneration&&request===selectionGeneration;
            openingFile=fileKey;button.disabled=true;message('opening');
            try {
                const result=await root.ScriptNekoEditor?.actions.openFile(fileKey);
                if(!current())return;
                if(result!==true){message('openFailed');return;}
                message('');document.dispatchEvent(new view.CustomEvent('v3:show-tab',{detail:{tab:'editor'}}));
            }catch(error) {if(current())message('openFailed',error instanceof Error?error.message:'');}
            finally {if(request===selectionGeneration)openingFile='';if(current())renderFiles();}
        }
        listen(filesBox,'click',event=>{void openFile(event);});
        listen(jobDialog,'click',event=>{void openFile(event);});
        listen(startDialog,'click',event=>{
            const button=event.target instanceof view.Element?event.target.closest('button'):null;
            if(button?.hasAttribute('data-translator-start-cancel'))startDialog.close();
            if(button?.id==='v3-translator-start-confirm'){const settle=settleStart;settleStart=null;startDialog.close();settle?.(true);}
        });
        listen(startDialog,'close',()=>{const settle=settleStart;settleStart=null;settle?.(false);});
        listen(element('job-close'),'click',()=>jobDialog.close());
        listen(jobDialog,'close',()=>{shownJobFile='';stopExchanges(true);logsOrigin.after(logsPanel);renderLogEntries();});
        listen(document,'i18n:changed',()=>{if(opened){message(statusKey,statusDetail);renderFiles();renderControls();renderLogEntries();renderLogControls();if(jobDialog.open)renderJobDetails();if(startDialog.open)renderStartDetails();}});
        listen(document,'visibilitychange',()=>{
            if(!opened||disposed)return;
            if(document.hidden){stopRead();stopLogs();stopExchanges();}
            else {renderLogEntries();void refresh();}
        });
        if(live?.projectId===projectId)listeners.push(live.subscribe(signal=>{
            if(disposed)return;
            const wasReady=liveReady;liveReady=signal.ready===true;
            if(liveReady!==wasReady){
                if(liveReady){workspaceBackoff=0;invalidate('workspace',0);}
                else {nextWorkspaceAt=Date.now()+reconciliationDelay();schedule();}
            }
            if(signal.change&&liveReady&&signal.change.project_id===projectId)invalidate(signal.change.area);
        }));
        return Object.freeze({open:async()=>{if(disposed||opened)return;++visibilityGeneration;opened=true;message(statusKey,statusDetail);renderControls();await refresh();},refresh,
            suspend:()=>{opened=false;++visibilityGeneration;workspaceDirty=logsDirty=false;nextWorkspaceAt=logRetryAt=0;closeTransient();stopRead();stopLogs();stopExchanges(true);starts?.suspend();if(statusKey==='opening')message('');},
            dispose:()=>{disposed=true;opened=false;++visibilityGeneration;closeTransient();stopRead();stopLogs();stopExchanges(true);starts?.suspend();listeners.splice(0).forEach(remove=>remove());}});
    }
    /** @type {WeakMap<Document,import('../docs/workspace-translator').TranslatorPresenter>} */const instances=new WeakMap();
    function init() {
        const document=root.document,bootstrap=document.getElementById('scriptneko-editor-bootstrap');
        if(!bootstrap||!document.getElementById('v3-translator-panel'))return null;
        if(instances.has(document))return instances.get(document)||null;
        const config=JSON.parse(bootstrap.textContent||'{}');
        const owner=create({document,window:root,projectId:config.PROJECT_ID,isAdmin:config.IS_ADMIN===true,api:root.scriptNekoApi,t:root.ScriptNekoWorkspaceI18n.text,live:root.ScriptNekoTranslationLive});
        const selected=()=>document.body.dataset.v3Scope==='project'&&document.body.dataset.v3Tab==='translator';
        /** @param {Event} event */
        const onTab=event=>{
            const detail=/** @type {CustomEvent<{scope?:string;tab?:string}>} */(event).detail;
            if(detail?.scope!=='project')return;
            if(detail.tab==='translator')void owner.open();else owner.suspend();
        };
        const onHide=()=>owner.suspend(),onShow=(/** @type {PageTransitionEvent} */ event)=>{if(event.persisted&&selected())void owner.open();};
        document.addEventListener('v3:tab-changed',onTab);root.addEventListener('pagehide',onHide);root.addEventListener('pageshow',onShow);
        const presenter=Object.freeze({...owner,dispose:()=>{document.removeEventListener('v3:tab-changed',onTab);root.removeEventListener('pagehide',onHide);root.removeEventListener('pageshow',onShow);owner.dispose();instances.delete(document);}});
        instances.set(document,presenter);if(selected())void presenter.open();return presenter;
    }
    Object.assign(root,{ScriptNekoWorkspaceTranslator:Object.freeze({create,init})});
    if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})(/** @type {Window & typeof globalThis & import('../docs/workspace-translator').TranslatorRuntime} */(globalThis));
