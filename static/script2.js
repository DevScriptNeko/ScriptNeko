// ==========================================
// SCRIPT2.JS - WIZARD I ZAAWANSOWANE FUNKCJE UI
// ==========================================

let wizardInputSelection=null,wizardInputSource=null,wizardInputNeedsChoice=false,wizardInputBusy=false,wizardInputVersion=0,wizardInputAbort=null;
let wizardTransferPhase="";
let wizardInputReading=false,wizardInputDragDepth=0,wizardInputDirectory=true;
let wizardLibraryPicker=null,wizardLibraryBusy=false,wizardLibraryCheck=0,wizardLibraryAvailable=false;
let wizardFileSource='library';
const wizardFileSources=['library','manual','ocr','luna'];
let wizardLunaOpening=false;
// Keep validation visible even when the middle of the wizard is scrolled.
function wizardFeedback(message = '', kind = 'error') {
    const target = document.getElementById('np-feedback');
    if (!target || !document.getElementById('new-project-wizard')?.classList.contains('active')) {
        if (message) projectListMessage(message);
        return;
    }
    target.dataset.kind = kind;
    target.setAttribute('role',kind === 'error' ? 'alert' : 'status');
    target.hidden = !message;
    target.textContent = message;
}
function revealWizardSection(target, block = 'nearest') {
    requestAnimationFrame(() => {
        if (target?.isConnected && !target.hidden) target.scrollIntoView({block, inline:'nearest'});
    });
}
function wizardContextProblem(kind, message, row) {
    const status = document.getElementById('np-'+kind+'-import-status');
    status.dataset.kind='error';
    status.textContent = message + (row > 0 ? ' ' + t('wizard.feedback.row',{row}) : '');
    revealWizardSection(status);
}
function wizardNoImportableFiles() {
    return wizardContentCounts && !wizardInputNeedsChoice && !currentWizardFolder &&
        !window.ScriptNekoGameAssets?.isEnabled() && !!wizardInputSource &&
        wizardImportKinds.every(kind => wizardContentCounts[kind]===0);
}
function wizardNameMissing() {
    const input=document.getElementById('np-name'),err=document.getElementById('np-name-error');
    input.setAttribute('aria-invalid','true');
    input.classList.add('input-error');
    err.textContent=t('wizard.needName');
    err.style.display='block';
    input.focus();
    revealWizardSection(err);
}
function wizardAutomationReview() {
    const summary=document.getElementById('np-mode-summary');
    const madman=wizardMode==='ai' && window.ScriptNekoAutomation?.isWizardMadman();
    const setup=document.getElementById('np-step-3');
    const help=setup.querySelector('.sn-wizard-intro p');
    setup.toggleAttribute('data-madman',!!madman);
    if(!madman && !help.hasAttribute('data-i18n')){
        help.setAttribute('data-i18n','v3.wizard.aiSetupHelp');
        help.textContent=t('v3.wizard.aiSetupHelp');
    }
    summary.toggleAttribute('data-automation',!!madman);
    if (!madman) {
        summary.textContent=t(wizardMode==='ai'?'v3.wizard.aiSummary':'v3.wizard.manualSummary');
        return;
    }
    const plan=document.querySelector('[data-wizard-automation-plan]');
    const value = key => plan.querySelector('[data-plan="'+key+'"]')?.value || '—';
    const automatic = document.querySelector('[data-wizard-automation-consent] input')?.checked;
    const limits={
        model:plan.querySelector('[data-plan=model]')?.value?.trim() || t('wizard.feedback.defaultModel'),
        cost:value('max_cost_micros'),calls:value('max_turns'),tokens:value('max_tokens'),
        online:t(plan.querySelector('[data-plan=enrich]')?.checked?'wizard.feedback.online':'wizard.feedback.offline')
    };
    help.removeAttribute('data-i18n');
    help.textContent=t('wizard.feedback.limits',limits);
    summary.textContent=t('wizard.feedback.plan',limits);
    if (wizardStage==='review' && !wizardFinalization && !wizardBusy) {
        const finish=document.getElementById('np-btn-finish');
        finish.textContent=t('wizard.feedback.createRun');
        finish.removeAttribute('data-i18n');
        finish.disabled ||= !automatic;
    }
}

