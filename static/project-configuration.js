/* Project configuration has one CAS command owner; page panels only present it. */
/** @param {Window & typeof globalThis & import('../docs/project-configuration').Runtime} root */
(function(root) {
    'use strict';
    /** @param {string} key */ const ui=key=>root.ScriptNekoWorkspaceI18n.text(key);
    /** @typedef {import('../docs/project-configuration').ConfigurationValues} Values */
    /** @typedef {import('../docs/project-configuration').Configuration} Configuration */
    /** @typedef {import('../docs/project-configuration').ConfigurationRecords} Records */
    /** @typedef {import('../docs/project-configuration').ConfigurationCommand} Command */
    /** @type {Array<keyof Values>} */
    const fields = ['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'];
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object = value => !!value && typeof value === 'object' && !Array.isArray(value);
    /** @param {unknown} value @param {string[]} keys @returns {value is Record<string,unknown>} */
    const exact = (value, keys) => object(value) && Object.keys(value).sort().join('|') === keys.slice().sort().join('|');
    /** @param {unknown} value @param {number} limit @returns {value is string} */
    const text = (value, limit) => typeof value === 'string' && value.isWellFormed() && Array.from(value).length <= limit;
    /** @param {unknown} value @returns {value is string} */
    const revision = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
    /** @template T @param {T} value @returns {T} */
    const clone = value => {if(value === undefined)return value;return JSON.parse(JSON.stringify(value));};
    /** @template T @param {T} value @returns {T} */
    function freeze(value) {if (value && typeof value === 'object') {Object.values(value).forEach(freeze);Object.freeze(value);}return value;}
    /** @param {string} value */
    const locale = value => value.split('-').map((part,index) => index === 0 ? part.toLowerCase() : part.length === 2 ? part.toUpperCase() : part.length === 4 ? part[0].toUpperCase()+part.slice(1).toLowerCase() : part.toLowerCase()).join('-');
    /** Projection is validated before use. @param {unknown} config @returns {Values} */
    const valuesOf = config => /** @type {Values} */(/** @type {unknown} */(Object.fromEntries(fields.map(name => [name,clone(object(config)?config[name]:undefined)]))));
    /** @param {unknown} value @returns {value is Values} */
    function shapedValues(value) {
        return exact(value,fields) && Array.isArray(value.templates) && value.templates.length <= 10000
            && value.templates.every(name => text(name,256) && !!name.trim()) && new Set(value.templates).size === value.templates.length
            && text(value.engine,128) && text(value.source_locale,128)
            && text(value.target_locale,128) && text(value.prompt_mode,20) && ['default','custom'].includes(value.prompt_mode)
            && text(value.prompt,1000000) && text(value.story_context,100000)
            && Array.isArray(value.characters) && value.characters.length <= 10000 && value.characters.every(row =>
                exact(row,['id','name','gender','desc','aliases','speakers','external_refs'])
                && typeof row.id === 'string' && /^[a-f0-9]{32}$/.test(row.id)
                && text(row.name,100000) && text(row.gender,1) && ['M','F','N'].includes(row.gender) && text(row.desc,100000)
                && Array.isArray(row.aliases) && row.aliases.length <= 10000 && row.aliases.every(value=>text(value,100000) && !!value.trim()) && new Set(row.aliases).size === row.aliases.length
                && Array.isArray(row.speakers) && row.speakers.length <= 10000 && row.speakers.every(value=>text(value,100000)) && new Set(row.speakers).size === row.speakers.length
                && Array.isArray(row.external_refs) && row.external_refs.length <= 100 && row.external_refs.every(ref=>exact(ref,['namespace','id']) && text(ref.namespace,64) && /^[a-z][a-z0-9_-]{0,63}$/.test(ref.namespace) && text(ref.id,256) && !!ref.id.trim()));
    }
    /** @param {unknown} value @returns {value is Values} */
    function validValues(value) {
        /** Match the canonical LanguagePair validator before publishing a command.
         * @param {string} tag */
        const validLocale = tag => tag === tag.trim() && /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(tag);
        if(!shapedValues(value))return false;
        const ids=new Set(),speakers=new Set(),references=new Set();
        for(const character of value.characters){
            if(ids.has(character.id))return false;ids.add(character.id);
            for(const names of [character.aliases,character.speakers])if(names.length>1000 || names.some(name=>!text(name,512)))return false;
            for(const name of character.speakers){if(speakers.has(name))return false;speakers.add(name);}
            for(const ref of character.external_refs){const key=JSON.stringify([ref.namespace,ref.id]);if(references.has(key))return false;references.add(key);}
        }
        return validLocale(value.source_locale) && validLocale(value.target_locale)
            && (value.prompt_mode !== 'custom' || !!value.prompt.trim());
    }

    const characterCsv=typeof module!=='undefined' ? require('./character-csv.js') : root.ScriptNekoCharacterCsv;
    const parseCharacterCsv=characterCsv.parse;
    /** Values follow the canonical schema; JSON object key order is not data.
     * @param {Values} left @param {Values} right @param {boolean} [normalizeLanguages] */
    function sameValues(left,right,normalizeLanguages = false) {
        return left.story_context === right.story_context && left.engine === right.engine && left.prompt_mode === right.prompt_mode && left.prompt === right.prompt &&
            left.source_locale === (normalizeLanguages ? locale(right.source_locale) : right.source_locale) &&
            left.target_locale === (normalizeLanguages ? locale(right.target_locale) : right.target_locale) &&
            left.templates.length === right.templates.length && left.templates.every((name,index) => name === right.templates[index]) &&
            left.characters.length === right.characters.length && left.characters.every((row,index) => {
                const other=right.characters[index];return row.id === other.id && row.name === other.name && row.gender === other.gender && row.desc === other.desc
                    && JSON.stringify(row.aliases) === JSON.stringify(other.aliases) && JSON.stringify(row.speakers) === JSON.stringify(other.speakers) && row.external_refs.length === other.external_refs.length && row.external_refs.every((ref,index)=>ref.namespace === other.external_refs[index].namespace && ref.id === other.external_refs[index].id);
            });
    }
    /** @param {unknown} value @returns {value is Command} */
    function validCommand(value) {return exact(value,['revision',...fields]) && revision(value.revision) && validValues(valuesOf(value));}
    /** @param {unknown} value @returns {value is Records} */
    function validRecords(value) {
        return object(value) && Object.keys(value).every(key => ['draft','pending'].includes(key))
            && (!Object.hasOwn(value,'draft') || (exact(value.draft,['revision','values']) && revision(value.draft.revision) && shapedValues(value.draft.values)))
            && (!Object.hasOwn(value,'pending') || validCommand(value.pending));
    }
    /** One-time local draft migration; an old pending command is never replayed.
     * @param {unknown} record @param {Configuration} snapshot @returns {Values|null} */
    function recoverLegacyDraft(record,snapshot) {
        if(!object(record) || Object.keys(record).some(key=>!['draft','pending'].includes(key)))return null;
        const old=object(record.draft)?record.draft.values:record.pending;
        if(!object(old) || !Array.isArray(old.characters) || typeof old.prompt !== 'string'
            || Object.keys(old).some(key=>![...fields,'prompt_preset','revision'].includes(key)))return null;
        const mode=old.prompt_mode || (old.prompt.trim()?'custom':'default');
        const used=new Set();
        const characters=old.characters.map(row=>{
            if(exact(row,['id','name','gender','desc','aliases','speakers','external_refs']))return clone(row);
            if(!exact(row,['name','gender','desc']))return null;
            const matches=snapshot.characters.filter(current=>current.name===row.name && !used.has(current.id));
            const current=matches.length===1?matches[0]:null;
            const id=current?.id || crypto.randomUUID().replaceAll('-','');used.add(id);
            return {id,name:row.name,gender:row.gender,desc:row.desc,aliases:clone(current?.aliases || []),
                speakers:clone(current?.speakers || (typeof row.name==='string' && row.name.length<=512?[row.name]:[])),external_refs:clone(current?.external_refs || [])};
        });
        const values={...valuesOf(old),prompt_mode:mode,story_context:typeof old.story_context==='string'?old.story_context:snapshot.story_context,characters};
        return shapedValues(values)?values:null;
    }
    /** @param {unknown} value @param {string} projectId @param {Command} [command] @returns {Configuration} */
    function validateConfiguration(value, projectId, command) {
        if (!object(value) || value.id !== projectId || !revision(value.revision) || !validValues(valuesOf(value))) {
            throw Object.assign(new Error('The server returned an invalid configuration.'),{code:'invalid_response',uncertain:true});
        }
        if (command && !sameValues(valuesOf(value),command,true)) {
            throw Object.assign(new Error('The acknowledgement does not match the submitted configuration.'),{code:'invalid_response',uncertain:true});
        }
        return freeze(/** @type {Configuration} */(/** @type {unknown} */(clone(value))));
    }

    /** @param {import('../docs/project-configuration').ConfigurationOwnerPorts} ports @returns {import('../docs/project-configuration').ConfigurationOwner} */
    function createCommandOwner({api,projectId,records = {},persist = (_records) => true}) {
        if (!/^[a-f0-9]{32}$/.test(projectId) || !validRecords(records)) throw new Error('Invalid configuration owner.');
        let saved = freeze(clone(records)), storageError = false;
        /** @type {Configuration|null} */ let snapshot = null;
        /** @type {Promise<Configuration>|null} */ let writing = null;
        const endpoint = '/api/v1/projects/'+encodeURIComponent(projectId)+'/configuration';
        /** @param {Records} next */ function publish(next) {
            if (!persist(clone(next))) {storageError = true;throw Object.assign(new Error('Could not preserve the draft. Keep this tab open and restore browser storage access.'),{code:'draft_storage'});}
            saved = freeze(clone(next)); storageError = false;
        }
        function state() {return Object.freeze({snapshot,draft:saved.draft || null,pending:saved.pending || null,busy:!!writing,storageError});}
        /** @param {import('../docs/frontend-sdk').ApiOptions} [options] */ async function read(options = {}) {
            if (writing) await writing.catch(() => {});
            const response = validateConfiguration(await api.request(endpoint,options),projectId);
            snapshot = response; return response;
        }
        /** @param {Values} values */ function capture(values) {
            if (!shapedValues(values)) throw Object.assign(new Error('Check the languages, parsers, instructions and characters.'),{code:'invalid'});
            if (!snapshot && !saved.draft) throw new Error('Load the configuration first.');
            if(!saved.pending && snapshot && sameValues(values,valuesOf(snapshot))) {publish({});return;}
            const baseline=saved.draft?.revision || snapshot?.revision;if(!baseline)throw new Error('Draft revision is missing.');
            publish({...saved,draft:{revision:baseline,values:clone(values)}});
        }
        /** @param {Command} command */ function send(command) {
            if (writing) return writing;
            writing = (async () => {
                const response = validateConfiguration(await api.request(endpoint,{method:'PATCH',json:command}),projectId,command);
                snapshot = response;
                const newer = saved.draft, changed = newer && !sameValues(newer.values,command);
                try {publish(changed && newer ? {draft:{revision:response.revision,values:newer.values}} : {});}
                catch (error) {throw Object.assign(error instanceof Error?error:new Error(String(error)),{confirmed:true});}
                return response;
            })().catch(error => {
                if(object(error) && error.code === 'native_language_bound' && error.uncertain !== true) {
                    // This policy rejection performs no write. Keep the form,
                    // but allow correcting its pair instead of retrying an
                    // immutable command that can never be accepted.
                    publish({draft:saved.draft || {revision:command.revision,values:valuesOf(command)}});
                }
                throw error;
            }).finally(() => {writing = null;});
            return writing;
        }
        /** @param {Values} values */ function save(values) {
            if (writing) return writing;
            if (saved.pending) return Promise.reject(Object.assign(new Error('Retry the previous save or explicitly reload the server version before submitting a different command.'),{code:'pending_command'}));
            try {
                if(!validValues(values) || !values.templates.length)throw Object.assign(new Error('Choose a parser, languages and a nonempty custom instruction.'),{code:'invalid'});
                capture(values);
                const baseline=saved.draft?.revision || snapshot?.revision;if(!baseline)throw new Error('Draft revision is missing.');
                const command = freeze({revision:baseline,...clone(saved.draft?.values || values)});
                publish({...saved,pending:command}); return send(command);
            } catch(error) {return Promise.reject(error);}
        }
        function retry() {return saved.pending ? send(saved.pending) : Promise.reject(new Error('No pending save to retry.'));}
        /** @param {import('../docs/frontend-sdk').ApiOptions} [options] */ async function reload(options = {}) {
            const response = await read(options); publish({}); return response;
        }
        return Object.freeze({state,read,capture,save,retry,reload});
    }

    /** @param {import('../docs/project-configuration').ConfigurationPanelPorts} ports */
    function create({document,window,api,projectId,isAdmin,providers = [],store,preview,parseCsv,legacyRecords=null,onLegacyRecovered=()=>{}}) {
        const host = document.getElementById('v3-project-configuration');
        if (!host) throw new Error('Project configuration panel is missing.');
        const charactersHost = document.getElementById('v3-characters-workspace');
        /** @param {string} id @returns {import('../docs/project-configuration').Control} */
        const element = id => {const node=document.getElementById(id);if(!node)throw new Error('Missing control: '+id);return /** @type {import('../docs/project-configuration').Control} */(node);};
        // The same catalogue, search and language tags serve the wizard and settings.
        const languagePickers = /** @type {const} */(['source','target']).map(role => ({role,
            picker:window.ScriptNekoLanguagePicker.mount(/** @type {HTMLSelectElement} */(/** @type {unknown} */(element('v3-config-'+role))),{role})}));
        languagePickers.forEach(({picker})=>picker.setDisabled(true));
        const lifecycle = ScriptNekoEditorLifetime.create(window);
        const owner = createCommandOwner({api,projectId,records:store?.records || {},persist:next => !store || store.write(next)});
        /** @type {Array<()=>void>} */ const subscriptions = [];
        /** @type {Map<string,number>} */ const downloadUrls = new Map();
        let enrichmentBusy=false,legacyRecovered=false,legacyChecked=false;
        let settingsOpened=false;
        /** @type {import('../docs/project-character-workspace').CharacterWorkspace|null} */ let charactersWorkspace=null;
        let active = false, disposed = false, loaded = false, generation = 0, loading = false;
        let formVersion = 0, sampleGeneration = 0, previewGeneration = 0;
        /** @type {import('../docs/project-configuration').Sample|null} */ let sample=null;
        /** @type {Promise<string>|null} */ let previewPending=null;
        /** @type {import('../docs/project-configuration').Recipe[]} */ let recipeCatalogue=[];
        /** @type {string[]} */ let recipeSelection=[];
        /** @type {import('../docs/project-configuration').PromptPreset[]} */ let promptPresets=[];
        let defaultProjectPrompt='';
        let presetsLoaded=false;
        let selectedCharacterId='';
        /** @type {string|null} */ let selectedDialogueSpeaker=null;
        /** @type {Map<string,import('../docs/project-configuration').Character>} */ const characterRecords=new Map();
        /** @type {string[]} */ let avatarSpeakers=[];
        /** @type {Record<string,string>} */ let characterAvatars={};
        /** @type {import('../docs/project-configuration').Member[]} */ let members=[];
        /** @type {import('../docs/project-configuration').Member[]} */ let accounts=[];
        let usersOffset = 0, usersTotal = 0, memberPage = 0;
        /** @type {Map<number,Promise<{roles:string[]}>>} */ const memberWrites=new Map();
        /** @type {Map<number,{roles:string[]}>} */ const memberAttempts=new Map();
        /** @template {keyof HTMLElementTagNameMap} T @param {T} tag @param {string|null} [className] @param {string} [textValue] @returns {HTMLElementTagNameMap[T]} */
        function node(tag,className,textValue) {const result=document.createElement(tag);if(className)result.className=className;if(textValue !== undefined)result.textContent=textValue;return result;}
        /** @template {keyof HTMLElementTagNameMap} T @param {T} tag @param {string|null} className @param {string} key */
        function uiNode(tag,className,key) {const result=node(tag,className);root.ScriptNekoWorkspaceI18n.label(result,key);return result;}
        /** @param {string} key @param {string} value */
        function uiOption(key,value) {const result=new window.Option('',value);root.ScriptNekoWorkspaceI18n.label(result,key);return result;}
        /** @param {string} id @param {string} [message] */
        function status(id,message) {for(const target of id === 'v3-config-status'?[element(id),element('v3-characters-status')]:[element(id)]){target.removeAttribute('data-i18n');target.textContent=message || '';}}
        /** @param {string} id @param {string} key */
        function message(id,key) {for(const target of id === 'v3-config-status'?[element(id),element('v3-characters-status')]:[element(id)])root.ScriptNekoWorkspaceI18n.label(target,key);}
        /** @param {unknown} error @returns {import('../docs/project-configuration').Problem} */
        const problem=error=>/** @type {import('../docs/project-configuration').Problem} */(error instanceof Error?error:new Error(String(error)));
        /** @param {unknown} error */
        const errorText = error => {const failure=problem(error);return failure.confirmed ? ui('config.confirmedStorage')+failure.message : failure.message || ui('config.operationFailed');};
        /** @param {EventTarget} target @param {string} event @param {(event:Event)=>void} handler */
        function listen(target,event,handler) {const action=/** @param {Event} event */event=>{if(active && !disposed)handler(event);};subscriptions.push(() => target.removeEventListener(event,action));target.addEventListener(event,action);}
        /** @param {number} ticket */ function current(ticket) {return active && !disposed && ticket === generation;}
        /** @template T @param {string} path @param {import('../docs/frontend-sdk').ApiOptions} [options] @returns {Promise<T>} */
        function read(path,options = {}) {return lifecycle.read(signal => api.request(path,{...options,signal}),new window.AbortController(),options.signal);}
        /** @param {string} suffix */
        const projectPath = suffix => '/api/v1/projects/'+encodeURIComponent(projectId)+suffix;
        /** @returns {HTMLElement|null} */
        function operationFocus() {return document.activeElement instanceof window.HTMLElement && (host?.contains(document.activeElement) || charactersHost?.contains(document.activeElement))?document.activeElement:null;}
        /** Disabling a launcher may send focus to body. Never steal deliberate focus.
         * @param {HTMLElement|null} launcher @param {number} ticket */
        function restoreOperationFocus(launcher,ticket) {
            if(current(ticket) && launcher?.isConnected && !launcher.matches(':disabled')
                && (document.activeElement === document.body || document.activeElement === document.documentElement))launcher.focus();
        }
        function busy() {
            const state=owner.state();
            document.dispatchEvent(new window.CustomEvent('project:configuration-state',{detail:{projectId,ready:loaded,dirty:!!state.draft || !!state.pending,busy:state.busy || loading || enrichmentBusy || !!charactersWorkspace?.busy}}));
            const blocked=!active || !isAdmin || !loaded || state.busy || loading || enrichmentBusy || !!charactersWorkspace?.busy;
            element('v3-config-fields').disabled=blocked;element('v3-config-story-context').disabled=blocked;
            languagePickers.forEach(({picker})=>picker.setDisabled(blocked));
            const contextFields=document.getElementById('v3-config-context-fields');if(contextFields instanceof window.HTMLFieldSetElement)contextFields.disabled=blocked;
            element('v3-config-character-add').disabled=blocked;element('v3-config-characters-import').disabled=blocked;
            element('v3-config-characters-export').disabled=!active || !loaded || loading;
            const genderBatch=document.getElementById('v3-characters-gender-check');if(genderBatch instanceof window.HTMLButtonElement)genderBatch.disabled=blocked;
            element('v3-config-characters').querySelectorAll('[data-ai-gender-check]').forEach(button=>{if(button instanceof window.HTMLButtonElement)button.disabled=blocked;});
            element('v3-config-save').disabled=blocked || !!state.pending || state.storageError;
            element('v3-config-retry').hidden=!state.pending;
            element('v3-config-retry').disabled=state.busy || loading || !isAdmin;
            element('v3-config-reload').disabled=state.busy || loading || !!charactersWorkspace?.busy;
            element('v3-characters-save').disabled=blocked || !!state.pending || state.storageError;
            element('v3-characters-retry').hidden=!state.pending;
            element('v3-characters-retry').disabled=state.busy || loading || !isAdmin || !!charactersWorkspace?.busy;
            element('v3-characters-reload').disabled=state.busy || loading || !!charactersWorkspace?.busy;
            element('v3-preview-sample').disabled=!loaded || loading;
            element('v3-preview-translate').disabled=!loaded || !isAdmin || !sample || !!previewPending || loading;
            element('v3-preview-engine').disabled=!isAdmin;
            element('v3-config-preset-source').disabled=blocked || !presetsLoaded;
            element('v3-config-preset-apply').disabled=blocked || !presetsLoaded;
            charactersWorkspace?.render();
        }
        /** @param {string} id @param {string} selected */ function providerOptions(id,selected) {
            const select=element(id);select.replaceChildren(uiOption(id === 'v3-config-engine' ? 'config.defaultProvider' : 'config.projectProvider',''));
            for(const provider of providers)select.append(new window.Option(provider.name || provider.id,provider.id));
            if(selected && !providers.some(provider=>provider.id === selected)) {
                const option=new window.Option(selected+ui('config.unavailableSuffix'),selected);option.disabled=true;select.append(option);
            }
            select.value=selected || '';
        }
        function renderRecipes() {
            const list=element('v3-config-recipes');list.replaceChildren();
            const names=[...recipeSelection,...recipeCatalogue.map(recipe=>recipe.name).filter(name=>!recipeSelection.includes(name))];
            if(!names.length)list.append(uiNode('p','v3-field-help','config.noParsers'));
            for(const name of names) {
                const row=node('div','v3-recipe-row'), label=node('label'), input=node('input');input.type='checkbox';input.checked=recipeSelection.includes(name);input.value=name;
                input.dataset.recipe=name;
                label.append(input,document.createTextNode(' '+name));row.append(label);
                if(!recipeCatalogue.some(recipe=>recipe.name === name) && isAdmin)row.append(uiNode('span','v3-field-help','config.unavailable'));
                for(const [labelText,delta] of /** @type {Array<[string,number]>} */ ([['↑',-1],['↓',1]])) {
                    const button=node('button','btn-editor',labelText);button.type='button';button.setAttribute('aria-label',(delta<0?ui('config.moveUp'):ui('config.moveDown'))+name);
                    const index=recipeSelection.indexOf(name);button.disabled=index<0 || index+delta<0 || index+delta>=recipeSelection.length;
                    button.dataset.moveRecipe=name;button.dataset.direction=String(delta);row.append(button);
                }
                list.append(row);
            }
        }
        /** @returns {HTMLElement[]} */
        function characterRows() {return [...element('v3-config-characters').children].filter(/** @returns {row is HTMLElement} */row=>row instanceof window.HTMLElement);}
        /** @param {HTMLElement} row @param {'name'|'gender'|'desc'} field */
        function characterValue(row,field) {return /** @type {HTMLInputElement} */(row.querySelector('[data-character="'+field+'"]')).value;}
        /** Both lists are projections of their own source, never configuration writers. */
        function renderCharacterSelection() {
            const rows=characterRows(),characters=formValues().characters;
            const bindings=new Map(characters.map(character=>[character.id,character.speakers]));
            const references=new Map(characters.map(character=>[character.id,character.external_refs]));
            const database=rows.map(row=>({id:row.dataset.characterId || '',name:characterValue(row,'name'),row}));
            /** @type {Map<string,{id:string;name:string;row:HTMLElement}|null>} */ const sourceOwners=new Map();
            for(const entry of database)for(const name of bindings.get(entry.id) || [])sourceOwners.set(name,sourceOwners.has(name)?null:entry);
            /** @param {{id:string,name:string}} entry */
            const caption=entry=>entry.name || ui(bindings.get(entry.id)?.includes('')?'settingsDesign.narrator':'character.unnamed');
            if(selectedDialogueSpeaker !== null && !avatarSpeakers.includes(selectedDialogueSpeaker))selectedDialogueSpeaker=null;
            const remembered=database.find(entry=>entry.id === selectedCharacterId) || database[0];
            selectedCharacterId=remembered?.id || '';
            const selected=selectedDialogueSpeaker === null?remembered:sourceOwners.get(selectedDialogueSpeaker) || undefined;
            for(const row of rows)row.hidden=row !== selected?.row;
            /** @param {HTMLElement} list @param {string} id @param {string} name @param {boolean} selected @param {boolean} dialogue @param {string|undefined} avatar @param {string} subtitle @param {Record<string,string|number>} [values] */
            function option(list,id,name,selected,dialogue,avatar,subtitle,values) {
                const button=node('button','sn-character-option');button.type='button';
                if(dialogue)button.dataset.dialogueChoice=id;else button.dataset.characterChoice=id;
                button.setAttribute('role','option');button.setAttribute('aria-selected',String(selected));button.classList.toggle('is-selected',selected);button.tabIndex=selected?0:-1;
                const portrait=node('span','sn-character-avatar');
                if(avatar){const thumb=node('img','sn-character-thumb');thumb.src=avatar;thumb.alt='';portrait.append(thumb);}
                else portrait.append(node('span','sn-character-initial',name.trim().slice(0,1).toLocaleUpperCase()));
                const description=node('span','sn-character-caption');description.append(node('strong',null,name));
                const help=node('small');root.ScriptNekoWorkspaceI18n.label(help,subtitle,undefined,values);description.append(help);
                const refs=references.get(id);
                if(!dialogue && refs?.length){
                    const source=node('small','sn-character-source');root.ScriptNekoWorkspaceI18n.label(source,'characters.source',undefined,{source:[...new Set(refs.map(ref=>ref.namespace.toUpperCase()))].join(' · ')});description.append(source);
                }
                button.append(portrait,description);list.append(button);
            }
            /** @param {HTMLElement} list @param {string} emptyKey */
            function finishList(list,emptyKey) {
                if(!list.querySelector('[tabindex="0"]'))list.querySelector('button')?.setAttribute('tabindex','0');
                if(!list.querySelector('button'))list.append(uiNode('p','v3-field-help',emptyKey));
            }
            const list=element('v3-config-character-list'),query=element('v3-config-character-search').value.toLocaleLowerCase();list.replaceChildren();
            for(const entry of database){
                const name=caption(entry);if(query && !name.toLocaleLowerCase().includes(query))continue;
                option(list,entry.id,name,entry === selected,false,characterAvatars[entry.id],characterValue(entry.row,'gender') === 'F'?'config.female':characterValue(entry.row,'gender') === 'M'?'config.male':'config.neutral');
            }
            finishList(list,database.length?'characters.noMatches':'characters.noDatabaseCharacters');
            root.ScriptNekoWorkspaceI18n.label(element('v3-config-character-count'),'characters.databaseCount',undefined,{count:database.length});
            const dialogueList=element('v3-dialogue-character-list'),speakerQuery=element('v3-dialogue-character-search').value.toLocaleLowerCase();dialogueList.replaceChildren();
            for(const name of avatarSpeakers){
                const label=name || ui('settingsDesign.narrator');if(speakerQuery && !label.toLocaleLowerCase().includes(speakerQuery))continue;
                const owner=sourceOwners.get(name) || null;
                option(dialogueList,name,label,selectedDialogueSpeaker === name,true,owner?characterAvatars[owner.id]:undefined,owner?'characters.boundTo':'characters.unboundSpeaker',owner?{name:caption(owner)}:undefined);
            }
            finishList(dialogueList,avatarSpeakers.length?'characters.noMatches':'characters.noDialogueSpeakers');
            root.ScriptNekoWorkspaceI18n.label(element('v3-dialogue-character-count'),'characters.dialogueCount',undefined,{count:avatarSpeakers.length});
            const title=element('v3-config-character-title');title.removeAttribute('data-i18n');
            title.textContent=selected?caption(selected):selectedDialogueSpeaker !== null?(selectedDialogueSpeaker || ui('settingsDesign.narrator')):ui('settingsDesign.characterDetails');
            element('v3-config-character-empty').hidden=!!selected || selectedDialogueSpeaker !== null;
            element('v3-config-character-undefined').hidden=selectedDialogueSpeaker === null || !!selected;
            document.dispatchEvent(new window.CustomEvent('v3:characters-selected',{detail:{id:selected?.id || null,name:selected?.name ?? selectedDialogueSpeaker}}));
        }
        /** @param {string[]} [ids] */ async function checkCharacterGender(ids) {
            const checker=root.ScriptNekoCharacterGender,state=owner.state(),snapshot=state.snapshot;
            if(!checker || !active || !isAdmin || !loaded || loading || state.busy || !snapshot)return;
            if(state.draft || state.pending){message('v3-config-status','characterGender.saveFirst');return;}
            const ticket=generation;
            await checker.open({api,projectId,revision:snapshot.revision,characters:snapshot.characters,
                initialIds:ids || snapshot.characters.filter(row=>row.gender==='N').slice(0,20).map(row=>row.id),
                getCharacter:id=>formValues().characters.find(row=>row.id===id),isCurrent:()=>current(ticket),
                onApply(id,hint,check){
                    if(!current(ticket) || owner.state().snapshot?.revision!==check.configuration_revision)return false;
                    const row=characterRows().find(row=>row.dataset.characterId===id);
                    const field=row?.querySelector('[data-character="gender"]');
                    if(!(field instanceof window.HTMLSelectElement))return false;
                    field.value=hint;formVersion++;capture();renderCharacterSelection();charactersWorkspace?.render();return true;
                }});
        }
        /** @param {import('../docs/project-configuration').ReadonlySnapshot<import('../docs/project-configuration').Character>} [value] */ function addCharacter(value = {id:window.crypto.randomUUID().replaceAll('-',''),name:'',gender:'N',desc:'',aliases:[],speakers:[],external_refs:[]}) {
            const row=node('div','v3-character-row');
            row.dataset.characterId=value.id;characterRecords.set(value.id,{...value,aliases:[...value.aliases],speakers:[...value.speakers],external_refs:value.external_refs.map(ref=>({...ref}))});
            const sources=node('div','sn-character-sources');
            if(value.external_refs.length)for(const ref of value.external_refs){
                const source=node('p','sn-character-source');root.ScriptNekoWorkspaceI18n.label(source,'characters.source',undefined,{source:ref.namespace.toUpperCase()+' · '+ref.id});sources.append(source);
            } else sources.append(uiNode('p','sn-character-source','characters.localSource'));
            row.append(sources);
            for(const [field,key] of [['name','config.characterName'],['gender','config.gender'],['desc','config.characterDescription'],['aliases','character.aliases'],['speakers','character.speakers']]) {
                const label=node('label','sn-settings-field'), input=node(field === 'gender'?'select':['desc','aliases','speakers'].includes(field)?'textarea':'input');input.dataset.character=field;
                label.append(uiNode('span',null,key));
                if(field === 'gender')for(const [code,key] of [['N','config.neutral'],['F','config.female'],['M','config.male']])input.append(uiOption(key,code));
                else {input.setAttribute('maxlength','100000');if(field === 'desc')input.setAttribute('rows','7');}
                input.value=field === 'aliases' || field === 'speakers'?value[field].filter(name=>field !== 'speakers' || name !== '').join('\n'):value[/** @type {'name'|'gender'|'desc'} */(field)];label.append(input);row.append(label);
            }
            const narratorLabel=node('label','guest-toggle-row'),narrator=node('input');narrator.type='checkbox';narrator.dataset.characterNarrator='true';narrator.checked=value.speakers.includes('');narratorLabel.append(narrator,uiNode('span',null,'character.narratorMapping'));row.append(narratorLabel);
            const remove=uiNode('button','btn-editor','config.remove');remove.type='button';root.ScriptNekoWorkspaceI18n.label(remove,'config.removeCharacter','aria-label');
            const genderCheck=uiNode('button','btn-editor','characterGender.check');genderCheck.type='button';genderCheck.dataset.aiGenderCheck=value.id;row.append(genderCheck);
            remove.dataset.removeCharacter='true';row.append(remove);element('v3-config-characters').append(row);
            return row;
        }
        /** Values are validated by the command owner before persistence. @returns {Values} */ function formValues() {
            return {templates:[...recipeSelection],engine:element('v3-config-engine').value,source_locale:element('v3-config-source').value.trim(),target_locale:element('v3-config-target').value.trim(),
                prompt_mode:/** @type {Values['prompt_mode']} */(element('v3-config-preset').value),prompt:element('v3-config-prompt').value,story_context:element('v3-config-story-context').value,
                characters:[...element('v3-config-characters').children].map(row=>{
                    const field=/** @param {'name'|'gender'|'desc'|'aliases'|'speakers'} name */name=>/** @type {HTMLInputElement} */(row.querySelector('[data-character="'+name+'"]')).value;
                    const id=/** @type {HTMLElement} */(row).dataset.characterId || '',original=characterRecords.get(id);
                    const names=/** @param {string} value */value=>[...new Set(value.split('\n').map(name=>name.trim()).filter(Boolean))];
                    const rawSpeakers=field('speakers'),narrator=/** @type {HTMLInputElement} */(row.querySelector('[data-character-narrator]')).checked;
                    // Source labels are identities. Keep their exact spelling, order and
                    // whitespace; the textarea only splits labels when explicitly edited.
                    const unchanged=original && rawSpeakers === original.speakers.filter(name=>name !== '').join('\n');
                    let speakers=unchanged?clone(original.speakers):[...new Set(rawSpeakers.split('\n').filter(name=>name !== ''))];
                    if(!narrator)speakers=speakers.filter(name=>name !== '');else if(!speakers.includes(''))speakers.push('');
                    const aliases=original && field('aliases') === original.aliases.join('\n')?clone(original.aliases):names(field('aliases'));
                    return {id,name:field('name'),gender:/** @type {'M'|'F'|'N'} */(field('gender')),desc:field('desc'),aliases,speakers,external_refs:clone(original?.external_refs || [])};
                })};
        }
        function promptMode() {element('v3-config-prompt-label').hidden=element('v3-config-preset').value !== 'custom';}
        /** @param {import('../docs/project-configuration').ReadonlySnapshot<Configuration>} config */ function renderConfiguration(config) {
            const value=owner.state().draft?.values || valuesOf(config);recipeSelection=[...value.templates];renderRecipes();providerOptions('v3-config-engine',value.engine);
            languagePickers.forEach(({role,picker})=>picker.setValue(role==='source'?value.source_locale:value.target_locale));
            for(const [id,name] of /** @type {Array<[string,'prompt_mode'|'prompt'|'story_context']>} */([['preset','prompt_mode'],['prompt','prompt'],['story-context','story_context']]))element('v3-config-'+id).value=value[name];
            element('v3-config-global-prompt').textContent=config.default_project_prompt || ui('config.noGlobalInstruction');
            replaceCharacters(value.characters);promptMode();
        }
        /** @param {ReadonlyArray<import('../docs/project-configuration').ReadonlySnapshot<import('../docs/project-configuration').Character>>} characters */
        function replaceCharacters(characters) {characterRecords.clear();element('v3-config-characters').replaceChildren();for(const character of characters)addCharacter(character);renderCharacterSelection();charactersWorkspace?.render();}
        function capture() {
            if(!loaded || !isAdmin)return;
            try {owner.capture(formValues());message('v3-config-status',owner.state().pending?'config.pendingNewDraft':'config.unsavedDraft');}
            catch(error) {if(problem(error).code !== 'invalid')status('v3-config-status',errorText(error));}
            busy();
        }
        /** @param {boolean} [retry] */ async function save(retry = false) {
            if(!active || !isAdmin || loading || enrichmentBusy || owner.state().busy || charactersWorkspace?.busy)return;
            const ticket=generation, version=formVersion, launcher=operationFocus();
            try {
                // Source review never changes or replays an already persisted command.
                if(!retry && charactersWorkspace && !await charactersWorkspace.beforeSave())return;
                if(!current(ticket) || version !== formVersion)return;
                message('v3-config-status','config.saving');const promise=retry?owner.retry():owner.save(formValues());busy();
                const result=await promise;
                if(!current(ticket))return;
                if(version === formVersion)renderConfiguration(result);
                message('v3-config-status',owner.state().draft?'config.savedNewDraft':'config.saved');
                document.dispatchEvent(new window.CustomEvent('v3:project-configuration-saved',{detail:{projectId,revision:result.revision}}));
            } catch(error) {
                if(current(ticket)) {
                    const code=problem(error).code;
                    status('v3-config-status',code === 'native_language_bound'?ui('config.nativeLanguageBound'):
                        code === 'conflict'?ui('config.conflict'):errorText(error));
                }
            } finally {if(active)busy();restoreOperationFocus(launcher,ticket);}
        }
        /** @param {boolean} [discard] */ async function loadConfiguration(discard = false) {
            if(!active || loading)return;const ticket=generation,launcher=operationFocus();loading=true;loaded=false;busy();message('v3-config-status','config.loading');
            try {
                const [configuration,catalogue]=await Promise.all([
                    lifecycle.read(signal=>(discard?owner.reload({signal}):owner.read({signal})),new window.AbortController()),
                    isAdmin?/** @type {Promise<{templates:import('../docs/project-configuration').Recipe[]}>} */(read('/api/v1/recipes')):Promise.resolve({templates:[]})
                ]);
                if(!current(ticket))return;
                if(!Array.isArray(catalogue.templates))throw new Error(ui('config.invalidParsers'));
                if(discard){charactersWorkspace?.reset();charactersWorkspace?.setSpeakers(avatarSpeakers);}
                recipeCatalogue=catalogue.templates;loaded=true;
                if(!legacyChecked){legacyChecked=true;const state=owner.state();if(!state.draft && !state.pending && legacyRecords){const recovered=recoverLegacyDraft(legacyRecords,/** @type {Configuration} */(clone(configuration)));if(recovered){owner.capture(recovered);onLegacyRecovered();legacyRecovered=true;}}}
                renderConfiguration(configuration);providerOptions('v3-preview-engine','');
                const state=owner.state();status('v3-config-status',!isAdmin?ui('config.readOnly'):state.pending?ui('config.restoredPending'):state.draft?ui(legacyRecovered?'character.recoveredDraft':'config.restoredDraft'): '');
            } catch(error) {if(current(ticket) && problem(error).code !== 'aborted')status('v3-config-status',errorText(error));}
            finally {if(current(ticket)){loading=false;busy();if(loaded && document.documentElement.dataset.v3Tab === 'characters')charactersWorkspace?.resume();restoreOperationFocus(launcher,ticket);}}
        }
        async function loadPromptPresets() {
            if(!active || !isAdmin)return;const ticket=generation;
            presetsLoaded=false;promptPresets=[];
            element('v3-config-preset-source').replaceChildren(uiOption('config.choosePreset',''),uiOption('config.globalInstructions','global:instructions'));busy();
            try {
                const result=/** @type {{values:{PROMPT_PRESETS:import('../docs/project-configuration').PromptPreset[],default_project_prompt:string}}} */(await read('/api/v1/settings/global'));if(!current(ticket))return;
                const presets=result.values?.PROMPT_PRESETS;
                if(!Array.isArray(presets) || presets.length > 100 || !presets.every(preset=>exact(preset,['id','name','prompt'])
                    && text(preset.id,128) && !!preset.id.trim() && text(preset.name,200) && !!preset.name.trim() && text(preset.prompt,100000))
                    || new Set(presets.map(preset=>preset.id)).size !== presets.length || !text(result.values.default_project_prompt,100000))throw new Error(ui('config.invalidPresets'));
                promptPresets=clone(presets);defaultProjectPrompt=result.values.default_project_prompt;presetsLoaded=true;
                const select=element('v3-config-preset-source');select.replaceChildren(uiOption('config.choosePreset',''),uiOption('config.globalInstructions','global:instructions'));
                for(const preset of promptPresets)select.append(new window.Option(preset.name,'preset:'+preset.id));status('v3-config-presets-status','');
            } catch(error) {if(current(ticket) && problem(error).code !== 'aborted')status('v3-config-presets-status',ui('config.presetsUnavailable')+errorText(error));}
            finally {if(current(ticket))busy();}
        }
        async function loadSample() {
            if(!active || !loaded)return;const ticket=generation, request=++sampleGeneration,launcher=operationFocus();++previewGeneration;sample=null;busy();message('v3-preview-status','config.loadingSample');
            element('v3-preview-source').value='';element('v3-preview-result').value='';
            try {
                const key=element('v3-preview-key').value.trim(), result=/** @type {import('../docs/project-configuration').Sample} */(await read(projectPath('/sample')+(key?'?id='+encodeURIComponent(key):'')));
                if(!current(ticket) || request !== sampleGeneration)return;
                if(!text(result.text,10000) || !result.text.trim() || !['string','number'].includes(typeof result.id) || !text(String(result.id),1024) || !String(result.id))throw new Error(ui('config.invalidSample'));
                sample=freeze(clone(result));element('v3-preview-source').value=sample.text;
                status('v3-preview-context',ui('config.keyPrefix')+sample.id+(sample.speaker?' · '+sample.speaker:'')+(sample.filename?' · '+sample.filename:''));message('v3-preview-status','config.sampleReady');
            } catch(error) {if(current(ticket) && request === sampleGeneration && problem(error).code !== 'aborted')status('v3-preview-status',errorText(error));}
            finally {if(active)busy();if(request === sampleGeneration)restoreOperationFocus(launcher,ticket);}
        }
        async function translateSample() {
            if(!active || !isAdmin || !loaded || !sample || previewPending)return;
            const ticket=generation, request=++previewGeneration, value=formValues(), state=owner.state(),launcher=operationFocus();
            if(!validValues(value)){message('v3-preview-status','config.checkForm');return;}
            if(!state.snapshot)return;
            /** @type {import('../docs/project-configuration').PreviewCommand} */
            const command={request_id:api.operationId(),revision:state.draft?.revision || state.snapshot.revision,
                line:{id:String(sample.id),text:sample.text,speaker:sample.speaker || null,gender:sample.gender === 'M'?'M':sample.gender === 'F'?'F':'N'},
                prompt:value.prompt,provider:element('v3-preview-engine').value,source_locale:value.source_locale,target_locale:value.target_locale,prompt_mode:value.prompt_mode};
            message('v3-preview-status','config.translatingSample');
            // Provider calls are not deduplicated. Suspension only invalidates presentation.
            previewPending=preview(api,projectId,command);busy();
            try {const result=await previewPending;if(current(ticket) && request === previewGeneration){element('v3-preview-result').value=result;message('v3-preview-status','config.sampleTranslated');}}
            catch(error) {if(current(ticket) && request === previewGeneration)status('v3-preview-status',problem(error).uncertain?ui('config.sampleUncertain'):errorText(error));}
            finally {previewPending=null;if(active)busy();if(request === previewGeneration)restoreOperationFocus(launcher,ticket);}
        }

        function renderAccounts() {
            const select=element('v3-members-user'), selected=select.value;select.replaceChildren(uiOption('config.chooseAccount',''));
            for(const account of accounts)if(account.is_active && account.role !== 'admin' && !members.some(member=>member.id === account.id))select.append(new window.Option(account.username,String(account.id)));
            select.value=selected;element('v3-members-users-more').hidden=usersOffset >= usersTotal;
        }
        /** @param {boolean} [reset] */ async function loadAccounts(reset = false) {
            if(!active || !isAdmin)return;const ticket=generation;if(reset){accounts=[];usersOffset=0;usersTotal=0;}
            try {
                const result=/** @type {import('../docs/project-configuration').AccountPage} */(await read('/api/v1/users?limit=100&offset='+usersOffset));if(!current(ticket))return;
                if(!Array.isArray(result.items) || !Number.isSafeInteger(result.total))throw new Error(ui('config.invalidAccounts'));
                for(const account of result.items)if(!accounts.some(item=>item.id === account.id))accounts.push(account);
                usersOffset=result.offset+result.items.length;usersTotal=result.total;renderAccounts();
            } catch(error) {if(current(ticket) && problem(error).code !== 'aborted')status('v3-members-status',errorText(error));}
        }
        /** @param {number} identity @param {string[]} roles */ async function membership(identity,roles) {
            if(!active || !isAdmin || memberWrites.has(identity))return;const ticket=generation;
            const attempt=memberAttempts.get(identity) || freeze({roles:[...roles]});memberAttempts.set(identity,attempt);
            const promise=/** @type {Promise<{roles:string[]}>} */(api.request(projectPath('/members/'+identity+'/roles'),{method:'PUT',json:attempt}));memberWrites.set(identity,promise);message('v3-members-status','config.savingAccess');
            let completed=false;
            try {
                const result=await promise;if(!Array.isArray(result.roles) || JSON.stringify(result.roles)!==JSON.stringify([...attempt.roles].sort()))throw new Error(ui('config.invalidRolesAck'));
                memberAttempts.delete(identity);memberWrites.delete(identity);completed=true;
                document.dispatchEvent(new window.CustomEvent('v3:project-members-changed',{detail:{projectId,userId:identity}}));
                root.ScriptNekoEditor?.actions.refreshProjectUsers();
                if(current(ticket)){message('v3-members-status','config.accessSaved');await loadMembers();}
            } catch(error) {if(current(ticket))status('v3-members-status',problem(error).uncertain?ui('config.accessUncertain'):errorText(error));}
            finally {memberWrites.delete(identity);if(active && !completed)void renderMembers();}
        }
        async function renderMembers() {
            if(!active || !isAdmin)return;const ticket=generation, list=element('v3-members-list');list.replaceChildren();
            const page=members.slice(memberPage*20,(memberPage+1)*20);
            if(!page.length)list.append(uiNode('p','sn-team-empty','config.emptyTeam'));
            /** @param {'roles'|'save'|'remove'} name */
            function icon(name) {
                const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS('http://www.w3.org/2000/svg','path');
                svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
                path.setAttribute('d',{roles:'M15 21v-3a6 6 0 0 0-12 0v3m14-7a5 5 0 0 1 4 5v2M12 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0m4-3a3 3 0 0 1 0 6',save:'M4 3h13l4 4v14H3V3h1m3 0v6h10V3M7 21v-8h10v8',remove:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7'}[name]);svg.append(path);return svg;
            }
            const slots=page.map(member=>{
                const row=node('article','v3-member-row sn-team-member');row.dataset.userId=String(member.id);
                const identity=node('div','sn-team-member-identity'),avatar=node('span','sn-team-member-avatar');
                const words=member.username.trim().split(/[\s_-]+/u);avatar.textContent=(words.length>1?words.slice(0,2).map(word=>Array.from(word)[0]).join(''):Array.from(member.username).slice(0,2).join('')).toLocaleUpperCase();avatar.dataset.palette=String(member.id%4);avatar.setAttribute('aria-hidden','true');
                const copy=node('div','sn-team-member-copy'),name=node('strong',null,member.username),state=uiNode('span','sn-team-member-status',member.is_active?'config.memberActive':'config.memberInactive');name.title=member.username;state.dataset.active=String(member.is_active);
                copy.append(name,state);identity.append(avatar,copy);row.append(identity);list.append(row);return {member,row};
            });
            // Only visible rows ask for roles, with a bounded number of simultaneous reads.
            let index=0;
            await Promise.all(Array.from({length:Math.min(4,slots.length)},async()=>{
                while(index<slots.length) {
                    const {member,row}=slots[index++];
                    if(member.role === 'admin'){row.append(uiNode('p','sn-team-admin-access','config.adminAccess'));continue;}
                    try {
                        const result=/** @type {{roles:string[]}} */(await read(projectPath('/members/'+member.id+'/roles')));if(!current(ticket) || !row.isConnected)continue;
                        if(!Array.isArray(result.roles))throw new Error(ui('config.invalidRoles'));
                        const roles=node('fieldset','sn-team-member-roles'),legend=node('legend','sn-team-column-heading'),options=node('div','sn-team-role-options');legend.append(icon('roles'),uiNode('span',null,'config.memberRoles'));roles.append(legend,options);
                        for(const [role,key] of [['translator','config.translator'],['editor','config.editor'],['proofreader','config.proofreader'],['graphics_editor','config.graphicsEditor'],['graphics_reviewer','config.graphicsReviewer'],['graphics_ai','config.graphicsAI']]) {
                            const label=node('label','sn-team-role'),input=node('input');input.type='checkbox';input.dataset.role=role;input.checked=result.roles.includes(role);input.disabled=memberWrites.has(member.id) || memberAttempts.has(member.id);label.append(input,uiNode('span',null,key));options.append(label);
                        }
                        row.append(roles);
                        const actions=node('div','sn-team-member-actions'),saveButton=node('button','btn-editor btn-editor-primary');saveButton.append(icon('save'),uiNode('span',null,memberAttempts.has(member.id)?'config.retryAccess':'config.saveRoles'));saveButton.type='button';saveButton.disabled=memberWrites.has(member.id);
                        saveButton.dataset.saveMember=String(member.id);actions.append(saveButton);
                        const remove=node('button','btn-editor');remove.append(icon('remove'),uiNode('span',null,'config.revokeAccess'));remove.type='button';remove.disabled=memberWrites.has(member.id) || memberAttempts.has(member.id);
                        remove.dataset.removeMember=String(member.id);actions.append(remove);
                        row.append(root.ScriptNekoMemberAIChat.create({document,window,api,path:projectPath('/members/'+member.id+'/ai-chat'),storage:window.sessionStorage,key:root.ScriptNekoBrowserScope.key(root.ScriptNekoBrowserScope.editor(document,projectId),'ai-member-'+projectId+'-'+member.id,1),member,t:key=>root.I18N.t(key),onSaved:async()=>{document.dispatchEvent(new window.CustomEvent('v3:project-members-changed',{detail:{projectId,userId:member.id}}));await loadMembers();}}));
                        row.append(actions);
                    } catch(error) {if(current(ticket) && row.isConnected && problem(error).code !== 'aborted')row.append(node('p','v3-field-help',errorText(error)));}
                }
            }));
            if(!current(ticket))return;
            const navigation=element('v3-members-pagination');navigation.replaceChildren();navigation.hidden=members.length<=20;
            for(const [labelText,next] of /** @type {Array<[string,number]>} */ ([[ui('config.previous'),memberPage-1],[ui('config.next'),memberPage+1]])) {
                const button=node('button','btn-editor',labelText);button.type='button';button.disabled=next<0 || next*20>=members.length;
                button.dataset.memberPage=String(next);navigation.append(button);
            }
            navigation.append(node('span','v3-field-help',ui('config.peoplePrefix')+members.length+ui('config.pagePrefix')+(memberPage+1)));renderAccounts();
        }
        async function loadMembers() {
            if(!active || !isAdmin)return;const ticket=generation;
            try {const result=/** @type {{items:import('../docs/project-configuration').Member[]}} */(await read(projectPath('/members')));if(!current(ticket))return;if(!Array.isArray(result.items))throw new Error(ui('config.invalidMembers'));members=result.items;memberPage=Math.min(memberPage,Math.max(0,Math.ceil(members.length/20)-1));await renderMembers();}
            catch(error) {if(current(ticket) && problem(error).code !== 'aborted')status('v3-members-status',errorText(error));}
        }
        /** @param {Event} event */ async function importCharacters(event) {
            const input=eventControl(event);if(!input)return;
            const file=input.files?.[0],ticket=generation,version=formVersion;input.value='';if(!file)return;
            try {
                if(file.size>4*1024*1024)throw new Error(ui('config.csvLimit'));
                const source=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer()).replace(/^\uFEFF/,'');if(!current(ticket) || version !== formVersion)return;
                const imported=parseCharacterCsv(source,parseCsv);
                if(!shapedValues({...formValues(),characters:[...formValues().characters,...imported]}))throw new Error(ui('config.csvInvalid'));
                for(const character of imported)addCharacter(character);renderCharacterSelection();formVersion++;capture();status('v3-config-status',ui('config.importedPrefix')+imported.length+ui('config.importedSuffix'));
            } catch(error) {
                const key=({csv_columns:'config.csvColumns',csv_gender:'config.csvGender',csv_limit:'config.csvLimit',csv_invalid:'config.csvInvalid'})[problem(error).code || ''];
                if(current(ticket))status('v3-config-status',key?ui(key):errorText(error));
            }
        }
        function exportCharacters() {
            const rows=formValues().characters,quote=characterCsv.quote;
            const content='\uFEFF'+[['name','gender','description'],...rows.map(row=>[row.name,row.gender,row.desc])].map(row=>row.map(quote).join(',')).join('\r\n');
            const url=window.URL.createObjectURL(new window.Blob([content],{type:'text/csv;charset=utf-8'}));
            const release=()=>{window.URL.revokeObjectURL(url);downloadUrls.delete(url);};
            const anchor=node('a');anchor.href=url;anchor.download='characters.csv';document.body.append(anchor);
            try {anchor.click();downloadUrls.set(url,window.setTimeout(release,1000));}catch(error){release();status('v3-config-status',errorText(error));}finally{anchor.remove();}
        }
        /** @param {Event} event @returns {import('../docs/project-configuration').Control|null} */
        function eventControl(event) {return event.target instanceof window.HTMLElement?/** @type {import('../docs/project-configuration').Control} */(event.target):null;}
        /** @param {Event} event */ function changed(event) {
            // The importer stages its own command after the asynchronous file
            // read. Its bubbling input/change must not obsolete that same read.
            const target=eventControl(event);if(!target || target.type === 'file' || target.closest('.sn-language-picker') || ['v3-config-character-search','v3-dialogue-character-search'].includes(target.id) || (!element('v3-config-fields').contains(target) && !element('v3-config-characters').contains(target) && target.id !== 'v3-config-story-context'))return;formVersion++;++previewGeneration;promptMode();capture();
            if(target.dataset.character === 'name' || target.dataset.character === 'gender')renderCharacterSelection();
            if(sample)message('v3-preview-status','config.sampleChanged');
        }
        listen(element('v3-config-form'),'submit',event=>{event.preventDefault();void save();});
        listen(element('v3-characters-form'),'submit',event=>{event.preventDefault();void save();});
        for(const prefix of ['v3-config','v3-characters']) {
            listen(element(prefix+'-retry'),'click',()=>void save(true));
            listen(element(prefix+'-reload'),'click',async()=>{const ticket=generation,version=formVersion;if(!(owner.state().draft || owner.state().pending) || await root.ScriptNekoDialogs.confirm(ui('config.reloadConfirm'))){if(current(ticket) && version===formVersion && !owner.state().busy && !charactersWorkspace?.busy)void loadConfiguration(true);}});
            listen(element(prefix+'-form'),'input',changed);listen(element(prefix+'-form'),'change',changed);
        }
        listen(element('v3-config-recipes'),'change',event=>{
            const target=eventControl(event),name=target?.dataset.recipe;if(!target || !name)return;
            recipeSelection=target.checked?[...new Set([...recipeSelection,name])]:recipeSelection.filter(item=>item!==name);formVersion++;renderRecipes();capture();
        });
        listen(element('v3-config-recipes'),'click',event=>{
            const button=/** @type {HTMLButtonElement|null|undefined} */(eventControl(event)?.closest('[data-move-recipe]'));if(!button || button.disabled)return;
            const index=recipeSelection.indexOf(button.dataset.moveRecipe || ''),other=index+Number(button.dataset.direction);
            if(index<0 || other<0 || other>=recipeSelection.length)return;
            [recipeSelection[index],recipeSelection[other]]=[recipeSelection[other],recipeSelection[index]];formVersion++;renderRecipes();capture();
        });
        const genderBatch=document.getElementById('v3-characters-gender-check');if(genderBatch instanceof window.HTMLButtonElement)listen(genderBatch,'click',()=>void checkCharacterGender());
        listen(element('v3-config-characters'),'click',event=>{
            const genderButton=eventControl(event)?.closest('[data-ai-gender-check]');if(genderButton instanceof window.HTMLButtonElement){void checkCharacterGender([genderButton.dataset.aiGenderCheck || '']);return;}
            const button=eventControl(event)?.closest('[data-remove-character]');if(!button)return;button.closest('.v3-character-row')?.remove();renderCharacterSelection();formVersion++;capture();
        });
        listen(element('v3-config-character-add'),'click',()=>{const row=addCharacter();selectedCharacterId=row.dataset.characterId || '';selectedDialogueSpeaker=null;renderCharacterSelection();row.querySelector('input')?.focus();formVersion++;capture();});
        /** @param {string} listId @param {string} searchId @param {boolean} dialogue */
        function mountCharacterList(listId,searchId,dialogue) {
            const list=element(listId);
            /** @param {HTMLButtonElement} button */
            const select=button=>{if(dialogue)selectedDialogueSpeaker=button.dataset.dialogueChoice ?? null;else{selectedDialogueSpeaker=null;selectedCharacterId=button.dataset.characterChoice || '';}};
            const focus=()=>{const selected=list.querySelector('[aria-selected="true"]');if(selected instanceof window.HTMLElement)selected.focus();};
            listen(list,'click',event=>{const button=eventControl(event)?.closest('button');if(!(button instanceof window.HTMLButtonElement))return;select(button);renderCharacterSelection();focus();});
            listen(list,'keydown',event=>{
                const key=/** @type {KeyboardEvent} */(event),options=[...list.querySelectorAll('button')],index=options.indexOf(/** @type {HTMLButtonElement} */(event.target));if(index<0)return;
                let next=index;if(key.key === 'ArrowDown')next=(index+1)%options.length;else if(key.key === 'ArrowUp')next=(index+options.length-1)%options.length;else if(key.key === 'Home')next=0;else if(key.key === 'End')next=options.length-1;else return;
                key.preventDefault();select(options[next]);renderCharacterSelection();focus();
            });
            listen(element(searchId),'input',renderCharacterSelection);
        }
        mountCharacterList('v3-config-character-list','v3-config-character-search',false);
        mountCharacterList('v3-dialogue-character-list','v3-dialogue-character-search',true);
        listen(element('v3-config-character-define'),'click',()=>{
            if(!isAdmin || !loaded || owner.state().busy || loading || enrichmentBusy || charactersWorkspace?.busy || selectedDialogueSpeaker === null)return;
            if(formValues().characters.some(character=>character.speakers.includes(/** @type {string} */(selectedDialogueSpeaker))))return;
            const row=addCharacter({id:window.crypto.randomUUID().replaceAll('-',''),name:selectedDialogueSpeaker,gender:'N',desc:'',aliases:[],speakers:[selectedDialogueSpeaker],external_refs:[]});
            selectedCharacterId=row.dataset.characterId || '';selectedDialogueSpeaker=null;renderCharacterSelection();row.querySelector('textarea')?.focus();formVersion++;capture();
        });
        listen(document,'v3:characters-speakers',event=>{
            const detail=/** @type {CustomEvent<import('../docs/editor-media').CharactersSpeakers>} */(event).detail;
            if(!detail || !Array.isArray(detail.names) || !detail.names.every(name=>typeof name === 'string'))return;
            avatarSpeakers=[...new Set(detail.names)];characterAvatars=detail.avatars || {};renderCharacterSelection();charactersWorkspace?.setSpeakers(avatarSpeakers);charactersWorkspace?.render();
        });
        listen(document,'i18n:changed',renderCharacterSelection);
        listen(element('v3-config-preset-apply'),'click',async()=>{
            if(!presetsLoaded || !loaded || owner.state().busy || loading)return;
            const selected=element('v3-config-preset-source').value,preset=promptPresets.find(item=>'preset:'+item.id === selected);
            const prompt=selected === 'global:instructions'?defaultProjectPrompt:preset?.prompt;
            if(typeof prompt !== 'string'){status('v3-config-presets-status',ui('config.chooseSavedPreset'));return;}
            const ticket=generation,version=formVersion;
            if(!await root.ScriptNekoDialogs.confirm(ui('config.replacePromptConfirm')) || !current(ticket) || version!==formVersion || owner.state().busy)return;
            element('v3-config-prompt').value=prompt;element('v3-config-preset').value=selected === 'global:instructions' && !prompt.trim()?'default':'custom';formVersion++;++previewGeneration;promptMode();capture();
        });
        listen(element('v3-config-characters-import'),'change',event=>void importCharacters(event));listen(element('v3-config-characters-export'),'click',exportCharacters);
        listen(element('v3-preview-sample'),'click',()=>void loadSample());listen(element('v3-preview-translate'),'click',()=>void translateSample());
        listen(element('v3-preview-engine'),'change',()=>{++previewGeneration;status('v3-preview-status',ui('config.sampleProviderChanged'));});
        if(isAdmin) {
            listen(element('v3-members-refresh'),'click',()=>void loadMembers());listen(element('v3-members-users-more'),'click',()=>void loadAccounts());
            const guide=document.querySelector('.sn-team-guide');
            if(guide instanceof HTMLDetailsElement)listen(guide,'toggle',()=>{if(guide.open)guide.scrollIntoView({block:'nearest'});});
            listen(element('v3-members-add-form'),'submit',event=>{event.preventDefault();const id=Number(element('v3-members-user').value);if(Number.isSafeInteger(id) && id>0)void membership(id,['translator']);else status('v3-members-status',ui('config.chooseAccountError'));});
            listen(element('v3-members-list'),'click',async event=>{
                const button=/** @type {HTMLButtonElement|null|undefined} */(eventControl(event)?.closest('[data-save-member],[data-remove-member]'));if(!button || button.disabled)return;
                const id=Number(button.dataset.saveMember || button.dataset.removeMember),member=members.find(item=>item.id === id);if(!member || member.role === 'admin')return;
                if(button.dataset.removeMember){const ticket=generation;if(await root.ScriptNekoDialogs.confirm(root.ScriptNekoWorkspaceI18n.text('config.revokeAccessConfirm',{name:member.username}),{tone:'danger',confirmLabel:ui('config.revokeAccess'),title:ui('config.revokeAccess')}) && current(ticket) && member===members.find(item=>item.id===id) && !button.disabled)void membership(id,[]);}
                else void membership(id,[...(button.closest('.v3-member-row')?.querySelectorAll('[data-role]:checked') || [])].map(input=>/** @type {HTMLInputElement} */(input).dataset.role || '').filter(Boolean));
            });
            listen(element('v3-members-pagination'),'click',event=>{const button=/** @type {HTMLButtonElement|null|undefined} */(eventControl(event)?.closest('[data-member-page]'));if(!button || button.disabled)return;memberPage=Number(button.dataset.memberPage);void renderMembers();});
        }
        const importState=/** @param {Event} event */event=>{
            const detail=/** @type {CustomEvent<{projectId:string;busy:boolean}>} */(event).detail;
            if(detail?.projectId!==projectId)return;enrichmentBusy=detail.busy;busy();
        };
        document.addEventListener('project:enrichment-apply-state',importState);
        subscriptions.push(()=>document.removeEventListener('project:enrichment-apply-state',importState));
        const beforeImport=/** @param {Event} event */event=>{
            const detail=/** @type {CustomEvent<{projectId:string}>} */(event).detail;
            if(detail?.projectId === projectId && (owner.state().draft || owner.state().pending || owner.state().busy || loading || enrichmentBusy || charactersWorkspace?.busy))event.preventDefault();
        };
        const imported=/** @param {Event} event */event=>{
            const detail=/** @type {CustomEvent<{project_id:string}>} */(event).detail;
            if(detail?.project_id !== projectId)return;
            if(owner.state().draft || owner.state().pending || owner.state().busy || loading)return;
            if(active)void loadConfiguration(true);
        };
        document.addEventListener('project:enrichment-before-apply',beforeImport);
        document.addEventListener('project:enriched',imported);
        subscriptions.push(()=>document.removeEventListener('project:enrichment-before-apply',beforeImport),()=>document.removeEventListener('project:enriched',imported));
        charactersWorkspace=ScriptNekoProjectCharacterWorkspace.create({document,window,isAdmin,projectId,read,
            revision:()=>owner.state().snapshot?.revision || null,recipes:()=>[...recipeSelection],characters:()=>formValues().characters,avatars:()=>characterAvatars,
            requiresReview:()=>formValues().characters.some(character=>character.speakers.length && JSON.stringify(character.speakers)!==JSON.stringify(owner.state().snapshot?.characters.find(saved=>saved.id===character.id)?.speakers || [])),
            applyCharacters:characters=>{if(!active || !isAdmin || !loaded || owner.state().busy || loading || enrichmentBusy)return;replaceCharacters(characters);++formVersion;capture();},
            active:()=>active,
            blocked:()=>!active || !loaded || owner.state().busy || loading || enrichmentBusy,onBusy:busy,errorText});
        lifecycle.suspend();
        async function open() {
            if(disposed)return;
            const opening=!active;if(opening){active=true;generation++;lifecycle.resume();loading=false;}
            if(document.documentElement.dataset.v3Tab === 'characters'){if(loaded)charactersWorkspace?.resume();}
            else charactersWorkspace?.suspend();
            // Media may have completed its cache before this presenter was mounted.
            if(opening)document.dispatchEvent(new window.CustomEvent('v3:characters-speakers-request'));
            const settings=isAdmin && document.documentElement.dataset.v3Tab === 'settings' && !settingsOpened;
            if(settings)settingsOpened=true;
            await Promise.all([opening?loadConfiguration():Promise.resolve(),settings?loadMembers():Promise.resolve(),settings?loadAccounts(true):Promise.resolve(),settings?loadPromptPresets():Promise.resolve()]);
        }
        function suspend() {if(!active)return;capture();active=false;charactersWorkspace?.suspend();settingsOpened=false;presetsLoaded=false;promptPresets=[];++generation;++sampleGeneration;++previewGeneration;lifecycle.suspend();loading=false;busy();}
        function dispose() {suspend();disposed=true;charactersWorkspace?.dispose();languagePickers.forEach(({picker})=>picker.dispose());lifecycle.dispose();for(const off of subscriptions.splice(0))off();for(const [url,timer] of downloadUrls){window.clearTimeout(timer);window.URL.revokeObjectURL(url);}downloadUrls.clear();}
        return Object.freeze({open,suspend,dispose});
    }

    let initialized = false;
    /** @type {import('../docs/project-configuration').ConfigurationPanel|null} */ let instance=null;
    function init() {
        if(initialized || !root.document?.getElementById('v3-project-configuration'))return instance;
        const document=root.document, bootstrap=document.getElementById('scriptneko-editor-bootstrap');if(!bootstrap || !root.scriptNekoApi || typeof ScriptNekoEditorLifetime === 'undefined')return null;
        const config=JSON.parse(bootstrap.textContent || '{}'), isAdmin=config.IS_ADMIN === true;
        /** @type {import('../docs/project-configuration').ConfigurationStore|null} */ let store=null;
        /** @type {unknown} */ let legacyRecords=null;
        let onLegacyRecovered=()=>{};
        if(isAdmin) {
            const scope=root.ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
            /** @type {Storage|null} */ let storage=null;try {storage=root.sessionStorage;}catch {}
            try{const marker=root.ScriptNekoBrowserScope.key(scope,'project-configuration-migrated',3);onLegacyRecovered=()=>storage?.setItem(marker,'1');const raw=storage?.getItem(marker)?null:(storage?.getItem(root.ScriptNekoBrowserScope.key(scope,'project-configuration',2)) || storage?.getItem(root.ScriptNekoBrowserScope.key(scope,'project-configuration',1)));const saved=raw?JSON.parse(raw):null;if(saved?.version===1 && JSON.stringify(saved.scope)===JSON.stringify(scope))legacyRecords=saved.records;}catch{}
            store=root.ScriptNekoDraftStore.create({storage,scope,key:root.ScriptNekoBrowserScope.key(scope,'project-configuration',3),validate:validRecords});
        }
        instance=create({document,window:root,api:root.scriptNekoApi,projectId:config.PROJECT_ID,isAdmin,providers:root.ScriptNeko?.providers || [],store,legacyRecords,onLegacyRecovered,
            preview:(api,projectId,command)=>root.ScriptNekoTranslationPreview.preview(api,projectId,command),
            parseCsv:(source,options)=>root.Papa.parse(source,options)});
        initialized=true;
        document.addEventListener('v3:tab-changed',event=>{const detail=/** @type {CustomEvent} */(event).detail;const tab=typeof detail === 'string'?detail:detail?.tab;if(tab === 'settings' || tab === 'characters')void instance?.open();else instance?.suspend();});
        root.addEventListener('pagehide',()=>instance?.suspend());
        root.addEventListener('pageshow',()=>{if(['settings','characters'].includes(document.documentElement.dataset.v3Tab || new URL(root.location.href).searchParams.get('tab') || ''))void instance?.open();});
        const tab=new URL(root.location.href).searchParams.get('tab');if(['settings','characters'].includes(document.documentElement.dataset.v3Tab || tab || ''))void instance.open();
        return instance;
    }
    const exports={createCommandOwner,create,init,validRecords,recoverLegacyDraft};
    if(typeof module !== 'undefined')module.exports=exports;
    else {
        Object.assign(root,{ScriptNekoProjectConfiguration:Object.freeze(exports)});
        root.document.addEventListener('editor:ready',init,{once:true});
        // A script loaded after bootstrap may observe the existing public readiness marker.
        if(root.ScriptNekoEditor && root.document.getElementById('v3-project-configuration') && root.document.documentElement.dataset.editorReady === 'true')init();
    }
})(/** @type {Window & typeof globalThis & import('../docs/project-configuration').Runtime} */(globalThis));
