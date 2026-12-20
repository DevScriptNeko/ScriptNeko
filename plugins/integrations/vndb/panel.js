/* VNDB Companion uses declared slots and host-owned project import services. */
(() => {
    'use strict';
    ScriptNeko.register('vndb', host => {
        const wizard = host.surface === 'dashboard';
        const slot = wizard ? 'wizard.enrichment' : 'characters.import';
        const body = host.mount(host.t('title'), {slot});
        body.className = 'vndb-panel'+(wizard?' vndb-wizard':'');
        let projectId = host.projectId, active = wizard || !!projectId, pending = false, generation = 0;
        let wizardData = null, wizardStorageBlocked = false, saveQueue = Promise.resolve(true);
        let sourceIdentifier = '', readyRunning = false, savePending = 0, wizardBusyPublished = false, disposed = false;
        let source = null, snapshot = null, preview = null, importAttempt = null;
        let journal = null, journalBlocked = false, definiteFailure = false, wizardNeedsRetry = false;
        let profileHint = '', prefilledIdentifier = '', suppressedProfile = '';
        const validIntent = value => !!value && typeof value==='object' && !Array.isArray(value) && Object.keys(value).length===2
            && /^[a-f0-9]{32}$/.test(value.preview_id || '') && /^[a-f0-9]{32}$/.test(value.operation_id || '');
        const choices = new Map(), rememberedChoices = new Map(), controls = {}, translated = [];
        let choicesGame = null;
        const element = (tag, className, value) => {
            const node = document.createElement(tag);
            if (className) node.className = className;
            if (value !== undefined) node.textContent = value;
            return node;
        };
        function label(node, key, values = {}) {
            translated.push({node,key,values});node.textContent = host.t(key,values);return node;
        }
        function button(key, action, className = 'btn-editor') {
            const node = label(element('button',className),key);node.type = 'button';
            node.addEventListener('click',action);return node;
        }
        function field(key, control) {
            const node = element('label','vndb-field');node.append(label(element('span'),key),control);return node;
        }
        function checkbox(key, checked = false) {
            const input = element('input');input.type='checkbox';input.checked=checked;
            const node=element('label','vndb-check');node.append(input,label(element('span'),key));return {node,input};
        }
        function status(key, values) {
            if(wizard){
                if(['error','uncertain','expired','conflicts','draft','wizard.storage','wizard.otherProject'].includes(key) || key?.startsWith('error.'))wizardNeedsRetry=true;
                if(!key || key==='success')wizardNeedsRetry=false;
            }
            message.textContent = key ? host.t(key,values) : '';
            message.toggleAttribute('data-error',wizard && wizardNeedsRetry && !!key && key!=='busy');
        }
        function invalidate() {preview=null;previewBox.hidden=true;if(importAttempt)return;if(wizard)void saveWizard();status(wizard?(source?'wizard.changed':''):'changed');renderBusy();}
        function policy() {
            return {identifier:identifier.value.trim(),...(release.value ? {release_id:release.value} : {}),
                include_spoilers:controls.spoilers.checked,include_aliases:controls.aliases.checked,
                include_descriptions:controls.descriptions.checked};
        }
        const scope = () => ({projectId});
        const intro = label(element('p','vndb-muted'),wizard?'wizard.intro':'intro');
        const identifier = element('input');identifier.type='text';identifier.placeholder=wizard?host.t('identifier'):'v211';identifier.maxLength=256;
        identifier.autocomplete='off';identifier.setAttribute('aria-label',host.t('identifier'));
        const lookupButton=button(wizard?'wizard.download':'lookup',()=>void lookup()),refreshButton=button('refresh',()=>void lookup(true),'btn-editor vndb-refresh');
        const search=element('div','vndb-search');search.append(wizard?identifier:field('identifier',identifier),lookupButton);if(!wizard)search.append(refreshButton);
        const hint=wizard?null:label(element('p','vndb-muted'),'lookupHint');
        const message=element('p','vndb-status');message.setAttribute('role','status');message.setAttribute('aria-live','polite');
        const privacy=wizard?null:element('details','vndb-policies');privacy?.append(label(element('summary'),'privacy'));
        const privacyFields=element('div','vndb-policy-grid');
        for(const key of ['spoilers','aliases','descriptions']) {
            const control=checkbox(key,true);controls[key]=control.input;privacyFields.append(control.node);
            control.input.addEventListener('change',()=>{invalidate();if(source)void lookup();});
        }
        privacy?.append(privacyFields);
        const content=element('div','vndb-content');content.hidden=true;
        const game=element('header','vndb-game'),gameImage=element('div','vndb-game-image'),gameTitle=element('h4'),gameSource=element('a');
        gameSource.target='_blank';gameSource.rel='noopener noreferrer';gameSource.textContent=host.t('sourceLink');
        const gameText=element('div');gameText.append(gameTitle,gameSource);game.append(gameImage,gameText);
        const release=element('select');release.addEventListener('change',()=>{invalidate();void lookup();});
        const options=element('div','vndb-policy-grid');
        for(const key of ['cover','portraits','story','glossary','images']) {
            const control=checkbox(key,true);controls[key]=control.input;options.append(control.node);
            control.input.addEventListener('change',()=>{invalidate();if(key==='images')renderImages();});
        }
        const count=element('p','vndb-muted'),mappingHint=label(element('p','vndb-muted'),'mappingHint');
        const genderHint=label(element('p','vndb-muted vndb-gender-hint'),'wizard.genderHint');
        const characters=element('div','vndb-characters'),previewBox=element('section','vndb-preview');previewBox.hidden=true;
        const previewTitle=label(element('h4'),'changes'),changes=element('ul','vndb-changes'),conflicts=element('div','vndb-conflicts');
        const reviewButton=button('preview',()=>void review(),'btn-editor btn-editor-primary');
        const applyButton=button('apply',()=>void apply(),'btn-editor btn-editor-primary');
        const retryButton=button('retry',()=>void apply(),'btn-editor btn-editor-primary');retryButton.hidden=true;
        const backButton=button('back',()=>{if(!pending && !importAttempt)invalidate();});
        const previewActions=element('div','vndb-actions');previewActions.append(applyButton,backButton);
        previewBox.append(previewTitle,changes,conflicts,previewActions);
        const recovery=element('section','vndb-preview');recovery.hidden=true;
        const recoveryHeading=label(element('h4'),'recovery.title'),recoveryHint=label(element('p','vndb-muted'),'recovery.hint');
        const discardButton=button('recovery.discard',()=>{
            if(pending || !definiteFailure || !importAttempt)return;
            if(!journal.clear()){journalBlocked=true;status('recovery.storage');renderBusy();return;}
            importAttempt=null;definiteFailure=false;preview=null;previewBox.hidden=true;status('changed');renderBusy();
        });
        const recoveryActions=element('div','vndb-actions');recoveryActions.append(retryButton,discardButton);recovery.append(recoveryHeading,recoveryHint,recoveryActions);
        reviewButton.hidden=wizard;
        const clearButton=button('wizard.clear',()=>void clearWizard());
        const clearHint=label(element('p','vndb-muted'),'wizard.clearHint');
        const setupRetryButton=button('wizard.retry',()=>void (projectId ? ready({projectId}) : lookup()));
        const wizardActions=element('div','vndb-actions');wizardActions.hidden=!wizard;wizardActions.append(setupRetryButton);
        const customization=element('details','vndb-customization');
        const advanced=element('div','vndb-advanced');advanced.hidden=true;
        if(wizard){
            options.append(...privacyFields.children);
            advanced.append(field('release',release),label(element('h4'),'characters'),genderHint,mappingHint,characters);
            const resetActions=element('div','vndb-actions vndb-reset-actions');resetActions.append(refreshButton,clearButton);
            customization.append(label(element('summary'),'wizard.customize'),options,advanced,resetActions,clearHint);
            gameText.insertBefore(count,gameSource);content.append(game,previewBox);
        }else content.append(game,field('release',release),options,label(element('h4'),'characters'),genderHint,mappingHint,count,characters,reviewButton,previewBox);
        body.append(intro,search);if(!wizard)body.append(hint,privacy);body.append(message,recovery,content);if(wizard){message.after(wizardActions);body.append(customization);}else body.append(label(element('p','vndb-attribution'),'source'));
        const guarded = () => {
            if(!projectId)return false;
            const state=host.projectState(scope());return state.ready && !state.dirty && !state.busy;
        };
        function renderBusy() {
            const blocked=pending || !active || (!wizard && !projectId) || !!importAttempt || journalBlocked;
            identifier.disabled=blocked;lookupButton.disabled=blocked;refreshButton.disabled=blocked;release.disabled=blocked;
            for(const key of ['spoilers','aliases','descriptions'])controls[key].disabled=blocked;
            options.querySelectorAll('input').forEach(input=>input.disabled=blocked || input.dataset.safe === 'false' || (input===controls.story && !controls.descriptions.checked));
            characters.querySelectorAll('input,select,textarea').forEach(input=>input.disabled=blocked || input.dataset.safe === 'false');
            reviewButton.disabled=blocked || !source || !guarded();
            applyButton.disabled=pending || !preview || !guarded() || !!importAttempt || journalBlocked || (preview.conflicts?.length && !replacementApproved());
            retryButton.disabled=pending || !active || !importAttempt || !guarded() || journalBlocked || definiteFailure;retryButton.hidden=!importAttempt;
            recovery.hidden=!importAttempt && !journalBlocked;discardButton.hidden=!definiteFailure;discardButton.disabled=pending || journalBlocked;
            applyButton.hidden=!!importAttempt;backButton.disabled=pending || !!importAttempt;
            clearButton.disabled=pending || readyRunning || !!importAttempt || journalBlocked;
            const hasSelection=!!source || !!wizardData?.lookup_id || !!identifier.value.trim() || wizardStorageBlocked;
            clearButton.hidden=!wizard || !hasSelection;clearHint.hidden=clearButton.hidden;
            refreshButton.hidden=wizard && !source && !wizardData?.lookup_id;
            setupRetryButton.disabled=pending || !!importAttempt || journalBlocked || wizardStorageBlocked;
            setupRetryButton.hidden=!wizard || !wizardNeedsRetry || (!source && !wizardData?.lookup_id && !identifier.value.trim());
            wizardActions.hidden=!wizard || setupRetryButton.hidden;
            body.setAttribute('aria-busy',String(pending));
        }
        function syncWizardBusy(){
            if(!wizard || disposed)return;const value=pending || savePending>0;
            if(value===wizardBusyPublished)return;wizardBusyPublished=value;host.wizard.busy(value);
        }
        function replacementApproved() {return [...conflicts.querySelectorAll('input')].every(input=>input.checked);}
        async function run(task, fetching=false) {
            if(pending || (!wizard && !projectId) || !active)return false;
            const ticket=generation;pending=true;syncWizardBusy();status('busy');renderBusy();
            try {await task(ticket);return true;}catch(error){
                if(ticket===generation){
                    const code=error?.data?.details?.plugin_code || error?.code;
                    if(importAttempt && !error?.uncertain && ['conflict','review_expired','expired','not_found'].includes(code)){definiteFailure=true;preview=null;previewBox.hidden=true;}
                    const key=code==='review_expired' || code==='expired'?'expired':error?.uncertain?'uncertain':({vndb_network:'error.network',vndb_not_found:'error.notFound',not_found:'error.notFound',vndb_rate_limit:'error.rateLimit',vndb_cache:'error.cache',vndb_invalid:'error.invalid',input:'error.invalid',conflict:'conflicts',wizard_storage:'wizard.storage'})[code] || 'error';
                    if(wizard && fetching) status(key==='uncertain' || key==='error'?'error.network':key);
                    else message.textContent=host.t(key);
                }
                return false;
            }finally{pending=false;syncWizardBusy();if(ticket===generation)renderBusy();}
        }
        function restoreJournal() {
            journal=null;importAttempt=null;journalBlocked=false;definiteFailure=false;
            if(!projectId)return;
            try {
                journal=host.commandJournal('apply',{projectId,validate:validIntent});
                importAttempt=journal.read();journalBlocked=!!journal.problem();
            }catch{journalBlocked=true;}
            if(journalBlocked)status('recovery.storage');else if(importAttempt)status('recovery.found');
        }
        async function lookup(refresh=false) {
            if(importAttempt || journalBlocked)return;
            if(!identifier.value.trim()){identifier.focus();return;}
            const previousChoices=source ? rememberChoices() : [];
            return run(async ticket=>{
                const [state,found]=await Promise.all([projectId ? host.action('state',{},scope()) : Promise.resolve({characters:[],speakers:[]}),host.action('lookup',{...policy(),refresh})]);
                const result=projectId ? await host.action('prepare',{lookup_id:found.lookup_id},scope()) : found;
                if(ticket!==generation)return;
                snapshot=state;source=result;sourceIdentifier=identifier.value.trim();preview=null;choices.clear();previewBox.hidden=true;content.hidden=false;
                const sameGame=choicesGame===source.game.id;
                if(!sameGame){rememberedChoices.clear();choicesGame=source.game.id;}
                renderSource();if(sameGame)restoreChoices(previousChoices);
                status(wizard?'':result.cache?.cached?'cached':'fetched');
                if(wizard){wizardData=null;if(!await saveWizard())throw Object.assign(new Error('Wizard storage unavailable'),{code:'wizard_storage'});if(!await host.wizard.suggest({name:Array.from(source.game.title).slice(0,200).join(''),prompt:source.suggested_prompt || ''})){wizardStorageBlocked=true;throw Object.assign(new Error('Wizard suggestion unavailable'),{code:'wizard_storage'});}}
                else if(!guarded())status('draft');
            },true);
        }
        function imageUrl(image) {
            if(!image)return null;
            try {const url=new URL(image.thumbnail || image.url);return url.protocol==='https:' && url.hostname==='t.vndb.org'?url.href:null;}catch{return null;}
        }
        const imagePreviews = new Map();
        function renderImages() {
            if(!source)return;
            const lookupId=source.lookup_id,ticket=generation;
            const mount=async(target,image,name,sourceId,visible=true)=>{
                target.replaceChildren(element('span',null,(name || '?').slice(0,1)));
                if(!controls.images.checked || !visible || !imageUrl(image))return;
                const key=lookupId+':'+sourceId;
                if(!imagePreviews.has(key))imagePreviews.set(key,host.action('image',{lookup_id:lookupId,source_id:sourceId}).then(result=>{
                    if(!['image/png','image/jpeg','image/webp','image/gif'].includes(result.mime) || typeof result.data!=='string' || result.data.length>8*1024*1024 || !/^[A-Za-z0-9+/]*={0,2}$/.test(result.data))throw Error('Invalid image preview');
                    return 'data:'+result.mime+';base64,'+result.data;
                }));
                try{const url=await imagePreviews.get(key);if(ticket!==generation || source?.lookup_id!==lookupId || !controls.images.checked || !target.isConnected)return;
                    const img=element('img');img.src=url;img.alt='';img.loading='lazy';target.replaceChildren(img);
                }catch{imagePreviews.delete(key);}
            };
            void mount(gameImage,source.game.cover,source.game.title,'cover');
            for(const [id,choice] of choices)void mount(choice.image,source.characters.find(row=>row.source_id===id)?.image,choice.name.value,id,choice.row.open);
        }
        function selectedCount() {count.textContent=host.t('selected',{count:[...choices.values()].filter(row=>row.selected.checked).length});}
        function renderSource() {
            advanced.hidden=false;
            translated.splice(0,translated.length,...translated.filter(item=>item.node.isConnected));
            gameTitle.textContent=source.game.title;gameSource.href=source.source.url;controls.cover.checked=controls.cover.checked && !!imageUrl(source.game.cover);controls.cover.dataset.safe=String(!!imageUrl(source.game.cover));
            const selectedRelease=release.value || (wizard ? wizardData?.policy?.release_id : '') || '';release.replaceChildren(new Option(host.t('allReleases'),''));
            for(const edition of source.releases || [])release.add(new Option([edition.title,...(edition.languages || []).map(value=>typeof value === 'string'?value:value.lang)].join(' · '),edition.id));
            release.value=selectedRelease;
            mappingHint.textContent=host.t('mappingHint');
            if(source.excluded_spoilers)mappingHint.textContent=host.t('excluded',{count:source.excluded_spoilers})+' · '+host.t('mappingHint');
            if(source.mapping?.ambiguous?.length)mappingHint.textContent+=' '+host.t('ambiguous',{count:source.mapping.ambiguous.length});
            characters.replaceChildren();
            for(const character of source.characters || [])renderCharacter(character);
            if(!choices.size)characters.append(label(element('p','vndb-muted'),'empty'));
            selectedCount();renderImages();
        }
        function renderCharacter(character) {
            const row=element('details','vndb-character');
            const local=(snapshot?.characters || []).find(value=>value.external_refs?.some(ref=>ref.namespace==='vndb' && ref.id===character.source_id));
            const selected=checkbox('select',true),portrait=checkbox('portrait',!!imageUrl(character.image));
            const header=element('summary'),image=element('span','vndb-portrait'),nameTitle=element('strong',null,character.name),role=label(element('small','vndb-muted'),'role.'+character.role);
            const title=element('span','vndb-character-caption');title.append(nameTitle,role);header.append(image,title);
            const fields=element('div','vndb-character-fields');fields.append(selected.node);
            // Propose source values. The host compares them with imported baselines
            // and preserves local edits through the reviewed conflict workflow.
            const name=element('input');name.value=character.name;name.maxLength=100000;fields.append(field('name',name));
            const target=element('select');target.add(new Option(host.t('newCharacter'),''));
            for(const value of snapshot?.characters || [])target.add(new Option(value.name,value.id));
            target.value=local?.id || '';fields.append(field('localCharacter',target));
            const gender=element('select');for(const [value,key] of [['N','neutral'],['F','female'],['M','male']])gender.add(new Option(host.t(key),value));gender.value=['M','F'].includes(character.gender_hint)?character.gender_hint:'N';fields.append(field('gender',gender));
            const speakerBox=element('div','vndb-speaker-list');
            const suggested=(source.mapping?.proposals || []).filter(value=>value.source_id===character.source_id).map(value=>value.speaker);
            const mapping=[];
            for(const value of snapshot?.speakers || []){
                const check=element('input');check.type='checkbox';check.checked=local?.speakers.includes(value.speaker) || (!value.character_id && suggested.includes(value.speaker));
                const label=element('label','vndb-check');label.append(check,element('span',null,value.speaker));speakerBox.append(label);mapping.push({name:value.speaker,input:check});
                check.addEventListener('change',()=>{if(check.checked)assignSpeaker(character.source_id,value.speaker,check);invalidate();});
            }
            if(!mapping.length)speakerBox.append(label(element('p','vndb-muted'),'noSpeakers'));
            fields.append(field('speakers',speakerBox),portrait.node);portrait.input.dataset.safe=String(!!imageUrl(character.image));portrait.input.disabled=!imageUrl(character.image);
            const desc=element('textarea');desc.rows=4;desc.maxLength=100000;desc.value=character.description || '';fields.append(field('description',desc));
            const aliases=element('textarea');aliases.rows=3;aliases.maxLength=100000;aliases.value=(character.aliases || []).join('\n');fields.append(field('aliasNames',aliases));
            const link=label(element('a','vndb-source-link'),'characterSource');link.href=character.source_url;link.target='_blank';link.rel='noopener noreferrer';fields.append(link);
            row.addEventListener('toggle',()=>{if(controls.images.checked)renderImages();});
            choices.set(character.source_id,{row,edited:new Set(),selected:selected.input,target,name,gender,desc,aliases,mapping,portrait:portrait.input,image});
            const track=event=>{const value=choices.get(character.source_id);for(const [key,input] of Object.entries({name,desc,aliases,gender,target,portrait:portrait.input,selected:selected.input}))if(event.target===input)value.edited.add(key);if(mapping.some(item=>item.input===event.target))value.edited.add('speakers');invalidate();selectedCount();};
            fields.addEventListener('input',track);fields.addEventListener('change',track);
            row.append(header,fields);characters.append(row);
        }
        function assignSpeaker(sourceId,speaker,input) {
            for(const choice of choices.values())for(const other of choice.mapping){
                if(other.name===speaker && other.input!==input && other.input.checked){other.input.checked=false;choice.edited.add('speakers');}
            }
            for(const [id,row] of rememberedChoices){
                const bindings=row.speakers || row.speakerChoices || [];
                if(id!==sourceId && bindings.includes(speaker)){
                    row.speakers=bindings.filter(name=>name!==speaker);row.speakerChoices=row.speakers;
                    if(!row.edited.includes('speakers'))row.edited.push('speakers');
                }
            }
        }
        function selection() {
            return {lookup_id:source.lookup_id,include_cover:controls.cover.checked,include_portraits:controls.portraits.checked,
                include_story_context:controls.story.checked && controls.descriptions.checked,glossary_names:controls.glossary.checked,
                characters:[...choices].map(([source_id,value])=>({source_id,selected:value.selected.checked,
                    target_id:value.target.value || undefined,name:value.name.value,gender:value.gender.value,desc:value.desc.value,
                    selected_fields:['name','speakers',...(value.gender.value!=='N' || value.edited.has('gender')?['gender']:[]),...(controls.descriptions.checked || value.edited.has('desc')?['desc']:[]),...(controls.aliases.checked || value.edited.has('aliases')?['aliases']:[])],
                    aliases:[...new Set(value.aliases.value.split('\n').map(name=>name.trim()).filter(Boolean))],
                    speakers:value.mapping.filter(row=>row.input.checked).map(row=>row.name),portrait:value.portrait.checked})),
                replace:[...conflicts.querySelectorAll('input:checked')].map(input=>input.value)};
        }
        const printable=value=>{
            let text=typeof value==='string'?value:typeof value==='number'?String(value):value==null?host.t('changes.none')
                :Array.isArray(value)?value.map(item=>typeof item==='string'?item:item.name || item.term || '').filter(Boolean).join(', ')
                :value.term?value.term+' → '+(value.translation || ''):value.name || '';
            return Array.from(text).slice(0,240).join('')+(Array.from(text).length>240?'…':'');
        };
        function changeLabel(key,result,added=false) {
            if(key==='cover')return host.t('changes.cover');if(key==='story_context')return host.t('changes.story');
            if(key==='characters')return host.t('changes.characters');if(key.startsWith('glossary:'))return host.t('changes.glossary',{name:key.slice(9)});
            const match=/^(character|portrait):([a-f0-9]{32})(?::(.+))?$/.exec(key);
            if(match){const local=result.characters?.find(value=>value.id===match[2]);const field=match[1]==='portrait'?'portrait':match[3];
                if(!field || added)return host.t('changes.addCharacter',{name:local?.name || ''});
                const fieldKey=field==='external_refs'?'externalRefs':field;
                return host.t('changes.characterField',{name:local?.name || '',field:host.t('changes.'+fieldKey)});
            }
            return host.t('changes.source');
        }
        function changeValues(key,before,after) {
            if(key==='cover' || key.startsWith('portrait:'))return (before?host.t('changes.existingImage'):host.t('changes.none'))+' → '+(after?host.t('changes.newImage'):host.t('changes.none'));
            return printable(before)+' → '+printable(after);
        }
        function renderPreview(result) {
            changes.replaceChildren();conflicts.replaceChildren();previewBox.hidden=false;
            for(const change of result.changes || []){
                const key=change.field || '',row=element('li');row.append(element('strong',null,changeLabel(key,result,change.before===null && /^character:[a-f0-9]{32}$/.test(key))));
                if(change.before!==undefined || change.after!==undefined)row.append(element('span','vndb-change-values',changeValues(key,change.before,change.after)));changes.append(row);
            }
            if(!result.changes?.length)changes.append(label(element('li'),'noChanges'));
            if(result.conflicts?.length){
                conflicts.append(label(element('p'),'conflicts'));
                for(const conflict of result.conflicts){
                    const original=conflict.field || '',option=checkbox('replace');let key=original;
                    const match=/^(character|portrait):([a-f0-9]{32})(?::(.+))?$/.exec(key);
                    if(match){const local=result.characters?.find(value=>value.id===match[2]);const ref=local?.external_refs.find(value=>value.namespace==='vndb');if(ref)key='character:'+ref.id+':'+(match[1]==='portrait'?'portrait':match[3]);}
                    option.input.value=key;option.node.append(element('strong',null,changeLabel(original,result)),element('span','vndb-change-values',changeValues(original,conflict.current,conflict.incoming)));
                    option.input.addEventListener('change',()=>{preview=null;applyButton.disabled=true;reviewButton.disabled=!guarded();});conflicts.append(option.node);
                }
            }
            previewBox.scrollIntoView?.({block:'nearest',behavior:'smooth'});
        }
        async function review() {
            if(importAttempt || journalBlocked)return;
            if(!source)return status('lookupFirst');
            if(!guarded() || !host.beforeEnrichmentApply(projectId))return status('draft');
            const command=selection();
            await run(async ticket=>{
                const result=await host.action('preview',command,scope());if(ticket!==generation)return;
                preview=result;renderPreview(result);status('');
            });
        }
        async function apply() {
            if(pending || !active || journalBlocked || definiteFailure)return false;
            if(!guarded() || !host.beforeEnrichmentApply(projectId)){status('draft');return false;}
            const intent=importAttempt || (preview && replacementApproved() ? {preview_id:preview.preview_id,operation_id:crypto.randomUUID().replaceAll('-','')} : null);
            if(!intent)return false;
            if(!journal || !journal.write(intent)){journalBlocked=true;status('recovery.storage');renderBusy();return false;}
            importAttempt=intent;
            return run(async ticket=>{
                host.enrichmentApplyState(projectId,true);
                try{
                    const result=await host.action('apply',importAttempt,scope());if(ticket!==generation)return;
                    if(result?.success!==true || result.project_id!==projectId || result.operation_id!==importAttempt.operation_id || typeof result.revision!=='string')throw Object.assign(new Error('Import acknowledgement mismatch'),{uncertain:true});
                    if(wizard){wizardData={...wizardData,projectId,completed:true};if(!await persistWizard(wizardData))throw Object.assign(new Error('Wizard completion could not be saved'),{uncertain:true});}
                    if(!journal.clear()){journalBlocked=true;status('recovery.storage');throw Object.assign(new Error('Import journal could not be cleared'),{uncertain:true});}
                    importAttempt=null;preview=null;snapshot=result;if(!wizard){source=null;content.hidden=true;rememberedChoices.clear();choicesGame=null;}
                    host.enrichmentApplied(result);status('success');
                }finally{try{host.enrichmentApplyState(projectId,false);}catch{}}
            });
        }
        function validWizardData(value) {
            if(value===null)return true;
            const object=(item,keys)=>item && typeof item==='object' && !Array.isArray(item) && Object.keys(item).every(key=>keys.includes(key));
            if(!object(value,['version','lookup_id','identifier','sourceIdentifier','projectId','completed','skipped','policy','characters']) || Object.keys(value).length!==9 || value.version!==1)return false;
            if(typeof value.identifier!=='string' || value.identifier.length>256 || typeof value.sourceIdentifier!=='string' || value.sourceIdentifier.length>256)return false;
            if(value.lookup_id!==null && !/^[a-f0-9]{32}$/.test(value.lookup_id || ''))return false;
            if(value.projectId!==null && !/^[a-f0-9]{32}$/.test(value.projectId || ''))return false;
            if(typeof value.completed!=='boolean' || typeof value.skipped!=='boolean' || (value.completed && (!value.projectId || !value.lookup_id || value.skipped)) || (value.skipped && (value.lookup_id || value.identifier || value.characters?.length)))return false;
            const booleans=['include_spoilers','include_aliases','include_descriptions','include_cover','include_portraits','include_story_context','glossary_names','images'];
            if(!object(value.policy,['identifier','release_id',...booleans]) || booleans.some(key=>key in value.policy && typeof value.policy[key]!=='boolean'))return false;
            if(value.lookup_id && booleans.some(key=>!(key in value.policy)))return false;
            if('identifier' in value.policy && (typeof value.policy.identifier!=='string' || value.policy.identifier.length>256))return false;
            if('release_id' in value.policy && !/^r[1-9][0-9]*$/.test(value.policy.release_id || ''))return false;
            if(!Array.isArray(value.characters) || value.characters.length>500 || new Set(value.characters.map(row=>row?.source_id)).size!==value.characters.length)return false;
            const strings=(items,limit,count)=>Array.isArray(items) && items.length<=count && new Set(items).size===items.length && items.every(name=>typeof name==='string' && name.length<=limit);
            return value.characters.every(row=>{
                if(!object(row,['source_id','selected','edited','name','gender','desc','aliases','speakers','portrait','target_id']) || !/^c[1-9][0-9]*$/.test(row.source_id || '') || typeof row.selected!=='boolean' || !strings(row.edited,16,8))return false;
                if(row.edited.some(key=>!['name','gender','desc','aliases','target','portrait','selected','speakers'].includes(key)))return false;
                const required={name:'name',gender:'gender',desc:'desc',aliases:'aliases',target:'target_id',portrait:'portrait',speakers:'speakers'};
                if(Object.entries(required).some(([edit,key])=>(key in row)!==row.edited.includes(edit)))return false;
                return (!row.edited.includes('name') || (typeof row.name==='string' && row.name.length<=100000))
                    && (!row.edited.includes('desc') || (typeof row.desc==='string' && row.desc.length<=100000))
                    && (!row.edited.includes('gender') || ['M','F','N'].includes(row.gender))
                    && (!row.edited.includes('aliases') || strings(row.aliases,1000,200))
                    && (!row.edited.includes('speakers') || strings(row.speakers,1000,512))
                    && (!row.edited.includes('portrait') || typeof row.portrait==='boolean')
                    && (!row.edited.includes('target') || row.target_id===null || /^[a-f0-9]{32}$/.test(row.target_id || ''));
            });
        }
        function recordChoices() {
            return [...choices].map(([source_id,value])=>{
                const row={source_id,selected:value.selected.checked,edited:[...value.edited],speakerChoices:value.mapping.filter(item=>item.input.checked).map(item=>item.name)};
                for(const key of row.edited){
                    if(['name','gender','desc'].includes(key))row[key]=value[key].value;
                    if(key==='aliases')row.aliases=[...new Set(value.aliases.value.split('\n').map(name=>name.trim()).filter(Boolean))];
                    if(key==='target')row.target_id=value.target.value || null;
                    if(key==='portrait')row.portrait=value.portrait.checked;
                    if(key==='speakers')row.speakers=value.mapping.filter(item=>item.input.checked).map(item=>item.name);
                }
                return row;
            });
        }
        function rememberChoices() {
            if(choicesGame!==source.game.id){rememberedChoices.clear();choicesGame=source.game.id;}
            // Filtering a release or spoilers can temporarily hide a character.
            // Keep explicit choices for this VN instead of silently selecting it
            // again when a later lookup includes it.
            for(const row of recordChoices())rememberedChoices.set(row.source_id,row);
            return [...rememberedChoices.values()];
        }
        function recordWizard() {
            // Checked default proposals are transient view state. Only explicit
            // speaker edits belong to the durable wizard selection.
            const rows=source ? rememberChoices().map(value=>{const row={...value};delete row.speakerChoices;return row;}) : wizardData?.characters || [];
            return {version:1,lookup_id:source?.lookup_id || wizardData?.lookup_id || null,identifier:identifier.value.trim(),sourceIdentifier:sourceIdentifier || wizardData?.sourceIdentifier || '',
                projectId:projectId || wizardData?.projectId || null,completed:false,skipped:false,characters:rows,
                policy:{...policy(),include_cover:controls.cover.checked,include_portraits:controls.portraits.checked,include_story_context:controls.story.checked,
                    glossary_names:controls.glossary.checked,images:controls.images.checked}};
        }
        function persistWizard(value) {
            const captured=structuredClone(value),ticket=generation;savePending++;syncWizardBusy();
            saveQueue=saveQueue.catch(()=>false).then(async()=>{
                let saved=false;
                try{
                    if(disposed || ticket!==generation)return false;
                    try{saved=validWizardData(captured) && await host.wizard.write(captured);}catch{}
                    if(disposed || ticket!==generation)return false;
                    wizardStorageBlocked=!saved;
                    if(saved)wizardData=captured;else status('wizard.storage');
                    renderBusy();return saved;
                }finally{savePending--;syncWizardBusy();}
            });
            return saveQueue;
        }
        function saveWizard() {
            if(!wizard || !active || disposed || importAttempt)return Promise.resolve(!wizardStorageBlocked);
            return persistWizard(recordWizard());
        }
        function restoreChoices(rows=wizardData?.characters || []) {
            if(choicesGame!==source.game.id){rememberedChoices.clear();choicesGame=source.game.id;}
            for(const row of rows){
                rememberedChoices.set(row.source_id,structuredClone(row));
                const choice=choices.get(row.source_id);if(!choice)continue;
                choice.selected.checked=row.selected;choice.edited=new Set(row.edited);
                for(const key of row.edited){
                    if(['name','gender','desc'].includes(key))choice[key].value=row[key];
                    if(key==='aliases')choice.aliases.value=row.aliases.join('\n');
                    if(key==='target'){
                        if(row.target_id && ![...choice.target.options].some(option=>option.value===row.target_id)){
                            const unavailable=label(new Option('',row.target_id),'targetUnavailable');unavailable.disabled=true;choice.target.add(unavailable);
                        }
                        choice.target.value=row.target_id || '';
                    }
                    if(key==='portrait')choice.portrait.checked=row.portrait && choice.portrait.dataset.safe!=='false';
                    if(key==='speakers')for(const item of choice.mapping)item.input.checked=row.speakers.includes(item.name);
                }
            }
            // Explicit bindings win over newly displayed name-match proposals.
            for(const row of rows)if(row.edited.includes('speakers')){
                const choice=choices.get(row.source_id);if(!choice)continue;
                for(const item of choice.mapping)if(item.input.checked)assignSpeaker(row.source_id,item.name,item.input);
            }
            selectedCount();
        }
        function restoreWizard() {
            if(!wizard)return;
            let value;
            try{value=host.wizard.read();if(!validWizardData(value))throw Error('Invalid wizard draft');}
            catch{wizardStorageBlocked=true;status('wizard.storage');renderBusy();return;}
            const changed=(value?.lookup_id || null)!==(wizardData?.lookup_id || null);
            wizardData=value;wizardStorageBlocked=false;
            if(changed || !value){source=null;snapshot=null;choices.clear();rememberedChoices.clear();choicesGame=null;content.hidden=true;preview=null;previewBox.hidden=true;}
            identifier.value=value?.identifier || '';sourceIdentifier=value?.sourceIdentifier || '';
            if(value){
                const saved=value.policy;
                for(const [key,field] of Object.entries({spoilers:'include_spoilers',aliases:'include_aliases',descriptions:'include_descriptions',cover:'include_cover',portraits:'include_portraits',story:'include_story_context',glossary:'glossary_names',images:'images'}))controls[key].checked=saved[field]===true;
                release.value=saved.release_id || '';
                if(source)restoreChoices();
                status(value.completed?'success':value.skipped?'':value.lookup_id?'wizard.restored':'');
            }else{
                for(const key of ['spoilers','aliases','descriptions','cover','portraits','story','glossary','images'])controls[key].checked=true;
                status('');
            }
            renderBusy();
        }
        function prefillProfile(profile) {
            const next=typeof profile?.vndb_id==='string' && /^v[1-9][0-9]*$(?![\s\S])/.test(profile.vndb_id)?profile.vndb_id:'';
            const key=next?JSON.stringify([profile.profile_id,profile.version,next]):'';
            profileHint=key;
            if(pending || readyRunning || wizardStorageBlocked || importAttempt || journalBlocked || source || wizardData?.lookup_id
                || wizardData?.identifier && wizardData.identifier!==prefilledIdentifier
                || key && suppressedProfile===key)return;
            const current=identifier.value.trim();
            if(current && current!==prefilledIdentifier)return;
            identifier.value=next;prefilledIdentifier=next;renderBusy();
        }
        async function clearWizard() {
            if(!wizard || pending || readyRunning || importAttempt || journalBlocked)return;
            await run(async ticket=>{
                // The host withdraws only unchanged auto-filled suggestions;
                // names, prompts and presets chosen by the user stay intact.
                if(!await host.wizard.suggest({name:'',prompt:''}) || !await persistWizard(null))throw Object.assign(new Error('Wizard reset could not be saved'),{code:'wizard_storage'});
                if(ticket!==generation)return;
                suppressedProfile=profileHint;prefilledIdentifier='';
                source=null;sourceIdentifier='';identifier.value='';choices.clear();rememberedChoices.clear();choicesGame=null;content.hidden=true;advanced.hidden=true;preview=null;previewBox.hidden=true;
                release.replaceChildren(new Option(host.t('allReleases'),''));
                for(const key of ['spoilers','aliases','descriptions','cover','portraits','story','glossary','images'])controls[key].checked=true;
                status('');identifier.focus();
            });
        }
        async function ready(detail) {
            if(!wizard || readyRunning || pending)return false;
            readyRunning=true;
            try{
                await saveQueue;
                let saved;
                try{saved=host.wizard.read();if(!validWizardData(saved))throw Error('Invalid wizard draft');}catch{status('wizard.storage');return false;}
                if(saved?.projectId && saved.projectId!==detail.projectId){status('wizard.otherProject');return false;}
                if(projectId!==detail.projectId){projectId=detail.projectId;restoreJournal();}
                if(wizardStorageBlocked){status('wizard.storage');return false;}
                if(journalBlocked){status('recovery.storage');return false;}
                active=true;wizardData=saved;
                if(importAttempt)return await apply();
                if(saved?.completed){status('success');return true;}
                // An ID suggested by a native profile or typed into the field
                // is not consent to fetch metadata. Download creates lookup_id.
                if(saved?.skipped || !saved?.lookup_id && !source)return true;
                if(!saved?.lookup_id || saved.identifier!==saved.sourceIdentifier){
                    status('wizard.changed');return false;
                }
                wizardData={...wizardData,projectId,completed:false};
                if(!await persistWizard(wizardData))return false;
                const prepared=await run(async ticket=>{
                    const [state,result]=await Promise.all([host.action('state',{},scope()),host.action('prepare',{lookup_id:wizardData.lookup_id},scope())]);
                    if(ticket!==generation)throw Error('Wizard changed');
                    snapshot=state;source=result;choices.clear();content.hidden=false;renderSource();restoreChoices();
                    const resultPreview=await host.action('preview',selection(),scope());
                    if(ticket!==generation)throw Error('Wizard changed');
                    preview=resultPreview;
                    if(resultPreview.conflicts?.length){renderPreview(resultPreview);status('conflicts');return;}
                    status('wizard.importing');
                });
                if(!prepared || !preview || preview.conflicts?.length)return false;
                return await apply();
            }finally{readyRunning=false;renderBusy();}
        }
        identifier.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();void lookup();}});
        identifier.addEventListener('input',()=>{
            prefilledIdentifier='';suppressedProfile=profileHint;invalidate();
        });
        host.on('project:configuration-state',detail=>{if(detail.projectId===projectId)renderBusy();});
        host.on('project:enriched',detail=>{if(detail.project_id===projectId && !pending){snapshot=detail;preview=null;previewBox.hidden=true;renderBusy();}});
        host.on('wizard:project-changed',detail=>{
            if(!wizard)return;
            if(pending || readyRunning)return;
            const nextId=detail.projectId || null;
            if(nextId!==projectId){projectId=nextId;restoreJournal();}
            const nextActive=detail.active !== false;if(nextActive!==active)generation++;
            active=nextActive;if(active){restoreWizard();prefillProfile(detail.gameProfile);}renderBusy();
        });
        host.on('i18n:changed',()=>{
            for(const item of translated)if(item.node.isConnected)item.node.textContent=host.t(item.key,item.values);
            const heading=body.parentElement?.querySelector('h3');if(heading)heading.textContent=host.t('title');
            identifier.setAttribute('aria-label',host.t('identifier'));gameSource.textContent=host.t('sourceLink');selectedCount();
            if(wizard)identifier.placeholder=host.t('identifier');
        });
        host.onDispose(()=>{disposed=true;active=false;generation++;choices.clear();rememberedChoices.clear();});
        restoreJournal();
        if(wizard){restoreWizard();host.wizard.onReady(ready);document.dispatchEvent(new CustomEvent('wizard:project-state-request'));}
        if(!active)status('wizardHint');renderBusy();
    });
})();
