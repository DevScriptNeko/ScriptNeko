/* Entry rendering and transient effects; no command or selection authority. */
(function(root) {
'use strict';
/** @param {import('../docs/editor-editing.d.ts').EntryViewPorts} ports
 * @returns {import('../docs/editor-editing.d.ts').EntryView} */
function create(ports) {
    const {document,t,esc}=ports,lifetime=ports.createLifetime();
    let shownId=0;
    /** @type {Readonly<import('../docs/editor-editing.d.ts').EditorEntry>|null} */ let shownEntry=null;
    /** @type {string|null} */ let queueFile=null;
    let indicatorKey='',indicatorClass='';
    /** @type {Array<{key:string;tag:string}>} */ let warningIssues=[];
    /** @type {(() => void)|null} */ let warning=null;
    /** @type {(() => void)|null} */ let flash=null;
    /** @param {string} id */ function element(id) {
        const node=document.getElementById(id);if(!node)throw new Error('Missing entry control: '+id);return node;
    }
    const target=()=>/** @type {HTMLTextAreaElement} */(element('tgt-ta'));
    /** @param {string} key @param {string} className */ function indicator(key,className) {
        indicatorKey=key;indicatorClass=className;
        const node=element('save-indicator');node.textContent=key?t(key):'';node.className='save-indicator'+className;
    }
    /** @param {Readonly<import('../docs/editor-editing.d.ts').EditorEntry>} entry
     * @param {boolean} [fromRemote] */
    function metadata(entry,fromRemote=false) {
        const sameSource=fromRemote&&shownEntry?.id===entry.id&&shownEntry?.document_id===entry.document_id&&
            shownEntry?.unit_id===entry.unit_id&&shownEntry?.source_text===entry.source_text;
        const contexts=Object.hasOwn(entry,'speaker_contexts')?entry.speaker_contexts
            :(sameSource?shownEntry?.speaker_contexts:null);
        const displayLabel=Object.hasOwn(entry,'speaker_display_label')?entry.speaker_display_label
            :(sameSource&&shownEntry?.speaker===entry.speaker?shownEntry?.speaker_display_label:null);
        shownEntry=Object.freeze({...entry,speaker_contexts:contexts,speaker_display_label:displayLabel});
        element('meta-key').textContent=entry.unit_id||'---';
        const editedBy=entry.editor_name||(entry.last_edited_ip?t('editor.guest'):null);
        const ipSuffix=entry.last_edited_ip?` (${entry.last_edited_ip})`:'';
        element('meta-last-edited').textContent=editedBy
            ?`${t('editor.lastEditedBy')} ${editedBy}${ipSuffix} · ${ports.fmtDate(entry.last_modified)}`
            :entry.last_modified?`${t('editor.synced')} · ${ports.fmtDate(entry.last_modified)}`:'';
        const speaker=entry.speaker||'';
        const names=contexts?[...new Set(contexts.map(item=>item.speaker))]:[];
        const speakerLabel=element('dlg-speaker');
        speakerLabel.textContent=(speaker&&displayLabel)||speaker||names.join(' · ')||'---';
        if(speaker&&displayLabel&&displayLabel!==speaker) {
            speakerLabel.title=speaker;
        } else if(!speaker&&contexts&&names.length>1) {
            speakerLabel.title=contexts.map(item=>item.speaker+' · '+item.event_sheet+' · '+item.consumer).join('\n');
        } else {
            speakerLabel.removeAttribute('title');
        }
        ports.renderAvatar(speaker);
        const lock=element('lock-btn');
        if(ports.isAdmin) {
            lock.style.display='';lock.textContent=entry.is_locked?'🔒':'🔓';lock.classList.toggle('locked',!!entry.is_locked);
        } else {lock.style.display=entry.is_locked?'':'none';lock.textContent='🔒';}
        target().readOnly=!ports.canEdit||!!entry.is_locked;
        element('lock-note-text').textContent=entry.lock_note||'';
        element('lock-note-bar').classList.toggle('show',!!entry.is_locked&&!!entry.lock_note);
    }
    /** @param {Readonly<import('../docs/editor-editing.d.ts').EditorEntry>} entry
     * @param {Readonly<import('../docs/editor-editing.d.ts').EntryViewContext>} context */
    function render(entry,context) {
        if(!lifetime.current())return;
        const previousId=shownId,previousValue=target().value;
        const start=target().selectionStart,end=target().selectionEnd,direction=target().selectionDirection;
        flash?.();flash=null;target().classList.remove('tgt-live-flash');shownId=entry.id;
        navigation(context);
        source(entry);ports.inlineGlossary(entry.source_text||'');
        target().value=context.draft??entry.target_text??'';
        target().classList.remove('dirty','saved');if(context.draft!==null)target().classList.add('dirty');
        if(previousId===entry.id&&target().value===previousValue)target().setSelectionRange(start,end,direction);
        indicator(context.durable?'':'review.storageUnavailable','');backdrop();counters();metadata(entry);ports.updatePipeline();
        queueFile=context.queue?(entry.file_key??null):null;
        const file=element('meta-file');file.textContent=queueFile?t('editor.fileLabel',{file:queueFile}):'';file.style.display=context.queue?'':'none';
    }
    /** @param {Readonly<Pick<import('../docs/editor-editing.d.ts').EntryViewContext,'index'|'total'>>} context */
    function navigation(context) {
        if(!lifetime.current())return;
        element('dlg-counter').textContent=`${context.index+1} / ${context.total}`;
        /** @type {HTMLButtonElement} */(element('btn-prev')).disabled=context.index===0;
        /** @type {HTMLButtonElement} */(element('btn-next')).disabled=context.index===context.total-1;
    }
    function counters() {
        if(!lifetime.current())return;
        const input=/** @type {HTMLInputElement|null} */(document.getElementById('char-limit-input'));
        const limit=parseInt(input?.value||'',10),tgtLen=[...target().value].length;
        const tgt=document.getElementById('tgt-char-count'),src=document.getElementById('src-char-count');
        /** @type {Array<[HTMLElement|null,number]>} */ const counts=[[tgt,tgtLen],[src,[...element('src-ta').innerText].length]];
        for(const [node,count] of counts){
            if(!node)continue;
            node.dataset.i18n='editor.characterCount';node.dataset.i18nValues=JSON.stringify({count});node.textContent=t('editor.characterCount',{count});
        }
        tgt?.classList.toggle('over',!isNaN(limit)&&limit>0&&tgtLen>limit);
    }
    function backdrop() {
        if(!lifetime.current())return;
        const ta=target(),bd=document.getElementById('tgt-backdrop');if(!bd)return;
        if(!ports.tagHighlight()){bd.innerHTML=esc(ta.value)+'\n';bd.scrollTop=ta.scrollTop;return;}
        let html='',last=0;const re=/(\{[^}]*\}|\[[^\]]*\])/g;
        for(const match of ta.value.matchAll(re)) {
            html+=esc(ta.value.slice(last,match.index));
            html+=`<span class="hl-tag ${match[0].startsWith('[')?'hl-tag-square':'hl-tag-curly'}">${esc(match[0])}</span>`;
            last=match.index+match[0].length;
        }
        bd.innerHTML=html+esc(ta.value.slice(last))+'\n';bd.scrollTop=ta.scrollTop;
    }
    /** @param {string} source @param {string} text */
    function warnTags(source,text) {
        if(!text||!lifetime.current())return false;
        const issues=[];
        for(const [open,close] of [['{','}'],['[',']']]) {
            if(!source.includes(open)&&!source.includes(close))continue;
            const opens=text.split(open).length-1,closes=text.split(close).length-1;
            if(opens!==closes)issues.push({key:opens>closes?'editor.unclosedTag':'editor.extraTag',tag:opens>closes?open:close});
        }
        const box=document.getElementById('tag-warn-box');
        if(issues.length&&box) {
            warningIssues=issues;paintTagWarning();box.classList.add('show');warning?.();
            warning=lifetime.timeout(()=>{warning=null;box.classList.remove('show');},3200);
        }
        return issues.length>0;
    }
    function paintTagWarning(){
        const box=document.getElementById('tag-warn-box');
        if(box)box.textContent=t('editor.tagWarning',{issues:warningIssues.map(issue=>t(issue.key,{tag:issue.tag})).join(', ')});
    }
    /** @param {Readonly<import('../docs/editor-editing.d.ts').EditorEntry>} entry */
    function source(entry) {if(lifetime.current()&&shownId===entry.id)element('src-ta').innerHTML=ports.renderSource(entry.source_text||'');}
    /** @param {string} [content] */
    function input(content) {
        if(!lifetime.current()||!ports.canEdit||target().readOnly)return;
        if(content!==undefined)target().value=content;
        target().classList.add('dirty');target().classList.remove('saved');indicator('editor.unsaved',' dirty');counters();backdrop();
    }
    /** @param {number} id @param {string} content */ function saved(id,content) {
        if(!lifetime.current()||shownId!==id||target().value!==content)return;
        target().classList.remove('dirty');target().classList.add('saved');indicator('common.saved',' saved');
    }
    /** @param {number} id */ function failed(id) {if(lifetime.current()&&shownId===id)indicator('editor.saveFailed',' dirty');}
    /** @param {Readonly<import('../docs/editor-editing.d.ts').EditorEntry>} entry @param {boolean} [preserveText] */
    function remote(entry,preserveText=false) {
        if(!lifetime.current()||shownId!==entry.id)return;
        if(shownEntry?.source_text!==entry.source_text) {
            source(entry);ports.inlineGlossary(entry.source_text||'');counters();
        }
        metadata(entry,true);ports.updatePipeline();
        const ta=target();if(preserveText||ta.classList.contains('dirty')||ta.value===(entry.target_text||''))return;
        ta.value=entry.target_text||'';saved(entry.id,ta.value);ta.classList.add('tgt-live-flash');flash?.();
        flash=lifetime.timeout(()=>{flash=null;ta.classList.remove('tgt-live-flash');},900);counters();backdrop();
    }
    function clearEffects() {warning=null;flash=null;document.getElementById('tag-warn-box')?.classList.remove('show');target().classList.remove('tgt-live-flash');}
    function mount() {
        lifetime.listen(document,'i18n:changed',()=>{
            if(shownEntry)metadata(shownEntry);counters();indicator(indicatorKey,indicatorClass);paintTagWarning();
            if(queueFile)element('meta-file').textContent=t('editor.fileLabel',{file:queueFile});
        });
        lifetime.listen(document,'keydown',event=>{
            const e=/** @type {KeyboardEvent} */(event);
            if(e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;
            if(document.documentElement.dataset.v3Tab&&document.documentElement.dataset.v3Tab!=='editor')return;
            if(document.querySelector('dialog[open]'))return;
            const gallery=document.getElementById('attach-gallery-modal');
            if(gallery&&gallery.style.display!=='none'&&gallery.style.display!=='') {
                if(e.key==='ArrowRight'){e.preventDefault();ports.galleryStep(1);}
                else if(e.key==='ArrowLeft'){e.preventDefault();ports.galleryStep(-1);}
                else if(e.key==='Escape')ports.closeGallery();
                return;
            }
            const active=/** @type {HTMLElement|null} */(document.activeElement),tag=active?.tagName||'';
            if(tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||active?.isContentEditable)return;
            if(e.key==='ArrowRight'){e.preventDefault();ports.next();}
            else if(e.key==='ArrowLeft'){e.preventDefault();ports.previous();}
        });
    }
    mount();
    return Object.freeze({render,navigation,remote,source,input,saved,failed,counters,backdrop,warnTags,
        suspend(){lifetime.suspend();clearEffects();},resume(){if(!lifetime.current()){lifetime.resume();mount();}},dispose(){lifetime.dispose();clearEffects();}});
}
if(typeof module!=='undefined')module.exports={create};
else Object.assign(root,{ScriptNekoEditorEntryView:Object.freeze({create})});
})(globalThis);
