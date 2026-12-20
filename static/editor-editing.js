/* Editing presentation owns neither durable intents nor the canonical selection. */
(function(root) {
'use strict';
/** @param {import('../docs/editor-editing.d.ts').EditingPorts} ports
 * @returns {import('../docs/editor-editing.d.ts').EditingController} */
function create(ports) {
    /** @typedef {import('../docs/editor-editing.d.ts').EditorEntry} Entry */
    /** @typedef {import('../docs/editor-editing.d.ts').EditingResult} Result */
    /** @typedef {import('../docs/editor-editing.d.ts').MetadataKind} Kind */
    /** @typedef {import('../docs/editor-editing.d.ts').MetadataChanges} Changes */
    /** @typedef {{entry:Readonly<Entry>,content:string,source:Document,frame:number,result?:Result,promise:Promise<boolean>}} Save */
    /** @typedef {{entry:Readonly<Entry>,changes:Changes,kind:Kind,frame:number,result?:Result,promise:Promise<Result>,locked?:boolean}} Metadata */
    const {document,drafts,view,t,toast}=ports,lifetime=ports.createLifetime();
    /** @type {Readonly<Entry>|null} */ let displayed=null;
    /** @type {Readonly<Entry>|null} */ let lockEntry=null;
    let frame=0,disposed=false;
    /** @type {Map<number,Save>} */ const saving=new Map();
    /** @type {Set<Save>} */ const saves=new Set();
    /** @type {Map<string,Metadata>} */ const writing=new Map();
    /** @type {Set<Metadata>} */ const metadataOutcomes=new Set();
    /** @type {Set<string>} */ const flushes=new Set();
    /** @type {Array<()=>void>} */ let errorActions=[];
    /** @type {(() => void)|null} */ let closeConflict=null;
    /** @type {(() => void)|null} */ let lockFocus=null;
    /** @type {Metadata|null} */ let metadataError=null;
    /** @type {{id:number,source:Document,frame:number}|null} */ let conflictReview=null;
    const target=()=>/** @type {HTMLTextAreaElement} */(document.getElementById('tgt-ta'));
    /** @param {Readonly<Entry>} entry */ const snapshot=entry=>Object.freeze({...entry});
    /** @param {{entry:Readonly<Entry>,frame:number}} observation */
    const presented=observation=>observation.frame===frame&&ports.selected()?.id===observation.entry.id;
    /** @param {Readonly<Entry>} entry */
    function advanceDisplayed(entry) {
        if(displayed?.id===entry.id&&displayed.revision<=entry.revision)displayed=snapshot(entry);
    }
    function clearError() {for(const release of errorActions)release();errorActions=[];document.getElementById('entry-write-error')?.remove();}
    /** @param {Readonly<Entry>} entry @param {boolean} [restored] */
    function bind(entry,restored=false) {
        if(!restored||displayed?.id!==entry.id){++frame;closeConflict?.();conflictReview=null;metadataError=null;}
        displayed=snapshot(entry);clearError();
        if(restored&&metadataError&&presented(metadataError))paintError(metadataError);
    }
    function capture() {
        if(!ports.canEdit)return;
        const ta=target();if(!ta||!displayed)return;
        // Canonical receipts may have settled while suspended. Compare against
        // that row before interpreting a surviving dirty CSS marker as a new edit.
        const entry=ports.findEntry(displayed.id)||displayed;
        if(ta.classList.contains('dirty')&&(ta.value!==(entry.target_text||'')||drafts.get(entry.id)))drafts.edit(entry,ta.value);
    }
    function input() {
        if(!lifetime.current()||!ports.canEdit)return;
        const entry=ports.selected();if(!entry)return;
        view.input();ports.input(entry,target().value,flush);
        if(!drafts.durable()){
            const indicator=document.getElementById('save-indicator');if(indicator)indicator.textContent=t('review.storageUnavailable');
        }
    }
    /** @param {number} id @param {string} content */
    function prepare(id,content) {
        const entry=ports.selected();if(!lifetime.current()||!ports.canEdit||!entry||entry.id!==id||entry.is_locked)return false;
        ports.cancelAutosave();if(!drafts.edit(entry,content))return false;view.input(content);return true;
    }
    /** @param {Readonly<Entry>} entry */
    function acceptOne(entry) {
        const row=ports.findEntry(entry.id),draft=drafts.get(entry.id);
        const known=Math.max(row?.revision??-1,draft?.revision??-1,draft?.remote?.revision??-1);
        if(entry.revision<known)return false;
        drafts.remote(snapshot(entry));ports.accept(entry);advanceDisplayed(entry);return true;
    }
    /** @param {ReadonlyArray<Readonly<Entry>>} entries */
    function accept(entries) {if(lifetime.current())capture();for(const entry of entries)acceptOne(entry);}
    /** Refresh a file snapshot without rebinding the selected entry or its writes.
     * @param {ReadonlyArray<Readonly<Entry>>} entries */
    function refresh(entries) {
        if(!lifetime.current())return;
        capture();const before=ports.selected();
        for(const entry of entries)acceptOne(entry);
        const after=ports.selected();
        if(before&&after&&before.id===after.id&&after.revision>before.revision) {
            view.remote(after,!!drafts.get(after.id));ports.refreshOverlay();
        }
    }
    /** @param {Readonly<Entry>} entry */
    function remote(entry) {
        const row=ports.findEntry(entry.id),draft=drafts.get(entry.id);
        const known=Math.max(row?.revision??-1,draft?.revision??-1,draft?.remote?.revision??-1);
        if(!row||!Number.isInteger(entry.revision)||entry.revision<=known)return;
        if(draft){drafts.remote(snapshot(entry));return;}
        ports.accept(entry);advanceDisplayed(entry);
        if(lifetime.current()&&ports.selected()?.id===entry.id){view.remote(entry);ports.refreshOverlay();}
    }
    function refreshOverlay() {
        const field=ports.overlayTarget();if(!field||field.dataset.entryId!==String(ports.selected()?.id))return;
        field.dataset.dirty=drafts.get(Number(field.dataset.entryId))?'1':'0';ports.refreshOverlay();
    }
    /** @param {number} id @param {Readonly<Entry>} current @param {Document} [source] */
    function conflict(id,current,source=document) {
        const draft=drafts.get(id);if(!draft)return;
        const known=draft.remote;
        if(!known||current.revision>=known.revision)drafts.remote(snapshot(current));
        if(!lifetime.current()||ports.selected()?.id!==id)return;
        const reviewed=drafts.get(id);if(!reviewed?.remote)return;
        const remote=snapshot(reviewed.remote),content=reviewed.content;
        const doc=source.defaultView&&!source.defaultView.closed?source:document;
        closeConflict?.();
        conflictReview={id,source:doc,frame};
        const dialog=doc.createElement('dialog');dialog.id='edit-conflict-dialog';dialog.className='edit-conflict-dialog';
        const title=doc.createElement('h3');title.textContent=t('editing.conflictTitle',{key:remote.unit_id||id});title.id='edit-conflict-title';
        title.setAttribute('data-i18n','editing.conflictTitle');title.setAttribute('data-i18n-values',JSON.stringify({key:remote.unit_id||id}));
        dialog.setAttribute('aria-labelledby',title.id);dialog.append(title);
        const ownFrame=frame;
        /** @type {Array<()=>void>} */ const resources=[];
        const focus=()=>{
            if(!lifetime.current()||frame!==ownFrame||ports.selected()?.id!==id)return;
            const field=/** @type {HTMLTextAreaElement|null} */(doc.getElementById('ov-tgt'));
            (field?.dataset.entryId===String(id)?field:target())?.focus({preventScroll:true});
        };
        let closed=false;
        const close=(restore=false)=>{
            if(closed)return;closed=true;
            for(const release of resources)release();
            if(dialog.open)dialog.close();dialog.remove();if(closeConflict===releaseDialog)closeConflict=null;
            if(restore){conflictReview=null;focus();}
        };
        const releaseDialog=()=>close();closeConflict=releaseDialog;
        resources.push(lifetime.own(releaseDialog));
        resources.push(lifetime.listen(dialog,'cancel',event=>{event.preventDefault();close(true);}));
        const versions=doc.createElement('div');versions.className='sn-conflict-versions';dialog.append(versions);
        for(const [key,value] of [['editing.localDraft',content],['editing.serverVersion',remote.target_text||'']]) {
            const heading=doc.createElement('p'),text=doc.createElement('pre');heading.textContent=t(key);heading.setAttribute('data-i18n',key);text.textContent=value;const version=doc.createElement('section');version.className='sn-conflict-version';version.dataset.version=key==='editing.localDraft'?'local':'server';version.append(heading,text);versions.append(version);
        }
        /** @param {boolean} useLocal */
        const choose=async(useLocal)=>{
            if(closed||!lifetime.current()||ownFrame!==frame||ports.selected()?.id!==id)return;
            const latest=drafts.get(id);
            // A decision only authorizes the versions actually displayed.
            // A newer remote event or local edit requires another review.
            if(latest?.remote&&(latest.remote.revision!==remote.revision||latest.remote.target_text!==remote.target_text||latest.content!==content)) {
                conflict(id,latest.remote,doc);return;
            }
            const resolved=drafts.resolve(id,useLocal);
            if(!resolved){toast(t(drafts.durable()?'editing.savePending':'review.storageUnavailable'),'err');return;}
            ports.accept(resolved);advanceDisplayed(resolved);close(true);
            if(useLocal) {
                const retained=drafts.get(id);if(retained&&await save(id,retained.content,resolved,doc))refreshOverlay();
            } else {
                target().classList.remove('dirty');ports.refreshView();refreshOverlay();focus();
            }
        };
        /** @type {Array<[string,()=>void]>} */ const actions=[
            ['editing.keepDraft',()=>{void choose(true);}],
            ['editing.loadServer',()=>{void choose(false);}],['editing.continueEditing',()=>close(true)]
        ];
        const footer=doc.createElement('div');footer.className='sn-dialog-actions';dialog.append(footer);
        for(const [key,action] of actions) {
            const button=doc.createElement('button');button.textContent=t(key);button.setAttribute('data-i18n',key);button.className=key==='editing.keepDraft'?'btn btn-primary':'btn btn-secondary';footer.append(button);
            resources.push(lifetime.listen(button,'click',action));
        }
        resources.push(lifetime.listen(document,'i18n:changed',()=>{
            title.textContent=t('editing.conflictTitle',{key:remote.unit_id||id});
            dialog.querySelectorAll('[data-i18n]').forEach(node=>{
                const key=node.getAttribute('data-i18n');if(key&&node!==title)node.textContent=t(key);
            });
        }));
        doc.body.append(dialog);dialog.showModal();/** @type {HTMLButtonElement} */(footer.lastElementChild).focus();
    }
    /** @param {Save} observation */
    function observeSave(observation) {
        if(!lifetime.current()||!observation.result)return;
        saves.delete(observation);const {entry,content,result,source}=observation;
        if(result.success) {
            ports.changed();
            if(presented(observation)&&!drafts.get(entry.id)) {
                view.saved(entry.id,content);refreshOverlay();
            }
            const remaining=drafts.get(entry.id);
            if(remaining&&!remaining.remote&&!remaining.request&&!drafts.pending.has(entry.id)) {
                const current=lifetime.ticket(),next=remaining.content;
                queueMicrotask(()=>{if(current()&&drafts.get(entry.id)?.content===next)void save(entry.id,next,entry,source);});
            }
        } else if(presented(observation)) {
            view.failed(entry.id);
            if(result.code==='conflict'&&result.current) {
                if(drafts.get(entry.id)?.revision!==result.current.revision)conflict(entry.id,result.current,source);
            } else {
                const indicator=document.getElementById('save-indicator');
                const error=['network_error','timeout','aborted'].includes(result.code||'')?t('common.networkError'):result.error;
                if(indicator&&ports.canEdit&&drafts.get(entry.id)) {
                    const retry=document.createElement('button');
                    retry.type='button';retry.className='btn-editor';retry.textContent=t('editor.groupRetry');
                    retry.onclick=()=>{
                        if(!lifetime.current()||ports.selected()?.id!==entry.id)return;
                        const draft=drafts.get(entry.id);
                        if(!draft||draft.content!==target().value)return;
                        retry.disabled=true;
                        void save(entry.id,draft.content,entry,source);
                    };
                    indicator.replaceChildren(t('editor.retryWrite')+(error?' '+error:''),retry);
                } else toast(t('editing.saveFailed')+(error?' '+error:''),'err');
            }
        }
    }
    /** @param {number} id @param {string} content @param {Readonly<Entry>|null} [entry] @param {Document} [source] */
    async function save(id,content,entry=null,source=document) {
        if(!lifetime.current()||!ports.canEdit)return false;
        const original=ports.findEntry(id)||entry;if(!original)return false;
        const pending=saving.get(id);
        if(pending){drafts.edit(original,content);return pending.promise;}
        /** @type {Save} */ const observation={entry:snapshot(original),content,source,frame,promise:Promise.resolve(false)};
        saves.add(observation);saving.set(id,observation);
        observation.promise=(async()=>{
            let result;
            try {
                // A user can type (or pagehide can flush) while their status
                // command has committed but its HTTP ACK is still in flight.
                // Own that text intent now, then await the exact metadata
                // outcome before choosing the canonical revision to send.
                /** @type {Readonly<Entry>|null} */ let confirmed=null;
                let queued=false;
                for(;;) {
                    const waiting=[...writing.values()].filter(item=>item.entry.id===id);
                    if(!waiting.length)break;
                    if(!queued) {
                        if(!drafts.edit(original,content)){result={success:false,code:'invalid_identity',error:'Draft identity is unavailable'};break;}
                        if(presented(observation)&&target()?.value!==content)view.input(content);
                    }
                    queued=true;
                    const outcomes=await Promise.all(waiting.map(item=>item.promise));
                    const blocked=outcomes.find(outcome=>!outcome.success);
                    if(blocked){result=blocked;break;}
                    for(const outcome of outcomes) {
                        const received=outcome.entries?.[0];
                        if(received&&(!confirmed||received.revision>confirmed.revision))confirmed=received;
                    }
                }
                if(!result) {
                    const row=ports.findEntry(id);
                    const canonical=confirmed&&(!row||row.revision<confirmed.revision)?confirmed:row||original;
                    observation.entry=snapshot(canonical);
                    observation.content=queued?drafts.get(id)?.content??content:content;
                    result=canonical.is_locked?{success:false,code:'locked',current:canonical,error:'Entry is locked'}
                        :await ports.save(canonical,observation.content);
                }
            } catch(error){result={success:false,uncertain:true,error:String(error)};}
            if(result.success&&result.entries?.[0]){ports.accept(result.entries[0]);advanceDisplayed(result.entries[0]);}
            observation.result=result;saving.delete(id);
            if(!disposed)observeSave(observation);
            return result.success&&!drafts.get(id);
        })();
        return observation.promise;
    }
    function flush() {
        if(!ports.canEdit)return;
        ports.cancelAutosave();const entry=ports.selected(),ta=target();
        if(!lifetime.current()||!entry||!ta?.classList.contains('dirty'))return;
        view.warnTags(entry.source_text||'',ta.value);
        const key=JSON.stringify([entry.id,ta.value]);if(flushes.has(key))return;
        flushes.add(key);void save(entry.id,ta.value).finally(()=>flushes.delete(key));
    }
    /** @param {Metadata} observation */
    function observeMetadata(observation) {
        if(!lifetime.current()||!observation.result)return;
        metadataOutcomes.delete(observation);if(!presented(observation))return;
        const {entry,changes,kind,result}=observation;
        const received=result.success?result.entries?.[0]:result.current;
        if(received&&received.revision<(ports.findEntry(entry.id)?.revision??-1)) {
            // The receipt still settles its own recovery action even when a
            // later remote command has superseded its entry contents.
            if(result.success&&metadataError?.entry.id===entry.id&&metadataError.kind===kind) {
                metadataError=null;clearError();
            }
            return;
        }
        metadataError=result.success?null:observation;
        if(result.success||result.current)ports.refreshView();clearError();
        if(metadataError)paintError(metadataError);
        if(observation.locked!==undefined)toast(result.success?t(observation.locked?'editing.locked':'editing.unlocked'):result.error||t('common.error'),result.success?'ok':'err');
    }
    /** @param {Metadata} observation */
    function paintError(observation) {
        const {entry,changes,kind,result}=observation;if(!result||!lifetime.current())return;
        const error=document.createElement('div');error.id='entry-write-error';error.setAttribute('role','status');error.textContent=result.error||t('common.error');
        if(result.uncertain||result.code==='pending_command'||!result.code) {
            const button=document.createElement('button');button.className='btn-editor';button.textContent=t('editor.groupRetry');
            errorActions.push(lifetime.listen(button,'click',()=>{button.disabled=true;void writeMetadata(entry,changes,kind,true);}));error.append(button);
        }
        document.getElementById('dialogue-view')?.before(error);
    }
    /** @param {Readonly<Entry>} entry @param {Changes} changes @param {Kind} kind @param {boolean} [retry] @param {boolean} [locked] */
    async function writeMetadata(entry,changes,kind,retry=false,locked) {
        if(!lifetime.current())return {success:false,code:'inactive'};
        if(!ports.canEdit)return {success:false,code:'role_forbidden'};
        const key=`${entry.id}:${kind}`;if(writing.has(key))return {success:false,code:'busy'};
        /** @type {Metadata} */ const observation={entry:snapshot(entry),changes:Object.freeze({...changes}),kind,frame,locked,promise:Promise.resolve({success:false})};
        writing.set(key,observation);metadataOutcomes.add(observation);
        observation.promise=(async()=>{
            let result;
            try {result=await(retry?ports.metadata.retry(entry,kind):ports.metadata.update(entry,changes,kind));}
            catch(error){result={success:false,uncertain:true,error:String(error)};}
            writing.delete(key);
            if(lifetime.current()&&presented(observation))capture();
            const received=result.success?result.entries?.[0]:result.current;
            // An explicit retry may refer to an older persisted command whose
            // original base is no longer this observed entry. Keep that case
            // conservative; only the first validated own receipt can rebase.
            const confirmation=!retry&&result.success?drafts.confirmMetadata(observation.entry,result):null;
            if(confirmation&&!confirmation.success)result={...confirmation,current:received};
            if(received)acceptOne(received);
            observation.result=result;if(!disposed)observeMetadata(observation);return result;
        })();
        return observation.promise;
    }
    /** @param {Readonly<Entry>} entry @param {boolean} locked @param {string} note */
    async function lock(entry,locked,note) {await writeMetadata(entry,{is_locked:locked,lock_note:note},'lock',false,locked);}
    function toggleLock() {
        if(!lifetime.current()||!ports.canEdit)return;const entry=ports.selected();if(!entry)return;
        if(entry.is_locked){void lock(entry,false,'');return;}
        lockEntry=snapshot(entry);
        const input=/** @type {HTMLTextAreaElement} */(document.getElementById('lock-note-input'));
        input.value='';document.getElementById('lock-note-modal')?.classList.add('show');lockFocus?.();
        lockFocus=lifetime.timeout(()=>{lockFocus=null;input.focus();},50);
    }
    function closeLockModal() {lockFocus?.();lockFocus=null;lockEntry=null;document.getElementById('lock-note-modal')?.classList.remove('show');}
    async function confirmLock() {
        if(!lifetime.current()||!ports.canEdit||!lockEntry)return;
        const entry=lockEntry,note=/** @type {HTMLTextAreaElement} */(document.getElementById('lock-note-input')).value.trim();
        closeLockModal();await lock(entry,true,note);
    }
    return Object.freeze({bind,capture,prepare,input,flush,save,conflict,remote,accept,refresh,writeMetadata,toggleLock,closeLockModal,confirmLock,
        suspend(){lifetime.suspend();errorActions=[];lockFocus=null;},
        resume(){
            lifetime.resume();
            if(metadataError&&presented(metadataError)){clearError();paintError(metadataError);}
            for(const observation of [...saves])observeSave(observation);for(const observation of [...metadataOutcomes])observeMetadata(observation);
            const review=conflictReview,remote=review&&drafts.get(review.id)?.remote;
            if(review&&remote&&review.frame===frame)conflict(review.id,remote,review.source);
        },
        dispose(){disposed=true;lifetime.dispose();saves.clear();metadataOutcomes.clear();errorActions=[];lockFocus=null;closeLockModal();}
    });
}
if(typeof module!=='undefined')module.exports={create};
else Object.assign(root,{ScriptNekoEditorEditing:Object.freeze({create})});
})(globalThis);
