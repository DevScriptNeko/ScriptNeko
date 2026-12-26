/* One chosen ZIP read per editor; suspended views retain its exact destination. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-download.d.ts').DownloadPorts} ports
     * @returns {import('../docs/editor-download.d.ts').DownloadController} */
    function create(ports) {
        const {document,window,t,toast}=ports, lifetime=ports.createLifetime();
        const modal=document.getElementById('editor-download-choice');
        const status=document.getElementById('editor-download-status');
        const choices=Array.from(modal?.querySelectorAll('button[data-editor-export-kind]')||[]);
        /** @typedef {{blob:Blob,error?:never}|{error:string,blob?:never}} Result */
        /** @typedef {{kind:'output'|'edited'|'ocr',generation:number,choice:HTMLButtonElement,controller:AbortController,promise:Promise<Result>,result?:Result,button:HTMLButtonElement|null,html:string,labelKey:string|null,disabled:boolean,focusHost:HTMLElement|null,tabIndex:string|null,heldFocus:boolean}} Read */
        /** @type {Read|null} */ let pending=null;
        /** @type {Read|null} */ let outcome=null;
        let disposed=false, choiceOpen=false, generation=0;
        function closeChoice(restoreFocus=true) {
            if(!choiceOpen)return;
            choiceOpen=false;generation++;modal?.classList.remove('active');modal?.setAttribute('aria-hidden','true');
            if(modal)modal.style.display='none';
            if(!restoreFocus)return;
            const button=document.getElementById('download-files-btn'),read=pending||outcome;
            if(button instanceof window.HTMLButtonElement&&!button.disabled)button.focus({preventScroll:true});
            else if(read?.focusHost){read.focusHost.tabIndex=-1;read.focusHost.focus({preventScroll:true});}
        }
        /** @param {Read} read */
        function paintBusy(read) {
            if(!lifetime.current())return;
            if(choiceOpen&&generation===read.generation){
                modal?.setAttribute('aria-busy','true');
                if(modal&&modal.contains(document.activeElement)){modal.tabIndex=-1;modal.focus({preventScroll:true});}
                choices.forEach(button=>{if(button instanceof window.HTMLButtonElement)button.disabled=true;});
            }
            if(read.button){
                read.button.disabled=true;delete read.button.dataset.i18n;
                const spinner=document.createElement('span');spinner.className='restart-spinner';
                const label=document.createElement('span');label.className='sr-only';label.dataset.i18n='editor.preparingFile';label.textContent=t('editor.preparingFile');
                read.button.replaceChildren(spinner,label);
            }
        }
        /** @param {Read} read @param {boolean} focus */
        function restore(read,focus) {
            if(read.button){
                read.button.disabled=read.disabled;
                if(read.labelKey){read.button.dataset.i18n=read.labelKey;read.button.textContent=t(read.labelKey);}
                else{
                    delete read.button.dataset.i18n;read.button.innerHTML=read.html;
                    for(const label of read.button.querySelectorAll('span[data-i18n]')){
                        const key=label.getAttribute('data-i18n');if(key)label.textContent=t(key);
                    }
                }
                if(focus&&read.heldFocus&&document.activeElement===read.focusHost&&read.button.getClientRects().length&&!read.button.closest('[inert]'))read.button.focus({preventScroll:true});
            }
            choices.forEach(button=>{if(button instanceof window.HTMLButtonElement)button.disabled=false;});
            modal?.removeAttribute('aria-busy');
            if(read.focusHost){
                if(read.tabIndex===null)read.focusHost.removeAttribute('tabindex');else read.focusHost.setAttribute('tabindex',read.tabIndex);
            }
        }
        /** @param {AbortController} controller @param {Read['kind']} kind @returns {Promise<Result>} */
        async function fetchZip(controller,kind) {
            try {
                const response=await ports.request(`/api/v1/projects/${encodeURIComponent(ports.projectId)}/exports/${kind}`,{
                    redirect:'error',signal:window.AbortSignal.any([controller.signal,window.AbortSignal.timeout(120000)])
                });
                if(!response.ok){
                    const value=/** @type {unknown} */ (await response.json().catch(()=>null));
                    const failure=value&&typeof value==='object'?/** @type {{error?:unknown,current?:{reason?:unknown,id?:unknown,first?:unknown,second?:unknown}}} */ (value):null;
                    if(kind==='ocr'){
                        if(response.status===404)return {error:t('ocr.noTranslations')};
                        if(response.status===409){
                            const reason=failure?.current?.reason;
                            if(reason==='ocr_id')return {error:t('ocr.invalidId')};
                            if(reason==='ocr_text')return {error:t('ocr.invalidText')};
                            if(reason==='ocr_spacing'){
                                const {first,second}=failure?.current??{};
                                const valid=[first,second].every(n=>typeof n==='number'&&Number.isInteger(n)&&n>=1&&n<=100000);
                                return {error:t('ocr.spacing')+(valid?' ('+first+', '+second+')':'')};
                            }
                            if(reason==='ocr_duplicate'){
                                const id=failure?.current?.id;
                                const suffix=typeof id==='string' && /^[a-f0-9]{12}$/.test(id)?' ('+id+')':'';
                                return {error:t('ocr.conflict')+suffix};
                            }
                        }
                        if(response.status===413)return {error:t('ocr.large')};
                        if(response.status===503)return {error:t('ocr.unavailable')};
                    }
                    return {error:typeof failure?.error==='string'?failure.error:t(response.status===404?'editor.downloadEmpty':'editor.downloadFailed')};
                }
                if(!(response.headers.get('Content-Type')||'').includes('application/zip'))return {error:t('editor.downloadFailed')};
                return {blob:await response.blob()};
            } catch {return {error:t('editor.downloadFailed')};}
        }
        /** @param {Read} read @param {Result} result */
        function finish(read,result) {
            if(!lifetime.current()||outcome!==read)return;
            outcome=null;
            const currentChoice=choiceOpen&&read.generation===generation;
            const dialogFocused=!!modal&&modal.contains(document.activeElement);
            try {
                if(result.error!==undefined){
                    if(currentChoice&&status)status.textContent=result.error;
                    else toast(result.error,'err');
                    return;
                }
                const url=window.URL.createObjectURL(result.blob), anchor=document.createElement('a');
                try {
                    anchor.href=url;anchor.download=`${ports.folder}_${read.kind}.zip`;document.body.append(anchor);anchor.click();
                } finally {
                    anchor.remove();
                    // WebKit can start reading the URL after click() returns.
                    // Release it on suspension or after the browser takes over.
                    const release=lifetime.own(()=>window.URL.revokeObjectURL(url));
                    lifetime.timeout(release,1000);
                }
                if(currentChoice)closeChoice(false);
                toast(t('editor.downloadReady',{name:anchor.download}),'ok');
            } catch {toast(t('editor.downloadFailed'),'err');}
            finally {
                restore(read,true);
                if(currentChoice&&dialogFocused){
                    if(choiceOpen)read.choice.focus({preventScroll:true});
                    else if(read.button?.getClientRects().length)read.button.focus({preventScroll:true});
                }
            }
        }
        /** @param {HTMLButtonElement} choice */
        async function choose(choice) {
            if(!lifetime.current()||!choiceOpen||pending||outcome||!choices.includes(choice))return;
            const kind=choice.dataset.editorExportKind;
            if(kind!=='output'&&kind!=='edited'&&kind!=='ocr')return;
            if(choice.hidden || (kind==='ocr'&&!ports.hasOcrFiles()))return;
            const button=document.getElementById('download-files-btn');
            const control=button instanceof window.HTMLButtonElement?button:null, focusHost=control?.parentElement||null;
            const controller=new window.AbortController(), current=lifetime.ticket();
            /** @type {Read} */ const read={kind,generation,choice,controller,button:control,html:control?.innerHTML||'',labelKey:control?.dataset.i18n||null,disabled:control?.disabled||false,
                focusHost,tabIndex:focusHost?.getAttribute('tabindex')??null,heldFocus:document.activeElement===choice,
                promise:Promise.resolve({error:''})};
            pending=read;if(status)status.textContent=t('editor.downloadPreparing');paintBusy(read);
            read.promise=fetchZip(controller,kind).then(result=>{
                if(pending===read)pending=null;
                if(!disposed){read.result=result;outcome=read;}
                return result;
            });
            const result=await read.promise;if(current())finish(read,result);
        }
        async function download() {
            if(!lifetime.current()||pending||outcome||!modal||!choices.length)return;
            const ocr=modal.querySelector('[data-editor-export-kind="ocr"]');
            if(ocr instanceof window.HTMLButtonElement)ocr.hidden=!ports.hasOcrFiles();
            if(status)status.textContent='';generation++;choiceOpen=true;
            modal.removeAttribute('aria-busy');modal.setAttribute('aria-hidden','false');modal.classList.add('active');
            modal.style.display='flex';
            const close=modal.querySelector('button[data-editor-export-close]');
            if(close instanceof window.HTMLButtonElement)close.focus({preventScroll:true});
        }
        /** @param {MouseEvent} event */
        function click(event) {
            const target=event.target instanceof window.Element?event.target:null;
            if(target===modal||target?.closest('[data-editor-export-close]')){closeChoice();return;}
            const choice=target?.closest('button[data-editor-export-kind]');
            if(choice instanceof window.HTMLButtonElement)void choose(choice);
        }
        /** @param {KeyboardEvent} event */
        function keydown(event) {
            if(!choiceOpen||!modal)return;
            if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeChoice();return;}
            if(event.key!=='Tab')return;
            const buttons=Array.from(modal.querySelectorAll('button')).filter(button=>!button.disabled&&button.getClientRects().length);
            const first=buttons[0],last=buttons[buttons.length-1];
            if(event.shiftKey&&(document.activeElement===first||document.activeElement===modal)){event.preventDefault();last?.focus();}
            else if(!event.shiftKey&&(document.activeElement===last||document.activeElement===modal)){event.preventDefault();first?.focus();}
        }
        modal?.addEventListener('click',click);document.addEventListener('keydown',keydown,true);
        function suspend() {const read=pending||outcome;closeChoice(false);lifetime.suspend();if(read)restore(read,false);}
        function resume() {
            if(lifetime.current())return;lifetime.resume();const read=pending||outcome;if(!read)return;
            paintBusy(read);const current=lifetime.ticket();
            if(read.result)finish(read,read.result);
            else void read.promise.then(result=>{if(current())finish(read,result);});
        }
        function dispose() {
            if(disposed)return;disposed=true;closeChoice(false);lifetime.dispose();const read=pending||outcome;
            if(read){read.controller.abort();restore(read,false);}pending=null;outcome=null;
            modal?.removeEventListener('click',click);document.removeEventListener('keydown',keydown,true);
        }
        return Object.freeze({download,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoEditorDownload:Object.freeze({create})});
})(globalThis);
