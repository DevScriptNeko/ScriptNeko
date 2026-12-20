/* Project batch settings view. Host supplies state, transport and navigation. */
(function(root) {
/** @param {import('../docs/editor-batch.d.ts').BatchPorts} ports
 * @returns {import('../docs/editor-batch.d.ts').BatchController} */
function create(ports) {
'use strict';
const {document,window,t,confirm,getFiles,acceptEntries,refreshEntryView,refreshFiles}=ports;
const batchEdits=ports.client,lifetime=ports.createLifetime();
// The theme omits administrator controls for members and guests.
if(!document.getElementById('settings-pane-bulk'))return Object.freeze({
    restoreBatchCommands:()=>{},invalidateBatchPreviews:()=>{},previewBulkReplace:async()=>{},
    copySourceToTarget:async()=>{},applyBulkReplace:async()=>{},
    suspend:()=>lifetime.suspend(),resume:()=>lifetime.resume(),dispose:()=>lifetime.dispose()
});
/** @typedef {import('../docs/editor-batch.d.ts').BatchKind} Kind */
/** @typedef {import('../docs/editor-batch.d.ts').BatchResult} Result */
/** @typedef {{promise:Promise<Result>,result?:Result}} Apply */
/** @type {ReadonlyArray<Kind>} */ const kinds=['replace','copy-source'];
/** @type {Map<Kind,Apply>} */ const applying=new Map();
/** @type {Map<Kind,Apply>} */ const outcomes=new Map();
/** @type {Map<Kind,Array<()=>void>>} */ const actions=new Map();
let disposed=false;
/** @param {string} id */
function field(id) {const node=document.getElementById(id);if(!(node instanceof window.HTMLInputElement||node instanceof window.HTMLSelectElement))throw new Error('Missing batch field: '+id);return node;}
/** @param {string} id */ function checkbox(id) {return /** @type {HTMLInputElement} */ (field(id));}
/** @param {string} tag @param {string} className @param {string} [text] */
function groupNode(tag,className,text='') {const node=document.createElement(tag);node.className=className;node.textContent=text;return node;}
/** @param {Kind} kind */ function releaseActions(kind) {for(const release of actions.get(kind)||[])release();actions.set(kind,[]);}
/** @param {Kind} kind @param {EventTarget} target @param {()=>void} callback */
function action(kind,target,callback) {const current=lifetime.ticket();actions.get(kind)?.push(lifetime.listen(target,'click',()=>{if(current())callback();}));}

/** @type {Map<Kind,string>} */ const batchMessages = new Map();
/** @type {Map<Kind,Promise<Result>>} */ const batchPreviews = new Map();
const replaceInputs = ['bulk-find','bulk-replace','bulk-case-sensitive','bulk-whole-word','bulk-use-regex','bulk-scope','bulk-status'];

function restoreScope() {
    const select=/** @type {HTMLSelectElement} */ (field('bulk-scope'));
    if(!select)return;
    const selected=batchEdits.get('replace')?.command ? batchEdits.get('replace')?.options.document_id || '' : select.value;
    select.replaceChildren(new window.Option(t('editor.batchProject'),''));
    const files=getFiles().filter(file=>file.document_id);
    files.forEach((file,index)=>{
        const chars=Array.from(file.file_key),label=chars.length>32?chars.slice(0,12).join('')+'…'+chars.slice(-19).join(''):file.file_key;
        select.append(new window.Option(`${index+1}. ${label}`,file.document_id || ''));
    });
    // Never silently broaden a restored selection if its document disappeared.
    if(selected&&!files.some(file=>file.document_id===selected))select.append(new window.Option(t('editor.batchMissingFile'),selected));
    select.value=selected;
}
function renderScope() {
    const selected=field('bulk-scope').value;
    const note=document.getElementById('bulk-scope-note');
    if(note)note.textContent=selected ? getFiles().find(file=>file.document_id===selected)?.file_key || t('editor.batchMissingFile') : t('editor.batchProject');
}

/** @param {Kind} kind @returns {import('../docs/editor-batch.d.ts').BatchOptions} */
function batchOptions(kind) {
    return kind === 'copy-source' ? {only_empty:checkbox('copy-src-only-empty').checked} : {
        find_text:field('bulk-find').value,
        replace_with_text:field('bulk-replace').value,
        case_sensitive:checkbox('bulk-case-sensitive').checked,
        whole_word:checkbox('bulk-whole-word').checked,
        use_regex:checkbox('bulk-use-regex').checked,
        ...(field('bulk-scope').value?{document_id:field('bulk-scope').value}:{}),
        ...(field('bulk-status').value?{entry_status:field('bulk-status').value}:{})};
}
function restoreBatchCommands() {
    if(!lifetime.current())return;
    restoreScope();
    for (const kind of kinds) {
        const record=batchEdits.get(kind);
        if (record?.command) {
            /** @type {Partial<Record<keyof import('../docs/editor-batch.d.ts').BatchOptions,string>>} */
            const ids=kind==='replace'?{'find_text':'bulk-find','replace_with_text':'bulk-replace','case_sensitive':'bulk-case-sensitive','whole_word':'bulk-whole-word','use_regex':'bulk-use-regex','document_id':'bulk-scope','entry_status':'bulk-status'}:{only_empty:'copy-src-only-empty'};
            for (const [key,id] of Object.entries(ids)) {
                const input=field(id),value=record.options[/** @type {keyof import('../docs/editor-batch.d.ts').BatchOptions} */ (key)];
                if(typeof value==='boolean'&&input instanceof window.HTMLInputElement)input.checked=value;else input.value=String(value??'');
            }
        }
        renderBatch(kind);
    }
}
/** @param {Kind} kind */
function renderBatch(kind) {
    if(!lifetime.current())return;releaseActions(kind);
    const replace=kind==='replace',record=batchEdits.get(kind);
    const result=document.getElementById(replace?'bulk-result':'copy-src-result');
    if (!result) return;
    const busy=batchEdits.busy(kind)||batchPreviews.has(kind);
    const inputs=replace?replaceInputs:['copy-src-only-empty'];
    for(const id of inputs){const input=field(id);input.disabled=busy||!!record?.command;}
    if(replace){
        const regex=checkbox('bulk-use-regex').checked;
        field('bulk-whole-word').disabled=busy||!!record?.command||regex;
        const note=document.getElementById('bulk-regex-note');if(note)note.hidden=!regex;
        renderScope();
    }
    const previewButton=document.querySelector(`#settings-pane-bulk button[onclick="ScriptNekoEditor.actions.${replace?'previewBulkReplace()':'copySourceToTarget()'}"]`);
    if(previewButton instanceof window.HTMLButtonElement)previewButton.disabled=busy||!!record?.command;
    result.replaceChildren();result.setAttribute('role','status');
    const message=batchMessages.get(kind) || (record?.command?t('editor.batchPending'):'');
    if(message)result.append(groupNode('p','',message));
    if(!batchEdits.durable())result.append(groupNode('p','',t('commands.storageBlocked')));
    if(record?.command) {
        const discard=document.createElement('button');discard.className='btn-editor';discard.textContent=t('commands.discard');
        discard.classList.add('batch-discard');discard.disabled=busy;discard.style.whiteSpace='normal';
        action(kind,discard,async()=>{
            const before=batchEdits.get(kind);
            if(!await confirm(t('commands.discardConfirm')) || !lifetime.current() || before!==batchEdits.get(kind) || batchEdits.busy(kind))return;
            const removed=batchEdits.discard(kind);
            if(removed.success)batchMessages.delete(kind);
            else batchMessages.set(kind,t('commands.storageBlocked'));
            renderBatch(kind);
        });
        result.append(discard);
    }
    if(record?.plan) {
        const emptyOnly=!replace && checkbox('copy-src-only-empty').checked;
        result.append(groupNode('p','sn-batch-total',!record.plan.count ? t(emptyOnly?'editor.batchNoEmpty':'editor.batchNoResults') : t('editor.batchCount').replace('{n}',String(record.plan.count))));
        for(const row of record.plan.preview) {
            const item=groupNode('div','bulk-match-item');
            item.append(groupNode('div','bulk-match-file',`${row.file_key} · ${row.unit_id}${row.is_locked?' 🔒':''}`),
                groupNode('div','bulk-match-old','− '+row.old_text.slice(0,160)),
                groupNode('div','bulk-match-new','+ '+row.new_text.slice(0,160)));
            result.append(item);
        }
    }
    const apply=replace?document.getElementById('bulk-apply-btn'):document.createElement('button');
    if(!(apply instanceof window.HTMLButtonElement))return;
    if(!replace)apply.className='btn-editor btn-editor-primary';
    apply.textContent=record?.command?t('editor.groupRetry'):!replace && record?.plan?.count && !checkbox('copy-src-only-empty').checked ? t('editor.batchOverwrite').replace('{n}',String(record.plan.count)) : t('editor.apply');
    apply.disabled=busy;
    apply.style.display=record?.plan?.count?'':'none';
    if(!replace){action(kind,apply,()=>void applyBatch('copy-source'));result.append(apply);}
}
function invalidateBatchPreviews() {
    for(const kind of kinds) {
        batchEdits.invalidate(kind);batchMessages.delete(kind);
    }
}
function mount() {
    for(const kind of kinds)for(const id of kind==='replace'?replaceInputs:['copy-src-only-empty']) {
        const current=lifetime.ticket();lifetime.listen(field(id),'input',()=>{
            if(!current())return;batchEdits.invalidate(kind);batchMessages.delete(kind);renderBatch(kind);
        });
    }
}
/** @param {Kind} kind */
async function previewBatch(kind) {
    if(!lifetime.current()||batchPreviews.has(kind)||batchEdits.busy(kind))return;
    const current=lifetime.ticket(),promise=batchEdits.preview(kind,batchOptions(kind));
    batchPreviews.set(kind,promise);batchMessages.delete(kind);renderBatch(kind);
    const result=await promise;if(batchPreviews.get(kind)===promise)batchPreviews.delete(kind);
    if(!current())return;
    if(!result.success&&result.code!=='stale')batchMessages.set(kind,result.error||t('editor.batchPending'));
    renderBatch(kind);
    const feedback=document.getElementById(kind==='replace'?'bulk-result':'copy-src-result');
    if((result.success || result.code!=='stale') && feedback?.getClientRects?.().length)feedback.scrollIntoView({block:'nearest'});
}
function previewBulkReplace(){return previewBatch('replace');}
function copySourceToTarget(){return previewBatch('copy-source');}
function applyBulkReplace(){return applyBatch('replace');}
/** @param {Kind} kind @param {Apply} command @param {Result} result */
function finish(kind,command,result) {
    if(!lifetime.current()||outcomes.get(kind)!==command)return;outcomes.delete(kind);
    if(result.success) {
        refreshEntryView();refreshFiles();batchMessages.set(kind,t('editor.batchDone').replace('{n}',String(result.count)));
    } else batchMessages.set(kind,result.error||t('editor.batchPending'));
    renderBatch(kind);
}
/** @param {Kind} kind */
async function applyBatch(kind) {
    if(!lifetime.current()||batchEdits.busy(kind)||!batchEdits.get(kind)?.plan?.count)return;
    const before=batchEdits.get(kind);
    if(!before?.command&&!await confirm(t('editor.batchConfirm')))return;
    if(!lifetime.current() || before!==batchEdits.get(kind) || batchEdits.busy(kind))return;
    const current=lifetime.ticket();
    /** @type {Apply} */ const command={promise:batchEdits.apply(kind)};
    applying.set(kind,command);renderBatch(kind);
    command.promise=command.promise.then(result=>{
        command.result=result;applying.delete(kind);if(!disposed)outcomes.set(kind,command);
        if(result.success&&result.entries)acceptEntries(result.entries);return result;
    });
    const result=await command.promise;if(current())finish(kind,command,result);
}
function suspend() {invalidateBatchPreviews();batchPreviews.clear();lifetime.suspend();}
function resume() {
    if(lifetime.current())return;lifetime.resume();mount();restoreBatchCommands();const current=lifetime.ticket();
    for(const kind of kinds) {
        const command=applying.get(kind)||outcomes.get(kind);if(!command)continue;
        if(command.result)finish(kind,command,command.result);
        else void command.promise.then(result=>{if(current())finish(kind,command,result);});
    }
}
function dispose() {if(disposed)return;disposed=true;invalidateBatchPreviews();batchPreviews.clear();lifetime.dispose();outcomes.clear();for(const kind of kinds)releaseActions(kind);}
mount();
return Object.freeze({restoreBatchCommands,invalidateBatchPreviews,previewBulkReplace,copySourceToTarget,applyBulkReplace,suspend,resume,dispose});
}
Object.assign(root,{ScriptNekoBatchEditor:create});
})(globalThis);