function changeWizardFileSource(source) {
    wizardFeedback();
    if(!wizardFileSources.includes(source) || !wizardCanChooseInput())return;
    wizardFileSource=source;updateWizardUI();
}
function wizardRecordingSource(source=wizardFileSource) {
    return source==='ocr' || source==='luna';
}
function renderWizardFileSource() {
    const library=document.getElementById('np-game-library'),manual=document.getElementById('np-manual-source');
    if(!library || !manual)return;
    document.querySelector('.sn-project-wizard').dataset.fileSource=wizardFileSource;
    const pending=!!window.ScriptNekoGameAssets?.hasPending() && !currentWizardFolder;
    document.getElementById('np-game-assets')?.toggleAttribute('data-resume',pending);
    library.hidden=wizardFileSource!=='library' || (pending && !window.ScriptNekoGameAssets?.isBusy());manual.hidden=wizardFileSource!=='manual';
    for(const source of wizardFileSources){
        const active=wizardFileSource===source;
        document.getElementById('np-source-'+source)?.setAttribute('aria-pressed',String(active));
        if(!wizardRecordingSource(source))continue;
        document.getElementById('np-'+source+'-source').hidden=!active;
        const recording=document.getElementById('np-'+source+'-selection');
        const selected=active && (currentWizardFolder || wizardOCRSelection());
        recording.hidden=!selected;
        if(selected && currentWizardFolder){
            recording.textContent=t('wizard.uploadedFound').replace('{n}',uploadedProjectFiles.length);
        }else if(selected){
            const files=wizardInputSelection.files;
            const progress=wizardTransferPhase?t(wizardTransferPhase):'';
            recording.textContent=progress || (files.length===1 ? files[0].file.name : t('wizard.intake.selected',{count:files.length,ignored:0}));
        }else recording.textContent='';
    }
}
let wizardImportKinds=['dialogue','image'],wizardImportedGraphics=0,wizardImportedDialogueFiles=0,wizardScopeBusy=false;
function wizardCanChooseInput() {
    return wizardStage==='files' && !wizardOperationBusy() && !currentWizardFolder && !wizardFinalization && !window.ScriptNekoGameAssets?.hasPending();
}
function mountWizardGameLibrary() {
    if(wizardLibraryPicker || !window.ScriptNekoGameLibraryModule || !document.getElementById('np-game-library'))return;
    wizardLibraryPicker=window.ScriptNekoGameLibraryModule.mount({document,api:scriptNekoApi,EventSource:window.EventSource,
        translate:(key,values)=>t(key,values),onSelect:selectWizardLibraryGame,
        onVNLanguage:source=>{
            if(!wizardCanChooseInput() || wizardUploadIntent)throw new Error('gameAssets.selectionLocked');
            setWizardLanguagePair({source_locale:source,target_locale:document.getElementById('np-target-locale').value});
            saveWizardLanguageChoice();
        },
        onVNStart:()=>{
            if(wizardInputSelection || wizardInputSource || window.ScriptNekoGameAssets?.isEnabled())void clearWizardInputs();
            wizardFeedback();
            wizardFileSource='library';renderWizardFileSource();
        },
        onVerified:async()=>{
            if(!wizardCanChooseInput() || wizardMediaError || !window.ScriptNekoGameAssets.isEnabled())return;
            // Videos can only be deselected after the installation scan.
            // Keep Files open for the user to confirm this choice with Next.
            if(wizardVideoSelection?.library)return;
            const source=document.getElementById('np-source-locale').value;
            const locales=window.ScriptNekoGameAssets.selectedProfile()?.source_locales || [];
            if(wizardImportKinds.includes('dialogue') && locales.length && !locales.includes(source))return;
            await wizardNext();
        },
        onBusy:busy=>{wizardLibraryBusy=busy;updateWizardUI();}});
    window.ScriptNekoGameLibrary=wizardLibraryPicker;
}
async function refreshWizardGameLibrary() {
    mountWizardGameLibrary();
    const version=++wizardLibraryCheck,opening=wizardFoldersVersion;
    const button=document.getElementById('np-input-pick-library');button.hidden=true;wizardLibraryAvailable=false;
    if(!wizardLibraryPicker)return;
    try {
        const available=await wizardLibraryPicker.available();
        if(version===wizardLibraryCheck && opening===wizardFoldersVersion){
            wizardLibraryAvailable=available;
            if(!available && wizardFileSource==='library'){wizardFileSource='manual';renderWizardFileSource();}
            button.hidden=document.getElementById('np-game-library').dataset.inline==='true' || !available;
            if(!document.getElementById('np-input-picker').hidden)positionWizardInputPicker();
            updateWizardUI();
        }
    } catch(_) {if(version===wizardLibraryCheck)button.hidden=true;}
}
function openWizardGameLibrary() {
    if(!wizardCanChooseInput() || !wizardLibraryPicker)return;
    closeWizardInputPicker(true);
    Promise.resolve(wizardLibraryPicker.open()).catch(()=>wizardFeedback(t('gameLibrary.scanFailed')));
}
function openWizardVNFolder() {
    if(!wizardCanChooseInput() || wizardUploadIntent || !wizardLibraryAvailable || !wizardLibraryPicker)return;
    void wizardLibraryPicker.scanVNFolder();
}
async function selectWizardLibraryGame(selection) {
    if(!wizardCanChooseInput())throw Object.assign(new Error('gameAssets.selectionLocked'),{code:'gameAssets.selectionLocked'});
    wizardFileSource='library';renderWizardFileSource();
    const opening=wizardFoldersVersion,version=++wizardInputVersion;
    wizardFeedback();
    wizardInputAbort?.abort();wizardInputAbort=null;resetWizardInputDrag();
    wizardInputSelection=null;wizardInputSource=null;wizardInputNeedsChoice=false;
    const name=document.getElementById('np-name');
    if(!name.value.trim()){
        name.value=Array.from(selection.name).slice(0,name.maxLength>0?name.maxLength:200).join('');
        autoFillProjectFolder();validateProjectName();
    }
    resetWizardContent();
    const controller=wizardInputAbort=new AbortController();
    const pending=window.ScriptNekoGameAssets.selectLibrarySelection(selection);
    wizardInputBusy=wizardMediaScan=true;updateWizardUI();
    try {
        await pending;
        if(version!==wizardInputVersion || opening!==wizardFoldersVersion)return;
        const locales=window.ScriptNekoGameAssets.selectedProfile()?.source_locales || [];
        if(locales.length===1){
            setWizardLanguagePair({source_locale:locales[0],target_locale:document.getElementById('np-target-locale').value});
            const language=document.getElementById('np-source-locale').selectedOptions[0]?.textContent || locales[0];
            document.dispatchEvent(new CustomEvent('game-library:stage',{detail:{label:t('v3.config.sourceLocale')+' · '+language}}));
        }
        document.dispatchEvent(new CustomEvent('game-library:stage',{detail:{label:t('wizard.intake.videoScan')}}));
        const counts=await scanWizardLibraryContent(selection,controller.signal);
        if(version!==wizardInputVersion || opening!==wizardFoldersVersion)return;
        await applyWizardContent(counts,true,true);
    } finally {
        if(version===wizardInputVersion){wizardInputBusy=wizardMediaScan=false;wizardInputAbort=null;updateWizardUI();}
    }
}
function closeWizardInputPicker(focus=false) {
    const picker=document.getElementById('np-input-picker'),button=document.getElementById('np-choose-input');
    if(picker.dataset.inline==='true')return;
    const wasOpen=!picker.hidden;
    picker.hidden=true;button.setAttribute('aria-expanded','false');
    if(focus && wasOpen && !button.disabled)button.focus();
}
function toggleWizardInputPicker() {
    if(!wizardCanChooseInput())return;
    const picker=document.getElementById('np-input-picker');
    if(picker.dataset.inline==='true'){chooseWizardInput(wizardInputDirectory);return;}
    if(!picker.hidden){closeWizardInputPicker();return;}
    picker.hidden=false;document.getElementById('np-choose-input').setAttribute('aria-expanded','true');
    positionWizardInputPicker();
    document.getElementById('np-input-pick-files').focus();
}
function positionWizardInputPicker() {
    const picker=document.getElementById('np-input-picker');
    if(picker.dataset.inline==='true')return;
    const anchor=document.getElementById('np-choose-input').getBoundingClientRect();
    const boundary=document.querySelector('.sn-project-wizard-body').getBoundingClientRect();
    picker.parentElement.dataset.pickerSide=boundary.bottom-anchor.bottom<picker.offsetHeight+8?'above':'below';
}
function chooseWizardInput(directory) {
    if(!wizardCanChooseInput())return;
    wizardLibraryPicker?.cancelPending();wizardInputDirectory=directory;
    renderWizardInputMode();
    closeWizardInputPicker(true);
    const input=document.getElementById(directory?'np-import-directory':'np-import-files');
    input.value='';input.click();
}
async function openWizardLunaOverlay() {
    if(!['ocr','luna'].includes(wizardFileSource) || wizardLunaOpening || !wizardCanChooseInput())return;
    const opening=wizardFoldersVersion;
    const source=wizardFileSource,status=document.getElementById('np-'+source+'-status');
    wizardLunaOpening=true;
    for(const id of ['np-ocr-open','np-luna-open'])document.getElementById(id).disabled=true;
    status.hidden=false;status.textContent=t('lunaWizard.opening');
    let message;
    try {
        const result=await scriptNekoApi.request('/api/v1/local-game-library/luna-overlay',{json:{language:I18N.getLang()}});
        message=result?.success===true?t(source==='ocr'?'ocr.opened':'lunaWizard.opened'):t('lunaWizard.failed');
    }catch(error){
        // The local launcher may return device-specific diagnostics. Show only
        // actionable messages and never retry a launch on the user's behalf.
        switch(error.status){
            case 401:case 403:message=t('lunaWizard.forbidden');break;
            case 409:message=t('lunaWizard.conflict');break;
            case 429:message=t('lunaWizard.limit');break;
            case 503:message=t('lunaWizard.unavailable');break;
            default:message=t('lunaWizard.failed');
        }
    }finally{
        if(opening===wizardFoldersVersion){
            wizardLunaOpening=false;
            for(const id of ['np-ocr-open','np-luna-open'])document.getElementById(id).disabled=!wizardCanChooseInput();
            status.textContent=message;
        }
    }
}
function chooseWizardOCR() {
    if(!wizardCanChooseInput() || !wizardRecordingSource())return;
    const input=document.getElementById('np-import-ocr');
    input.value='';input.click();
}
function wizardOCRSelection() {
    return !!wizardInputSelection?.files.length && !wizardInputSelection.ignored &&
        wizardInputSelection.files.every(item=>/\.ocr\.json$/i.test(item.file.name)) &&
        !wizardInputNeedsChoice && !window.ScriptNekoGameAssets?.isEnabled();
}
async function selectWizardOCR(input) {
    const files=Array.from(input.files || []);
    input.value='';
    if(!files.length || !wizardCanChooseInput() || !wizardRecordingSource())return;
    if(!files.every(file=>/\.ocr\.json$/i.test(file.name))){
        wizardFeedback(t('ocr.wrongFile'));return;
    }
    // Both recorders use the ordinary document preview and the same frozen upload.
    const opening=wizardFoldersVersion,source=wizardFileSource;
    await selectWizardInputs({files},false,source);
    if(opening===wizardFoldersVersion && source===wizardFileSource && wizardCanChooseInput() && wizardOCRSelection()){
        document.getElementById('np-'+source+'-choose').focus({preventScroll:true});
        revealWizardSection(document.getElementById('np-'+source+'-selection'));
    }
}
function renderWizardInputMode() {
    for(const directory of [true,false])document.getElementById(directory?'np-input-pick-directory':'np-input-pick-files')?.setAttribute('aria-pressed',String(directory===wizardInputDirectory));
}
async function clearWizardInputs() {
    if(!wizardCanChooseInput())return;
    ++wizardInputVersion;wizardInputAbort?.abort();wizardInputAbort=null;
    wizardInputSelection=null;wizardInputSource=null;wizardInputNeedsChoice=false;
    if(wizardContentProfile)wizardImportKinds=['dialogue','image'];
    resetWizardContent();
    wizardLibraryPicker?.cancelPending();wizardLibraryPicker?.clearSelection();
    window.ScriptNekoGameAssets?.reset(null,{import_kinds:[...wizardImportKinds]});
    for(const id of ['np-import-files','np-import-directory'])document.getElementById(id).value='';
    renderWizardInputLabel();updateWizardUI();await saveWizardDraft();
}
function resetWizardInputDrag() {
    wizardInputDragDepth=0;document.getElementById('np-input-controls').classList.remove('is-dragover');
}
async function dropWizardInputs(event) {
    event.preventDefault();event.stopPropagation();resetWizardInputDrag();closeWizardInputPicker();
    if(!wizardCanChooseInput() || !event.dataTransfer)return;
    wizardLibraryPicker?.cancelPending();
    const opening=wizardFoldersVersion,version=++wizardInputVersion;
    wizardInputAbort?.abort();wizardInputAbort=new AbortController();
    const controller=wizardInputAbort;
    // Capture entry handles while the browser's drop data store is readable.
    // Reading a directory is a separate cancellable phase before detection.
    const pending=ScriptNekoProjectInputDrop.read(event.dataTransfer,{signal:controller.signal});
    wizardInputBusy=wizardInputReading=true;updateWizardUI();
    try {
        const source=await pending;
        if(controller.signal.aborted || version!==wizardInputVersion || opening!==wizardFoldersVersion)return;
        wizardInputBusy=wizardInputReading=false;updateWizardUI();
        // The normal selection owner performs profile detection, validation and
        // upload identity. Drag-and-drop has no separate import protocol.
        await selectWizardInputs({files:source.files},source.directory);
    } catch(error) {
        if(!controller.signal.aborted && version===wizardInputVersion && opening===wizardFoldersVersion)
            wizardFeedback(t(error.code || 'wizard.intake.dropReadFailed'));
    } finally {
        if(version===wizardInputVersion){wizardInputBusy=wizardInputReading=false;wizardInputAbort=null;updateWizardUI();}
    }
}
function mountWizardInputPicker() {
    const zone=document.getElementById('np-input-controls');if(!zone)return;
    const isFileDrag=event=>Array.from(event.dataTransfer?.types || []).includes('Files');
    zone.addEventListener('dragenter',event=>{
        if(!isFileDrag(event))return;
        event.preventDefault();if(wizardCanChooseInput()){wizardInputDragDepth++;zone.classList.add('is-dragover');}
    });
    zone.addEventListener('dragleave',()=>{if(--wizardInputDragDepth<=0)resetWizardInputDrag();});
    zone.addEventListener('dragover',event=>{
        if(!isFileDrag(event))return;
        event.preventDefault();event.dataTransfer.dropEffect=wizardCanChooseInput()?'copy':'none';
    });
    zone.addEventListener('drop',event=>{if(isFileDrag(event))void dropWizardInputs(event);});
    document.addEventListener('dragend',resetWizardInputDrag);
    // Prevent the browser from navigating to a file dropped outside the field
    // while the wizard is open. Such a drop does not select or upload anything.
    for(const type of ['dragover','drop'])document.addEventListener(type,event=>{
        if(isFileDrag(event) && document.getElementById('new-project-wizard').classList.contains('active'))event.preventDefault();
    });
    document.addEventListener('pointerdown',event=>{
        if(!event.target.closest('.sn-wizard-intake-actions'))closeWizardInputPicker();
    });
    document.addEventListener('focusin',event=>{
        if(!event.target.closest('.sn-wizard-intake-actions'))closeWizardInputPicker();
    });
    document.addEventListener('keydown',event=>{
        const picker=document.getElementById('np-input-picker');if(picker.hidden)return;
        if(picker.dataset.inline==='true')return;
        if(event.key==='Escape') {
            event.preventDefault();event.stopPropagation();closeWizardInputPicker(true);return;
        }
        if(['ArrowDown','ArrowUp','Home','End'].includes(event.key) && event.target.closest('.sn-wizard-intake-actions')) {
            event.preventDefault();
            const choices=Array.from(picker.querySelectorAll('button:not([hidden]):not(:disabled)'));
            const index=choices.indexOf(document.activeElement),direction=event.key==='ArrowUp'?-1:1;
            const next=event.key==='Home'?0:event.key==='End'?choices.length-1:(index+direction+choices.length)%choices.length;
            choices[next]?.focus();
        }
    },true);
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mountWizardInputPicker,{once:true});else mountWizardInputPicker();
function wizardGraphicsOnly() {
    return !!window.ScriptNekoGameAssets?.isGraphicsOnly()
        || !!wizardProjectId && wizardImportKinds.includes('image') && wizardImportedGraphics>0 && wizardImportedDialogueFiles===0;
}
// Dialogue and graphics determine the immutable import recipe. Videos are a
// separate local playback choice and never become editable archive members.
let wizardContentCounts=null, wizardVideoSelection=null, wizardLocalVideos=[], wizardContentProfile=false;
let wizardMediaScan=false, wizardMediaError=false;
function resetWizardContent() {
    wizardContentCounts=null;wizardContentProfile=false;
    wizardVideoSelection=null;wizardLocalVideos=[];wizardMediaScan=false;wizardMediaError=false;
}
function renderWizardImportKinds(locked=false) {
    for(const kind of ['dialogue','image','video']) {
        const input=document.getElementById('np-import-'+kind);
        if(!input)continue;
        const count=wizardContentCounts?.[kind],badge=document.getElementById('np-count-'+kind);
        const video=kind==='video';
        input.checked=video?!!count && !!wizardVideoSelection?.enabled:wizardImportKinds.includes(kind);
        input.disabled=locked || (video?!count:wizardContentProfile && count===0);
        if(badge){
            badge.hidden=!Number.isSafeInteger(count);
            badge.textContent=badge.hidden?'':count.toLocaleString(document.documentElement.lang || undefined);
        }
    }
    const note=document.getElementById('np-video-note');
    const scope=document.querySelector('#np-game-detection-status .sn-game-scope');
    if(scope){
        const tags=['dialogue','image','video'].filter(kind=>document.getElementById('np-import-'+kind).checked && wizardContentCounts?.[kind]!==0);
        const label=tags.map(kind=>t(kind==='video'?'moduleAccess.module.movies':'wizard.intake.'+kind)).join(' · ');
        if(label!==scope.textContent){
            scope.textContent=label;
            if(wizardStage==='files' && wizardFileSource==='library' && wizardVideoSelection?.enabled)revealWizardSection(scope);
        }
    }
    if(note){
        const key=wizardMediaScan?'wizard.intake.videoScan':wizardMediaError?'gameLibrary.scanFailed':'movies.local';
        note.hidden=!(wizardMediaScan || wizardMediaError || wizardVideoSelection?.enabled && !wizardVideoSelection.library);
        if(note.getAttribute('data-i18n')!==key){note.setAttribute('data-i18n',key);note.textContent=t(key);}
    }
}
async function applyWizardContent(counts,library,native,videoFiles=[]) {
    wizardContentCounts=counts;wizardContentProfile=native;wizardLocalVideos=videoFiles;
    const enabled=counts.video>0 && (wizardVideoSelection?.enabled ?? true);
    wizardVideoSelection=counts.video>0?{enabled,count:counts.video,library}:null;
    // Keep an explicit scope for both library and browser folders. Only
    // switch roles if none of the requested ones exists in this game.
    if(native && !wizardUploadIntent && !window.ScriptNekoGameAssets.hasPending()){
        const supported=['dialogue','image'].filter(k=>counts[k]!==0);
        const requested=supported.filter(k=>wizardImportKinds.includes(k));
        const next=requested.length?requested:supported;
        if(next.length && !wizardValuesEqual(wizardImportKinds,next)){
            const previous=wizardImportKinds;
            wizardImportKinds=next;
            try {await window.ScriptNekoGameAssets.setImportKinds(next,{detected:true});}
            catch(error){wizardImportKinds=previous;throw error;}
        }
    }
    renderWizardInputLabel();
    await saveWizardDraft();
}
function applyFolderSourceLocale() {
    const locales=window.ScriptNekoGameAssets.selectedProfile()?.source_locales || [];
    const target=document.getElementById('np-target-locale').value;
    if(locales.length===1 && locales[0]!==target)setWizardLanguagePair({source_locale:locales[0],target_locale:target});
}
async function scanWizardLibraryContent(selection,signal) {
    const fallback={dialogue:null,image:null,...window.ScriptNekoGameAssets.sourceCounts?.(),video:null};
    const endpoint='/api/v1/local-game-library/content';
    let finished=false;
    const poll=async()=>{
        if(signal.aborted || finished)return;
        try{
            const data=await scriptNekoApi.request(endpoint,{method:'POST',signal,timeoutMs:5000,
                json:{selection_id:selection.selection_id,progress_only:true}});
            if(finished || signal.aborted)return;
            if(data.success && Number.isSafeInteger(data.total) && data.total>0 &&
                Number.isSafeInteger(data.done) && data.done>=0 && data.done<=data.total){
                document.dispatchEvent(new CustomEvent('game-library:meter',{detail:{
                    done:data.done,total:data.total,counter:data.done+' / '+data.total
                }}));
            }
        }catch{/* The preview request below owns the result and retry state. */}
        if(!finished && !signal.aborted)timer=setTimeout(poll,1200);
    };
    let timer=setTimeout(poll,900);
    try {
        const result=await scriptNekoApi.request('/api/v1/local-game-library/content',{
            method:'POST',json:{selection_id:selection.selection_id},signal,timeoutMs:0});
        if(!result.success || !['dialogue','image','video'].every(k=>Number.isSafeInteger(result.counts?.[k]) && result.counts[k]>=0))
            throw new Error('Invalid source counts');
        return result.counts;
    } catch(error) {
        if(signal.aborted)throw error;
        wizardMediaError=true;return fallback;
    }finally{
        finished=true;clearTimeout(timer);
        if(!signal.aborted){
            document.dispatchEvent(new CustomEvent('game-library:meter',{detail:{}}));
        }
    }
}
async function inspectWizardFiles(files,directory,native,signal) {
    const media=window.ScriptNekoWizardVideos;
    let counts=null;
    if(!native && !directory && files.length===1 && /\.zip$/i.test(files[0].name)){
        const index=await media.inspectZip(files[0],{signal});
        if(!index.video)counts=index;
        else files=await media.unpack(files[0],{signal});
    }
    const videos=await media.scan(files,{directory,signal});
    const inputs=files.filter(file=>!media.isVideo(file));
    if(!counts)counts=native?window.ScriptNekoGameAssets.sourceCounts?.() || {dialogue:null,image:null}
        :ScriptNekoProjectIntake.counts(inputs);
    return {inputs,videos,counts:{...counts,video:videos.length}};
}
async function saveWizardVideos(projectId) {
    if(!wizardVideoSelection || wizardVideoSelection.library || !wizardLocalVideos.length)return;
    try {
        await window.ScriptNekoWizardVideos.save(projectId,wizardLocalVideos,wizardVideoSelection.enabled);
        wizardLocalVideos=[];
    } catch {
        // The text/graphics project already exists. Never replay a successful
        // import on a browser quota error or when local storage is unavailable.
        wizardVideoSelection={...wizardVideoSelection,enabled:false};
        wizardFeedback(t('wizard.intake.videoStorage'));
    }
}
function renderWizardInputLabel() {
    if(currentWizardFolder)return;
    const label=document.getElementById('np-zip-filename');
    const native=window.ScriptNekoGameAssets?.isEnabled();
    const selected=!!wizardInputSelection || !!wizardInputSource || native;
    const clear=document.getElementById('np-input-clear');if(clear)clear.hidden=!selected;
    label.classList.toggle('selected',selected);
    if(selected)label.removeAttribute('data-i18n');else label.setAttribute('data-i18n','v3.design.wizard.noArchive');
    label.textContent=wizardInputSelection && wizardVideoSelection?.enabled && !native
        ?t('wizard.feedback.fileScope',{count:wizardInputSelection.files.length,video:wizardVideoSelection.count,ignored:wizardInputSelection.ignored})
        :wizardInputSelection?.kind==='zip'?t('wizard.zipChosen')+wizardInputSelection.files[0].file.name
        :wizardInputSelection?t('wizard.intake.selected',{count:wizardInputSelection.files.length,ignored:wizardInputSelection.ignored})
        :native?t('wizard.intake.selected',{count:window.ScriptNekoGameAssets.readDraft().files.length,ignored:0})
        :wizardInputNeedsChoice?wizardInputSource?.issue?'':t('gameAssets.selectProfile')
        :wizardInputSource?t('wizard.intake.empty'):t('v3.design.wizard.noArchive');
}
async function changeWizardImportKinds() {
    const next=['dialogue','image'].filter(kind=>document.getElementById('np-import-'+kind).checked);
    if(wizardStage!=='files' || wizardOperationBusy() || currentWizardFolder || wizardFinalization || wizardUploadIntent || window.ScriptNekoGameAssets?.hasPending()) {
        renderWizardImportKinds();return;
    }
    wizardFeedback();
    if(!next.length){renderWizardImportKinds();wizardFeedback(t(wizardNoImportableFiles()?'wizard.feedback.noContent':wizardVideoSelection?.enabled?'wizard.intake.videoBase':'wizard.intake.chooseContent'));return;}
    const previous=wizardImportKinds,previousVideo=wizardVideoSelection;
    if(wizardVideoSelection)wizardVideoSelection={...wizardVideoSelection,enabled:document.getElementById('np-import-video').checked};
    wizardImportKinds=next;
    const pending=window.ScriptNekoGameAssets.setImportKinds(next);
    wizardScopeBusy=true;updateWizardUI();
    try {
        if(await pending!==true)throw Object.assign(new Error('wizard.draft.storage'),{code:'wizard.draft.storage'});
        if(previousVideo?.enabled!==wizardVideoSelection?.enabled && !(await saveWizardDraft()))wizardVideoSelection=previousVideo;
        if(wizardInputSource && !wizardInputNeedsChoice && !wizardInputSource.gameFolder && !window.ScriptNekoGameAssets.isEnabled()) {
            try{wizardInputSelection=ScriptNekoProjectIntake.select(wizardInputSource.files,{directory:wizardInputSource.directory,import_kinds:wizardImportKinds});}
            catch{wizardInputSelection=null;}
        }
        renderWizardInputLabel();
        if (wizardNoImportableFiles()) wizardFeedback(t('wizard.feedback.noContent'));
    } catch(error) {
        wizardImportKinds=previous;wizardVideoSelection=previousVideo;renderWizardImportKinds();
        wizardFeedback(t(error.code || 'wizard.draft.storage'));
    } finally {wizardScopeBusy=false;updateWizardUI();}
}
async function selectWizardInputs(input,directory,source='manual') {
    if(wizardStage!=='files' || wizardOperationBusy() || currentWizardFolder || wizardFinalization)return;
    const files=Array.from(input.files || []);if(!files.length)return;
    if(window.ScriptNekoGameAssets?.hasPending()){wizardFeedback(t('gameAssets.selectionLocked'));return;}
    wizardFeedback();
    wizardFileSource=source;renderWizardFileSource();
    wizardLibraryPicker?.cancelPending();wizardLibraryPicker?.clearSelection();wizardInputDirectory=directory;renderWizardInputMode();
    const opening=wizardFoldersVersion,version=++wizardInputVersion;
    closeWizardInputPicker();resetWizardInputDrag();
    wizardInputAbort?.abort();wizardInputAbort=new AbortController();
    const controller=wizardInputAbort;
    // Start detection before disabling the controls. It owns its own cancellation
    // guard and must be able to inspect a new selection, not an accepted import.
    // A sent generic import has one frozen receipt. Reselect only its original
    // bytes; switching to the native protocol would create a second operation.
    const detection=wizardUploadIntent?Promise.resolve({matched:false,status:'no_match',candidates:[]})
        :window.ScriptNekoGameAssets.selectInputFiles(files,{directory,signal:controller.signal});
    const previousChoice=!wizardInputSource && !wizardContentCounts?wizardVideoSelection:null;
    resetWizardContent();
    wizardVideoSelection=previousChoice;
    wizardInputBusy=true;wizardInputSelection=null;wizardInputSource=null;wizardInputNeedsChoice=false;updateWizardUI();
    try {
        const result=await detection;
        if(version!==wizardInputVersion || opening!==wizardFoldersVersion)return;
        wizardMediaScan=files.some(file=>window.ScriptNekoWizardVideos.isVideo(file) || /\.zip$/i.test(file.name));updateWizardUI();
        const {inputs,videos,counts}=await inspectWizardFiles(files,directory,result.matched,controller.signal);
        if(version!==wizardInputVersion || opening!==wizardFoldersVersion)return;
        wizardInputSource={files:inputs,directory,gameFolder:!!result.game_folder,issue:result.folder_issue};
        wizardInputNeedsChoice=!result.matched && (wizardInputSource.gameFolder || ['ambiguous','unverified'].includes(result.status));
        if(result.matched && directory)applyFolderSourceLocale();
        if(!result.matched && !wizardInputNeedsChoice) {
            try{wizardInputSelection=ScriptNekoProjectIntake.select(inputs,{directory,import_kinds:wizardImportKinds});}
            catch(error){if(!result.candidates.length && !videos.length)throw error;
                if(videos.length && error.code!=='wizard.intake.empty')throw error;}
        }
        await applyWizardContent(counts,false,!!result.matched,videos);
        // Keep the full picker visible if this selection needs a manual choice.
        if(wizardRecordingSource(source) && version===wizardInputVersion && !wizardOCRSelection())wizardFileSource='manual';
        // Retain only local handles. A resumed draft must reselect the same bytes;
        // its frozen content digest is checked before any retry is sent.
    } catch(error) {
        if(!controller.signal.aborted && version===wizardInputVersion) {
            document.getElementById('np-zip-filename').textContent='';
            document.getElementById('np-game-detection-status').hidden=true;
            wizardFeedback(t(error.code || 'gameAssets.failed'));
        }
    } finally {
        if(version===wizardInputVersion){wizardInputBusy=wizardMediaScan=false;wizardInputAbort=null;updateWizardUI();}
    }
}

let wizardFoldersVersion = 0;
let wizardRecipeSourceVersion = 0;
let _existingProjectNames = [];

// Walidacja nazwy projektu — czerwona ramka + komunikat gdy nazwa już zajęta.
function validateProjectName() {
    const input = document.getElementById('np-name');
    const err = document.getElementById('np-name-error');
    const name = input.value.trim().toLowerCase();
    const dup = !!name && _existingProjectNames.includes(name);
    input.classList.toggle('input-error', dup);
    input.setAttribute('aria-invalid',String(dup));
    if (err) {err.textContent=t('wizard.nameExists');err.style.display=dup?'block':'none';}
    return !dup;
}

