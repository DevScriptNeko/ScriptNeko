/* Native image edits use host-selected programs and private working copies, never browser paths. */
(function(root){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const identity=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is {filename:string}|null} */
    const program=value=>value===null||(object(value)&&Object.keys(value).length===1&&typeof value.filename==='string'&&value.filename.length>0&&value.filename.length<=255&&!/[\x00-\x1f/\\]/.test(value.filename));
    const terminal=new Set(['selected','opened','imported','discarded','cancelled','failed','uncertain']);
    const kinds={selection:new Set(['selecting','selected','cancelled','failed','uncertain']),open:new Set(['opening','opened','discarded','failed','uncertain']),import:new Set(['importing','imported','failed','uncertain']),discard:new Set(['discarding','discarded','failed','uncertain'])};
    /** @param {import('../docs/graphic-local-editor').GraphicLocalEditorPorts} ports
     * @returns {import('../docs/graphic-local-editor').GraphicLocalEditorController} */
    function create({document,window:view,api,projectId,storage,storageKey,t,changed}){
        if(!identity(projectId))throw new TypeError('Canonical project required');
        const base='/api/v1/projects/'+projectId+'/graphics/local-editor';
        /** @template {HTMLElement} T @param {string} name @returns {T} */
        const el=name=>{const value=document.getElementById('graphics-local-editor-'+name);if(!value)throw new Error('Local image editor control unavailable');return /** @type {T} */(value);};
        const box=/** @type {HTMLDialogElement} */(el('dialog'));
        const choose=/** @type {HTMLButtonElement} */(el('choose')),launch=/** @type {HTMLButtonElement} */(el('open'));
        const upload=/** @type {HTMLButtonElement} */(el('import')),reconcile=/** @type {HTMLButtonElement} */(el('reconcile'));
        const discard=/** @type {HTMLButtonElement} */(el('discard'));
        const status=el('status'),name=el('program');
        /** @type {import('../docs/graphic-local-editor').LocalImageSelection|null} */let selected=null;
        /** @type {import('../docs/graphic-local-editor').LocalImageRecord} */let record={pending:null,sessions:{}};
        /** @type {{filename:string}|null} */let selectedProgram=null;
        /** @type {EventSource|null} */let stream=null;
        /** @type {number|undefined} */let timer;
        let available=false,busy=false,disposed=false,storageBlocked=false,notAdmitted=false,revision=0,generation=0,lastMessage='loading',openAfterSelection='';
        /** @type {Array<()=>void>} */const cleanups=[];
        /** @param {string} key */const tr=key=>t('graphics.localEditor.'+key);
        /** @param {string} key */function say(key){lastMessage=key;status.textContent=tr(key);status.dataset.i18n='graphics.localEditor.'+key;}
        /** @param {EventTarget} target @param {string} type @param {EventListener} action */function listen(target,type,action){target.addEventListener(type,action);cleanups.push(()=>target.removeEventListener(type,action));}
        function controls(){
            const locked=busy||!!record.pending||storageBlocked||!available;
            choose.disabled=launch.disabled=locked||!selected;
            launch.disabled=launch.disabled||!selectedProgram;
            const session=selected&&record.sessions[selected.graphic_id];
            upload.hidden=!session;upload.disabled=locked||!session;
            discard.hidden=!session;discard.disabled=locked||!session;launch.disabled=launch.disabled||!!session;
            reconcile.hidden=!record.pending;reconcile.disabled=busy||!!stream||!available||storageBlocked;
            reconcile.textContent=tr(notAdmitted?'retryOriginal':'reconcile');
            reconcile.dataset.i18n='graphics.localEditor.'+(notAdmitted?'retryOriginal':'reconcile');
            choose.textContent=tr(selectedProgram?'change':'choose');choose.dataset.i18n='graphics.localEditor.'+(selectedProgram?'change':'choose');
            name.textContent=selectedProgram?.filename||tr('noProgram');if(selectedProgram)delete name.dataset.i18n;else name.dataset.i18n='graphics.localEditor.noProgram';
            box.setAttribute('aria-busy',String(busy||!!stream));
        }
        /** @param {import('../docs/graphic-local-editor').LocalImageRecord} next */
        function persist(next){try{storage.setItem(storageKey,JSON.stringify(next));record=next;return true;}catch{storageBlocked=true;say('storage');controls();return false;}}
        /** Stored commands are data, never a source of filesystem paths or arbitrary API routes. */
        function restore(){
            try{
                const raw=storage.getItem(storageKey);if(raw===null)return;
                if(raw.length>65536)throw new Error('Invalid journal');
                const value=JSON.parse(raw);
                if(!object(value)||Object.keys(value).sort().join(',')!=='pending,sessions'||!object(value.sessions)||Object.keys(value.sessions).length>1000||Object.entries(value.sessions).some(([id,session])=>!identity(id)||!identity(session)))throw new Error('Invalid sessions');
                if(value.pending!==null){
                    const item=value.pending;
                    if(!object(item)||Object.keys(item).sort().join(',')!=='body,graphic_id,kind,operation_id,path'||!identity(item.operation_id)||!identity(item.graphic_id)||!object(item.body)||item.body.operation_id!==item.operation_id)throw new Error('Invalid command');
                    const fields=Object.keys(item.body).sort().join(',');
                    if(item.kind==='selection'){
                        if(item.path!==base+'/program-selections'||fields!=='operation_id')throw new Error('Invalid selection');
                    }else if(item.kind==='open'){
                        if(item.path!==base+'/sessions'||fields!=='expected_graphic_revision,expected_source_version_id,graphic_id,operation_id,version_id'||item.body.graphic_id!==item.graphic_id||!identity(item.body.version_id)||!identity(item.body.expected_source_version_id)||!Number.isSafeInteger(item.body.expected_graphic_revision)||Number(item.body.expected_graphic_revision)<0)throw new Error('Invalid opening');
                    }else if(item.kind==='import'||item.kind==='discard'){
                        if(typeof item.path!=='string'||!new RegExp('^'+base+'/sessions/[a-f0-9]{32}/'+(item.kind==='import'?'imports':'discard')+'$').test(item.path)||fields!=='operation_id')throw new Error('Invalid session command');
                    }else throw new Error('Invalid kind');
                }
                record=/** @type {import('../docs/graphic-local-editor').LocalImageRecord} */(/** @type {unknown} */(value));
            }catch{storageBlocked=true;say('storage');}
        }
        function stop(){stream?.close();stream=null;if(timer!==undefined)view.clearTimeout(timer);timer=undefined;}
        /** @param {unknown} value @returns {import('../docs/graphic-local-editor').LocalImageReceipt} */
        function receipt(value){
            const pending=record.pending;
            if(!pending||!object(value)||value.success!==true||value.operation_id!==pending.operation_id||value.kind!==pending.kind||typeof value.state!=='string'||!kinds[pending.kind].has(value.state)||!Number.isSafeInteger(value.revision)||Number(value.revision)<1||!program(value.program)||(value.error!==null&&(!object(value.error)||typeof value.error.code!=='string'||typeof value.error.message!=='string'))||(value.session_id!==null&&!identity(value.session_id))||(value.version_id!==null&&!identity(value.version_id))||(value.state==='opened'&&!identity(value.session_id))||(value.state==='imported'&&!identity(value.version_id)))throw new Error('Invalid native image receipt');
            return /** @type {import('../docs/graphic-local-editor').LocalImageReceipt} */(/** @type {unknown} */(value));
        }
        /** @param {unknown} value */
        function accept(value){
            const item=receipt(value);if(item.revision<revision)return null;
            revision=item.revision;selectedProgram=item.program;
            if(!terminal.has(item.state)){say(item.state);controls();return item;}
            const pending=record.pending;if(!pending)return item;
            if(item.state==='uncertain'&&(item.kind==='import'||item.kind==='discard')){stop();notAdmitted=true;say('unconfirmed');controls();return item;}
            const sessions={...record.sessions};
            if((item.state==='opened'||item.state==='uncertain'&&item.kind==='open')&&item.session_id)sessions[pending.graphic_id]=item.session_id;
            if(item.state==='imported'||item.state==='discarded')delete sessions[pending.graphic_id];
            stop();notAdmitted=false;
            if(!persist({pending:null,sessions}))return item;
            const errorKey=item.error?.code==='program_changed'?'programChanged':item.error&&['conflict','source_changed','executable_changed','binding_changed','graphic_changed'].includes(item.error.code)?'changed':item.error?.code==='unchanged'?'unchanged':item.state==='selected'?'source':item.state==='uncertain'?'unconfirmed':item.state;
            say(errorKey);controls();
            if(item.state==='imported')changed();
            if(item.state==='selected'&&item.operation_id===openAfterSelection){
                openAfterSelection='';
                void Promise.resolve().then(()=>{if(!disposed&&box.open&&!busy&&!record.pending)void run('open');});
            }
            return item;
        }
        function observe(){
            if(!record.pending||disposed||!box.open||notAdmitted)return;
            stop();
            const source=new view.EventSource(base+'/operations/'+record.pending.operation_id+'/events');stream=source;
            source.addEventListener('progress',event=>{if(disposed||stream!==source||!record.pending)return;try{accept(JSON.parse((/** @type {MessageEvent<string>} */(event)).data));}catch{stop();say('unconfirmed');controls();}});
            source.addEventListener('revoked',()=>{if(stream!==source)return;stop();available=false;say('unavailable');controls();});
            source.onerror=()=>{if(stream!==source)return;stop();say('unconfirmed');controls();};
            timer=view.setTimeout(()=>{stop();say('unconfirmed');controls();},10*60*1000);controls();
        }
        async function check(){
            if(!record.pending||busy||!available||storageBlocked||disposed)return;
            busy=true;notAdmitted=false;stop();say('loading');controls();
            try{accept(await api.request(base+'/operations/'+record.pending.operation_id));if(record.pending)observe();}
            catch(error){notAdmitted=object(error)&&error.status===404;say('unconfirmed');}
            finally{busy=false;controls();}
        }
        /** @param {import('../docs/graphic-local-editor').LocalImageCommand} command */
        async function send(command){
            if(busy||!available||storageBlocked||disposed)return null;
            if(!persist({...record,pending:command}))return null;
            revision=0;busy=true;notAdmitted=false;say(command.kind==='selection'?'selecting':command.kind==='open'?'opening':command.kind==='discard'?'discarding':'importing');controls();
            try{const result=accept(await api.request(command.path,{method:'POST',json:command.body}));if(record.pending)observe();return result;}
            catch(error){
                if(object(error)&&error.uncertain===false&&typeof error.status==='number'&&error.status>=400&&error.status<500){
                    if(persist({...record,pending:null}))say(['conflict','state'].includes(String(error.code))?'changed':['forbidden','role_forbidden','sign_in_required','disabled'].includes(String(error.code))?'unavailable':'failed');
                }else say('unconfirmed');
                return null;
            }
            finally{busy=false;controls();}
        }
        /** @param {import('../docs/graphic-local-editor').LocalImageKind} kind */
        async function run(kind){
            if(!selected||record.pending||busy||!available||storageBlocked||disposed)return;
            const operation_id=api.operationId(),selection=selected,session=record.sessions[selection.graphic_id];
            if((kind==='import'||kind==='discard')&&!session){say('missingSession');return;}
            const path=base+(kind==='selection'?'/program-selections':kind==='open'?'/sessions':'/sessions/'+session+(kind==='import'?'/imports':'/discard'));
            const body=kind==='open'?{operation_id,graphic_id:selection.graphic_id,version_id:selection.version_id,expected_graphic_revision:selection.expected_graphic_revision,expected_source_version_id:selection.expected_source_version_id}:{operation_id};
            if(kind==='selection'&&!session)openAfterSelection=operation_id;
            await send({operation_id,kind,graphic_id:selection.graphic_id,path,body});
        }
        async function load(){
            const ticket=++generation;busy=true;available=false;say('loading');controls();
            try{
                const value=await api.request(base);
                if(disposed||ticket!==generation)return;
                if(!object(value)||value.success!==true||typeof value.available!=='boolean'||!program(value.program))throw new Error('Invalid local editor configuration');
                available=value.available;selectedProgram=value.program;
                say(!available?'localOnly':record.pending?'unconfirmed':selected&&record.sessions[selected.graphic_id]?'opened':'source');
            }catch{if(ticket===generation)say('unavailable');}
            finally{if(ticket===generation){busy=false;controls();if(record.pending&&available)void check();}}
        }
        listen(choose,'click',()=>{void run('selection');});listen(launch,'click',()=>{void run('open');});listen(upload,'click',()=>{void run('import');});
        listen(discard,'click',()=>{void run('discard');});
        listen(reconcile,'click',()=>{if(notAdmitted&&record.pending)void send(record.pending);else void check();});
        function close(){generation++;stop();busy=false;openAfterSelection='';if(box.open)box.close();}
        listen(el('close'),'click',close);listen(box,'close',()=>{if(box.open)return;generation++;stop();busy=false;openAfterSelection='';});
        listen(document,'i18n:changed',()=>{say(lastMessage);controls();});
        restore();controls();
        return Object.freeze({open(/** @type {import('../docs/graphic-local-editor').LocalImageSelection} */selection){if(disposed)return;selected={...selection};if(!box.open)box.showModal();void load();},close,dispose(){if(disposed)return;close();disposed=true;for(const cleanup of cleanups)cleanup();}});
    }
    root.ScriptNekoGraphicLocalEditor=Object.freeze({create});
})(/** @type {Window & typeof globalThis & {ScriptNekoGraphicLocalEditor?:import('../docs/graphic-local-editor').GraphicLocalEditorModule}} */(globalThis));