// Storage identity is generated once per name and frozen with the upload intent.
// A prefixed random suffix also avoids Windows device names and concurrent tabs.
function autoFillProjectFolder() {
    const folderInput = document.getElementById('np-folder');
    if (!folderInput || currentWizardFolder || wizardUploadIntent) return;
    const name = document.getElementById('np-name').value.trim();
    if (folderInput.dataset.generatedName===name && folderInput.value) return;
    if (!name) { folderInput.value = ''; return; }
    const base = Array.from(name.normalize('NFKC').replace(/[\\\/:*?"<>|\x00-\x1f]+/g, '').trim().replace(/\s+/g, '_').replace(/[. ]+$/g,'')).slice(0,80).join('') || 'Project';
    folderInput.value = 'project-'+base+'-'+crypto.randomUUID().replaceAll('-','').slice(0,12);
    folderInput.dataset.generatedName=name;
}

// ===== Szkic kreatora (draft) — zapis postępu, wznowienie po zamknięciu =====
function createWizardDraftStore() {
    const owner = ScriptNekoBrowserScope.account(document);
    return ScriptNekoWizardDrafts.create({storage:localStorage, owner,
        key:ScriptNekoBrowserScope.key(owner, 'wizard', 1),
        lock:ScriptNekoStorageLock.create(navigator.locks)});
}
let wizardDraftStore = null;
let wizardDraftSaveQueue = Promise.resolve(true);
function wizardDraftError(error) { wizardFeedback(error.draftCode ? t('wizard.draft.' + error.draftCode) : error.message || t('wizard.draft.storage')); }
let wizardBusy = false, wizardProjectId = '', wizardUploadId = '', wizardConfigurationRevision = '';
let wizardStage = 'start', currentWizardFolder = '', uploadedProjectFiles = [];
let wizardMode = 'manual', wizardAccess = 'private', wizardMembers = [];
let wizardLinkDays=30,wizardTunnelRequested=false,wizardMembersDialogState=null;
let wizardResult=null,wizardResultGeneration=0,wizardResultTimer=null;
let wizardUploadIntent = null, wizardFinalization = null;
let wizardAccounts = [], wizardMembersLoading = false, wizardMembersLoaded = false, wizardMemberRequest = 0;
let wizardEnrichmentBaseline = null, wizardMigrationReview = false, wizardEnrichmentBusy = false;
// Imported context is application state, independent of the wizard's visible
// fields. Character links update this same canonical collection.
let wizardContext = {characters:[],glossary:[],storyContext:''};
let wizardContextVersion=0,wizardContextImportBusy=false;
const wizardContextPages={characters:0,glossary:0};
const wizardContextPageSize=20;
let wizardAccountCreationBusy = false, wizardAccountCreationUncertain = '';
let wizardPluginApplyBusy = false;
let wizardEnrichmentRequest = 0, wizardPublishedProject = '';
let wizardPluginDrafts = {}, wizardSetupBusy = false, wizardAdoption = Promise.resolve();
let wizardConfigurationNeedsRefresh = false, wizardSetupConflict = false;
let wizardSpeakerReview = null, wizardSpeakerDiscovery = null, wizardMappingView = null;
let wizardMappingRequest = 0;
const wizardStages = {1:'start',10:'files',2:'formats',8:'glossary',9:'enrichment',7:'characters',5:'mapping',3:'ai',6:'prompt',4:'review'};
const wizardSetupHandlers = new Map();
const wizardPreparations = new Set();
const wizardLanguagePickers = new Map();
function wizardResourceBusy() { return wizardBusy || wizardInputBusy || wizardLibraryBusy || wizardScopeBusy || wizardEnrichmentBusy || wizardPluginApplyBusy || wizardAccountCreationBusy || wizardContextImportBusy; }
function wizardOperationBusy() { return wizardResourceBusy() || wizardSetupBusy || wizardPreparations.size>0; }

function mountWizardLanguagePickers() {
    if (!window.ScriptNekoLanguagePicker) return;
    for (const role of ['source','target']) {
        if (wizardLanguagePickers.has(role)) continue;
        const select=document.getElementById('np-'+role+'-locale');
        if (select) wizardLanguagePickers.set(role,ScriptNekoLanguagePicker.mount(select,{role}));
    }
}
function setWizardLanguagePair(configuration={}) {
    const native=window.ScriptNekoGameAssets?.readDraft();
    if(native?.operation_id && (configuration.source_locale!==native.source_locale || configuration.target_locale!==native.target_locale))
        throw Object.assign(new Error(t('gameAssets.sameSelection')),{code:'gameAssets.sameSelection'});
    for (const [role,fallback] of [['source','en'],['target','pl']]) {
        const tag=configuration[role+'_locale'] || fallback,select=document.getElementById('np-'+role+'-locale');
        const picker=wizardLanguagePickers.get(role);
        if (picker) picker.setValue(tag);
        else if (select) {
            if (!Array.from(select.options).some(option=>option.value===tag)) select.add(new Option(tag,tag));
            select.value=tag;
        }
    }
}
function saveWizardLanguageChoice() {
    const native=window.ScriptNekoGameAssets?.readDraft();
    if(native?.operation_id)setWizardLanguagePair(native);
    else if(wizardUploadIntent && !currentWizardFolder)setWizardLanguagePair(wizardUploadIntent);
    if(wizardVNRescanNeeded())wizardFeedback(t('gameAssets.vnRescan'));
    else if(document.getElementById('np-feedback')?.textContent===t('gameAssets.vnRescan'))wizardFeedback();
    if (!wizardOperationBusy() && !wizardFinalization && document.getElementById('new-project-wizard')?.classList.contains('active')) void saveWizardDraft();
}
function wizardVNRescanNeeded() {
    return !currentWizardFolder && window.ScriptNekoGameAssets?.needsVNRescan?.(document.getElementById('np-target-locale').value);
}

// Plugins contribute to this same account-scoped wizard draft. The host owns
// persistence, defaults, lifecycle and continuation; no plugin edits form nodes.
window.ScriptNekoWizardBridge = Object.freeze({
    read(id) { return structuredClone(wizardPluginDrafts[id]?.data ?? null); },
    busy(id,value) { if(value)wizardPreparations.add(id);else wizardPreparations.delete(id);updateWizardUI(); },
    async write(id,data) {
        if (!document.getElementById('new-project-wizard')?.classList.contains('active') || wizardFinalization) return false;
        const previous=wizardPluginDrafts[id];
        wizardPluginDrafts={...wizardPluginDrafts,[id]:{data:structuredClone(data),suggestions:previous?.suggestions || {}}};
        if (await saveWizardDraft()) return true;
        if (previous) wizardPluginDrafts[id]=previous; else delete wizardPluginDrafts[id];
        return false;
    },
    async suggest(id,values) {
        if (!document.getElementById('new-project-wizard')?.classList.contains('active') || wizardFinalization) return false;
        const previous=wizardPluginDrafts[id] || {data:null,suggestions:{}};
        const before={};const accepted={...previous.suggestions};
        for (const key of ['name','prompt']) {
            if (values[key]===undefined || (key==='name' && (currentWizardFolder || wizardUploadIntent))) continue;
            const input=document.getElementById('np-'+key);
            if (input.value && input.value!==previous.suggestions[key]) continue;
            before[key]=input.value;input.value=values[key];accepted[key]=values[key];
        }
        wizardPluginDrafts={...wizardPluginDrafts,[id]:{data:previous.data,suggestions:accepted}};
        autoFillProjectFolder();validateProjectName();
        if (await saveWizardDraft()) return true;
        for (const [key,value] of Object.entries(before)) document.getElementById('np-'+key).value=value;
        wizardPluginDrafts[id]=previous;autoFillProjectFolder();return false;
    },
    onReady(id,callback,{stage='project'}={}) {
        if(!['project','enrichment'].includes(stage))throw new TypeError('Unknown wizard setup stage');
        if (wizardSetupHandlers.has(id)) throw new Error('Wizard setup handler already registered');
        const entry={callback,stage};wizardSetupHandlers.set(id,entry);
        return ()=>{if(wizardSetupHandlers.get(id)===entry)wizardSetupHandlers.delete(id);};
    }
});

async function runWizardSetup({includeEnrichment=false}={}) {
    wizardSetupConflict=false;
    if (!wizardProjectId || wizardFinalization) return true;
    const projectId=wizardProjectId, opening=wizardFoldersVersion;
    wizardSetupBusy=true;updateWizardUI();
    try {
        // A prepared draft cannot silently lose its required plugin on reload.
        if (Object.entries(wizardPluginDrafts).some(([id,entry])=>entry.data!==null && !wizardSetupHandlers.has(id))) {
            wizardFeedback(t('v3.wizard.pluginUnavailable'));return false;
        }
        for (const {callback:handler,stage} of wizardSetupHandlers.values()) {
            if(stage==='enrichment' && !includeEnrichment && ['start','files','formats','glossary','enrichment'].includes(wizardStage))continue;
            const languages=_collectWizardDraft();
            if (await handler({projectId,source_locale:languages.source_locale,target_locale:languages.target_locale,import_kinds:[...wizardImportKinds]})!==true) return false;
            await wizardAdoption;
            if (opening!==wizardFoldersVersion || projectId!==wizardProjectId || wizardMigrationReview) return false;
        }
        if (wizardSetupHandlers.size) {
            // A read cannot acknowledge another administrator's write. Only an
            // exact own-write receipt or explicit reload may advance our CAS.
            const configuration=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(projectId)+'/configuration');
            if (opening!==wizardFoldersVersion || projectId!==wizardProjectId) return false;
            const native=window.ScriptNekoGameAssets?.readDraft();
            if(native?.operation_id && (configuration.source_locale!==native.source_locale || configuration.target_locale!==native.target_locale))
                throw Object.assign(new Error(t('gameAssets.sameSelection')),{code:'gameAssets.sameSelection'});
            if (configuration.revision!==wizardConfigurationRevision || wizardConfigurationNeedsRefresh) {
                wizardSetupConflict=true;
                await reloadWizardConfiguration();
                return false;
            }
        }
        return !!wizardEnrichmentBaseline && !wizardConfigurationNeedsRefresh;
    } catch(error) { wizardFeedback(error.message || t('v3.wizard.pluginSetupFailed'));return false; }
    finally { wizardSetupBusy=false;updateWizardUI(); }
}

function wizardContextValues(draft = _collectWizardDraft()) {
    return {characters:draft.characters,glossary:draft.glossary,storyContext:draft.storyContext};
}
function wizardContextDirty() {
    return !wizardEnrichmentBaseline || !wizardValuesEqual(wizardContextValues(),wizardEnrichmentBaseline);
}
function publishWizardProjectState() {
    const active=!!document.getElementById('new-project-wizard')?.classList.contains('active');
    const projectId=active ? wizardProjectId || null : null;
    const gameProfile=active ? window.ScriptNekoGameAssets?.selectedProfile?.() || null : null;
    const identity=JSON.stringify([projectId,active,gameProfile]);
    if (wizardPublishedProject!==identity) {
        wizardPublishedProject=identity;
        document.dispatchEvent(new CustomEvent('wizard:project-changed',{detail:{projectId,active,gameProfile}}));
    }
    if (projectId) document.dispatchEvent(new CustomEvent('project:configuration-state',{detail:{projectId,
        ready:!!wizardEnrichmentBaseline && !wizardMigrationReview && !wizardConfigurationNeedsRefresh,
        dirty:wizardContextDirty(),busy:wizardResourceBusy() || !!wizardFinalization}}));
    const slot=document.querySelector('[data-plugin-slot="wizard.context"]');
    if (slot) slot.inert=!projectId || !wizardEnrichmentBaseline || wizardMigrationReview || wizardOperationBusy() || !!wizardFinalization;
    const startSlot=document.querySelector('[data-plugin-slot="wizard.start"]');
    if (startSlot) startSlot.inert=wizardResourceBusy() || !!wizardFinalization;
    const enrichmentSlot=document.querySelector('[data-plugin-slot="wizard.enrichment"]');
    if(enrichmentSlot)enrichmentSlot.inert=!projectId || !wizardEnrichmentBaseline || wizardMigrationReview || wizardResourceBusy() || !!wizardFinalization;
}
document.addEventListener('wizard:project-state-request',()=>{ wizardPublishedProject=''; publishWizardProjectState(); });
document.addEventListener('game-assets:state',()=>{if(document.getElementById('new-project-wizard')?.classList.contains('active'))updateWizardUI();});
document.addEventListener('game-assets:folder-profile',async()=>{
    if(!wizardInputSource?.directory || !wizardCanChooseInput())return;
    wizardScopeBusy=true;updateWizardUI();
    try {
        applyFolderSourceLocale();
        const counts=window.ScriptNekoGameAssets.sourceCounts?.() || {dialogue:null,image:null};
        await applyWizardContent({...counts,video:wizardLocalVideos.length},false,true,wizardLocalVideos);
    }catch(error){wizardFeedback(t(error.code || 'gameAssets.failed'));}
    finally{wizardScopeBusy=false;updateWizardUI();}
});
document.addEventListener('change',event=>{
    if(event.target.id!=='np-game-enabled' || event.target.checked || !wizardInputSource)return;
    // Disabling an identified game profile is not consent to upload unrelated
    // license, readme or configuration files as generic translation sources.
    if(wizardInputSource.gameFolder){
        wizardInputSelection=null;wizardInputNeedsChoice=true;renderWizardInputLabel();return;
    }
    wizardInputNeedsChoice=false;
    try{wizardInputSelection=ScriptNekoProjectIntake.select(wizardInputSource.files,{directory:wizardInputSource.directory,import_kinds:wizardImportKinds});}
    catch{wizardInputSelection=null;}
    renderWizardInputLabel();
});
function observeWizardEnrichment() {
    const slot=document.querySelector('[data-plugin-slot="wizard.enrichment"]');
    if(slot)new MutationObserver(()=>{if(document.getElementById('new-project-wizard')?.classList.contains('active'))updateWizardUI();}).observe(slot,{childList:true});
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',observeWizardEnrichment,{once:true});else observeWizardEnrichment();
document.addEventListener('project:enrichment-before-apply',event=>{
    if (event.detail?.projectId!==wizardProjectId || !document.getElementById('new-project-wizard')?.classList.contains('active')) return;
    if (!wizardEnrichmentBaseline || wizardMigrationReview || wizardConfigurationNeedsRefresh || wizardContextDirty() || wizardResourceBusy() || wizardFinalization) {
        event.preventDefault();
        wizardFeedback(t('v3.wizard.contextDirty'));
    }
});
document.addEventListener('project:enrichment-apply-state',event=>{
    if (event.detail?.projectId!==wizardProjectId || !document.getElementById('new-project-wizard')?.classList.contains('active')) return;
    wizardPluginApplyBusy=event.detail.busy===true; updateWizardUI();
});
function replaceWizardContext(configuration) {
    wizardConfigurationNeedsRefresh=false;
    wizardContext=structuredClone({characters:configuration.characters,glossary:configuration.glossary,storyContext:configuration.story_context});
    ++wizardContextVersion;renderWizardContextEditors();
    wizardEnrichmentBaseline=structuredClone(wizardContext);
    wizardConfigurationRevision=configuration.revision;
}
function replaceWizardConfiguration(configuration) {
    // Validate a native import's immutable language pair before changing fields.
    setWizardLanguagePair(configuration);
    document.getElementById('np-prompt').value=configuration.prompt;
    document.getElementById('np-engine').value=configuration.engine;
    renderTemplateChecklist('np-template',configuration.templates);
    replaceWizardContext(configuration);
    wizardFinalization=null;wizardMigrationReview=false;
}
async function reloadWizardConfiguration() {
    if (!(await ScriptNekoDialogs.confirm(t('wizard.reloadConfiguration'),{tone:'warning'}))) return false;
    const projectId=wizardProjectId,opening=wizardFoldersVersion;
    const saved=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(projectId)+'/configuration');
    if(projectId!==wizardProjectId || opening!==wizardFoldersVersion)return false;
    replaceWizardConfiguration(saved);
    renderWizardMapping();updateWizardUI();
    return await saveWizardDraft();
}
async function adoptWizardEnrichment(snapshot) {
    if (snapshot?.project_id!==wizardProjectId || !document.getElementById('new-project-wizard')?.classList.contains('active')) return;
    const projectId=wizardProjectId, opening=wizardFoldersVersion, request=++wizardEnrichmentRequest;
    wizardEnrichmentBusy=true; updateWizardUI();
    try {
        // Enrichment has its own resource revision. Bind adoption to the exact
        // configuration acknowledged by this receipt, never a newer GET value.
        const configuration=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(projectId)+'/configuration');
        if (request!==wizardEnrichmentRequest || projectId!==wizardProjectId || opening!==wizardFoldersVersion) return;
        if(!/^[a-f0-9]{64}$/.test(snapshot.configuration_revision || '') || configuration.revision!==snapshot.configuration_revision) {
            wizardConfigurationNeedsRefresh=true;return;
        }
        replaceWizardContext(configuration);
        await saveWizardDraft();
    } catch(error) {
        if (request===wizardEnrichmentRequest) { wizardConfigurationNeedsRefresh=true; wizardFeedback(error.message); }
    } finally {
        if (request===wizardEnrichmentRequest) { wizardEnrichmentBusy=false; updateWizardUI(); }
    }
}
document.addEventListener('project:enriched',event=>{ wizardAdoption=adoptWizardEnrichment(event.detail); });

async function reviewMigratedWizardDraft() {
    if (wizardOperationBusy() || !wizardMigrationReview) return false;
    if (!(await ScriptNekoDialogs.confirm(t('wizard.reloadConfiguration'),{tone:'warning'}))) return false;
    wizardBusy=true; updateWizardUI();
    try {
        const saved=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(wizardProjectId)+'/configuration');
        replaceWizardConfiguration(saved);
        return await saveWizardDraft();
    } catch(error) { wizardFeedback(error.message); return false; }
    finally { wizardBusy=false; updateWizardUI(); }
}
async function saveWizardContext() {
    if (wizardOperationBusy() || wizardFinalization || wizardMigrationReview || !wizardProjectId) return false;
    const draft=_collectWizardDraft();
    if (!draft.templates.length && !wizardGraphicsOnly()) { wizardFeedback(t('wizard.selectTemplateAlert')); return false; }
    wizardBusy=true; updateWizardUI();
    const intent={templates:draft.templates,characters:draft.characters,glossary:draft.glossary,story_context:draft.storyContext};
    try {
        if(wizardConfigurationNeedsRefresh) {await reloadWizardConfiguration();return false;}
        const before=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(wizardProjectId)+'/configuration');
        if(before.revision!==wizardConfigurationRevision)throw {code:'conflict'};
        const saved=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(wizardProjectId)+'/configuration',{
            method:'PATCH',json:{revision:wizardConfigurationRevision,...intent}});
        // The API may safely acknowledge a stale no-op partial PATCH. That
        // receipt must not rebase unrelated fields for later full finalization.
        const expected={...before,...intent};
        if(['templates','engine','source_locale','target_locale','prompt_mode','prompt','glossary','characters','story_context']
            .some(key=>!wizardValuesEqual(saved[key],expected[key]))) {
            wizardConfigurationNeedsRefresh=true;throw {code:'conflict'};
        }
        replaceWizardContext(saved);
        return await saveWizardDraft();
    } catch(error) {
        // A GET matching these partial context fields cannot prove which write
        // its revision acknowledges: another editor may have changed AI fields.
        if(error.uncertain)wizardConfigurationNeedsRefresh=true;
        if (error.code==='conflict' || error.uncertain) {
            try {
                await reloadWizardConfiguration();
            } catch(reloadError) {wizardFeedback(reloadError.message);}
        } else wizardFeedback(error.message);
        return false;
    }
    finally { wizardBusy=false; updateWizardUI(); }
}

async function resolveWizardProject() {
    if (!wizardProjectId) throw new Error(t('wizard.needZip'));
    const project = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(wizardProjectId));
    if (project.id !== wizardProjectId) throw new Error(t('wizard.draftIdentityChanged'));
    currentWizardFolder = project.folder;
    document.getElementById('np-folder').value = project.folder;
    if (!wizardConfigurationRevision) {
        const configuration = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(project.id) + '/configuration');
        wizardConfigurationRevision = configuration.revision;
        wizardEnrichmentBaseline=JSON.parse(JSON.stringify({characters:configuration.characters,glossary:configuration.glossary,storyContext:configuration.story_context}));
        if (!(await saveWizardDraft())) throw new Error(t('wizard.draft.storage'));
    }
    return project;
}

function _collectWizardDraft() {
    const engSel = document.getElementById('np-engine');
    return {
        stage: wizardStage,
        name: document.getElementById('np-name').value,
        folder: document.getElementById('np-folder').value,
        wizFolder: currentWizardFolder,
        projectId: wizardProjectId,
        uploadId: wizardUploadId,
        configurationRevision: wizardConfigurationRevision,
        files: uploadedProjectFiles,
        ...(wizardVideoSelection?{videoSelection:{...wizardVideoSelection}}:{}),
        importKinds:[...wizardImportKinds],graphicsCount:wizardImportedGraphics,dialogueCount:wizardImportedDialogueFiles,
        templates: getSelectedTemplateNames('np-template'),
        prompt: document.getElementById('np-prompt').value,
        ...structuredClone(wizardContext),
        enrichmentBaseline:wizardEnrichmentBaseline,migrationReview:wizardMigrationReview,
        engine: engSel ? engSel.value : '',
        source_locale: document.getElementById('np-source-locale').value,
        target_locale: document.getElementById('np-target-locale').value,
        mode:wizardMode, automation:window.ScriptNekoAutomation?.wizardDraft() || {mode:'assisted',plan:null,operation_id:'',run_id:''}, access:wizardAccess, members:wizardMembers,linkDays:wizardLinkDays,tunnelRequested:wizardTunnelRequested,
        uploadIntent:wizardUploadIntent, finalization:wizardFinalization, pluginDrafts:wizardPluginDrafts,
        speakerReview:wizardSpeakerReview
    };
}

async function saveWizardDraft() {
    const store=wizardDraftStore;
    wizardDraftSaveQueue=wizardDraftSaveQueue.catch(()=>false).then(async()=>{
        try {
            if (store!==wizardDraftStore) throw {draftCode:'changed'};
            await store.write(_collectWizardDraft());return true;
        } catch (error) {wizardDraftError(error);return false;}
    });
    return wizardDraftSaveQueue;
}
async function clearWizardDraft() { return wizardDraftStore.remove(wizardDraftStore.snapshot()); }

async function recoverHistoricalWizardDraft() {
    const opening=wizardFoldersVersion;
    if (wizardBusy || !(await ScriptNekoDialogs.confirm(t('wizard.draft.recoverConfirm'),{tone:'warning'}))) return;
    if (wizardBusy || opening!==wizardFoldersVersion) return;
    try {
        const store = createWizardDraftStore();
        if (store.read()) throw {draftCode:'occupied'};
        const raw = store.legacy();
        const recovered = ScriptNekoWizardDrafts.recover(raw);
        await store.write(recovered);
        await openNewProjectModal(true);
    } catch (error) { wizardDraftError(error); }
}

async function _restoreWizardDraft(d) {
    window.ScriptNekoAutomation?.restoreWizard(d.automation);
    document.getElementById('np-name').value = d.name || '';
    validateProjectName();
    const folderInput = document.getElementById('np-folder');
    folderInput.value = d.folder || '';
    folderInput.dataset.generatedName=d.name || '';
    currentWizardFolder = d.wizFolder || '';
    wizardProjectId = d.projectId || '';
    wizardUploadId = d.uploadId || '';
    wizardConfigurationRevision = d.configurationRevision || '';
    wizardMode = d.mode; wizardAccess = d.access; wizardMembers = d.members;
    wizardVideoSelection=d.videoSelection?{...d.videoSelection}:null;
    if(wizardVideoSelection && wizardProjectId)wizardContentCounts={video:wizardVideoSelection.count,dialogue:d.dialogueCount,image:d.graphicsCount};
    wizardImportKinds=[...d.importKinds];wizardImportedGraphics=d.graphicsCount;wizardImportedDialogueFiles=d.dialogueCount;renderWizardImportKinds();
    wizardLinkDays=d.linkDays;wizardTunnelRequested=d.tunnelRequested;
    document.getElementById('np-link-days').value=String(wizardLinkDays);
    const tunnelChoice=document.getElementById('np-tunnel-requested');if(tunnelChoice)tunnelChoice.checked=wizardTunnelRequested;
    wizardUploadIntent = d.uploadIntent; wizardFinalization = d.finalization;
    wizardEnrichmentBaseline=d.enrichmentBaseline; wizardMigrationReview=d.migrationReview;
    wizardPluginDrafts=structuredClone(d.pluginDrafts);
    window.ScriptNekoGameAssets?.reset(wizardPluginDrafts.game_assets?.data ?? null,{import_kinds:wizardImportKinds});
    wizardSpeakerReview=structuredClone(d.speakerReview);
    document.getElementById('np-mode-' + wizardMode).checked = true;
    document.getElementById('np-access-' + wizardAccess).checked = true;
    uploadedProjectFiles = d.files || [];
    if (uploadedProjectFiles.length > 0) {
        const infoBox = document.getElementById('np-files-info');
        infoBox.style.display = 'block';
        infoBox.textContent = t('wizard.uploadedFound').replace('{n}', uploadedProjectFiles.length);
    }
    document.getElementById('np-prompt').value = d.prompt || '';
    wizardContext=structuredClone({characters:d.characters,glossary:d.glossary,storyContext:d.storyContext});
    ++wizardContextVersion;renderWizardContextEditors();
    const engSel = document.getElementById('np-engine');
    if (engSel) engSel.value = d.engine || '';
    setWizardLanguagePair(d);
    const savedTemplates = d.templates;
    if (savedTemplates) await refreshWizardTemplates(savedTemplates);
    else if (allTemplates.length === 0) await refreshWizardTemplates();
    wizardStage = d.stage;
    if (wizardProjectId && wizardDraftStore.requiresLanguagePairRefresh()) {
        // Historical browser drafts did not record the pair. Read only those
        // fields from the saved project, keeping local edits and the original
        // configuration revision so a later CAS still detects server changes.
        const configuration=await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(wizardProjectId)+'/configuration');
        setWizardLanguagePair(configuration);
    }
}

async function openNewProjectModal(forceResume = false, projectDraft = null) {
    if (wizardOperationBusy()) return;
    mountWizardLanguagePickers();
    document.getElementById('np-feedback').hidden=true;
    let _draft;
    try {
        wizardDraftStore = createWizardDraftStore();
        _draft = wizardDraftStore.read();
        if (_draft && projectDraft && _draft.projectId !== projectDraft.projectId) throw {draftCode:'occupied'};
        if (_draft && !forceResume) {
            const store=wizardDraftStore, snapshot=store.snapshot();
            if (!(await ScriptNekoDialogs.confirm(t('wizard.resumeConfirm').replace('{name}', _draft.name || _draft.folder),{title:t('wizard.feedback.resumeTitle'),confirmLabel:t('wizard.feedback.resume')}))) return;
            if (wizardBusy || wizardDraftStore!==store) return;
            if (store.raw()!==snapshot) throw {draftCode:'changed'};
        }
        if (!_draft && projectDraft) {
            wizardBusy = true;
            const id = projectDraft.projectId;
            if (!id) throw {draftCode:'invalid'};
            const project = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(id));
            const saved = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(id) + '/configuration');
            const nativeDraft=await window.ScriptNekoGameAssets?.projectDraft(project);
            if (project.id !== id || project.status !== 'draft') throw {draftCode:'changed'};
            _draft = {...ScriptNekoWizardDrafts.empty(), name:project.name, folder:project.folder,
                wizFolder:project.folder, projectId:id, files:projectDraft.files || [],
                configurationRevision:saved.revision, templates:saved.templates, engine:saved.engine,
                source_locale:saved.source_locale, target_locale:saved.target_locale,
                importKinds:nativeDraft?.import_kinds || project.import_kinds || ['dialogue','image'],
                graphicsCount:nativeDraft?.inspection?.image ?? project.graphics_count ?? 0,
                dialogueCount:nativeDraft?(projectDraft.files?.length || nativeDraft.inspection?.dialogue || 0):(project.dialogue_count || 0),
                prompt:saved.prompt, glossary:saved.glossary, characters:saved.characters, storyContext:saved.story_context,
                enrichmentBaseline:{characters:saved.characters,glossary:saved.glossary,storyContext:saved.story_context},stage:'formats',
                ...(nativeDraft ? {pluginDrafts:{game_assets:{data:nativeDraft,suggestions:{}}}} : {})};
            if(nativeDraft?.inspection?.dialogue===0 && nativeDraft.inspection.image>0
                || _draft.importKinds.includes('image') && _draft.graphicsCount>0 && _draft.dialogueCount===0)_draft.stage='glossary';
            await wizardDraftStore.write(_draft);
        }
    } catch (error) { wizardDraftError(error); return; }
    finally { wizardBusy = false; }
    wizardProjectId = wizardUploadId = wizardConfigurationRevision = "";
    wizardMode = 'manual'; wizardAccess = 'private'; wizardMembers = [];
    resetWizardContent();
    wizardImportKinds=['dialogue','image'];wizardImportedGraphics=0;wizardImportedDialogueFiles=0;renderWizardImportKinds();
    resetWizardMembersDialog();wizardLinkDays=30;wizardTunnelRequested=false;
    document.getElementById('np-link-days').value='30';
    const tunnelChoice=document.getElementById('np-tunnel-requested');if(tunnelChoice)tunnelChoice.checked=false;
    wizardUploadIntent = wizardFinalization = null;
    wizardEnrichmentBaseline=null; wizardMigrationReview=false; wizardEnrichmentBusy=false; wizardPluginApplyBusy=false; ++wizardEnrichmentRequest;
    wizardContext={characters:[],glossary:[],storyContext:''};
    ++wizardContextVersion;wizardContextImportBusy=false;
    for(const kind of ['characters','glossary']) {wizardContextPages[kind]=0;document.getElementById('np-'+kind+'-search').value='';document.getElementById('np-'+kind+'-import-status').textContent='';}
    renderWizardContextEditors();
    resetWizardAccountForm();
    wizardPluginDrafts={};wizardSetupBusy=false;wizardAdoption=Promise.resolve();wizardConfigurationNeedsRefresh=false;
    window.ScriptNekoGameAssets?.reset();
    wizardSpeakerReview=null;wizardSpeakerDiscovery=null;++wizardMappingRequest;
    wizardMappingView?.destroy();wizardMappingView=null;
    document.getElementById('np-character-mapping').replaceChildren();
    wizardAccounts = []; wizardMembersLoaded = wizardMembersLoading = false; ++wizardMemberRequest;
    document.getElementById('np-mode-manual').checked = true;
    window.ScriptNekoAutomation?.restoreWizard(null);
    document.getElementById('np-access-private').checked = true;
    document.getElementById('np-members').replaceChildren();
    document.getElementById('np-member-filter').value = '';
    document.getElementById('np-members-status').textContent = '';
    document.getElementById('np-members-retry').hidden = true;
    wizardStage = 'start';
    document.getElementById('np-name').value = '';
    document.getElementById('np-name').classList.remove('input-error');
    const nameErr = document.getElementById('np-name-error');
    if (nameErr) nameErr.style.display = 'none';
    // Szkice (status 'draft') nie blokują nazwy — wznowiony kreator używa tej samej nazwy
    _existingProjectNames = Object.values(window.__projectsCache || {})
        .filter(p => p.status !== 'draft')
        .map(p => (p.name || '').trim().toLowerCase()).filter(Boolean);
    document.getElementById('np-folder').value = '';
    document.getElementById('np-folder').dataset.generatedName = '';
    document.getElementById('np-prompt').value = '';
    wizardLunaOpening=false;
    const lunaStatus=document.getElementById('np-luna-status');
    lunaStatus.hidden=true;lunaStatus.textContent='';
    const ocrStatus=document.getElementById('np-ocr-status');
    ocrStatus.hidden=true;ocrStatus.textContent='';
    wizardFileSource='library';renderWizardFileSource();
    const presetSel = document.getElementById('np-preset-select');
    if (presetSel) presetSel.value = '';
    ++wizardInputVersion;wizardInputAbort?.abort();wizardInputAbort=null;wizardInputBusy=wizardInputReading=false;wizardTransferPhase="";wizardInputSelection=null;wizardInputSource=null;wizardInputNeedsChoice=false;
    wizardLibraryPicker?.clearSelection();wizardInputDirectory='webkitdirectory' in document.getElementById('np-import-directory');renderWizardInputMode();
    closeWizardInputPicker();resetWizardInputDrag();
    for(const id of ['np-import-files','np-import-directory'])document.getElementById(id).value='';
    const inputLabel=document.getElementById('np-zip-filename');
    inputLabel.textContent=t('v3.design.wizard.noArchive');inputLabel.setAttribute('data-i18n','v3.design.wizard.noArchive');inputLabel.classList.remove('selected');

    uploadedProjectFiles = [];
    currentWizardFolder = "";
    document.getElementById('np-files-info').style.display = 'none';
    const engSel = document.getElementById('np-engine');
    if (engSel) engSel.value = '';
    setWizardLanguagePair();

    renderTemplateChecklist('np-template');

    ++wizardFoldersVersion;

    const restoredDraft = !!_draft;
    wizardBusy=true;
    try {
        if (_draft) await _restoreWizardDraft(_draft);
        else loadGlobalPromptToWizard();
    } catch (error) {wizardDraftError(error);return;}
    finally {wizardBusy=false;}
    try { document.getElementById('np-recover-draft').hidden = !!_draft || !wizardDraftStore.legacy(); }
    catch (_) { document.getElementById('np-recover-draft').hidden = true; }
    if (allTemplates.length === 0 && !restoredDraft) refreshWizardTemplates();

    updateWizardUI();
    document.getElementById('new-project-wizard').classList.add('active');
    void refreshWizardGameLibrary();
    publishWizardProjectState();
    if (wizardMode === 'ai') loadWizardPresets();
    if (wizardAccess === 'team') loadWizardMembers();
    if (wizardProjectId && !wizardMigrationReview && !wizardFinalization && !(await runWizardSetup())) {wizardStage='files';updateWizardUI();await saveWizardDraft();}
    if (wizardStage==='mapping' && !wizardFinalization) await readWizardSpeakers();
}

async function closeNewProjectWizard() {
    const wizard = document.getElementById('new-project-wizard');
    ++wizardLibraryCheck;wizardLibraryPicker?.close();
    closeWizardInputPicker();resetWizardInputDrag();
    if(wizardInputBusy){++wizardInputVersion;wizardInputAbort?.abort();wizardInputAbort=null;window.ScriptNekoGameAssets?.cancelDetection();wizardInputBusy=wizardInputReading=wizardMediaScan=false;updateWizardUI();}
    if(wizardBusy && window.ScriptNekoGameAssets?.isBusy()) {
        // Close the progress view, retaining its durable operation. Native
        // processing already accepted by the server continues independently.
        window.ScriptNekoGameAssets.detach();wizardBusy=false;updateWizardUI();
    }
    if (wizardOperationBusy() || !wizard?.classList.contains('active')) return;
    if(document.getElementById('np-members-dialog').open && !(await closeWizardMembersDialog()))return;
    // Cancel pending source navigation as soon as closing is requested. Draft
    // persistence may wait for another tab while this dialog is still visible.
    const opening = wizardFoldersVersion;
    ++wizardRecipeSourceVersion;
    ++wizardMappingRequest;
    document.dispatchEvent(new CustomEvent('wizard:closing',{detail:{projectId:wizardProjectId || null}}));
    // Zapisz szkic, żeby móc wznowić przerwane tworzenie projektu
    const d = _collectWizardDraft();
    if ((d.name || d.wizFolder) && !(await saveWizardDraft())) return;
    if (opening !== wizardFoldersVersion || wizardOperationBusy()) return;
    wizard.classList.remove('active');
    resetWizardAccountForm();
    publishWizardProjectState();
    // Import plików tworzy folder projektu na dysku — po zamknięciu kreatora
    // (także w połowie) odśwież listę, żeby stan na stronie odpowiadał dyskowi.
    if (typeof fetchStatusSnapshot === 'function') fetchStatusSnapshot();
}

let wizardProviderSettingsBusy = false;
async function openWizardProviderSettings() {
    if (wizardBusy || wizardProviderSettingsBusy) return;
    wizardProviderSettingsBusy = true;
    const opening = wizardFoldersVersion;
    try {
        await closeNewProjectWizard();
        if (opening !== wizardFoldersVersion || document.getElementById('new-project-wizard').classList.contains('active')) return;
        openTranslationSettings();
    } finally { wizardProviderSettingsBusy = false; }
}

function wizardUsesNativeFormats() {
    const native=window.ScriptNekoGameAssets?.readDraft(),profile=window.ScriptNekoGameAssets?.selectedProfile();
    if(!native?.enabled || !profile)return false;
    // A ready native import owns its generated recipes. Before import, only
    // the exact fingerprint-confirmed selection can hide the format stage.
    if(native.state==='ready')return !!currentWizardFolder && getSelectedTemplateNames('np-template').length>0;
    const detection=window.ScriptNekoGameAssets?.getDetection();
    return detection?.matched===true && detection.status==='confirmed' && detection.profile_id===native.profile_id
        && detection.candidates.some(candidate=>candidate.confirmed && candidate.profile_id===native.profile_id && candidate.version===native.profile_version);
}
function wizardAfterFilesStage() {
    const ids=wizardStepIds();return wizardStages[ids[ids.indexOf(10)+1]];
}
function wizardStepIds() {
    const graphicsOnly=wizardGraphicsOnly();
    const formats=!graphicsOnly && !wizardUsesNativeFormats();
    if(wizardMode==='ai' && window.ScriptNekoAutomation?.isWizardMadman())return [1,10,...(formats?[2]:[]),3,4];
    const enrichment=!!document.querySelector('[data-plugin-slot="wizard.enrichment"] > *');
    if(wizardMode==='ai')return [1,10,...(formats?[2]:[]),...(enrichment?[9]:[]),6,3,...(!graphicsOnly?[7]:[]),...(!graphicsOnly&&wizardContext.characters.length?[5]:[]),8,4];
    return [1,10,...(formats?[2]:[]),8,...(enrichment?[9]:[]),...(!graphicsOnly&&wizardContext.characters.length?[5]:[]),4];
}
function wizardMaxStep() { return wizardStepIds().length; }

function wizardContextNode(tag,className,text) {
    const node=document.createElement(tag);if(className)node.className=className;if(text!==undefined)node.textContent=text;return node;
}
function wizardContextField(kind,index,key,label,tag='input') {
    const entry=wizardContext[kind][index],wrapper=wizardContextNode('label','sn-wizard-entry-field');
    const control=wizardContextNode(tag,tag==='select'?'form-select':tag==='textarea'?'form-textarea':'form-input');
    control.id='np-'+kind+'-'+(entry.id || index)+'-'+key;wrapper.htmlFor=control.id;
    wrapper.append(wizardContextNode('span','form-label',t(label)),control);
    control.dataset.wizardField=key;control.disabled=wizardOperationBusy() || !!wizardFinalization;
    if(tag==='select') {
        for(const gender of ['N','F','M']) {const option=wizardContextNode('option',null,t('v3.wizard.characters.gender'+gender));option.value=gender;control.append(option);}
    } else {control.maxLength=100000;if(tag==='textarea')control.rows=kind==='characters'?3:2;else control.type='text';}
    control.value=entry[key];
    control.oninput=()=>{
        if(wizardOperationBusy() || wizardFinalization || wizardContext[kind][index]!==entry)return;
        control.removeAttribute('aria-invalid');
        entry[key]=control.value;++wizardContextVersion;publishWizardProjectState();
        document.getElementById('np-'+kind+'-import-status').textContent='';
    };
    control.onchange=()=>{if(!wizardOperationBusy() && !wizardFinalization)void saveWizardDraft();};
    return wrapper;
}
async function openWizardGenderChecks(ids) {
    if(wizardOperationBusy() || wizardFinalization || !wizardProjectId || !window.ScriptNekoCharacterGender)return;
    const projectId=wizardProjectId,opening=wizardFoldersVersion;
    if(!await saveWizardContext() || projectId!==wizardProjectId || opening!==wizardFoldersVersion)return;
    const revision=wizardConfigurationRevision,characters=structuredClone(wizardContext.characters);
    await window.ScriptNekoCharacterGender.open({api:scriptNekoApi,projectId,revision,characters,initialProvider:document.getElementById('np-engine').value,
        onConfigureProvider:async()=>{
            if(projectId!==wizardProjectId || opening!==wizardFoldersVersion || wizardOperationBusy())return;
            wizardStage='ai';updateWizardUI();await saveWizardDraft();
            document.getElementById('np-engine').focus();
        },
        initialIds:ids || characters.filter(row=>row.gender==='N').slice(0,20).map(row=>row.id),
        getCharacter:id=>wizardContext.characters.find(row=>row.id===id),
        isCurrent:()=>projectId===wizardProjectId && opening===wizardFoldersVersion && document.getElementById('new-project-wizard')?.classList.contains('active'),
        onApply(id,hint,check){
            if(projectId!==wizardProjectId || opening!==wizardFoldersVersion || wizardConfigurationRevision!==check.configuration_revision || wizardOperationBusy())return false;
            const character=wizardContext.characters.find(row=>row.id===id);if(!character)return false;
            character.gender=hint;++wizardContextVersion;renderWizardContextEntries('characters');publishWizardProjectState();void saveWizardDraft();return true;
        }});
}
function renderWizardContextEditors() {
    for(const kind of ['characters','glossary'])renderWizardContextEntries(kind);
}
function filterWizardContext(kind) {wizardContextPages[kind]=0;renderWizardContextEntries(kind);}
function renderWizardContextEntries(kind) {
    const container=document.getElementById('np-'+kind+'-entries');if(!container)return;
    const query=document.getElementById('np-'+kind+'-search').value.trim().toLocaleLowerCase();
    const rows=wizardContext[kind].map((entry,index)=>({entry,index})).filter(({entry})=>(kind==='characters'?entry.name+' '+entry.desc:entry.term+' '+entry.trans).toLocaleLowerCase().includes(query));
    const maxPage=Math.max(0,Math.ceil(rows.length/wizardContextPageSize)-1);wizardContextPages[kind]=Math.min(wizardContextPages[kind],maxPage);
    const offset=wizardContextPages[kind]*wizardContextPageSize;
    container.replaceChildren();
    if(!rows.length)container.append(wizardContextNode('p','sn-wizard-collection-empty',t(query?'v3.wizard.collection.noMatches':'v3.wizard.'+kind+'.empty')));
    for(const {entry,index} of rows.slice(offset,offset+wizardContextPageSize)) {
        const row=wizardContextNode(kind==='characters'?'article':'div',kind==='characters'?'sn-wizard-character-entry':'sn-wizard-glossary-entry');
        row.dataset.wizardEntry=String(index);if(entry.id)row.dataset.characterId=entry.id;
        const remove=wizardContextNode('button','btn btn-secondary sn-wizard-entry-remove','×');remove.type='button';remove.dataset.wizardRemove='';remove.setAttribute('aria-label',t('common.delete'));remove.disabled=wizardOperationBusy() || !!wizardFinalization;
        remove.onclick=()=>{
            if(wizardOperationBusy() || wizardFinalization)return;
            wizardContext[kind].splice(index,1);++wizardContextVersion;renderWizardContextEntries(kind);updateWizardUI();void saveWizardDraft();
        };
        if(kind==='characters') {
            const header=wizardContextNode('div','sn-wizard-character-entry-head');
            header.append(wizardContextField(kind,index,'name','v3.wizard.characters.name'),wizardContextField(kind,index,'gender','v3.wizard.characters.gender','select'),remove);row.append(header);
            const check=wizardContextNode('button','btn btn-secondary',t('v3.characterGender.check'));check.type='button';check.disabled=wizardOperationBusy() || !!wizardFinalization;check.onclick=()=>void openWizardGenderChecks([entry.id]);row.append(check);
            row.append(wizardContextField(kind,index,'desc','v3.wizard.characters.description','textarea'));
            if(entry.external_refs.length)row.append(wizardContextNode('small','sn-wizard-entry-source',t('v3.wizard.characters.source',{source:[...new Set(entry.external_refs.map(ref=>ref.namespace.toUpperCase()))].join(', ')})));
        } else row.append(wizardContextField(kind,index,'term','v3.wizard.glossary.term','textarea'),wizardContextField(kind,index,'trans','v3.wizard.glossary.translation','textarea'),remove);
        container.append(row);
    }
    const navigation=document.getElementById('np-'+kind+'-pages');navigation.replaceChildren();
    navigation.append(wizardContextNode('span','form-help',t('v3.wizard.collection.count',{count:wizardContext[kind].length,visible:rows.length})));
    if(maxPage) {
        for(const [label,next] of [['previous',wizardContextPages[kind]-1],['next',wizardContextPages[kind]+1]]) {
            const button=wizardContextNode('button','btn btn-secondary',t('v3.wizard.collection.'+label));button.type='button';button.dataset.wizardPageAllowed=String(next>=0 && next<=maxPage);button.disabled=next<0 || next>maxPage;
            button.onclick=()=>{if(wizardOperationBusy() || next<0 || next>maxPage)return;wizardContextPages[kind]=next;renderWizardContextEntries(kind);container.querySelector('[data-wizard-field]')?.focus({preventScroll:true});revealWizardSection(container,'start');};navigation.append(button);
        }
        navigation.append(wizardContextNode('span','form-help',t('v3.wizard.collection.page',{page:wizardContextPages[kind]+1,total:maxPage+1})));
    }
}
function addWizardContextEntry(kind) {
    if(wizardOperationBusy() || wizardFinalization || !['characters','glossary'].includes(kind))return;
    if(wizardContext[kind].length>=10000){wizardFeedback(t('v3.wizard.collection.limit'));return;}
    wizardContext[kind].unshift(kind==='characters'?ScriptNekoWizardDrafts.newCharacter():{term:'',trans:''});
    ++wizardContextVersion;document.getElementById('np-'+kind+'-search').value='';wizardContextPages[kind]=0;
    renderWizardContextEntries(kind);updateWizardUI();void saveWizardDraft();
    document.querySelector('#np-'+kind+'-entries [data-wizard-field]')?.focus();
}
function validateWizardContextEntries(kind) {
    try {
        if(kind==='glossary')ScriptNekoGlossaryCsv.validate(wizardContext.glossary);
        else {
            const missing=wizardContext.characters.findIndex(row=>!row.name.trim() && !row.speakers.includes(''));
            if(missing!==-1) {
                document.getElementById('np-characters-search').value='';
                wizardContextPages.characters=Math.floor(missing/wizardContextPageSize);
                renderWizardContextEntries('characters');
                const field=document.querySelector('#np-characters-entries [data-wizard-entry="'+missing+'"] [data-wizard-field="name"]');
                field?.setAttribute('aria-invalid','true');
                field?.focus();
                throw new Error(t('v3.wizard.characters.nameRequired'));
            }
            if(new TextEncoder().encode(JSON.stringify(wizardContext.characters)).byteLength>4*1024*1024)throw new Error(t('v3.wizard.collection.limit'));
        }
        document.getElementById('np-'+kind+'-import-status').textContent='';return true;
    } catch(error) {
        wizardContextProblem(kind,kind==='glossary' && ['limit','encoding','term','duplicate'].includes(error.code)?t('glossary.csv.'+error.code):error.message,error.row);
        return false;
    }
}
async function importWizardContextFile(input,kind) {
    const file=input.files?.[0];input.value='';
    if(!file || wizardOperationBusy() || wizardFinalization || !['characters','glossary'].includes(kind))return;
    const opening=wizardFoldersVersion,version=wizardContextVersion,projectId=wizardProjectId;
    const current=()=>opening===wizardFoldersVersion && version===wizardContextVersion && projectId===wizardProjectId && document.getElementById('new-project-wizard').classList.contains('active');
    const status=document.getElementById('np-'+kind+'-import-status');
    let applied=false;
    wizardContextImportBusy=true;updateWizardUI();status.dataset.kind='busy';status.textContent=t('common.loading');
    try {
        if(file.size>4*1024*1024)throw Object.assign(new Error(t('v3.wizard.collection.limit')),{code:'limit'});
        const bytes=await file.arrayBuffer();if(!current())return;
        const imported=kind==='characters'?ScriptNekoCharacterCsv.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes),(text,options)=>Papa.parse(text,options)):ScriptNekoGlossaryCsv.parse(bytes,Papa);
        if(!imported.length)throw new Error(t('v3.wizard.collection.emptyImport'));
        const combined=[...wizardContext[kind],...imported];
        if(combined.length>10000 || new TextEncoder().encode(JSON.stringify(combined)).byteLength>4*1024*1024)throw Object.assign(new Error(t('v3.wizard.collection.limit')),{code:'limit'});
        if(kind==='glossary'){
            try {ScriptNekoGlossaryCsv.validate(combined);}
            catch(error) {
                if(error.row>wizardContext.glossary.length)error.row-=wizardContext.glossary.length;
                throw error;
            }
        }
        if(!current())return;
        wizardContext[kind]=combined;++wizardContextVersion;document.getElementById('np-'+kind+'-search').value='';wizardContextPages[kind]=0;renderWizardContextEntries(kind);
        applied=true;
        status.dataset.kind='success';
        status.textContent=t('v3.wizard.collection.imported',{count:imported.length});
        await saveWizardDraft();
    } catch(error) {
        if(current()) {
            const csvKey=kind==='characters'?({csv_columns:'v3.config.csvColumns',csv_gender:'v3.config.csvGender',csv_limit:'v3.config.csvLimit',csv_invalid:'v3.config.csvInvalid'})[error.code]:['limit','encoding','empty','format','ambiguous','term','duplicate'].includes(error.code)?'glossary.csv.'+error.code:null;
            const reason=csvKey?t(csvKey):error instanceof TypeError?t('v3.wizard.collection.encoding'):error.message;
            const duplicate=error.code==='duplicate' && error.term ? ' „'+error.term+'”' : '';
            wizardContextProblem(kind,t('wizard.feedback.rejected')+' '+reason+duplicate,error.row);
        }
    } finally {
        if(opening===wizardFoldersVersion) {
            wizardContextImportBusy=false;
            if(!applied && projectId===wizardProjectId && version!==wizardContextVersion)status.textContent=t('v3.wizard.collection.changed');
            updateWizardUI();
        }
    }
}

function wizardMappingCharacters() {
    return _collectWizardDraft().characters.map(character=>{
        const portrait=wizardSpeakerDiscovery?.portraits?.find(row=>row.id===character.id)?.portrait;
        return {...character,...(portrait ? {portraitUrl:'/api/v1/projects/'+encodeURIComponent(wizardProjectId)+'/characters/'+character.id+'/portrait/thumbnail?revision='+portrait.revision} : {})};
    });
}
function renderWizardMapping() {
    if (!wizardSpeakerDiscovery) return;
    const data=wizardSpeakerDiscovery, summary=document.getElementById('np-mapping-summary');
    summary.textContent=t('wizard.characterMapping.scanSummary',{files:data.summary.files_parsed,dialogues:data.summary.dialogues_total});
    const warning=document.getElementById('np-mapping-warning'), unknown=document.getElementById('np-mapping-unknown');
    warning.hidden=!data.summary.files_failed;
    warning.querySelector('p').textContent=t('wizard.characterMapping.scanWarnings',{count:data.summary.files_failed});
    const list=warning.querySelector('ul');list.replaceChildren();
    for (const file of data.files.filter(file=>file.status==='error')) {
        const item=document.createElement('li');item.textContent=file.file_key;list.append(item);
    }
    unknown.hidden=!data.summary.unknown_speaker_dialogues;
    unknown.textContent=t('wizard.characterMapping.unknownSpeakers',{count:data.summary.unknown_speaker_dialogues});
    const options={characters:wizardMappingCharacters(),speakers:data.speakers.map(row=>({name:row.speaker,count:row.count,samples:row.samples.map(sample=>sample.source)})),disabled:wizardOperationBusy(),t};
    if (wizardMappingView) wizardMappingView.update(options);
    else wizardMappingView=ScriptNekoCharacterMapping.mount(document.getElementById('np-character-mapping'),{
        ...options,onChange:characters=>{
            if (wizardOperationBusy() || wizardFinalization) return;
            // The mapping view adds presentation-only portraits. Keep exactly
            // the canonical configuration fields in durable wizard state.
            wizardContext.characters=characters.map(({id,name,gender,desc,aliases,speakers,external_refs})=>structuredClone({id,name,gender,desc,aliases,speakers,external_refs}));
            ++wizardContextVersion;renderWizardContextEditors();
            publishWizardProjectState();saveWizardDraft();
        }
    });
}

// Discovery uses the selected recipes and original files, without publishing
// editor documents or asking an enrichment plugin to import its data again.
async function readWizardSpeakers({verify=false}={}) {
    if (wizardOperationBusy() || !wizardProjectId || wizardFinalization) return false;
    const recipes=getSelectedTemplateNames('np-template').sort();
    if (!recipes.length) {wizardFeedback(t('wizard.selectTemplateAlert'));return false;}
    const previous=wizardSpeakerReview, acknowledged=document.getElementById('np-mapping-acknowledge').checked;
    const projectId=wizardProjectId, opening=wizardFoldersVersion, request=++wizardMappingRequest;
    const current=()=>request===wizardMappingRequest && opening===wizardFoldersVersion && projectId===wizardProjectId;
    wizardBusy=true;updateWizardUI();
    const status=document.getElementById('np-mapping-status');status.textContent=t('wizard.characterMapping.loading');
    try {
        const base='/api/v1/projects/'+encodeURIComponent(projectId);
        const results=await Promise.allSettled([
            scriptNekoApi.request(base+'/speaker-discovery',{method:'POST',json:{recipe_names:recipes,expected_revision:wizardConfigurationRevision},timeoutMs:0}),
            scriptNekoApi.request(base+'/characters')
        ]);
        if (!current()) return false;
        if (results[0].status==='rejected') throw results[0].reason;
        const data=results[0].value;
        const changed=!!previous && (previous.sourceRevision!==data.source_revision || JSON.stringify(previous.recipeNames)!==JSON.stringify(recipes));
        wizardSpeakerDiscovery={...data,portraits:results[1].status==='fulfilled' ? results[1].value.characters : []};
        wizardSpeakerReview={recipeNames:recipes,sourceRevision:data.source_revision};
        document.getElementById('np-mapping-acknowledge').checked=!changed && acknowledged;
        status.textContent=changed ? t('wizard.characterMapping.changed') : '';
        renderWizardMapping();
        if (!(await saveWizardDraft())) return false;
        return !(verify && changed);
    } catch(error) {
        if (current()) {
            status.textContent=t('wizard.characterMapping.failed');
            if (error.code==='conflict') {
                try {
                    if(current())await reloadWizardConfiguration();
                } catch(reloadError) {wizardFeedback(reloadError.message);}
            } else if (error.code!=='conflict') wizardFeedback(error.message);
        }
        return false;
    } finally {if(current()) {wizardBusy=false;updateWizardUI();}}
}

async function reviewWizardMapping() {
    if (!(await readWizardSpeakers({verify:true}))) return false;
    if (wizardSpeakerDiscovery.summary.files_failed && !document.getElementById('np-mapping-acknowledge').checked) {
        document.getElementById('np-mapping-acknowledge').focus();return false;
    }
    return await saveWizardContext();
}
function loadWizardPresets() {
    if (typeof loadPromptPresets === 'function') loadPromptPresets().then(refreshPresetDropdowns).catch(()=>{});
}
async function changeWizardMode() {
    if (wizardBusy || wizardFinalization) return;
    wizardMode = document.querySelector('input[name="np-mode"]:checked').value;
    if (['characters','ai','prompt'].includes(wizardStage) && wizardMode!=='ai') wizardStage='glossary';
    if (wizardMode === 'ai') loadWizardPresets();
    updateWizardUI();
    if(wizardMode==='ai')revealWizardSection(document.querySelector('[data-wizard-automation-choice]'));
    await saveWizardDraft();
}
async function changeWizardAccess() {
    if (wizardBusy || wizardFinalization) return;
    wizardAccess = document.querySelector('input[name="np-access"]:checked').value;
    const password=document.getElementById('np-new-user-password');
    if (wizardAccess!=='team' && password) password.value='';
    if(wizardAccess!=='link')wizardTunnelRequested=false;
    updateWizardUI();
    await saveWizardDraft();
    if(wizardAccess==='team')openWizardMembersDialog();
    if(wizardAccess==='link')revealWizardSection(document.getElementById('np-link-options'));
}

async function changeWizardLinkOptions() {
    if(wizardOperationBusy() || wizardFinalization)return;
    wizardLinkDays=Number(document.getElementById('np-link-days').value);
    wizardTunnelRequested=wizardAccess==='link' && !!document.getElementById('np-tunnel-requested')?.checked;
    await saveWizardDraft();
}
function resetWizardMembersDialog() {
    const dialog=document.getElementById('np-members-dialog'),state=wizardMembersDialogState;
    wizardMembersDialogState=null;
    if(state){state.parent.inert=state.inert;state.body.style.overflow=state.overflow;state.body.scrollTop=state.scrollTop;}
    if(dialog?.open)dialog.close();
    const password=document.getElementById('np-new-user-password');if(password)password.value='';
    if(state?.trigger?.isConnected && document.getElementById('new-project-wizard').classList.contains('active'))state.trigger.focus({preventScroll:true});
}
function openWizardMembersDialog() {
    if(wizardOperationBusy() || wizardFinalization || wizardStage!=='review' || wizardAccess!=='team')return;
    const dialog=document.getElementById('np-members-dialog');if(dialog.open)return;
    const parent=document.querySelector('.sn-project-wizard'),body=document.querySelector('.sn-project-wizard-body');
    wizardMembersDialogState={parent,body,inert:parent.inert,overflow:body.style.overflow,scrollTop:body.scrollTop,trigger:document.activeElement};
    parent.inert=true;body.style.overflow='hidden';
    dialog.showModal();document.getElementById('np-member-filter').focus({preventScroll:true});
    if(!wizardMembersLoaded)void loadWizardMembers();else renderWizardMembers();
}
async function closeWizardMembersDialog() {
    if(wizardOperationBusy())return false;
    if(!(await saveWizardDraft()))return false;
    resetWizardMembersDialog();updateWizardUI();return true;
}

function renderWizardMembers() {
    const container=document.getElementById('np-members'), focused=container.contains(document.activeElement) ? document.activeElement : null;
    const focusSelector=focused?.dataset.memberSelect ? '[data-member-select="'+focused.dataset.memberSelect+'"]'
        : focused?.dataset.memberRole ? '[data-member-role="'+focused.dataset.memberRole+'"][value="'+focused.value+'"]' : null;
    container.replaceChildren();
    const query=document.getElementById('np-member-filter').value.trim().toLocaleLowerCase();
    const available=wizardAccounts.filter(account=>account.role!=='admin');
    const visible=available.filter(account=>account.username.toLocaleLowerCase().includes(query));
    for (const account of visible) {
        const selected=wizardMembers.find(member=>member.id===account.id);
        const row=document.createElement('div'); row.className='sn-wizard-member'; row.dataset.userId=String(account.id);
        const label=document.createElement('label'); label.className='sn-wizard-member-name';
        const checkbox=document.createElement('input'); checkbox.type='checkbox'; checkbox.checked=!!selected;
        checkbox.dataset.memberSelect=String(account.id); checkbox.disabled=wizardOperationBusy() || !!wizardFinalization || !account.is_active;
        const name=document.createElement('span'); name.textContent=account.username;
        if (!account.is_active) { const inactive=document.createElement('small'); inactive.textContent=t('users.inactive'); name.append(inactive); }
        label.append(checkbox,name); row.append(label);
        const roleGroup=document.createElement('div'); roleGroup.className='sn-wizard-member-roles';
        roleGroup.setAttribute('role','group'); roleGroup.setAttribute('aria-label',t('v3.wizard.rolesFor',{name:account.username}));
        for (const role of ['translator','proofreader','editor']) {
            const roleLabel=document.createElement('label'), input=document.createElement('input'); input.type='checkbox'; input.value=role;
            input.dataset.memberRole=String(account.id); input.checked=selected?.roles.includes(role) || false;
            input.disabled=!selected || wizardOperationBusy() || !!wizardFinalization || !account.is_active;
            roleLabel.append(input,document.createTextNode(t('roles.'+role))); roleGroup.append(roleLabel);
        }
        checkbox.onchange=async()=>{
            if (wizardOperationBusy() || wizardFinalization) return;
            wizardMembers=wizardMembers.filter(member=>member.id!==account.id);
            if (checkbox.checked) wizardMembers.push({id:account.id,roles:['translator']});
            renderWizardMembers(); await saveWizardDraft();
        };
        roleGroup.onchange=async()=>{
            if (wizardOperationBusy() || wizardFinalization) return;
            const member=wizardMembers.find(member=>member.id===account.id);
            if (!member) return;
            const selectedRoles=Array.from(roleGroup.querySelectorAll('input:checked')).map(input=>input.value);
            if (!selectedRoles.length) { renderWizardMembers(); document.getElementById('np-members-status').textContent=t('v3.wizard.roleRequired'); return; }
            member.roles=selectedRoles; await saveWizardDraft();
        };
        row.append(roleGroup); container.append(row);
    }
    if (focusSelector) container.querySelector(focusSelector)?.focus({preventScroll:true});
    document.getElementById('np-members-status').textContent=!available.length ? t('v3.wizard.noCollaborators') : !visible.length ? t('v3.wizard.noMatchingCollaborators') : '';
}
async function loadWizardMembers() {
    if (wizardMembersLoading) return false;
    const request=++wizardMemberRequest, opening=wizardFoldersVersion;
    wizardMembersLoading=true;
    updateWizardAccountForm();
    const status=document.getElementById('np-members-status'), retry=document.getElementById('np-members-retry');
    status.textContent=t('common.loading'); retry.hidden=true;
    try {
        const accounts=[]; let offset=0;
        while (true) {
            const page=await scriptNekoApi.request('/api/v1/users?limit=100&offset='+offset);
            if (request!==wizardMemberRequest || opening!==wizardFoldersVersion) return false;
            accounts.push(...page.items); offset+=page.items.length;
            if (offset>=page.total || !page.items.length) break;
        }
        wizardAccounts=accounts; wizardMembersLoaded=true; renderWizardMembers();
        return true;
    } catch(error) {
        if (request===wizardMemberRequest && opening===wizardFoldersVersion) { status.textContent=t('v3.wizard.membersUnavailable'); retry.hidden=false; }
        return false;
    } finally { if (request===wizardMemberRequest) {wizardMembersLoading=false;updateWizardAccountForm();} }
}

function resetWizardAccountForm() {
    document.getElementById('np-new-user-form')?.reset();
    const panel=document.getElementById('np-new-user-panel');if(panel)panel.open=false;
    const status=document.getElementById('np-new-user-status');if(status)status.textContent='';
    wizardAccountCreationUncertain='';
}
function updateWizardAccountForm() {
    const form=document.getElementById('np-new-user-form');if(!form)return;
    const blocked=wizardAccountCreationUncertain===document.getElementById('np-new-user-name').value.trim();
    document.getElementById('np-new-user-submit').disabled=wizardOperationBusy() || wizardMembersLoading || !!wizardFinalization || blocked;
    document.getElementById('np-new-user-refresh').hidden=!wizardAccountCreationUncertain;
}
async function createWizardUser(event) {
    event.preventDefault();
    const form=document.getElementById('np-new-user-form');
    if (!form || event.target!==form || wizardOperationBusy() || wizardMembersLoading || wizardFinalization || wizardStage!=='review' || wizardAccess!=='team') return;
    const username=document.getElementById('np-new-user-name').value.trim();
    const passwordInput=document.getElementById('np-new-user-password');
    const status=document.getElementById('np-new-user-status');
    document.getElementById('np-new-user-name').value=username;
    if (!form.reportValidity() || username===wizardAccountCreationUncertain) return;
    const roles=Array.from(form.querySelectorAll('[name="np-new-user-role"]:checked')).map(input=>input.value);
    if (!roles.length) {status.textContent=t('v3.wizard.roleRequired');return;}
    const opening=wizardFoldersVersion,password=passwordInput.value;
    wizardAccountCreationBusy=true;updateWizardUI();status.textContent=t('v3.wizard.creatingUser');
    try {
        // Account creation has no idempotency receipt. Only its definite,
        // validated response permits selecting a newly created collaborator.
        const account=await scriptNekoApi.request('/api/v1/users',{method:'POST',json:{username,password,role:'translator'}});
        if (!Number.isSafeInteger(account?.id) || account.id<=0 || account.username!==username || account.role!=='translator' || account.is_active!==true) {
            throw Object.assign(new Error(t('v3.wizard.userCreationUncertain')),{uncertain:true});
        }
        passwordInput.value='';
        if (opening!==wizardFoldersVersion) return;
        await loadWizardMembers();
        if (opening!==wizardFoldersVersion) return;
        if (!wizardAccounts.some(item=>item.id===account.id)) wizardAccounts.push(account);
        wizardMembers=wizardMembers.filter(member=>member.id!==account.id);
        wizardMembers.push({id:account.id,roles});
        form.reset();wizardAccountCreationUncertain='';
        document.getElementById('np-member-filter').value='';renderWizardMembers();
        status.textContent=t('v3.wizard.userCreated',{name:account.username});
        await saveWizardDraft();
    } catch(error) {
        if (opening!==wizardFoldersVersion) return;
        if (error.uncertain) {
            passwordInput.value='';wizardAccountCreationUncertain=username;
            await loadWizardMembers();
            if (opening!==wizardFoldersVersion) return;
            status.textContent=t('v3.wizard.userCreationUncertain');
        } else {
            status.textContent=error.code==='conflict' ? t('v3.wizard.userExists') : error.message;
            if (error.code==='conflict') await loadWizardMembers();
        }
    } finally {
        wizardAccountCreationBusy=false;
        if (opening===wizardFoldersVersion) updateWizardUI();
    }
}

function revealWizardActiveStep() {
    const progress=document.querySelector('.sn-project-wizard-progress'),activeIndicator=progress?.querySelector('[aria-current="step"]');
    if(progress?.clientWidth && activeIndicator) {
        const rail=progress.getBoundingClientRect(),active=activeIndicator.getBoundingClientRect();
        if(active.left<rail.left)progress.scrollLeft+=active.left-rail.left;
        else if(active.right>rail.right)progress.scrollLeft+=active.right-rail.right;
    }
}
window.addEventListener('resize',()=>{if(document.getElementById('new-project-wizard')?.classList.contains('active'))revealWizardActiveStep();});

function updateWizardUI() {
    window.ScriptNekoAutomation?.renderWizard(wizardMode);
    if(wizardStage==='enrichment' && !wizardStepIds().includes(9))wizardStage=wizardMode==='ai'?(wizardStepIds().includes(6)?'prompt':'ai'):'glossary';
    if(wizardGraphicsOnly() && ['formats','characters','mapping'].includes(wizardStage))wizardStage='glossary';
    if(wizardStage==='formats' && !wizardStepIds().includes(2))wizardStage=wizardAfterFilesStage();
    if (wizardStage==='mapping' && !wizardStepIds().includes(5)) wizardStage=wizardMode==='ai'?'glossary':wizardStepIds().includes(2)?'formats':'glossary';
    const maxStep = wizardMaxStep();
    const ids=wizardStepIds(), current=ids.find(id=>wizardStages[id]===wizardStage), wizardStep=ids.indexOf(current)+1;
    const busy=wizardOperationBusy();
    document.getElementById('new-project-wizard').setAttribute('aria-busy',String(busy));
    const progress=document.querySelector('.sn-project-wizard-progress');
    progress.style.setProperty('--wizard-step-count',String(ids.length));
    progress.toggleAttribute('data-compact',ids.length>=7);
    for(const id of ids){const indicator=document.getElementById('np-step-indicator-'+id);if(indicator)progress.append(indicator);}
    for(const i of [1,10,2,8,9,7,5,3,6,4]) {
        const stepContent = document.getElementById(`np-step-${i}`);
        const indicator = document.getElementById(`np-step-indicator-${i}`);
        if (!stepContent || !indicator) continue;
        indicator.hidden=!ids.includes(i);
        indicator.querySelector('.step-icon').textContent=String(ids.indexOf(i)+1);
        stepContent.classList.toggle('active',i===current);
        if (i === current) {
            stepContent.style.display = 'flex';
            if(i >= 3) stepContent.classList.add('active');
            indicator.classList.add('active');
            indicator.setAttribute('aria-current','step');
        } else {
            stepContent.style.display = 'none';
            indicator.classList.remove('active');
            indicator.removeAttribute('aria-current');
        }
        indicator.classList.toggle('complete',ids.indexOf(i)>=0 && ids.indexOf(i)<wizardStep-1);
    }
    const body=document.querySelector('.sn-project-wizard-body');
    if(body.dataset.wizardStage!==wizardStage){body.dataset.wizardStage=wizardStage;body.scrollTop=0;wizardFeedback();}
    revealWizardActiveStep();
    document.querySelectorAll('#new-project-wizard input, #new-project-wizard select, #new-project-wizard textarea, #new-project-wizard button').forEach(el => { if (!el.closest('[data-plugin-slot],#np-character-mapping,#np-game-library,[data-native-import-cancel]')) el.disabled = busy || !!wizardFinalization; });
    const languageLocked=busy || !!wizardFinalization || !!window.ScriptNekoGameAssets?.hasPending() || !!wizardUploadIntent && !currentWizardFolder;
    for (const picker of wizardLanguagePickers.values()) picker.setDisabled(languageLocked);
    for(const role of ['source','target'])document.getElementById('np-'+role+'-locale').disabled=languageLocked;
    document.querySelectorAll('#new-project-wizard [data-wizard-page-allowed]').forEach(button=>{button.disabled ||= button.dataset.wizardPageAllowed!=='true';});
    wizardMappingView?.update({disabled:busy || !!wizardFinalization});
    for (const id of ['np-name', 'np-folder']) document.getElementById(id).disabled = busy || !!currentWizardFolder;
    for (const id of ['np-name','np-folder']) document.getElementById(id).disabled ||= !!wizardUploadIntent;
    for (const id of ['np-name','np-folder']) document.getElementById(id).disabled ||= !!window.ScriptNekoGameAssets?.hasPending();
    renderWizardImportKinds(wizardStage!=='files' || busy || !!currentWizardFolder || !!wizardFinalization || !!wizardUploadIntent || !!window.ScriptNekoGameAssets?.hasPending());
    window.ScriptNekoGameAssets?.sync({busy,projectExists:!!currentWizardFolder,finalizing:!!wizardFinalization,sourceLocked:wizardStage!=='files' || !!wizardUploadIntent});
    for(const id of ['np-choose-input','np-input-pick-library','np-input-pick-files','np-input-pick-directory','np-import-files','np-import-directory'])document.getElementById(id).disabled=!wizardCanChooseInput();
    const vnFolder=document.getElementById('np-manual-vn-folder');
    if(vnFolder){
        vnFolder.hidden=!wizardLibraryAvailable;
        vnFolder.disabled=!wizardCanChooseInput() || !!wizardUploadIntent;
    }
    for(const source of wizardFileSources){
        const button=document.getElementById('np-source-'+source);if(button)button.disabled=!wizardCanChooseInput();
        if(wizardRecordingSource(source))document.getElementById('np-'+source+'-choose').disabled=!wizardCanChooseInput();
    }
    document.getElementById('np-luna-open').disabled=wizardLunaOpening || !wizardCanChooseInput();
    document.getElementById('np-ocr-open').disabled=wizardLunaOpening || !wizardCanChooseInput();
    document.getElementById('np-ocr-format').hidden=!wizardOCRFiles();
    renderWizardFileSource();
    document.getElementById('np-input-clear').disabled=!wizardCanChooseInput();
    document.getElementById('np-input-clear').hidden=!wizardInputSelection && !wizardInputSource && !window.ScriptNekoGameAssets?.isEnabled();
    document.getElementById('np-input-pick-directory').hidden=!('webkitdirectory' in document.getElementById('np-import-directory'));
    document.getElementById('np-input-controls').setAttribute('aria-busy',String(wizardInputBusy || wizardLibraryBusy));
    const reading=document.getElementById('np-input-reading');
    const phase=wizardTransferPhase || (wizardInputReading?'wizard.intake.reading':wizardMediaScan?'wizard.intake.videoScan':'');
    const show=!!phase && wizardFileSource==='manual' && !document.querySelector('#np-detection-progress:not([hidden]),#np-archive-progress:not([hidden])');
    if(show){
        const label=document.getElementById('np-input-phase');
        if(label){label.dataset.i18n=phase;label.textContent=t(phase);}
        if(reading.hidden)requestAnimationFrame(()=>{if(!reading.hidden)reading.scrollIntoView({block:'nearest'});});
    }
    reading.hidden=!show;
    const library=document.getElementById('np-game-library');
    if(library?.dataset.inline==='true' && wizardLibraryPicker){
        const active=document.getElementById('new-project-wizard').classList.contains('active');
        const locked=!!window.ScriptNekoGameAssets?.hasPending() || wizardStage!=='files' || !!currentWizardFolder || !!wizardFinalization || !!wizardUploadIntent
            || wizardBusy || wizardInputBusy || wizardScopeBusy || wizardSetupBusy;
        wizardLibraryPicker.sync(locked);
        if(active && wizardStage==='files' && (!window.ScriptNekoGameAssets?.hasPending() || window.ScriptNekoGameAssets?.isBusy())){if(!wizardLibraryPicker.isOpen())void wizardLibraryPicker.open();}
        else if(wizardLibraryPicker.isOpen())wizardLibraryPicker.close();
    }
    if(!wizardCanChooseInput()){closeWizardInputPicker();resetWizardInputDrag();}
    document.getElementById('np-upload-retry').hidden=!wizardUploadIntent || !!currentWizardFolder;
    if (currentWizardFolder) document.getElementById('np-zip-filename').textContent=t('wizard.uploadedFound').replace('{n}',uploadedProjectFiles.length);
    document.getElementById('np-members-summary-panel').hidden=wizardAccess!=='team';
    document.getElementById('np-members-summary').textContent=t('v3.wizard.membersSummary',{count:wizardMembers.length});
    document.getElementById('np-link-options').hidden=wizardAccess!=='link';
    const nonGuestHelp=document.getElementById('np-non-guest-help');
    if(nonGuestHelp)nonGuestHelp.hidden=wizardAccess==='link';
    const tunnelChoice=document.getElementById('np-tunnel-requested');if(tunnelChoice)tunnelChoice.checked=wizardTunnelRequested;
    document.querySelectorAll('#np-members input[data-member-role]').forEach(input=>{
        input.disabled=busy || !!wizardFinalization || !wizardMembers.some(member=>member.id===Number(input.dataset.memberRole)) || !wizardAccounts.find(account=>account.id===Number(input.dataset.memberRole))?.is_active;
    });
    document.querySelectorAll('#np-members input[data-member-select]').forEach(input=>{ input.disabled=busy || !!wizardFinalization || !wizardAccounts.find(account=>account.id===Number(input.dataset.memberSelect))?.is_active; });
    const btnBack = document.getElementById('np-btn-back');
    const btnNext = document.getElementById('np-btn-next');
    const btnFinish = document.getElementById('np-btn-finish');
    btnBack.disabled = btnNext.disabled = btnFinish.disabled = busy;
    btnBack.disabled ||= !!wizardFinalization; btnNext.disabled ||= !!wizardFinalization;
    if(wizardStage==='files' && !currentWizardFolder){
        if(wizardRecordingSource() && !wizardOCRSelection())btnNext.disabled=true;
        if(wizardVNRescanNeeded()){
            btnNext.disabled=true;
            wizardFeedback(t('gameAssets.vnRescan'));
        }
        btnNext.disabled ||= document.getElementById('np-game-new-attempt')?.hidden===false
            || document.getElementById('np-archive-progress')?.hidden===false;
        btnNext.disabled ||= !!wizardInputSource?.issue && !window.ScriptNekoGameAssets?.isEnabled() || wizardNoImportableFiles()===true;
    }
    const closeDisabled=busy && !wizardInputBusy && !window.ScriptNekoGameAssets?.isBusy();
    document.querySelector('#new-project-wizard .modal-close').disabled=closeDisabled;
    const cancel=document.querySelector('#new-project-wizard .sn-wizard-cancel');
    if(cancel) {
        cancel.disabled=closeDisabled;
        const key=busy?'common.close':'common.cancel';
        cancel.textContent=t(key);cancel.setAttribute('data-i18n',key);
    }
    btnBack.style.display = wizardStep > 1 ? 'block' : 'none';
    if (wizardStep === maxStep) { btnNext.style.display = 'none'; btnFinish.style.display = 'block'; }
    else { btnNext.style.display = 'block'; btnFinish.style.display = 'none'; }
    if(!busy && !wizardFinalization){
        const nextLabel=wizardStage==='formats' && !allTemplates.length
            ?wizardOCRFiles()?'ocr.use':'v3.design.wizard.createFormat':'wizard.next';
        btnNext.setAttribute('data-i18n',nextLabel);
        btnNext.textContent=t(nextLabel);
    }
    const stepLabel=document.getElementById('np-step-label');
    if (stepLabel) stepLabel.textContent=t('v3.design.wizard.stepCount',{step:wizardStep,total:maxStep});
    const summary=document.getElementById('np-summary');
    if (summary) {
        const draft=_collectWizardDraft();
        summary.textContent=t('v3.design.wizard.summary',{name:draft.name || draft.folder,files:wizardImportedDialogueFiles,graphics:wizardImportedGraphics,formats:draft.templates.length,terms:draft.glossary.length,characters:draft.characters.length});
    }

    const aiDeferred=wizardMode==='ai' && !document.getElementById('np-engine').value;
    for(const id of ['np-ai-deferred','np-review-ai-deferred']){const notice=document.getElementById(id);if(notice)notice.hidden=!aiDeferred;}
    const finishStatus=document.getElementById('np-finish-status');
    finishStatus.hidden=!wizardFinalization;
    if (wizardFinalization && !wizardBusy) finishStatus.textContent=t('v3.wizard.finishPending');
    if (!wizardBusy) { btnFinish.textContent=t(wizardFinalization?'v3.wizard.retryFinish':'wizard.finish'); btnFinish.setAttribute('data-i18n',wizardFinalization?'v3.wizard.retryFinish':'wizard.finish'); }
    wizardAutomationReview();
    document.getElementById('np-migration-review').hidden=!wizardMigrationReview;
    document.getElementById('np-review-migration').disabled=busy;
    updateWizardAccountForm();
    publishWizardProjectState();
}

async function wizardNext() {
    if (wizardOperationBusy() || wizardFinalization || document.getElementById('np-members-dialog').open) return;
    const btnNext = document.getElementById('np-btn-next');
    if(wizardStage==='files' && document.getElementById('np-archive-progress')?.hidden===false)return;
    wizardFeedback();

    // The first screen records project choices only. File selection and all
    // import operations belong to their own stable, resumable stage.
    if (wizardStage === 'start') {
        autoFillProjectFolder();
        const name=document.getElementById('np-name').value.trim();
        if(!name || !document.getElementById('np-folder').value){wizardNameMissing();return;}
        if(!currentWizardFolder && !validateProjectName()){document.getElementById('np-name').focus();return;}
        wizardStage='files';wizardBusy=true;updateWizardUI();
        try {if(!(await saveWizardDraft()))wizardStage='start';}
        finally {wizardBusy=false;updateWizardUI();}
        return;
    }

    if (wizardStage === 'files') {
        if(wizardRecordingSource() && !currentWizardFolder && !wizardOCRSelection())return;
        if(wizardVNRescanNeeded()){wizardFeedback(t('gameAssets.vnRescan'));return;}
        autoFillProjectFolder();
        const name = document.getElementById('np-name').value.trim();
        const folder = document.getElementById('np-folder').value;
        if(!name || !folder) { wizardFeedback(t('wizard.needName')); return; }
        if(!currentWizardFolder && !validateProjectName()) { document.getElementById('np-name').focus(); return; }
        if(wizardNoImportableFiles()){wizardFeedback(t('wizard.feedback.noContent'));return;}
        if(wizardUploadIntent && window.ScriptNekoGameAssets?.isEnabled()){wizardFeedback(t('v3.wizard.sameArchiveRequired'));return;}
        if(wizardInputNeedsChoice && !window.ScriptNekoGameAssets?.isEnabled()){
            if(wizardInputSource?.issue){
                const detail=document.getElementById('np-game-detection-status');
                detail.scrollIntoView({block:'nearest'});
                detail.querySelector('button')?.focus();return;
            }
            wizardFeedback(t('gameAssets.selectProfile'));return;
        }
        if(window.ScriptNekoGameAssets?.isEnabled() && !currentWizardFolder) {
            const nativeOpening=wizardFoldersVersion;
            const libraryTitle=wizardFileSource==='library' && document.getElementById('np-library-progress-title')?.textContent;
            const importedName=libraryTitle || window.ScriptNekoGameAssets.selectedProfileName?.() || name;
            wizardBusy=true;updateWizardUI();
            try {
                const languages=_collectWizardDraft();
                const data=await window.ScriptNekoGameAssets.importFiles({name,folder,videos:wizardVideoSelection?.enabled,
                    source_locale:languages.source_locale,target_locale:languages.target_locale,import_kinds:[...wizardImportKinds]});
                if(nativeOpening!==wizardFoldersVersion || !document.getElementById('new-project-wizard').classList.contains('active'))return;
                uploadedProjectFiles=data.files;
                wizardImportedGraphics=data.inspection?.image || 0;
                wizardImportedDialogueFiles=data.files.length;
                currentWizardFolder=data.project.folder;wizardProjectId=data.project.id;
                await saveWizardVideos(wizardProjectId);
                if(!(await saveWizardDraft()))return;
                await resolveWizardProject();await refreshWizardTemplates(data.templates);
                wizardBusy=false;updateWizardUI();
                if(!(await runWizardSetup()))return;
                const infoBox=document.getElementById('np-files-info');
                infoBox.style.display=uploadedProjectFiles.length?'block':'none';
                infoBox.textContent=t('wizard.uploadedFound').replace('{n}',uploadedProjectFiles.length);
                wizardStage=wizardAfterFilesStage();updateWizardUI();
                wizardFeedback(t('wizard.feedback.imported',{name:importedName}),'success');
                await saveWizardDraft();
            } catch(error) {
                const onPanel=error.code==='gameAssets.cancelUnconfirmed' && document.getElementById('np-archive-progress')?.hidden===false;
                if(!onPanel && !['gameAssets.detached','gameAssets.cancelled'].includes(error.code) && nativeOpening===wizardFoldersVersion)
                    wizardFeedback(error.code==='gameAssets.sourceLocaleMismatch' || error.code==='gameAssets.failed' ? error.message
                        :['unsupported_filesystem','project.unsupportedFilesystem'].includes(error.code) ? t('project.unsupportedFilesystem')
                        :error.code?.startsWith('gameAssets.') ? t(error.code) : t('wizard.error')+error.message);
            } finally {
                if(nativeOpening===wizardFoldersVersion){wizardBusy=false;btnNext.textContent=t('wizard.next');updateWizardUI();}
            }
            return;
        }
        if(currentWizardFolder || !wizardInputSelection) {
            // A confirmed import already owns these files. Revisiting Files
            // must not replay its frozen upload with newly edited languages.
            // Unconfirmed imports still require the exact original selection.
            if (currentWizardFolder) {
                wizardBusy = true; btnNext.disabled = true;
                try {
                    await resolveWizardProject();wizardBusy=false;updateWizardUI();
                    if (!(await runWizardSetup())) return;
                    wizardStage=wizardAfterFilesStage(); await saveWizardDraft();
                }
                catch (error) { wizardFeedback(error.message); }
                finally { wizardBusy = false; btnNext.disabled = false; updateWizardUI(); }
                return;
            }
            wizardFeedback(t(wizardVideoSelection?.count?'wizard.intake.videoBase':'wizard.intake.needFiles')); return;
        }

        wizardBusy = true; updateWizardUI();
        try {
            const selection=wizardInputSelection;
            // A browser can expose unreadable local files as empty File objects.
            // Do not publish an empty copy or skip a selected source silently.
            const unreadable=selection.files.find(item=>item.file.size===0);
            if(unreadable)throw new Error(t('wizard.intake.emptyOrUnreadable',{path:unreadable.path}));
            const languages=_collectWizardDraft();
            wizardTransferPhase='gameLibrary.hashing';updateWizardUI();
            const sha256=await ScriptNekoProjectIntake.fingerprint(selection,file=>window.ScriptNekoGameAssets.hashFile(file));
            if (wizardUploadIntent && (wizardUploadIntent.sha256!==sha256 || wizardUploadIntent.name!==name || wizardUploadIntent.folder!==folder
                || !wizardValuesEqual(wizardUploadIntent.import_kinds,wizardImportKinds)
                || wizardUploadIntent.source_locale!==languages.source_locale || wizardUploadIntent.target_locale!==languages.target_locale)) throw new Error(t('v3.wizard.sameArchiveRequired'));
            wizardUploadId ||= scriptNekoApi.operationId();
            wizardUploadIntent ||= {name,folder,sha256,import_kinds:[...wizardImportKinds],source_locale:languages.source_locale,target_locale:languages.target_locale};
            if (!(await saveWizardDraft())) return;
            wizardTransferPhase='wizard.uploading';updateWizardUI();
            btnNext.disabled = true;
            const formData = new FormData();
            formData.append('name',wizardUploadIntent.name); formData.append('folder',wizardUploadIntent.folder);
            formData.append('upload_id',wizardUploadId);
            formData.append('import_kinds',JSON.stringify(wizardUploadIntent.import_kinds));
            formData.append('source_locale',wizardUploadIntent.source_locale);formData.append('target_locale',wizardUploadIntent.target_locale);
            if(selection.kind==='zip')formData.append('file',selection.files[0].file);
            else {
                formData.append('paths',JSON.stringify(selection.files.map(item=>item.path)));
                for(const item of selection.files)formData.append('files',item.file);
            }
            const data = await scriptNekoApi.request('/api/v1/projects/imports', {method:'POST', body:formData, timeoutMs:0});

            wizardTransferPhase='';
            uploadedProjectFiles = data.files || [];
            wizardImportedGraphics=data.graphics_count;
            wizardImportedDialogueFiles=data.dialogue_count;
            currentWizardFolder = data.project.folder;
            wizardProjectId = data.project.id;
            await saveWizardVideos(wizardProjectId);
            for(const id of ['np-import-files','np-import-directory'])document.getElementById(id).value='';
            if (!(await saveWizardDraft())) return;
            await resolveWizardProject();
            wizardBusy=false;updateWizardUI();
            if (!(await runWizardSetup())) return;

            const infoBox = document.getElementById('np-files-info');
            if(uploadedProjectFiles.length > 0) {
                infoBox.style.display = 'block';
                infoBox.textContent = t('wizard.uploadedFound').replace('{n}', uploadedProjectFiles.length);
            } else infoBox.style.display = 'none';

            wizardStage=wizardAfterFilesStage(); updateWizardUI(); await saveWizardDraft();
        } catch(e) {
            // Invalid archives and size-limit failures are rejected during private
            // staging, before publication. A new corrected upload is safe only
            // after that definite response; ambiguous attempts keep their intent.
            if (!wizardProjectId && !e.uncertain && ([400,413].includes(e.status) || e.code==='unsupported_filesystem')) {
                wizardUploadIntent=null; wizardUploadId=''; await saveWizardDraft();
            }
            document.getElementById('np-game-detection-status').hidden=true;
            wizardFeedback(e.code==='unsupported_filesystem' ? t('project.unsupportedFilesystem') :
                e.message==='Invalid or unsupported ZIP archive' ? t('wizard.feedback.badZip') : t('wizard.error') + e.message);
        }
        finally { wizardTransferPhase='';wizardBusy = false; btnNext.disabled = false; btnNext.textContent = t('wizard.next'); updateWizardUI(); }
        return;
    }

    if (wizardStage === 'formats') {
        if (!(await runWizardSetup())) {wizardStage='files';updateWizardUI();await saveWizardDraft();return;}
        if(!getSelectedTemplateNames('np-template').length) {
            if(wizardOCRFiles()){
                if(!allTemplates.length)await useWizardOCRFormat();
                else {wizardFeedback(t('ocr.formatHelp'));document.getElementById('np-ocr-use').focus();}
                return;
            }
            if(!allTemplates.length){
                await openTemplateEditorWithServerFiles();
                return;
            }
            wizardFeedback(t('wizard.selectTemplateAlert'));
            document.querySelector('#np-template input')?.focus();
            return;
        }
    }
    if (['glossary','characters'].includes(wizardStage)) {
        if (!validateWizardContextEntries(wizardStage)) return;
        if (wizardContextDirty() && !(await saveWizardContext())) return;
        if ((wizardStage==='characters' || wizardMode!=='ai') && wizardStepIds().includes(5) && !(await readWizardSpeakers())) return;
    }
    if(wizardStage==='enrichment') {
        if(wizardContextDirty() && !(await saveWizardContext()))return;
        if(!(await runWizardSetup({includeEnrichment:true})))return;
        if(wizardMode!=='ai' && wizardStepIds().includes(5) && !(await readWizardSpeakers()))return;
    }
    if (wizardStage==='mapping' && !(await reviewWizardMapping())) return;
    const ids=wizardStepIds(), index=ids.findIndex(id=>wizardStages[id]===wizardStage);
    if (index<ids.length-1) {wizardStage=wizardStages[ids[index+1]];updateWizardUI();await saveWizardDraft();}
}

async function wizardPrev() {
    if (wizardOperationBusy() || wizardFinalization || document.getElementById('np-members-dialog').open) return;
    const ids=wizardStepIds(), index=ids.findIndex(id=>wizardStages[id]===wizardStage);
    if (index>0) {
        if (wizardStage==='review') {const password=document.getElementById('np-new-user-password');if(password)password.value='';}
        wizardStage=wizardStages[ids[index-1]];updateWizardUI();await saveWizardDraft();
    }
}

function wizardOCRFiles() {
    return wizardStage==='formats' && !!wizardProjectId && uploadedProjectFiles.length>0 &&
        uploadedProjectFiles.every(name=>typeof name==='string' && /\.ocr\.json$/i.test(name));
}
async function useWizardOCRFormat() {
    if(!wizardOCRFiles() || wizardOperationBusy() || wizardFinalization)return;
    // Keep v1 projects on their original source-only recipe. The separate
    // target also accepts older recordings that have no translation field.
    const recipe={
        name:'ScriptNeko OCR v2',description:'ScriptNeko OCR',file_extension:'.ocr.json',
        schema_version:2,template_type:'json',config:{mapping:{
            records:['entries',{each:true}],id:{mode:'field',value:{pointer:'/id'}},
            sources:[{pointer:'/text'}],targets:['/translation'],target_mode:'separate'
        }}
    };
    const project=wizardProjectId,opening=wizardFoldersVersion;
    const current=()=>project===wizardProjectId && opening===wizardFoldersVersion && wizardOCRFiles() &&
        document.getElementById('new-project-wizard').classList.contains('active');
    wizardBusy=true;wizardFeedback();updateWizardUI();
    try {
        const base='/api/v1/recipes';
        const read=()=>scriptNekoApi.request(base+'/item?name='+encodeURIComponent(recipe.name));
        let item;
        try {item=await read();}
        catch(error) {
            if(error.status!==404 || error.code!=='not_found')throw error;
            if(!current())return;
            // Only the explicit button can create a format. A null revision
            // keeps another administrator's recipe safe on concurrent writes.
            await scriptNekoApi.request(base,{json:{operation_id:scriptNekoApi.operationId(),revision:null,recipe}});
            if(!current())return;
            item=await read();
        }
        if(!current())return;
        const catalog=await scriptNekoApi.request(base);
        if(!current())return;
        if(!['name','file_extension','schema_version','template_type','config'].every(
            key=>wizardValuesEqual(item.template?.[key],recipe[key])) ||
            !catalog.templates.some(entry=>entry.name===recipe.name && entry.revision===item.revision)){
            wizardFeedback(t('ocr.differentFormat'));return;
        }
        allTemplates=catalog.templates;
        renderTemplateChecklist('np-template',[recipe.name]);
        if(await saveWizardDraft() && current())wizardFeedback(t('ocr.selected'),'success');
    } catch(error) {
        if(current())wizardFeedback(error.code==='conflict'?t('ocr.differentFormat'):error.message || t('wizard.editorError'));
    } finally {
        if(opening===wizardFoldersVersion){wizardBusy=false;updateWizardUI();}
    }
}

async function openTemplateEditorWithServerFiles() {
    if(!uploadedProjectFiles || uploadedProjectFiles.length === 0) { wizardFeedback(t('wizard.noFiles')); return; }
    const request = ++wizardRecipeSourceVersion, opening = wizardFoldersVersion;
    const projectId = wizardProjectId;
    const current = () => request === wizardRecipeSourceVersion && opening === wizardFoldersVersion
        && document.getElementById('new-project-wizard').classList.contains('active');
    try {
        if (!projectId) throw new Error(t('wizard.editorError'));
        const project = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(projectId));
        if (!current()) return;
        if (project.id !== projectId) throw new Error(t('wizard.editorError'));
        await prepareEditorWithFiles(project.id);
    } catch (error) {if (current()) wizardFeedback(error.message || t('wizard.editorError'));}
}

async function refreshWizardTemplates(selectNames = null, notice = '') {
    const selected = getSelectedTemplateNames('np-template');
    if (selectNames) selected.push(...normalizeTemplateSelection(selectNames));
    const data = await scriptNekoApi.result('/api/v1/recipes');
    if (data.success === false) { wizardFeedback(data.error); return; }
    allTemplates = data.templates || [];
    renderTemplateChecklist('np-template', selected);
    if (getSelectedTemplateNames('np-template').length) wizardFeedback(notice, 'success');
}

function loadGlobalPromptToWizard() {
    document.getElementById('np-prompt').value = '';
    const prompt=document.getElementById('np-prompt');prompt.setAttribute('data-i18n-placeholder','wizard.promptHint');prompt.placeholder=t('wizard.promptHint');
}

async function persistWizardFinalization() {
    if (!(await saveWizardDraft())) throw new Error(t('wizard.draft.storage'));
}
function wizardValuesEqual(left,right) {
    const canonical=value=>Array.isArray(value) ? value.map(canonical) : value && typeof value==='object'
        ? Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])) : value;
    return JSON.stringify(canonical(left))===JSON.stringify(canonical(right));
}
async function applyWizardAccess(projectId, desired) {
    const base='/api/v1/projects/'+encodeURIComponent(projectId);
    const {items}=await scriptNekoApi.request(base+'/members');
    const selected=new Map(desired.map(member=>[member.id,member.roles]));
    // Reconcile persisted membership on every retry. An acknowledged or uncertain
    // role PUT is never replayed if the canonical read already matches its intent.
    for (const member of items) {
        if (member.role==='admin' || selected.has(member.id)) continue;
        await scriptNekoApi.request(base+'/members/'+member.id+'/roles',{method:'PUT',json:{roles:[]}});
    }
    for (const member of desired) {
        const current=items.find(item=>item.id===member.id);
        if (current?.role==='admin') continue;
        let savedRoles=[];
        if (current) ({roles:savedRoles}=await scriptNekoApi.request(base+'/members/'+member.id+'/roles'));
        if (!current || JSON.stringify([...savedRoles].sort())!==JSON.stringify([...member.roles].sort())) {
            await scriptNekoApi.request(base+'/members/'+member.id+'/roles',{method:'PUT',json:{roles:member.roles}});
        }
    }
    const verified=await scriptNekoApi.request(base+'/members');
    const actual=verified.items.filter(member=>member.role!=='admin');
    if (actual.length!==desired.length || actual.some(member=>!selected.has(member.id))) throw new Error(t('v3.wizard.accessChanged'));
    for (const member of actual) {
        const {roles}=await scriptNekoApi.request(base+'/members/'+member.id+'/roles');
        if (JSON.stringify([...roles].sort())!==JSON.stringify([...selected.get(member.id)].sort())) throw new Error(t('v3.wizard.accessChanged'));
    }
}
function wizardProjectLinkClient() {
    return ScriptNekoProjectLinks.createClient({request:(path,options)=>scriptNekoApi.request(path,options),origin:location.origin,t});
}
async function closeWizardGuestGate(projectId) {
    const client=wizardProjectLinkClient(),base='/api/v1/projects/'+encodeURIComponent(projectId)+'/guest-access';
    const link=await client.read(projectId);
    if(link.enabled || link.expires_at!==null)await client.revoke(projectId,link.revision);
    const valid=policy=>policy?.success===true && /^[a-f0-9]{64}$/.test(policy.revision) && ['allow_guest_edit','download_allow_user','download_allow_guest'].every(key=>typeof policy[key]==='boolean');
    let policy=await scriptNekoApi.request(base);
    if(!valid(policy))throw new Error(t('v3.sharing.invalidResponse'));
    if(policy.allow_guest_edit) {
        try {await scriptNekoApi.request(base,{method:'PATCH',json:{revision:policy.revision,allow_guest_edit:false,download_allow_user:policy.download_allow_user,download_allow_guest:policy.download_allow_guest}});}
        catch(error) {if(!error.uncertain)throw error;}
        policy=await scriptNekoApi.request(base);
        if(!valid(policy) || policy.allow_guest_edit)throw new Error(t('v3.wizard.accessChanged'));
    }
    const checked=await client.read(projectId);
    if(checked.enabled || checked.expires_at!==null)throw new Error(t('v3.wizard.accessChanged'));
}
function currentWizardResult(state) {return state===wizardResult && state.generation===wizardResultGeneration && document.getElementById('np-result-dialog').open;}
function closeWizardResult() {
    const state=wizardResult;wizardResult=null;++wizardResultGeneration;
    if(state){state.created=null;state.tunnelOrigin=null;}
    clearTimeout(wizardResultTimer);wizardResultTimer=null;state?.controller.abort();
    document.getElementById('np-result-link').value='';document.getElementById('np-result-link-panel').hidden=true;
    const dialog=document.getElementById('np-result-dialog');if(dialog.open)dialog.close();
}
function showWizardResult(project,accessPlan) {
    closeWizardResult();
    const sharing=accessPlan.mode==='link';
    wizardResult={projectId:project.id,days:accessPlan.linkDays,tunnelRequested:accessPlan.tunnelRequested,
        sharing,generation:wizardResultGeneration,controller:new AbortController(),created:null,linkBusy:false,tunnelBusy:false,tunnelOrigin:null};
    const name=document.getElementById('np-result-name');if(name)name.textContent=project.name;
    const open=document.getElementById('np-result-open');
    if(open)open.href='/editor/'+encodeURIComponent(project.folder)+'/?project_id='+encodeURIComponent(project.id);
    const deferred=document.getElementById('np-result-ai-deferred');if(deferred)deferred.hidden=wizardMode!=='ai' || !!document.getElementById('np-engine').value;
    document.getElementById('np-result-status').hidden=!sharing && !!name;
    document.getElementById('np-result-status').textContent=sharing?t('v3.wizard.resultLinkPreparing'):t('wizard.created');
    document.getElementById('np-result-link-retry').hidden=true;
    document.getElementById('np-result-tunnel').hidden=!sharing || !accessPlan.tunnelRequested;
    document.getElementById('np-result-tunnel-status').textContent='';document.getElementById('np-result-tunnel-retry').hidden=true;
    document.getElementById('np-result-copy').textContent=t('v3.wizard.resultCopy');
    document.getElementById('np-result-dialog').showModal();if(sharing)void generateWizardResultLink();
}
function renderWizardResultLink(state) {
    if(!currentWizardResult(state) || !state.created)return false;
    try {document.getElementById('np-result-link').value=wizardProjectLinkClient().url(state.created,state.tunnelOrigin || location.origin);}
    catch(error) {
        if(error.code!=='insecure_origin')throw error;
        document.getElementById('np-result-status').textContent=t(state.tunnelRequested?'v3.wizard.resultAwaitTunnel':'v3.sharing.insecureOrigin');
        return false;
    }
    const status=document.getElementById('np-result-status');
    status.textContent='';status.hidden=true;
    document.getElementById('np-result-link-panel').hidden=false;
    const date=new Intl.DateTimeFormat(document.documentElement.lang || undefined,{dateStyle:'medium',timeStyle:'short'}).format(new Date(state.created.expires_at));
    document.getElementById('np-result-expiry').textContent=t('v3.wizard.resultExpires',{date});
    return true;
}
async function generateWizardResultLink() {
    const state=wizardResult;if(!state?.sharing || state.linkBusy || !currentWizardResult(state))return;
    state.linkBusy=true;state.created=null;
    const status=document.getElementById('np-result-status'),retry=document.getElementById('np-result-link-retry');
    status.hidden=false;status.textContent=t('v3.wizard.resultLinkPreparing');retry.hidden=true;document.getElementById('np-result-link-panel').hidden=true;document.getElementById('np-result-link').value='';
    try {
        const client=wizardProjectLinkClient(),options={signal:state.controller.signal};
        const current=await client.read(state.projectId,options);if(!currentWizardResult(state))return;
        const created=await client.create(state.projectId,current.revision,state.days,options);if(!currentWizardResult(state))return;
        state.created=created;renderWizardResultLink(state);
        if(state.tunnelRequested)void startWizardResultTunnel();
    } catch(error) {
        if(currentWizardResult(state)){status.textContent=t('v3.wizard.resultLinkFailed')+' '+error.message;retry.hidden=false;}
    } finally {if(currentWizardResult(state))state.linkBusy=false;}
}
async function copyWizardResultLink() {
    const state=wizardResult;if(!state?.created || !currentWizardResult(state))return;
    const button=document.getElementById('np-result-copy'),link=document.getElementById('np-result-link').value;
    if(!link)return;
    try {await navigator.clipboard.writeText(link);if(currentWizardResult(state))button.textContent=t('v3.wizard.resultCopied');}
    catch {if(currentWizardResult(state)){const status=document.getElementById('np-result-status');status.hidden=false;status.textContent=t('v3.wizard.resultCopyFailed');document.getElementById('np-result-link').focus();document.getElementById('np-result-link').select();}}
}
async function startWizardResultTunnel() {
    const state=wizardResult;if(!state?.created || state.tunnelBusy || !currentWizardResult(state))return;
    clearTimeout(wizardResultTimer);state.tunnelBusy=true;
    const status=document.getElementById('np-result-tunnel-status'),retry=document.getElementById('np-result-tunnel-retry');
    status.textContent=t('v3.wizard.resultTunnelStarting');retry.hidden=true;
    const deadline=Date.now()+60000,client=wizardProjectLinkClient(),options={signal:state.controller.signal};
    const failure=message=>{if(currentWizardResult(state)){state.tunnelBusy=false;status.textContent=t('v3.wizard.resultTunnelFailed')+(message?' '+message:'');retry.hidden=false;}};
    const receive=result=>{
        if(!currentWizardResult(state))return;
        if(result.status==='running'){state.tunnelOrigin=result.url;state.tunnelBusy=false;renderWizardResultLink(state);status.textContent=t('v3.wizard.resultTunnelReady');return;}
        if(result.status!=='starting' || Date.now()>=deadline){failure(result.error || '');return;}
        wizardResultTimer=setTimeout(async()=>{try{receive(await client.statusTunnel(options));}catch(error){failure(error.message);}},1000);
    };
    try {receive(await client.startTunnel(options));}catch(error){failure(error.message);}
}
for(const [id,close] of [['np-members-dialog',closeWizardMembersDialog],['np-result-dialog',closeWizardResult]]) {
    const dialog=document.getElementById(id);
    dialog.addEventListener('cancel',event=>{event.preventDefault();event.stopPropagation();void close();});
    dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom)void close();});
}
document.getElementById('np-template').addEventListener('change',()=>wizardFeedback());
document.getElementById('np-new-user-panel')?.addEventListener('toggle',event=>{
    if(event.currentTarget.open) revealWizardSection(event.currentTarget);
});
document.querySelector('[data-wizard-automation-consent] input')?.addEventListener('change',updateWizardUI);
document.querySelector('[data-wizard-automation-plan]')?.addEventListener('input',wizardAutomationReview);
document.getElementById('np-members-dialog').addEventListener('close',event=>{if(wizardMembersDialogState && !event.currentTarget.open)resetWizardMembersDialog();});
document.getElementById('np-result-dialog').addEventListener('close',event=>{if(wizardResult && !event.currentTarget.open)closeWizardResult();});
window.addEventListener('pagehide',closeWizardResult);
async function finishProjectCreation() {
    if (wizardOperationBusy() || wizardStage!=='review' || document.getElementById('np-members-dialog').open) return;
    if (wizardMigrationReview) { await reviewMigratedWizardDraft(); return; }
    if (!(await runWizardSetup())) {if(!wizardSetupConflict)wizardStage='files';updateWizardUI();await saveWizardDraft();return;}
    if (!wizardFinalization && wizardStepIds().includes(5)) {
        const checked=await readWizardSpeakers({verify:true});
        if (!checked || (wizardSpeakerDiscovery?.summary.files_failed && !document.getElementById('np-mapping-acknowledge').checked)) {
            wizardStage='mapping';updateWizardUI();await saveWizardDraft();return;
        }
    }
    const btn=document.getElementById('np-btn-finish');
    const draft=_collectWizardDraft();
    if (!draft.templates.length && !wizardGraphicsOnly()) { wizardFeedback(t('wizard.templateRequired')); return; }
    if (!wizardFinalization && wizardAccess==='team') {
        if (!wizardMembersLoaded) { wizardFeedback(t('v3.wizard.membersUnavailable')); return; }
        if (!wizardMembers.length) { wizardFeedback(t('v3.wizard.selectCollaborators')); return; }
        if (wizardMembers.some(member=>!wizardAccounts.some(account=>account.id===member.id && account.is_active && account.role!=='admin'))) { wizardFeedback(t('v3.wizard.membersChanged')); return; }
    }
    wizardBusy=true; updateWizardUI(); btn.textContent=t('wizard.saving');
    try {
        const project=await resolveWizardProject();
        if (!wizardFinalization) {
            const engine=wizardMode==='ai' ? draft.engine : '';
            const prompt=wizardMode==='ai' ? draft.prompt : '';
            wizardFinalization={stage:'configuration',revision:wizardConfigurationRevision,
                configuration:{templates:[...draft.templates],engine,prompt,prompt_mode:prompt.trim()?'custom':'default',
                    source_locale:draft.source_locale,target_locale:draft.target_locale,
                    glossary:draft.glossary,characters:draft.characters,story_context:draft.storyContext},
                members:wizardAccess==='team' ? JSON.parse(JSON.stringify(wizardMembers)) : [],
                accessPlan:{mode:wizardAccess,linkDays:wizardLinkDays,tunnelRequested:wizardTunnelRequested}};
        }
        await persistWizardFinalization();
        const base='/api/v1/projects/'+encodeURIComponent(project.id), intent=wizardFinalization;
        if (intent.stage==='configuration') {
            const current=await scriptNekoApi.request(base+'/configuration');
            // A lost PATCH response can leave its old revision in durable storage.
            // Advance only when every intended field is already committed; never
            // rebase different server content onto a newer revision automatically.
            const committed=Object.keys(intent.configuration).every(key=>wizardValuesEqual(current[key],intent.configuration[key]));
            const saved=committed ? current : await scriptNekoApi.request(base+'/configuration',{method:'PATCH',json:{revision:intent.revision,...intent.configuration}});
            wizardConfigurationRevision=intent.revision=saved.revision; intent.stage='access';
            await persistWizardFinalization();
        }
        if (intent.stage==='access') {
            document.getElementById('np-finish-status').textContent=t('v3.wizard.savingAccess');
            await closeWizardGuestGate(project.id);
            await applyWizardAccess(project.id,intent.members);
            intent.stage='finalize'; await persistWizardFinalization();
        }
        // Recheck after a previous failed finalization or a restored draft, so
        // completion cannot silently promise access that another admin changed.
        await applyWizardAccess(project.id,intent.members);
        await closeWizardGuestGate(project.id);
        await scriptNekoApi.request(base+'/finalize',{method:'POST',json:{templates:intent.configuration.templates}});
        const automation=wizardMode==='ai' ? await window.ScriptNekoAutomation?.startWizard(project) : null;
        if (!(await clearWizardDraft())) throw new Error(t('wizard.draft.changed'));
        document.getElementById('new-project-wizard').classList.remove('active');
        resetWizardAccountForm();
        publishWizardProjectState();
        fetchStatusSnapshot();
        if(automation?.run)void window.ScriptNekoAutomation.open(project.id,automation.run.id);
        else showWizardResult(project,intent.accessPlan);
    } catch(error) {
        if (error.code==='conflict' && wizardFinalization?.stage==='configuration') {
            try {
                await reloadWizardConfiguration();
            } catch(reloadError) { wizardFeedback(reloadError.message); }
        } else if (error.code!=='conflict' || wizardFinalization?.stage!=='configuration')
            wizardFeedback(error.code==='unsupported_filesystem' ? t('project.unsupportedFilesystem') : error.message);
    } finally { wizardBusy=false; updateWizardUI(); }
}
