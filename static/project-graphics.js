/* SPDX-License-Identifier: GPL-3.0-only */
(/** @param {typeof globalThis & Pick<import('../docs/project-graphics').GraphicsRuntime,'ScriptNekoNativePreview'>} root */
function (root) {
    'use strict';

    /** @typedef {{job:string, draft:string, operation:string|null}} PreviewReceipt */
    /** @typedef {{graphic:string, draft:string|null, saved?:PreviewReceipt|null, job?:string|null}} PreviewContext */
    /** @typedef {{context:PreviewContext, controller:AbortController, images:HTMLImageElement[],
     * saved:PreviewReceipt|null, ready:boolean, saving:boolean, refresh?:boolean,
     * path:string, anchor:string, confirmation:string}} PreviewState */
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
    /** @param {unknown} value @param {string} anchor */
    const confirmed = (value,anchor) => record(value) && record(value.versions) && id(value.versions[anchor]);
    /** @param {unknown} value @returns {value is string} */
    const id = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is string} */
    const hash = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);

    /** @param {import('../docs/project-graphics').NativePreviewPorts} ports */
    function create({document, window: view, api, base, targetLocale, storage, storageKey, t, changed}) {
        const elements = {
            button: /** @type {HTMLButtonElement|null} */ (document.getElementById('graphics-native-preview')),
            dialog: /** @type {HTMLDialogElement|null} */ (document.getElementById('graphics-native-preview-dialog')),
            body: document.getElementById('graphics-native-preview-frames'),
            status: document.getElementById('graphics-native-preview-status'),
            consent: /** @type {HTMLInputElement|null} */ (document.getElementById('graphics-native-preview-consent')),
            save: /** @type {HTMLButtonElement|null} */ (document.getElementById('graphics-native-preview-save')),
            dismiss: /** @type {HTMLButtonElement|null} */ (document.getElementById('graphics-native-preview-close')),
            title: document.getElementById('graphics-native-preview-title'),
            instructions: document.getElementById('graphics-native-preview-instructions'),
            label: document.getElementById('graphics-native-preview-consent-label'),
        };
        if (!elements.button || !elements.dialog || !elements.body || !elements.status || !elements.consent || !elements.save || !elements.dismiss || !elements.title || !elements.instructions || !elements.label) return null;
        const button = elements.button;
        const dialog = elements.dialog;
        const body = elements.body;
        const status = elements.status;
        const consent = elements.consent;
        const save = elements.save;
        const dismiss = elements.dismiss;
        const title = elements.title;
        const instructions = elements.instructions;
        const label = elements.label;
        /** @type {PreviewContext|null} */
        let current = null;
        /** @type {PreviewState|null} */
        let opened = null;
        let disposed = false;
        /** @param {string} key */
        const tr = key => t('graphics.nativePreview.'+key);
        /** @param {string} graphic */
        const route = graphic => `${base}/${graphic}/native-preview`;
        /** @param {PreviewContext} context */
        const key = context => `${storageKey}-native-preview-${context.graphic}-${targetLocale}`;
        /** @param {string} [name] */
        const report = name => { status.textContent = name ? tr(name) : ''; };

        /** @param {PreviewContext} context @returns {PreviewReceipt|null} */
        function journal(context) {
            try {
                const saved = JSON.parse(storage.getItem(key(context)) || 'null');
                return saved && id(saved.job) && id(saved.draft) && (saved.operation === null || id(saved.operation)) ? saved : null;
            } catch (_) { return null; }
        }

        /** @param {PreviewContext} context */
        function clear(context) {
            try { storage.removeItem(key(context)); } catch (_) { /* Server state remains authoritative. */ }
        }

        function reset() {
            if (opened) {
                const refresh = opened.refresh;
                opened.controller.abort();
                for (const image of opened.images) image.removeAttribute('src');
                opened = null;
                if (refresh && !disposed) changed();
            }
            body.replaceChildren();
            consent.checked = false;
            consent.disabled = true;
            save.disabled = true;
        }

        function close() {
            reset();
            if (dialog.open) dialog.close();
        }

        /** @param {import("../docs/project-graphics").ProjectGraphic|undefined} graphic @param {string} locale @param {boolean} available @param {string} selectedVersion @param {boolean} locked */
        function update(graphic, locale, available, selectedVersion, locked) {
            button.textContent = tr('open');
            if (disposed || !available || !graphic || locale !== targetLocale) {
                current = null;
                button.hidden = true;
                close();
                return;
            }
            const local = graphic.localization;
            const draft = local?.current_review_state === 'draft' && !local.stale && id(local.current_version_id) ? local.current_version_id : null;
            if (current?.graphic === graphic.id && current.draft === draft) {
                button.textContent = tr(current.saved || current.job ? 'resume' : 'open');
                button.disabled = locked || (!current.saved && selectedVersion !== draft);
                return;
            }
            if (opened?.context.graphic === graphic.id && !opened.saving && !opened.refresh) {
                opened.ready = false;
                consent.checked = false;
                consent.disabled = true;
                save.disabled = true;
                report('changed');
                opened.controller.abort();
            } else if (opened?.context.graphic !== graphic.id) close();
            button.hidden = true;
            /** @type {PreviewContext} */
            const context = {graphic:graphic.id, draft};
            current = context;
            context.saved = journal(context);
            button.disabled = locked || (!context.saved && selectedVersion !== draft);
            if (context.saved) {
                button.textContent = tr('resume');
                button.hidden = false;
            } else if (draft) {
                void api.request(`${route(context.graphic)}?draft=${draft}`, {cache:'no-store'}).then(value => {
                    if (disposed || current !== context || !record(value) || value.draft !== draft || typeof value.frame !== 'string' || (value.job !== null && !id(value.job))) return;
                    context.job = value.job;
                    button.textContent = tr(value.job ? 'resume' : 'open');
                    button.hidden = false;
                }).catch(() => {});
            }
        }

        /** @template {keyof HTMLElementTagNameMap} K
         * @param {K} tag @param {string} [value] */
        function node(tag, value) {
            const part = document.createElement(tag);
            if (value) part.textContent = value;
            return part;
        }

        /** @param {string} framePath @param {string} role @param {PreviewState} state */
        async function image(framePath, role, state) {
            const figure = node('figure');
            const caption = tr(role);
            const graphic = node('img');
            graphic.alt = caption;
            figure.append(node('figcaption', caption), graphic);
            graphic.src = `${framePath}?image=${role === 'requested' ? 'requested' : 'preview'}`;
            state.images.push(graphic);
            await graphic.decode();
            return figure;
        }

        async function open() {
            if (!current || button.hidden || button.disabled || dialog.open) return;
            const context = current;
            /** @type {PreviewState} */
            const state = {context, path:'', anchor:'', confirmation:'', controller:new view.AbortController(),images:[],saved:journal(context),ready:false,saving:false};
            const basePath = route(context.graphic);
            opened = state;
            title.textContent = tr('open');
            instructions.textContent = tr('summary');
            label.textContent = tr('confirm');
            save.textContent = tr('save');
            dismiss.textContent = tr('close');
            consent.checked = false;
            consent.disabled = true;
            save.disabled = true;
            report('loading');
            dialog.showModal();
            try {
                const options = {cache:/** @type {const} */ ('no-store'),signal:state.controller.signal};
                if (!state.saved) {
                    const capability = await api.request(`${basePath}?draft=${context.draft}`, options);
                    if (!context.draft || !record(capability) || capability.draft !== context.draft || typeof capability.frame !== 'string') throw new Error('Wrong draft');
                    if (opened !== state || state.controller.signal.aborted) return;
                    let job = capability.job;
                    if (job === null) {
                        const created = await api.request(basePath, {
                            ...options, method:'POST', json:{drafts:{[capability.frame]:context.draft}},
                        });
                        job = record(created) && created.id;
                    }
                    if (opened !== state || state.controller.signal.aborted) return;
                    if (!id(job)) throw new Error('Invalid preview identifier');
                    state.saved = {job, draft:context.draft, operation:null};
                    storage.setItem(key(context), JSON.stringify(state.saved));
                    context.saved = state.saved;
                }
                state.path = `${basePath}/${state.saved.job}`;
                const info = await api.request(state.path, options);
                if (opened !== state) return;
                if (!record(info) || info.id !== state.saved.job || info.draft !== state.saved.draft || typeof info.anchor !== 'string' || !hash(info.confirmation)) throw new Error('Wrong preview');
                if (info.result) {
                    if (!confirmed(info.result, info.anchor)) throw new Error('Draft save was not confirmed');
                    finish(state);
                    return;
                }
                if (info.draft !== context.draft || !Array.isArray(info.frames) || !info.frames.length || info.frames.length > 16 ||
                        !info.frames.every(frame => record(frame) && typeof frame.id === 'string' && typeof frame.reused === 'boolean') ||
                        !info.frames.some(frame => frame.id === info.anchor)) throw new Error('Invalid preview scope');
                state.confirmation = info.confirmation;
                state.anchor = info.anchor;
                for (const frame of info.frames) {
                    const group = node('section');
                    group.className = 'sn-native-preview-frame';
                    const frameLabel = frame.reused ? `${frame.id} · ${tr('previous')}` : frame.id;
                    const pair = node('div');
                    pair.className = 'sn-native-preview-pair';
                    const path = `${state.path}/${encodeURIComponent(frame.id)}`;
                    pair.append(...await Promise.all([image(path,'requested',state), image(path,'compatible',state)]));
                    if (opened !== state || state.controller.signal.aborted) return;
                    group.append(node('h3',frameLabel),pair);
                    body.append(group);
                }
                state.ready = true;
                consent.disabled = false;
                report();
            } catch (error) {
                if (opened !== state || state.controller.signal.aborted) return;
                const code = record(error) && typeof error.code === 'string' ? error.code : '';
                if (['conflict','not_found','gone'].includes(code)) {
                    clear(context);
                    context.saved = null;
                    context.job = null;
                }
                report(code === 'gone' ? 'expired' : 'failed');
            }
        }

        /** @param {PreviewState} state */
        function finish(state) {
            clear(state.context);
            state.context.saved = null;
            state.context.job = null;
            state.ready = false;
            state.refresh = true;
            consent.checked = false;
            consent.disabled = true;
            save.disabled = true;
            report('stored');
        }

        async function accept() {
            const state = opened;
            if (!state?.ready || !state.saved || state.saving || !consent.checked) return;
            state.saving = true;
            save.disabled = true;
            consent.disabled = true;
            report('saving');
            try {
                state.saved.operation ||= view.crypto.randomUUID().replaceAll('-','');
                storage.setItem(key(state.context), JSON.stringify(state.saved));
                const result = await api.request(`${state.path}/accept`, {method:'POST', json:{confirm:true,
                    confirmation:state.confirmation, operation_id:state.saved.operation}});
                if (!confirmed(result,state.anchor)) {
                    const info = await api.request(state.path, {cache:'no-store'});
                    if (!record(info) || info.id !== state.saved.job || info.draft !== state.saved.draft || info.anchor !== state.anchor || !confirmed(info.result, state.anchor)) throw new Error('Draft save was not confirmed');
                }
                if (opened === state) finish(state);
                else { clear(state.context); changed(); }
            } catch (_) {
                if (opened === state) {
                    consent.checked = false;
                    state.ready = false;
                    report('failed');
                }
            } finally { state.saving = false; }
        }

        const onConsent = () => { save.disabled = !opened?.ready || opened.saving || !consent.checked; };
        const onOpen = () => void open();
        const onAccept = () => void accept();
        button.addEventListener('click',onOpen);
        save.addEventListener('click',onAccept);
        consent.addEventListener('change',onConsent);
        dismiss.addEventListener('click',close);
        dialog.addEventListener('close',reset);
        return {update,close,dispose() {
            disposed = true;
            close();
            button.removeEventListener('click',onOpen);
            save.removeEventListener('click',onAccept);
            consent.removeEventListener('change',onConsent);
            dismiss.removeEventListener('click',close);
            dialog.removeEventListener('close',reset);
        }};
    }

    root.ScriptNekoNativePreview = {create};
})(globalThis);

/* Project asset localization. Versions are immutable; commands and drafts have separate owners. */
(function(root){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const identity=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is number} */
    const integer=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {unknown} value @returns {value is string} */
    const text=value=>typeof value==='string';
    /** @param {unknown} value @returns {value is string} */
    const locale=value=>typeof value==='string'&&/^[a-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value);
    const statuses=['not_started','todo','in_progress','in_review','approved'];
    const colors={purple:'#a78bfa',blue:'#8eabf0',green:'#79c9a3',yellow:'#e3c878',red:'#df939d',pink:'#dfa1c3',gray:'#a6a7b8'};
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicTag} */
    const tag=value=>object(value)&&identity(value.id)&&text(value.name)&&Object.hasOwn(colors,String(value.color))&&integer(value.revision);
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicVersion} */
    const version=value=>object(value)&&identity(value.id)&&identity(value.graphic_id)&&identity(value.project_id)&&['source','localized'].includes(String(value.kind))&&locale(value.locale)&&integer(value.number)&&value.number>0&&text(value.filename)&&['image/png','image/jpeg'].includes(String(value.mime))&&integer(value.size)&&value.size>0&&text(value.sha256)&&/^[a-f0-9]{64}$/.test(value.sha256)&&integer(value.width)&&value.width>0&&integer(value.height)&&value.height>0&&(value.source_version_id===null||identity(value.source_version_id))&&['draft','in_review','approved','changes_requested'].includes(String(value.review_state))&&integer(value.review_revision)&&typeof value.stale==='boolean';
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicLocalization} */
    const localization=value=>object(value)&&locale(value.locale)&&text(value.target_text)&&text(value.notes)&&integer(value.revision)&&statuses.includes(String(value.status))&&(value.current_version_id===null||identity(value.current_version_id))&&(value.approved_version_id===null||identity(value.approved_version_id))&&typeof value.stale==='boolean'&&(value.current_version_id===null?value.current_review_state===null&&value.current_review_revision===null:['draft','in_review','approved','changes_requested'].includes(String(value.current_review_state))&&integer(value.current_review_revision));
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').ProjectGraphic} */
    const graphic=value=>object(value)&&identity(value.id)&&identity(value.project_id)&&text(value.name)&&text(value.game_path)&&text(value.description)&&text(value.category)&&text(value.source_text)&&integer(value.revision)&&integer(value.tag_revision)&&typeof value.archived==='boolean'&&Array.isArray(value.tags)&&value.tags.every(tag)&&integer(value.version_count)&&integer(value.comment_count)&&integer(value.open_task_count)&&(value.source===null||version(value.source))&&(value.localization===null||localization(value.localization))&&statuses.includes(String(value.status));
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicsCapabilities} */
    const capabilities=value=>object(value)&&['can_edit','can_review','can_comment','can_purge'].every(key=>typeof value[key]==='boolean');
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicsMember} */
    const member=value=>object(value)&&integer(value.id)&&value.id>0&&text(value.username);
    /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicComment} */
    const comment=value=>object(value)&&identity(value.id)&&identity(value.graphic_id)&&(value.version_id===null||identity(value.version_id))&&text(value.body)&&integer(value.revision)&&typeof value.can_edit==='boolean';
    /** @param {string} message */
    const invalid=message=>Object.assign(new Error(message),{code:'invalid_response',uncertain:true});

    /** One exact command survives suspension, reload and an unconfirmed response.
     * Upload bytes remain a File in memory. After reload, the user must reselect identical bytes.
     * @param {import('../docs/project-graphics').GraphicsClientPorts} ports
     * @returns {import('../docs/project-graphics').GraphicsCommandClient} */
    function createCommandClient({api,storage,key,base,crypto,FormData:Form}){
        if(!/^\/api\/v1\/projects\/[a-f0-9]{32}\/graphics$/.test(base))throw new Error('Canonical graphics project required');
        let busy=false;
        const pathPattern=/^(?:\/tags|\/[a-f0-9]{32}(?:\/(?:versions(?:\/[a-f0-9]{32}\/(?:review|delete))?|comments(?:\/[a-f0-9]{32})?|localizations\/[a-z]{2,8}(?:-[A-Za-z0-9]{1,8})*|tags|tasks|archive))?)?$/;
        /** @param {unknown} value @returns {value is import('../docs/project-graphics').GraphicsCommand} */
        function command(value){
            if(!object(value)||!text(value.path)||!value.path.startsWith(base)||!pathPattern.test(value.path.slice(base.length))||!['POST','PATCH'].includes(String(value.method))||!object(value.data)||!identity(value.data.operation_id))return false;
            if(Object.keys(value).some(key=>!['path','method','data','file'].includes(key)))return false;
            return value.file===undefined||object(value.file)&&text(value.file.name)&&integer(value.file.size)&&value.file.size>0&&value.file.size<=33554432&&text(value.file.sha256)&&/^[a-f0-9]{64}$/.test(value.file.sha256)&&text(value.file.type)&&['image/png','image/jpeg',''].includes(value.file.type);
        }
        function pending(){const raw=storage.getItem(key);if(raw===null)return null;if(raw.length>131072)throw new Error('Invalid saved graphics command');let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid saved graphics command');}if(!command(value))throw new Error('Invalid saved graphics command');return value;}
        /** @param {File} file */
        async function describeFile(file){
            if(file&&file.size>33554432)throw Object.assign(new Error('Image exceeds 32 MiB'),{code:'too_large',uncertain:false});
            if(!file||!text(file.name)||!integer(file.size)||file.size<1||!/[.](png|jpe?g)$/i.test(file.name)||!['image/png','image/jpeg',''].includes(file.type))throw Object.assign(new Error('Expected a PNG or JPEG image'),{code:'invalid',uncertain:false});
            const digest=await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
            return {name:file.name,size:file.size,type:file.type,sha256:Array.from(new Uint8Array(digest),value=>value.toString(16).padStart(2,'0')).join('')};
        }
        /** @param {import('../docs/project-graphics').GraphicsCommand} [desired] @param {File} [file] */
        async function run(desired,file){
            if(busy)throw new Error('A graphics command is already running');
            const saved=pending();if(saved&&desired)throw new Error('Resolve the saved graphics command first');
            const supplied=saved||desired;const attempt=supplied?JSON.parse(JSON.stringify(supplied)):supplied;if(!command(attempt))throw new Error('Invalid graphics command');
            busy=true;
            try{
                /** @type {{method:string;body?:FormData;json?:unknown}} */const options={method:attempt.method};
                if(attempt.file){
                    if(!file)throw Object.assign(new Error('Reselect the original upload to retry'),{code:'file_required',uncertain:true});
                    const selected=await describeFile(file);
                    if(selected.name!==attempt.file.name||selected.size!==attempt.file.size||selected.sha256!==attempt.file.sha256)throw Object.assign(new Error('Reselected upload does not match the saved bytes'),{code:'file_mismatch',uncertain:true});
                    const form=new Form();for(const [key,value]of Object.entries(attempt.data)){if(typeof value!=='string'&&typeof value!=='number')throw new Error('Invalid multipart field');form.set(key,String(value));}form.set('file',file,file.name);options.body=form;
                }else options.json=attempt.data;
                const raw=JSON.stringify(attempt);if(raw.length>131072)throw new Error('Graphics command exceeds its local journal limit');storage.setItem(key,raw);
                const response=await api.request(attempt.path,options);
                if(!object(response)||response.success!==true||response.operation_id!==attempt.data.operation_id)throw invalid('Graphics operation was not confirmed');
                if(attempt.file&&(!version(response.version)||response.version.project_id!==base.split('/')[4]||response.version.sha256!==attempt.file.sha256||response.version.size!==attempt.file.size))throw invalid('Uploaded graphic bytes were not confirmed');
                storage.removeItem(key);return /** @type {import('../docs/project-graphics').GraphicsReceipt} */(response);
            }catch(error){if(object(error)&&error.uncertain===false)storage.removeItem(key);throw error;}finally{busy=false;}
        }
        return Object.freeze({pending,busy:()=>busy,run,describeFile});
    }

    /** @param {import('../docs/project-graphics').GraphicsPorts} ports
     * @returns {import('../docs/project-graphics').GraphicsController} */
    function create({document,window:view,api,projectId,sourceLocale,targetLocale,enabled,isAdmin=false,storage,storageKey,t}){
        if(!identity(projectId)||!locale(sourceLocale)||!locale(targetLocale))throw new Error('Canonical graphics project and languages required');
        const base='/api/v1/projects/'+projectId+'/graphics',latestCommentLimit=8;
        const client=createCommandClient({api,storage,key:storageKey,base,crypto:view.crypto,FormData:view.FormData});
        /** @param {string} key @param {Record<string,string|number>} [values] */const tr=(key,values)=>t('graphics.'+key,values);
        /** @param {string} id */function el(id){const node=document.getElementById('graphics-'+id);if(!(node instanceof view.HTMLElement))throw new Error('Missing graphics control: '+id);return node;}
        /** @param {string} id */const input=id=>/** @type {HTMLInputElement} */(el(id));
        /** @param {string} id */const field=id=>/** @type {HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement} */(el(id));
        /** @param {string} id */const select=id=>/** @type {HTMLSelectElement} */(el(id));
        /** @param {string} id */const dialog=id=>/** @type {HTMLDialogElement} */(el(id));
        /** @template {keyof HTMLElementTagNameMap} K @param {K} name @param {string} [className] @param {string} [content] */
        function node(name,className='',content=''){const element=document.createElement(name);element.className=className;element.textContent=content;return element;}
        /** @param {string} label @param {string} [className] */function button(label,className='btn-editor'){const result=node('button',className,label);result.type='button';return result;}
        /** @param {string|number} value */function date(value){const parsed=new Date(typeof value==='number'?value*1000:value);return Number.isFinite(parsed.getTime())?parsed.toLocaleString(document.documentElement.lang||'en'):'';}
        /** @param {number} value */function size(value){return new Intl.NumberFormat(document.documentElement.lang||'en',{maximumFractionDigits:1}).format(value/(value>=1048576?1048576:1024))+' '+(value>=1048576?'MB':'KB');}
        /** @param {import('../docs/project-graphics').GraphicVersion} value @param {'thumbnail'|'preview'|'download'} kind */
        const binary=(value,kind)=>base+'/'+value.graphic_id+'/versions/'+value.id+'/'+kind;
        /** @type {import('../docs/project-graphics').GraphicList|null} */let listing=null;
        /** @type {import('../docs/project-graphics').GraphicDetail|null} */let detail=null;
        /** @type {import('../docs/project-graphics').GraphicNeighbors|null} */let neighbors=null;
        /** @type {import('../docs/image-viewport').ImageViewport|null} */let fullscreen=null;
        /** @type {'source'|'version'|null} */let fullscreenKind=null;
        /** @type {Map<string,File>} */const inlineFiles=new Map();
        /** @type {Map<string,{x:number;y:number;onImage:boolean;dragged:boolean}>} */const imagePointers=new Map();
        let layoutFrame=0;
        /** @type {import('../docs/project-graphics').GraphicComment[]} */let latestComments=[];
        /** @type {import('../docs/project-graphics').GraphicVersion[]} */let versions=[];
        /** @type {import('../docs/project-graphics').GraphicComment[]} */let comments=[];
        /** @type {import('../docs/project-graphics').GraphicTask[]} */let tasks=[];
        /** @type {import('../docs/project-graphics').GraphicActivity[]} */let history=[];
        /** @type {import('../docs/project-graphics').GraphicTag[]} */let tags=[];
        /** @type {Map<string,import('../docs/project-graphics').GraphicsLanguagePicker>} */const pickers=new Map();
        /** @type {import('../docs/image-viewport').ImageViewport[]} */let previews=[];
        /** @type {Array<()=>void>} */const listeners=[];
        const references=view.ScriptNekoTextReferences.create({document,window:view,projectId,api,enabled:()=>allowed,users:()=>detail?.members||listing?.members||[],t});
        const imageEditor=view.ScriptNekoGraphicImageEditor?.create({document,window:view,api,projectId,storage,storageKey:storageKey+'-image-edits',t,changed:()=>refresh()});
        const nativePreview=view.ScriptNekoNativePreview?.create({document,window:view,api,base,targetLocale,storage,storageKey,t,changed:()=>refresh()});
        const localEditor=isAdmin?view.ScriptNekoGraphicLocalEditor?.create({document,window:view,api,projectId,storage,storageKey:storageKey+'-local-image-editor',t,changed:()=>refresh()}):null;
        let openedImageEditId='';
        /** @type {import('../docs/text-references').ReferenceComposer[]} */const editComposers=[];
        /** @type {Array<{file:File;state:string;operation_id:string}>} */let queue=[];
        /** @type {Map<string,File>} */const attemptFiles=new Map();
        let allowed=enabled,active=false,disposed=false,authorityStale=false,writing=false,exporting=false,generation=0,listGeneration=0,offset=0,commentsTotal=0;
        let detailLoading=false,refreshQueued=false,selectedLocale=targetLocale;
        let selectedId='',selectedVersion='',section='translation',previewMode='version',viewMode='grid',statusKey='',statusKind='';
        const gridDensities=[3,5,8],pageSizes=[24,48,96,192,384,500];let gridColumns=gridDensities[0],pageSize=pageSizes[0];
        /** @type {'source'|'localized'} */let uploadKind='localized';
        /** @type {Record<string,string|number>|undefined} */let statusValues;
        let metadataDirty=false,localizationDirty=false,commentDirty=false,importing=false;
        const metadataFields=new Set(),localizationFields=new Set(),selectedGraphics=new Set();
        /** @type {Map<string,string>} */const draftBases=new Map();
        /** @type {HTMLDialogElement|null} */let mergeDialog=null;
        /** @type {import('../docs/project-graphics').GraphicsTaskChoice[]} */let taskChoices=[];
        let taskOffset=0,taskTotal=0,taskTicket=0,existingTaskId=0,existingTaskTitle='';
        /** @type {ReturnType<typeof setTimeout>|null} */let taskSearchTimer=null;
        /** @type {number|null} */let metadataRevision=null;
        /** @type {number|null} */let localizationRevision=null;
        /** @type {string|null} */let localizationSource=null;
        const metadataNames={name:'name','game-path':'game_path',description:'description',category:'category','source-text':'source_text','detail-assignee':'assigned_to'};
        /** @type {ReturnType<typeof setTimeout>|null} */let searchTimer=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let messageTimer=null;
        function cancelSearch(){if(searchTimer!==null)view.clearTimeout(searchTimer);searchTimer=null;}
        /** @param {EventTarget} target @param {string} type @param {EventListener} action @param {AddEventListenerOptions} [options] */function listen(target,type,action,options){target.addEventListener(type,action,options);listeners.push(()=>target.removeEventListener(type,action,options));}
        const fileMenu=/** @type {HTMLDetailsElement} */(el('file-menu'));
        /** @param {boolean} [restoreFocus] */function closeFileMenu(restoreFocus=false){if(!fileMenu.open)return;fileMenu.open=false;if(restoreFocus)fileMenu.querySelector('summary')?.focus({preventScroll:true});}
        listen(document,'pointerdown',event=>{if(fileMenu.open&&event.target instanceof view.Node&&!fileMenu.contains(event.target))closeFileMenu();},{capture:true});
        listen(document,'focusin',event=>{if(fileMenu.open&&event.target instanceof view.Node&&!fileMenu.contains(event.target))closeFileMenu();});
        listen(fileMenu,'keydown',event=>{if(event instanceof view.KeyboardEvent&&event.key==='Escape'&&fileMenu.open){event.preventDefault();event.stopPropagation();closeFileMenu(true);}});
        const advancedFilters=el('advanced-filters'),filterToggle=/** @type {HTMLButtonElement} */(el('filters-toggle'));
        function sizeAdvancedFilters(){
            if(advancedFilters.hidden)return;
            const room=Math.max(120,Math.floor(view.innerHeight-advancedFilters.getBoundingClientRect().top-12));
            advancedFilters.style.setProperty('--graphics-filters-max-height',room+'px');
        }
        /** @param {boolean} [restoreFocus] */
        function closeAdvancedFilters(restoreFocus=false){
            if(advancedFilters.hidden)return;
            advancedFilters.hidden=true;filterToggle.setAttribute('aria-expanded','false');
            if(restoreFocus)filterToggle.focus({preventScroll:true});
        }
        listen(filterToggle,'click',()=>{
            if(!advancedFilters.hidden){closeAdvancedFilters();return;}
            closeFileMenu();advancedFilters.hidden=false;filterToggle.setAttribute('aria-expanded','true');sizeAdvancedFilters();
            select('archived').focus({preventScroll:true});
        });
        listen(el('filters-close'),'click',()=>closeAdvancedFilters(true));
        listen(document,'pointerdown',event=>{
            if(!advancedFilters.hidden&&event.target instanceof view.Node&&!advancedFilters.contains(event.target)&&!filterToggle.contains(event.target))closeAdvancedFilters();
        },{capture:true});
        listen(document,'keydown',event=>{
            if(event instanceof view.KeyboardEvent&&event.key==='Escape'&&!advancedFilters.hidden){event.preventDefault();event.stopPropagation();closeAdvancedFilters(true);}
        });
        /** @param {unknown} error */function issue(error){const code=object(error)?error.code:'';if(code==='conflict')return 'conflict';if(code==='too_large'||code==='capacity')return 'tooLarge';if(['forbidden','role_forbidden','sign_in_required','module_disabled','disabled','not_found'].includes(String(code)))return 'denied';if(code==='file_required'||code==='file_mismatch')return String(code);if(code==='invalid')return 'invalidImage';return object(error)&&error.uncertain===false?'failed':'uncertain';}
        /** @param {string} key @param {string} [kind] @param {Record<string,string|number>} [values] */
        function message(key,kind='',values){
            if(messageTimer!==null)view.clearTimeout(messageTimer);messageTimer=null;
            statusKey=key;statusKind=kind;statusValues=values;
            if(active){
                const status=el('message');status.textContent=key?tr(key,values):'';status.dataset.kind=kind;
                const issue=document.getElementById('graphics-import-error');
                if(issue)issue.textContent=kind==='error'&&dialog('import-dialog').open?status.textContent:'';
                const fullscreenStatus=el('fullscreen-message');fullscreenStatus.textContent=status.textContent;
                fullscreenStatus.dataset.kind=kind;fullscreenStatus.hidden=!key||key==='loading';
                // Progress belongs to the existing navigation slot. Keep its
                // announcement accessible without adding a row below the view.
                status.classList.toggle('sr-only',key==='loading');
                if(detail&&!detailLoading)fitWorkspace();
                if(key&&kind==='success')messageTimer=view.setTimeout(()=>{
                    messageTimer=null;
                    if(statusKey===key&&statusKind==='success')message('');
                },2200);
            }
        }
        function pending(){try{return client.pending();}catch{message('invalidPending','error');return 'invalid';}}
        function controls(){
            if(disposed)return;
            const saved=pending(),locked=writing||detailLoading||!!saved,cap=detail?.capabilities||listing?.capabilities;
            dialog('fullscreen-dialog').setAttribute('aria-busy',String(detailLoading));
            const current=detail?.graphic.localization;
            const reviewable=!!current?.current_version_id&&!current.stale;
            for(const name of ['detail-status','fullscreen-status']){
                const status=select(name);status.value=detail?.graphic.status||'not_started';status.dataset.status=status.value;
                for(const option of status.options)option.disabled=option.value==='approved'?!cap?.can_review||!reviewable
                    :option.value==='in_review'?!cap?.can_edit||!reviewable:!cap?.can_edit;
                status.disabled=locked||!detail||!!detail.graphic.archived||detail.graphic.purged===true
                    ||!Array.from(status.options).some(option=>!option.disabled);
            }
            for(const name of ['status-shortcuts','fullscreen-status-shortcuts'])for(const control of el(name).querySelectorAll('[data-graphics-set-status]')){
                if(!(control instanceof view.HTMLButtonElement))continue;
                const value=control.dataset.graphicsSetStatus,option=Array.from(select('detail-status').options).find(item=>item.value===value);
                control.disabled=select('detail-status').disabled||!option||option.disabled;
                control.dataset.status=value;control.setAttribute('aria-pressed',String(value===detail?.graphic.status));
            }
            const disable=/** @param {string} name @param {boolean} value */(name,value)=>{/** @type {HTMLButtonElement} */(el(name)).disabled=value;};
            disable('import',locked||!cap?.can_edit);
            el('image-ai').hidden=!imageEditor;disable('image-ai',locked||!detail||!currentVersion(selectedVersion)||!!detail?.graphic.archived);
            el('local-editor').hidden=!localEditor;disable('local-editor',locked||!detail||!currentVersion(selectedVersion)||!!detail?.graphic.archived);
            for(const control of el('list').querySelectorAll('[data-graphics-import-trigger]'))if(control instanceof view.HTMLButtonElement)control.disabled=locked||!cap?.can_edit;disable('export',exporting||!listing?.total);disable('detail-export',exporting||detailLoading||!detail||detail.graphic.purged===true);
            const chosenVersion=currentVersion(selectedVersion);
            el('delete-version').hidden=!chosenVersion||chosenVersion.kind==='source'||!cap?.can_edit||chosenVersion.review_state==='approved'&&!cap.can_review;
            disable('delete-version',locked||!detail||!!detail.graphic.archived||!chosenVersion);
            disable('upload-source',locked||!detail?.capabilities.can_edit||detail.graphic.archived);
            el('ai-image').hidden=document.getElementById('ai-assistant-toggle')?.hidden!==false;disable('ai-image',!detail||!currentVersion(selectedVersion));
            disable('new-task',locked||!detail?.capabilities.can_comment||detail.graphic.archived);
            disable('archive',locked||!detail?.capabilities.can_edit);
            select('version-select').disabled=detailLoading||!detail;select('version-select').value=selectedVersion;
            disable('previous',locked||!detail||!neighbors?.previous_id);
            disable('next',locked||!detail||!neighbors?.next_id);
            const canUpload=!!detail?.capabilities.can_edit&&!detail?.graphic.archived&&!detail?.graphic.purged;
            nativePreview?.update(detail?.graphic,selectedLocale,active&&canUpload,selectedVersion,locked);
            input('inline-version-file').disabled=locked||!canUpload;
            disable('inline-version-submit',locked||!canUpload||!inlineFiles.has(selectedId));
            el('workspace-content').querySelectorAll('[data-graphics-fullscreen]').forEach(control=>{
                if(control instanceof view.HTMLButtonElement){const item=control.dataset.graphicsFullscreen==='source'?previewSource():currentVersion(selectedVersion);control.disabled=!item||item.purged===true;}
            });
            for(const [name,allowed]of /** @type {Array<[string,boolean]>} */([['metadata-form',!!detail?.capabilities.can_edit],['localization-form',!!detail?.capabilities.can_edit],['tags-form',!!detail?.capabilities.can_edit],['comment-form',!!detail?.capabilities.can_comment]]))el(name).querySelectorAll('input,textarea,select,button').forEach(element=>{if(element instanceof view.HTMLInputElement||element instanceof view.HTMLTextAreaElement||element instanceof view.HTMLSelectElement||element instanceof view.HTMLButtonElement)element.disabled=locked||!allowed||!!detail?.graphic.archived;});
            // Detail refresh recreates review controls; keep its draft input locked
            // through the same pending read/write boundary as the other forms.
            el('review-actions').querySelectorAll('textarea,button').forEach(element=>{if(element instanceof view.HTMLTextAreaElement||element instanceof view.HTMLButtonElement)element.disabled=locked||!cap?.can_review;});
            for(const form of ['import-form','version-form','task-form'])el(form).querySelectorAll('input,select,textarea,button[type="submit"]').forEach(element=>{if(element instanceof view.HTMLInputElement||element instanceof view.HTMLSelectElement||element instanceof view.HTMLTextAreaElement||element instanceof view.HTMLButtonElement)element.disabled=locked||importing;});
            el('retry').hidden=!saved||saved==='invalid'||writing;disable('retry',writing||detailLoading);el('reload').hidden=!statusKey||!['error','warning'].includes(statusKind)||writing||!!saved;
            if(saved&&saved!=='invalid'&&saved.file&&!attemptFiles.has(saved.data.operation_id+'')&&!document.getElementById('graphics-retry-file')){
                const label=node('label','sn-graphics-retry-file',tr('reselectFile')),file=node('input');file.type='file';file.id='graphics-retry-file';file.accept='.png,.jpg,.jpeg';label.append(file);el('retry').before(label);
                listen(file,'change',()=>{const selected=file.files?.[0];if(selected)attemptFiles.set(String(saved.data.operation_id),selected);});
            }
            if(!saved)document.getElementById('graphics-retry-file')?.parentElement?.remove();
            el('workspace-content').setAttribute('aria-busy',String(writing||detailLoading));
            el('workspace-content').dataset.loading=String(detailLoading);
            paintTaskForm();paintExportForm();scheduleLayout();
        }
        function draftKey(){return storageKey+'-draft-'+selectedId+'-'+(detail?.locale||selectedLocale);}
        function saveDraft(){if(!detail)return;const value={bases:Object.fromEntries(draftBases),revision:metadataRevision??detail.graphic.revision,localization_revision:localizationRevision??detail.graphic.localization?.revision??0,source_version_id:localizationSource??detail.graphic.current_source_version_id,metadata:{name:field('name').value,game_path:field('game-path').value,description:field('description').value,category:field('category').value,source_text:field('source-text').value,assigned_to:field('detail-assignee').value},localized:{target_text:field('target-text').value,notes:field('localization-notes').value},comment:field('comment-body').value,metadataDirty,localizationDirty,commentDirty,metadataFields:Array.from(metadataFields),localizationFields:Array.from(localizationFields)};try{storage.setItem(draftKey(),JSON.stringify(value));}catch{message('draftUnavailable','error');}}
        function restoreDraft(){
            resetDirtyFields();
            try{
                const raw=storage.getItem(draftKey());if(!raw||raw.length>524288)return;
                const value=JSON.parse(raw);
                if(!object(value)||!object(value.metadata)||!object(value.localized)||!text(value.comment))return;
                metadataDirty=value.metadataDirty===true;localizationDirty=value.localizationDirty===true;commentDirty=value.commentDirty===true;
                if(metadataDirty&&integer(value.revision))metadataRevision=value.revision;
                if(localizationDirty&&integer(value.localization_revision))localizationRevision=value.localization_revision;
                if(localizationDirty&&identity(value.source_version_id))localizationSource=value.source_version_id;
                for(const [id,key]of Object.entries({...metadataNames,'target-text':'target_text','localization-notes':'notes'})){
                    const metadata=Object.hasOwn(metadataNames,id);
                    const fields=metadata?value.metadataFields:value.localizationFields;
                    const saved=(metadata?value.metadata:value.localized)[key];
                    if(!(metadata?metadataDirty:localizationDirty)||!Array.isArray(fields)||!fields.includes(id)||!text(saved))continue;
                    (metadata?metadataFields:localizationFields).add(id);
                    if(object(value.bases)&&text(value.bases[id]))draftBases.set(id,value.bases[id]);
                    field(id).value=saved;
                }
                if(commentDirty)field('comment-body').value=value.comment;
                if((metadataDirty&&value.revision!==detail?.graphic.revision)||(localizationDirty&&
                    (value.localization_revision!==(detail?.graphic.localization?.revision||0)||value.source_version_id!==detail?.graphic.current_source_version_id)))message('draftConflict','error');
            }catch{message('draftUnavailable','error');}
        }
        /** @param {import('../docs/project-graphics').ProjectGraphic} item
         * @returns {Record<string,string>} */
        function formValues(item){
            return {name:item.name,'game-path':item.game_path,description:item.description,category:item.category,
                'source-text':item.source_text,'detail-assignee':item.assigned_to===null?'':String(item.assigned_to),
                'target-text':item.localization?.target_text||'','localization-notes':item.localization?.notes||''};
        }
        /** @param {string} id @param {string} local @param {string} remote @param {boolean} sourceChanged
         * @returns {Promise<'local'|'remote'|null>} */
        function chooseField(id,local,remote,sourceChanged){
            return new Promise(resolve=>{
                const box=node('dialog','edit-conflict-dialog');mergeDialog=box;box.id='graphics-conflict-dialog';
                box.setAttribute('aria-labelledby','graphics-conflict-title');
                const title=node('h3','',field(id).labels?.[0]?.querySelector('span')?.textContent||tr('compare'));
                title.id='graphics-conflict-title';box.append(title);
                if(sourceChanged)box.append(node('p','',tr('stale')));
                const versions=node('div','sn-conflict-versions');box.append(versions);
                for(const [kind,value]of [['local',local],['server',remote]]){
                    const section=node('section','sn-conflict-version');section.dataset.version=kind;
                    const name=id==='detail-assignee'?Array.from(select(id).options).find(option=>option.value===value)?.textContent:value;
                    section.append(node('p','',t(kind==='local'?'review.localDraft':'review.serverVersion')),node('pre','',name??value));
                    versions.append(section);
                }
                const actions=node('div','sn-dialog-actions');box.append(actions);
                for(const [key,choice]of [['review.keepLocal','local'],['review.loadRemote','remote'],['review.returnToEditing','']]){
                    const action=button(t(key),choice==='local'?'btn btn-primary':'btn btn-secondary');action.dataset.i18n=key;
                    action.onclick=()=>box.close(choice);actions.append(action);
                }
                box.onclose=()=>{
                    if(mergeDialog===box)mergeDialog=null;
                    box.remove();
                    resolve(box.returnValue==='local'||box.returnValue==='remote'?box.returnValue:null);
                };
                document.body.append(box);box.showModal();
                if(actions.lastElementChild instanceof view.HTMLElement)actions.lastElementChild.focus();
            });
        }
        async function reloadDraft(){
            if(!selectedId){void loadList();return;}
            if(mergeDialog||writing||detailLoading||!await loadDetail()||!detail)return;
            const latest=detail, ticket=generation, item=latest.graphic, remote=formValues(item);
            const useRemote=new Set();
            // Until every overlap is resolved keep both old revision guards,
            // including when a legacy draft has no saved baseline.
            for(const id of [...metadataFields,...localizationFields]){
                const local=field(id).value, original=draftBases.get(id);
                const sourceChanged=localizationFields.has(id)&&localizationSource!==item.current_source_version_id;
                if(local===remote[id]||local===original){useRemote.add(id);continue;}
                if(!sourceChanged&&remote[id]===original)continue;
                const choice=await chooseField(id,local,remote[id],sourceChanged);
                if(!active||disposed||generation!==ticket||detail!==latest)return;
                if(!choice||local!==field(id).value){message('draftConflict','error');controls();return;}
                if(choice==='remote')useRemote.add(id);
            }
            for(const id of [...metadataFields,...localizationFields]){
                if(useRemote.has(id)){
                    field(id).value=remote[id];metadataFields.delete(id);localizationFields.delete(id);draftBases.delete(id);
                }else draftBases.set(id,remote[id]);
            }
            metadataDirty=!!metadataFields.size;localizationDirty=!!localizationFields.size;
            metadataRevision=metadataDirty?item.revision:null;
            localizationRevision=localizationDirty?item.localization?.revision??0:null;
            localizationSource=localizationDirty?item.current_source_version_id:null;
            saveDraft();controls();
        }
        /** @param {import('../docs/project-graphics').GraphicsMember[]} members */function memberOptions(members){const filter=select('assignee').value,selected=select('detail-assignee').value;select('detail-assignee').replaceChildren(new view.Option(tr('unassigned'),''));select('assignee').replaceChildren(new view.Option(tr('allPeople'),'all'),new view.Option(tr('assignedToMe'),'me'),new view.Option(tr('unassigned'),'unassigned'));for(const item of members){select('detail-assignee').add(new view.Option(item.username,String(item.id)));select('assignee').add(new view.Option(item.username,String(item.id)));}select('detail-assignee').value=selected;select('assignee').value=filter;}
        function renderTags(){const known=el('known-tags');known.replaceChildren(...tags.map(item=>{const option=node('option');option.value=item.name;return option;}));if(!detail)return;const list=el('detail-tags');list.replaceChildren();for(const item of detail.graphic.tags){const remove=button(item.name+' ×','sn-graphics-tag');remove.style.setProperty('--graphic-tag-color',colors[/** @type {keyof typeof colors} */(item.color)]);remove.disabled=writing||detailLoading||!!pending()||!detail.capabilities.can_edit;remove.setAttribute('aria-label',tr('removeTag',{tag:item.name}));remove.addEventListener('click',()=>void assignTags(detail?.graphic.tags.filter(value=>value.id!==item.id).map(value=>value.id)||[]));list.append(remove);}}
        /** @param {string[]} paths */
        function icon(paths){
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
            svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
            for(const d of paths){const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',d);svg.append(path);}
            return svg;
        }
        function paintFilters(){
            for(const control of el('filter-form').querySelectorAll('[data-graphics-status]')){
                if(control instanceof view.HTMLButtonElement)control.setAttribute('aria-pressed',String(control.dataset.graphicsStatus===select('status').value));
            }
            const count=Number(select('archived').value==='true')+Number(select('sort').value!=='updated'),badge=el('filters-count');
            badge.textContent=String(count);badge.hidden=count===0;
            const label=count?tr('activeFilters',{count}):tr('moreFilters');filterToggle.setAttribute('aria-label',label);filterToggle.title=label;
        }
        function renderView(){
            const list=el('list');list.className=viewMode==='grid'?'sn-graphics-grid':'sn-graphics-rows';
            list.dataset.columns=String(gridColumns);list.style.setProperty('--graphics-grid-columns',String(gridColumns));
            for(const control of document.querySelectorAll('[data-graphics-view]')){
                if(!(control instanceof view.HTMLElement))continue;
                control.setAttribute('aria-pressed',String(control.dataset.graphicsView===viewMode));
                if(control.dataset.graphicsView==='grid'){
                    control.dataset.gridColumns=String(gridColumns);
                    control.dataset.i18nAriaLabel='graphics.gridDensity';control.dataset.i18nTitle='graphics.gridDensity';
                    control.dataset.i18nValues=JSON.stringify({count:gridColumns});
                    const label=tr('gridDensity',{count:gridColumns});control.setAttribute('aria-label',label);control.title=label;
                }
            }
        }
        /** @param {string|undefined} next */
        function changeView(next){
            if(next==='grid'&&viewMode==='grid'){
                gridColumns=gridDensities[(gridDensities.indexOf(gridColumns)+1)%gridDensities.length];
                renderView();
            }else if((next==='grid'||next==='list')&&next!==viewMode){
                viewMode=next;renderList();
            }
        }
        function renderPagination(){
            if(!listing)return;
            const pages=el('pagination');pages.replaceChildren();
            if(listing.limit!==pageSize)return;
            const total=Math.max(1,Math.ceil(listing.total/pageSize)),current=Math.floor(listing.offset/pageSize)+1;
            const windowSize=view.matchMedia('(max-width:600px)').matches?3:9;
            const start=Math.max(1,Math.min(current-Math.floor(windowSize/2),total-windowSize+1));
            const end=Math.min(total,start+windowSize-1);
            /** @param {number} number */
            function page(number){
                const control=button(String(number));control.dataset.page=String(number);
                control.setAttribute('aria-label',tr('goToPage',{page:number}));
                if(number===current){control.setAttribute('aria-current','page');control.disabled=true;}
                control.addEventListener('click',()=>{cancelSearch();offset=(number-1)*pageSize;void loadList();});pages.append(control);
            }
            function gap(){const dots=node('span','sn-graphics-page-gap','…');dots.setAttribute('aria-hidden','true');pages.append(dots);}
            if(start>1){page(1);if(start>2)gap();}
            for(let number=start;number<=end;number++)page(number);
            if(end<total){if(end<total-1)gap();page(total);}
        }
        function renderList(){
            if(!active||!listing)return;
            el('count').textContent=tr('count',{count:listing.total});paintFilters();
            const list=el('list');renderView();list.replaceChildren();
            if(!listing.graphics.length){
                const filtered=input('search').value.trim()||input('tag').value.trim()||select('status').value!=='all'||
                    select('assignee').value!=='all'||select('archived').value!=='false';
                list.append(node('p','sn-graphics-empty',tr(filtered?'empty':'emptyGallery')));
            }
            const metricPaths={versions:['m12 3 9 5-9 5-9-5z','m3 12 9 5 9-5','m3 16 9 5 9-5'],comments:['M21 11a9 9 0 0 1-9 9 10 10 0 0 1-4-1l-5 2 1-5a9 9 0 1 1 17-5Z'],tags:['m3 3 9 0 9 9-9 9-9-9Z','M7 7h.01'],tasks:['M9 4H5v18h14V4h-4','M9 2h6v4H9z','M8 11h8M8 15h6']};
            for(const item of listing.graphics){
                const card=node('article','sn-graphics-card'),open=button('','sn-graphics-card-open'),image=node('img');
                open.dataset.graphicId=item.id;image.alt='';image.loading='lazy';image.decoding='async';
                if(item.source)image.src=binary(item.source,'thumbnail');
                const frame=node('div','sn-graphics-thumb'),status=node('span','sn-graphics-status',tr('status.'+item.status));
                status.dataset.status=item.status;status.title=status.textContent||'';frame.append(image,status);
                const copy=node('div','sn-graphics-card-copy'),title=node('strong','',item.name),path=node('span','sn-graphics-card-path',item.game_path);
                title.title=item.name;path.title=item.game_path;copy.append(title,path);
                if(item.source){
                    const formatted=size(item.source.size),fileSize=node('span','sn-graphics-card-size',formatted);
                    fileSize.title=tr('fileSize',{size:formatted});fileSize.setAttribute('aria-label',fileSize.title);copy.append(fileSize);
                }
                const footer=node('div','sn-graphics-card-footer'),counts=node('div','sn-graphics-card-counts');
                const metrics=/** @type {Array<['versions'|'comments'|'tags'|'tasks',number]>} */([['versions',item.version_count],['comments',item.comment_count],['tags',item.tags.length]]);
                if(item.open_task_count>0)metrics.push(['tasks',item.open_task_count]);
                for(const [key,value]of metrics){
                    const metric=node('span','sn-graphics-card-metric'),label=node('span','sn-graphics-card-metric-copy');
                    label.append(node('span','',tr(key)),node('strong','',String(value)));metric.title=tr(key)+': '+value;metric.append(icon(metricPaths[key]),label);counts.append(metric);
                }
                footer.append(counts);
                if(item.assignee_username){
                    const person=node('span','sn-graphics-card-assignee',item.assignee_username.slice(0,2).toUpperCase());
                    person.title=tr('assignee')+': '+item.assignee_username;person.setAttribute('aria-label',person.title);footer.append(person);
                }
                copy.append(footer);
                if(item.localization?.stale)copy.append(node('span','sn-graphics-stale',tr('stale')));
                if(item.tags.length){
                    const labels=node('div','sn-graphics-tags');
                    for(const itemTag of item.tags.slice(0,4)){const badge=node('span','sn-graphics-tag',itemTag.name);badge.style.setProperty('--graphic-tag-color',colors[/** @type {keyof typeof colors} */(itemTag.color)]);labels.append(badge);}
                    copy.append(labels);
                }
                open.append(frame,copy);open.addEventListener('click',()=>void openGraphic(item.id));
                const check=node('input');check.type='checkbox';check.checked=selectedGraphics.has(item.id);check.dataset.graphicSelect=item.id;
                check.setAttribute('aria-label',tr('selectGraphic',{name:item.name}));
                check.addEventListener('change',()=>{if(check.checked)selectedGraphics.add(item.id);else selectedGraphics.delete(item.id);card.classList.toggle('is-selected',check.checked);paintSelection();});
                card.classList.toggle('is-selected',check.checked);card.append(open,check);list.append(card);
            }
            const template=document.getElementById('graphics-import-card-template');
            if(viewMode==='grid'&&listing.capabilities.can_edit&&select('archived').value==='false'&&template instanceof view.HTMLTemplateElement){
                const tile=/** @type {DocumentFragment} */(template.content.cloneNode(true)),trigger=tile.querySelector('[data-graphics-import-trigger]');
                for(const label of tile.querySelectorAll('[data-i18n]'))if(label instanceof view.HTMLElement)label.textContent=t(label.dataset.i18n||'');
                if(trigger instanceof view.HTMLButtonElement){
                    trigger.disabled=writing||detailLoading||!!pending();trigger.addEventListener('click',openImport);
                    trigger.addEventListener('dragover',event=>{event.preventDefault();trigger.classList.add('is-dragging');});
                    trigger.addEventListener('dragleave',()=>trigger.classList.remove('is-dragging'));
                    trigger.addEventListener('drop',event=>{event.preventDefault();trigger.classList.remove('is-dragging');if(event.dataTransfer?.files.length)queueImport(Array.from(event.dataTransfer.files));});
                }
                list.append(tile);
            }
            renderPagination();
            paintSelection();controls();
        }
        function openImport(){const error=document.getElementById('graphics-import-error');if(error)error.textContent='';if(writing||pending()||!listing?.capabilities.can_edit)return;dialog('import-dialog').showModal();renderQueue();}
        /** @param {File[]} files */
        function queueImport(files){
            const issue=document.getElementById('graphics-import-error');if(issue)issue.textContent='';
            if(writing||pending()||!listing?.capabilities.can_edit)return;
            queue=files.map(file=>({file,state:'queued',operation_id:api.operationId()}));openImport();
        }
        function listingQuery(){
            const query=new URLSearchParams({locale:targetLocale,status:select('status').value,
                q:input('search').value.trim(),assigned_to:select('assignee').value,sort:select('sort').value,archived:select('archived').value});
            const name=input('tag').value.trim(),selectedTag=tags.find(item=>item.name.toLocaleLowerCase()===name.toLocaleLowerCase());
            if(name&&!selectedTag)throw Object.assign(new Error('Unknown graphics tag'),{code:'unknown_tag',uncertain:false});
            if(selectedTag)query.set('tag_id',selectedTag.id);
            return query;
        }
        async function loadList(){
            if(!active||disposed)return;
            const ticket=++listGeneration;paintFilters();el('list').setAttribute('aria-busy','true');
            try{
                const requestedSize=pageSize,requestedOffset=offset;
                const query=listingQuery();query.set('limit',String(requestedSize));query.set('offset',String(requestedOffset));
                const result=await api.request(base+'?'+query);
                if(!active||disposed||ticket!==listGeneration)return;
                if(!object(result)||result.success!==true||result.project_id!==projectId||!Array.isArray(result.graphics)||!result.graphics.every(graphic)||result.graphics.length>requestedSize||result.limit!==requestedSize||result.offset!==requestedOffset||!integer(result.total)||!capabilities(result.capabilities)||!Array.isArray(result.members)||!result.members.every(member))throw invalid('Invalid graphics listing');
                const lastOffset=Math.max(0,(Math.ceil(result.total/requestedSize)-1)*requestedSize);
                if(offset>lastOffset){offset=lastOffset;await loadList();return;}
                listing=/** @type {import('../docs/project-graphics').GraphicList} */(/** @type {unknown} */(result));
                const wanted=select('assignee').value;memberOptions(listing.members);select('assignee').value=wanted;renderList();
                if(!pending())message('');
            }catch(error){if(active&&ticket===listGeneration)message(object(error)&&error.code==='unknown_tag'?'unknownTag':issue(error),'error');}
            finally{if(ticket===listGeneration)el('list').setAttribute('aria-busy','false');}
        }
        function renderNavigation(){
            el('position').textContent=neighbors?.position?tr('graphicPosition',{position:neighbors.position,total:neighbors.total}):detail?tr('notInResults'):'';
            controls();
        }
        /** @param {-1|1} direction */
        async function navigateGraphic(direction){
            if(!active||writing||detailLoading||pending()||!detail)return;
            const id=direction<0?neighbors?.previous_id:neighbors?.next_id;
            if(id)await openGraphic(id,true,'',dialog('fullscreen-dialog').open);
        }
        async function loadTags(){try{const result=await api.request(base+'/tags?limit=100&offset=0');if(!active||disposed)return;if(!object(result)||result.success!==true||!Array.isArray(result.tags)||!result.tags.every(tag))throw invalid('Invalid graphic tags');tags=result.tags;renderTags();}catch(error){if(active)message(issue(error),'error');}}
        function disposePreviews(){for(const preview of previews.splice(0))preview.dispose();}
        /** @param {string} id */const currentVersion=id=>versions.find(item=>item.id===id)||null;
        function previewSource(){const item=currentVersion(selectedVersion)||detail?.graphic.source;return item?.kind==='source'?item:currentVersion(item?.source_version_id||'')||detail?.graphic.source||null;}
        function renderPreview(){
            if(!active||!detail)return;
            if(previewMode==='compare'&&view.matchMedia('(max-width:600px)').matches)previewMode='version';
            const item=currentVersion(selectedVersion)||detail.graphic.source,source=previewSource();
            el('source-figure').hidden=previewMode==='version';el('version-figure').hidden=previewMode==='source';
            el('compare').classList.toggle('is-comparing',previewMode==='compare');
            const sourceImage=/** @type {HTMLImageElement} */(el('source-image')),versionImage=/** @type {HTMLImageElement} */(el('version-image'));
            if(source&&!source.purged){
                const url=binary(source,'preview');loadPreview(sourceImage,url);
                sourceImage.alt=tr('original')+' — '+detail.graphic.name;
            }else sourceImage.removeAttribute('src');
            if(item&&!item.purged){
                const url=binary(item,'preview');loadPreview(versionImage,url);
                versionImage.alt=detail.graphic.name;
                el('version-caption').textContent=tr(item.kind==='source'?'original':'versionNumber',{number:item.number,locale:item.locale});
                el('version-meta').textContent=[item.width+' × '+item.height,size(item.size),item.creator_username||tr('unknownAuthor'),date(item.created_at)].filter(Boolean).join(' · ');
                const download=/** @type {HTMLAnchorElement} */(el('download-version'));download.href=binary(item,'download');download.hidden=false;
            }else{versionImage.removeAttribute('src');el('download-version').hidden=true;}
            document.querySelectorAll('[data-graphics-preview]').forEach(control=>control.setAttribute('aria-pressed',String(control instanceof view.HTMLElement&&control.dataset.graphicsPreview===previewMode)));
            if(!previews.length){for(const name of ['source','version'])previews.push(view.ScriptNekoImageViewport.create({document,window:view,viewport:el(name+'-viewport'),image:/** @type {HTMLImageElement} */(el(name+'-image')),toolbar:el(name+'-controls'),t}));}
            const textBox=el('text-comparison');textBox.replaceChildren();
            for(const [title,content]of [[tr('originalText'),detail.graphic.source_text],[tr('localizedText'),detail.graphic.localization?.target_text||'']])if(content){const column=node('div');column.append(node('strong','',title),node('p','',content));textBox.append(column);}
            textBox.hidden=!textBox.childElementCount;
        }
        /** @param {'source'|'version'} kind */
        function openFullscreen(kind){
            const item=kind==='source'?previewSource():currentVersion(selectedVersion)||detail?.graphic.source;
            if(!active||!detail||detailLoading||!item||item.purged)return;
            const box=dialog('fullscreen-dialog');fullscreenKind=kind;
            if(!box.open){
                box.showModal();
                fullscreen=view.ScriptNekoImageViewport.create({document,window:view,viewport:el('fullscreen-viewport'),image:/** @type {HTMLImageElement} */(el('fullscreen-image')),toolbar:el('fullscreen-controls'),t});
            }
            renderFullscreen();el('fullscreen-close').focus();
        }
        /** @param {HTMLImageElement} image @param {string} url */
        function loadPreview(image,url){
            const host=image.parentElement;
            if(!host||image.getAttribute('src')===url)return;
            let notice=host.querySelector('.sn-preview-status');
            if(!notice){notice=node('span','sn-preview-status');notice.setAttribute('role','status');host.append(notice);}
            const label=notice;
            label.textContent=tr('loading');
            image.onload=()=>{if(image.getAttribute('src')===url)label.textContent='';};
            image.onerror=()=>{if(image.getAttribute('src')===url)label.textContent=tr('imageLoadFailed');};
            image.src=url;
        }
        function renderFullscreen(){
            if(!active||!detail||!dialog('fullscreen-dialog').open)return;
            const item=fullscreenKind==='source'?previewSource():currentVersion(selectedVersion)||detail.graphic.source;
            if(!item||item.purged){closeFullscreen();return;}
            const image=/** @type {HTMLImageElement} */(el('fullscreen-image'));
            el('fullscreen-title').textContent=detail.graphic.name+' · '+tr(item.kind==='source'?'originalNumber':'versionNumber',{number:item.number,locale:item.locale});
            image.alt=el('fullscreen-title').textContent||detail.graphic.name;
            const source=binary(item,'preview');if(image.getAttribute('src')!==source)image.src=source;
        }
        function closeFullscreen(){
            if(dialog('fullscreen-dialog').open)dialog('fullscreen-dialog').close();
            fullscreen?.dispose();fullscreen=null;fullscreenKind=null;el('fullscreen-image').removeAttribute('src');
        }
        /** @param {string} id */
        async function chooseVersion(id){
            const item=currentVersion(id);if(!item||!detail||detailLoading)return;
            saveDraft();
            if(item.kind==='localized'&&item.locale!==selectedLocale){
                await loadDetail(true,selectedId,id,item.locale);
            }else{selectedVersion=id;renderVersions();renderPreview();scheduleLayout();}
        }
        function renderVersions(){
            if(!detail)return;
            const selection=select('version-select');
            selection.replaceChildren(...versions.map(item=>new view.Option(tr(item.kind==='source'?'originalNumber':'versionNumber',{number:item.number,locale:item.locale})+' · '+tr('review.'+item.review_state),item.id)));
            selection.value=selectedVersion;
            const list=el('versions-list');list.replaceChildren();
            for(const item of [...versions].sort((a,b)=>a.number-b.number)){
                const row=button('','sn-graphics-version-row');row.dataset.versionId=item.id;row.setAttribute('aria-pressed',String(item.id===selectedVersion));
                const image=node('img','sn-graphics-version-thumb');image.alt='';image.loading='lazy';image.decoding='async';
                if(!item.purged)image.src=binary(item,'thumbnail');
                const copy=node('span','sn-graphics-version-copy');
                copy.append(node('strong','',tr(item.kind==='source'?'originalNumber':'versionNumber',{number:item.number,locale:item.locale})),node('span','',tr(item.kind==='source'?'original':'review.'+item.review_state)),node('small','',[item.creator_username||tr('unknownAuthor'),date(item.created_at)].join(' · ')));
                if(item.stale)copy.append(node('small','sn-graphics-stale',tr('stale')));
                row.append(image,copy);row.addEventListener('click',()=>void chooseVersion(item.id));list.append(row);
            }
            controls();renderReview();
        }
        function renderReview(){
            const panel=el('review-actions'),selected=currentVersion(selectedVersion);
            const key=detail&&selected?detail.graphic.id+':'+selected.id:'';
            const previous=panel.querySelector('textarea');
            const draft=panel.dataset.reviewKey===key&&previous instanceof view.HTMLTextAreaElement?previous.value:'';
            panel.replaceChildren();panel.dataset.reviewKey=key;
            if(!detail||!selected||selected.kind==='source')return;if(selected.review_reason)panel.append(node('p','sn-graphics-review-reason',selected.review_reason));if(selected.stale){panel.append(node('p','sn-graphics-stale',tr('staleReview')));return;}if(detail.capabilities.can_review&&['in_review','approved'].includes(selected.review_state)){const reason=node('textarea');reason.value=draft;reason.id='graphics-review-reason';reason.rows=2;reason.maxLength=2000;reason.placeholder=tr('reviewReason');reason.setAttribute('aria-label',tr('reviewReason'));const approve=button(tr('approve'),'btn-editor btn-editor-primary'),reject=button(tr('requestChanges'));for(const control of [reason,approve,reject])control.disabled=writing||detailLoading||!!pending();approve.addEventListener('click',()=>void review('approved',reason.value));reject.addEventListener('click',()=>void review('changes_requested',reason.value));panel.append(reason);if(selected.review_state==='in_review')panel.append(approve);panel.append(reject);}}
        function renderComments(){
            for(const composer of editComposers.splice(0))composer.dispose();
            const list=el('comments-list');list.replaceChildren();
            if(!comments.length)list.append(node('p','sn-graphics-empty',tr('noComments')));
            for(const item of comments){
                const row=node('article','sn-graphics-comment');row.dataset.commentId=item.id;
                const header=node('header');header.append(node('strong','',item.username||tr('unknownAuthor')),node('time','',date(item.created_at)));
                if(item.version_id){const mentioned=currentVersion(item.version_id),link=button(mentioned?tr('versionNumber',{number:mentioned.number,locale:mentioned.locale}):tr('version'),'sn-graphics-comment-version');link.addEventListener('click',()=>void chooseVersion(item.version_id||''));header.append(link);}
                const body=node('p','sn-graphics-comment-body',item.body);row.append(header,body);
                const actions=node('div','sn-graphics-comment-actions'),task=button(tr('createTask'),'sn-graphics-text-button');
                task.disabled=writing||detailLoading||!!pending()||!detail?.capabilities.can_comment;task.addEventListener('click',()=>openTaskForm(item.id));actions.append(task);
                if(item.can_edit){const edit=button(tr('edit'),'sn-graphics-text-button');edit.addEventListener('click',()=>editComment(item));actions.append(edit);}
                row.append(actions);list.append(row);
                void references.enhance(body,{current:()=>active&&!disposed});
            }
            el('comments-more').hidden=comments.length>=commentsTotal;renderLatestComments();
        }
        /** @param {import('../docs/project-graphics').GraphicComment} item */
        function editComment(item){
            if(detailLoading)return;
            const row=el('comments-list').querySelector('[data-comment-id="'+item.id+'"]');if(!row)return;
            const form=node('form','sn-graphics-comment-edit'),body=node('textarea');body.value=item.body;body.rows=4;body.maxLength=10000;body.required=true;body.setAttribute('aria-label',tr('editComment'));
            const bar=node('div','sn-graphics-comment-actions-row'),tools=node('div','sn-graphics-comment-tools'),actions=node('div','sn-graphics-comment-tools');
            const save=button(tr('save'));save.type='submit';const cancel=button(t('common.cancel'));cancel.addEventListener('click',renderComments);
            actions.append(cancel,save);bar.append(tools,actions);form.append(body,bar);row.replaceChildren(form);
            editComposers.push(references.mountComposer({container:tools,input:body}));
            form.addEventListener('submit',event=>{event.preventDefault();if(detail)void mutate({path:base+'/'+detail.graphic.id+'/comments/'+item.id,method:'PATCH',data:{operation_id:api.operationId(),expected_revision:item.revision,body:body.value}},undefined,'commentSaved');});
        }
        function taskNavigation(/** @type {number} */id){const url=new URL(view.location.href),hash=new URLSearchParams(url.hash.slice(1));hash.set('tab','tasks');hash.set('task',String(id));hash.delete('graphic');hash.delete('version');url.hash=hash.toString();view.history.pushState(null,'',url);document.dispatchEvent(new view.CustomEvent('v3:show-tab',{detail:{tab:'tasks',history:false}}));view.dispatchEvent(new view.PopStateEvent('popstate'));}
        function renderTasks(){const list=el('tasks-list');list.replaceChildren();if(!tasks.length)list.append(node('p','sn-graphics-empty',tr('noTasks')));for(const item of tasks){const open=button('','sn-graphics-task');open.append(node('strong','',item.title),node('span','',t('v3.tasks.'+({todo:'toDo',in_progress:'inProgress',resolved:'resolved'}[item.status]||'toDo'))));open.addEventListener('click',()=>taskNavigation(item.task_id));list.append(open);}}
        function renderHistory(){const list=el('detail-history');list.replaceChildren();for(const item of history)list.append(node('p','',[tr('activity.'+item.action),item.username||tr('unknownAuthor'),date(item.created_at)].join(' · ')));}
        function renderLatestComments(){
            const list=el('latest-comments');list.replaceChildren();
            if(!latestComments.length){list.append(node('p','sn-graphics-empty',tr('noComments')));return;}
            for(const item of [...latestComments].reverse()){
                const row=node('article','sn-graphics-latest-comment'),avatar=node('span','sn-graphics-comment-avatar',(item.username||'?').slice(0,2).toUpperCase()),copy=node('div');
                const header=node('header');header.append(node('strong','',item.username||tr('unknownAuthor')),node('time','',date(item.created_at)));
                const body=node('p','sn-graphics-latest-comment-text',item.body);copy.append(header,body);row.append(avatar,copy);list.append(row);void references.enhance(body,{current:()=>active&&!disposed});
            }
        }
        function renderInlineUpload(){
            const file=inlineFiles.get(selectedId),field=input('inline-version-file');
            if(file&&field.files?.[0]!==file){const transfer=new view.DataTransfer();transfer.items.add(file);field.files=transfer.files;}
            else if(!file)field.value='';
            el('inline-version-name').textContent=file?file.name+' · '+size(file.size):'';el('inline-version-name').title=file?.name||'';
        }
        function fitWorkspace(){
            const workspace=el('workspace-content');
            if(detailLoading&&detail)return;
            if(!active||!detail||view.matchMedia('(max-width:900px)').matches){
                workspace.style.removeProperty('--graphics-stage-height');workspace.style.removeProperty('--graphics-panel-max-height');workspace.style.removeProperty('--graphics-side-height');return;
            }
            const preview=workspace.querySelector('.sn-graphics-preview'),gallery=workspace.querySelector('.sn-graphics-version-gallery'),column=workspace.querySelector('.sn-graphics-image-column');
            const quick=workspace.querySelector('.sn-graphics-quick-actions');
            if(!(preview instanceof view.HTMLElement)||!(gallery instanceof view.HTMLElement)||!(column instanceof view.HTMLElement)||!(quick instanceof view.HTMLElement)||!preview.offsetWidth)return;
            const pixels=/** @param {string} value */value=>Number.parseFloat(value)||0;
            let bottom=12,parent=workspace.parentElement;
            while(parent){const style=view.getComputedStyle(parent);bottom+=pixels(style.paddingBottom);parent=parent.parentElement;}
            // Reserve only genuine in-flow controls after the gallery panel.
            // Floating notifications must never reduce the image's height.
            let tail=0,branch=el('detail-view');
            while(branch!==workspace){
                const parent=branch.parentElement;if(!parent)break;
                const parentStyle=view.getComputedStyle(parent);
                tail+=pixels(parentStyle.paddingBottom)+pixels(parentStyle.borderBottomWidth)+pixels(view.getComputedStyle(branch).marginBottom);
                for(let child=branch.nextElementSibling;child;child=child.nextElementSibling){
                    if(!(child instanceof view.HTMLElement)||child.tagName==='DIALOG')continue;
                    const style=view.getComputedStyle(child);
                    if(style.display==='none'||style.position==='absolute'||style.position==='fixed')continue;
                    tail+=child.getBoundingClientRect().height+pixels(style.marginTop)+pixels(style.marginBottom);
                }
                branch=parent;
            }
            const available=Math.max(120,view.innerHeight-preview.getBoundingClientRect().top-view.scrollY-bottom-tail);
            const gap=pixels(view.getComputedStyle(column).rowGap);
            const imageBudget=available-gallery.getBoundingClientRect().height-gap-2;
            const stage=Math.floor(Math.max(120,imageBudget));
            let panel=Math.floor(available);
            if(section!=='comments'&&section!=='details'){
                const commentsBudget=Math.min(220,Math.max(200,available*.36));
                const remaining=available-quick.getBoundingClientRect().height-gap*2;
                let minimumPanel=section==='comparison'?232:120;
                if(section==='translation'){
                    const pane=el('translation-pane'),paneStyle=view.getComputedStyle(pane),tabs=workspace.querySelector('.sn-graphics-detail-tabs');
                    if(tabs instanceof view.HTMLElement)minimumPanel=Math.ceil(tabs.getBoundingClientRect().height+el('inline-version-form').getBoundingClientRect().height+pixels(paneStyle.paddingTop)+pixels(paneStyle.paddingBottom)+2);
                }
                // Translation keeps room for actions and recent comments.
                panel=Math.floor(Math.max(120,Math.min(remaining-120,Math.max(minimumPanel,remaining-commentsBudget))));
            }
            const write=/** @param {string} name @param {number} value */(name,value)=>{const next=value+'px';if(workspace.style.getPropertyValue(name)!==next)workspace.style.setProperty(name,next);};
            write('--graphics-stage-height',stage);write('--graphics-panel-max-height',panel);write('--graphics-side-height',Math.floor(available));
        }
        function scheduleLayout(){
            if(disposed||layoutFrame)return;
            layoutFrame=view.requestAnimationFrame(()=>{layoutFrame=0;fitWorkspace();});
        }
        const layoutObserver=new view.ResizeObserver(scheduleLayout);
        function observeLayout(){
            for(const selector of ['.sn-graphics-detail-heading','.sn-graphics-version-gallery','.sn-graphics-detail-tabs','#graphics-inline-version-form','.sn-graphics-quick-actions','.sn-graphics-latest-comments-panel']){
                const element=el('workspace-content').querySelector(selector);if(element)layoutObserver.observe(element);
            }
            scheduleLayout();
        }
        function renderDetail(restore=false){
            if(!active||!detail)return;
            const item=detail.graphic;
            renderAiPresence();
            el('detail-name').textContent=item.name;el('detail-path').textContent=item.game_path;
            const source=item.source;
            el('detail-meta').textContent=[source?source.width+' × '+source.height:'',source?size(source.size):'',source?source.mime.split('/')[1].toUpperCase():'',tr('addedMeta',{date:date(item.created_at),author:item.creator_username||tr('unknownAuthor')})].filter(Boolean).join(' · ');
            select('detail-status').value=item.status;el('detail-status').dataset.status=item.status;
            const warnings=[];
            if(item.archived)warnings.push(tr('archived'));
            if(item.localization?.stale)warnings.push(tr('status.stale'));
            if(item.localization?.current_review_state==='changes_requested')warnings.push(tr('status.changes_requested'));
            el('detail-warning').textContent=warnings.join(' · ');el('detail-warning').hidden=!warnings.length;
            memberOptions(detail.members);
            for(const [name,value]of Object.entries(formValues(item)))if(!metadataFields.has(name)&&!localizationFields.has(name))field(name).value=value;
            if(!commentDirty)field('comment-body').value='';
            el('localization-title').textContent=tr('localizationTitle',{locale:selectedLocale});el('archive').textContent=tr(item.archived?'restore':'archive');
            if(restore)restoreDraft();
            renderTags();renderVersions();renderComments();renderTasks();renderHistory();renderPreview();renderInlineUpload();selectTab(section);renderNavigation();controls();
            renderFullscreen();
            // Fit changed version/comment panels before the browser can paint
            // with the preceding asset's height budget and introduce a scrollbar.
            fitWorkspace();
            const requestedImageEdit=new URLSearchParams(view.location.hash.slice(1)).get('image_edit');
            if(identity(requestedImageEdit)&&requestedImageEdit!==openedImageEditId){openedImageEditId=requestedImageEdit;openImageEditor(requestedImageEdit);}
        }
        /** @param {string} [jobId] */
        function openImageEditor(jobId){const asset=detail?.graphic,current=currentVersion(selectedVersion);if(!asset||!current||!asset.current_source_version_id)return;imageEditor?.open({graphic_id:asset.id,version_id:current.id,expected_graphic_revision:asset.revision,expected_source_version_id:asset.current_source_version_id,name:asset.name,...(jobId?{job_id:jobId}:{})});}
        function openLocalEditor(){const asset=detail?.graphic,current=currentVersion(selectedVersion);if(!asset||!current||!asset.current_source_version_id)return;localEditor?.open({graphic_id:asset.id,version_id:current.id,expected_graphic_revision:asset.revision,expected_source_version_id:asset.current_source_version_id,name:asset.name});}
        function renderAiPresence(){
            const target=el('ai-presence');target.replaceChildren();
            for(const user of view.ScriptNekoPresence?.snapshot(projectId)||[]){
                if(user.kind!=='ai'||user.resource_kind!=='graphics'||!user.graphic_ids?.includes(selectedId))continue;
                const avatar=node('span','sn-graphics-ai-avatar');avatar.title=tr('aiPresence',{name:user.name});avatar.setAttribute('role','img');avatar.setAttribute('aria-label',avatar.title);
                if(view.ScriptNekoAiRoleAvatar)avatar.append(view.ScriptNekoAiRoleAvatar.create(document,user.role||'coordinator'));else avatar.textContent='AI';target.append(avatar);
            }
            target.hidden=!target.childElementCount;
        }
        /** @param {string} name */
        function selectTab(name){
            const disclosure=name==='versions'||name==='tasks'?name:null;
            if(disclosure)name='details';
            if(!['translation','comparison','comments','details'].includes(name))return;
            const wasComparison=section==='comparison';section=name;
            const expanded=name==='comments'||name==='details',workspace=el('workspace-content');
            workspace.dataset.resourceTab=name;
            el('quick-actions').hidden=expanded;el('latest-comments-panel').hidden=expanded;
            const side=el('detail-view').querySelector('.sn-graphics-side-column');
            if(side instanceof view.HTMLElement)side.dataset.expanded=String(expanded);
            document.querySelectorAll('[data-graphics-tab][role="tab"]').forEach(control=>{if(control instanceof view.HTMLElement){const selected=control.dataset.graphicsTab===name;control.setAttribute('aria-selected',String(selected));control.tabIndex=selected?0:-1;}});
            for(const pane of ['translation','comparison','comments','details'])el(pane+'-pane').hidden=pane!==name;
            if(disclosure){const pane=el(disclosure+'-pane');if(pane instanceof view.HTMLDetailsElement)pane.open=true;}
            if(name==='comparison')previewMode='compare';else if(wasComparison)previewMode='version';
            renderPreview();fitWorkspace();
        }
        /** @param {string} id @param {boolean} [historyChange] @param {string} [requestedVersion] @param {boolean} [preserveFullscreen] */
        async function openGraphic(id,historyChange=true,requestedVersion='',preserveFullscreen=false){
            if(!identity(id)||!active||writing)return false;
            closeAdvancedFilters();
            if(detail)saveDraft();if(!preserveFullscreen)closeFullscreen();
            el('list-view').hidden=true;el('detail-view').hidden=false;
            const loaded=await loadDetail(true,id,requestedVersion,id===selectedId?selectedLocale:targetLocale);
            if(loaded&&historyChange){
                const url=new URL(view.location.href),hash=new URLSearchParams(url.hash.slice(1));
                hash.set('tab','graphics');hash.set('graphic',id);hash.delete('version');
                url.hash=hash.toString();view.history.pushState(null,'',url);
            }
            return loaded;
        }
        function resetDirtyFields(){
            draftBases.clear();
            metadataDirty=localizationDirty=commentDirty=false;
            metadataFields.clear();localizationFields.clear();metadataRevision=localizationRevision=null;localizationSource=null;
        }
        /** Read into local variables, then publish the complete selection in one render.
         * The previous graphic remains visible, with editing locked, while requests are pending.
         * @param {boolean} [restore] @param {string} [id] @param {string} [requestedVersion] @param {string} [chosen]
         * @param {boolean} [background] */
        async function loadDetail(restore=false,id=selectedId,requestedVersion=selectedVersion,chosen=selectedLocale,background=false){
            if(!active||!id||disposed)return false;
            const ticket=++generation;detailLoading=true;
            // A live refresh of this graphic may race its save acknowledgement.
            // Keep the original confirmation timer. Errors still replace it.
            if(!background||statusKind!=='success')message('loading');
            controls();
            try{
                const reads=await Promise.all([
                    api.request(base+'/'+id+'?locale='+encodeURIComponent(chosen)),
                    api.request(base+'/'+id+'/versions?limit=100&offset=0'),
                    api.request(base+'/'+id+'/comments?limit=30&offset=0'),
                    api.request(base+'/'+id+'/tasks'),api.request(base+'/'+id+'/activity?limit=30&offset=0'),
                    api.request(base+'/'+id+'/neighbors?'+listingQuery())
                ]);
                if(!active||disposed||ticket!==generation)return false;
                let [asset,versionsResponse,commentsResponse,tasksResponse,activityResponse,navigation]=reads;
                if(!object(versionsResponse)||!Array.isArray(versionsResponse.versions)||!versionsResponse.versions.every(version)||
                    !object(commentsResponse)||!Array.isArray(commentsResponse.comments)||!commentsResponse.comments.every(comment)||!integer(commentsResponse.total)||
                    !object(tasksResponse)||!Array.isArray(tasksResponse.tasks)||!object(activityResponse)||!Array.isArray(activityResponse.activity))throw invalid('Invalid graphic resources');
                const requested=versionsResponse.versions.find(item=>item.id===requestedVersion);
                if(requested?.kind==='localized'&&requested.locale!==chosen){
                    chosen=requested.locale;asset=await api.request(base+'/'+id+'?locale='+encodeURIComponent(chosen));
                    if(!active||disposed||ticket!==generation)return false;
                }
                if(!object(asset)||asset.success!==true||asset.project_id!==projectId||asset.locale!==chosen||!graphic(asset.graphic)||asset.graphic.id!==id||
                    !capabilities(asset.capabilities)||!Array.isArray(asset.members)||!asset.members.every(member)||!Array.isArray(asset.localizations)||!asset.localizations.every(localization))throw invalid('Invalid graphic details');
                if(!object(navigation)||navigation.success!==true||navigation.project_id!==projectId||navigation.graphic_id!==id||!integer(navigation.total)||
                    (navigation.position!==null&&(!integer(navigation.position)||navigation.position<1||navigation.position>navigation.total))||
                    (navigation.previous_id!==null&&!identity(navigation.previous_id))||(navigation.next_id!==null&&!identity(navigation.next_id)))throw invalid('Invalid graphics navigation');
                let latest=commentsResponse.comments.slice(-latestCommentLimit);
                if(commentsResponse.total>commentsResponse.comments.length){
                    const result=await api.request(base+'/'+id+'/comments?limit='+latestCommentLimit+'&offset='+Math.max(0,commentsResponse.total-latestCommentLimit));
                    if(!active||disposed||ticket!==generation)return false;
                    if(!object(result)||!Array.isArray(result.comments)||!result.comments.every(comment))throw invalid('Invalid latest comments');
                    latest=result.comments;
                }
                if(selectedId!==id||selectedLocale!==chosen){resetDirtyFields();disposePreviews();}
                selectedId=id;selectedLocale=chosen;
                neighbors=/** @type {import('../docs/project-graphics').GraphicNeighbors} */(/** @type {unknown} */(navigation));
                detail=/** @type {import('../docs/project-graphics').GraphicDetail} */(/** @type {unknown} */(asset));
                versions=versionsResponse.versions;comments=commentsResponse.comments;commentsTotal=commentsResponse.total;latestComments=latest;
                tasks=/** @type {import('../docs/project-graphics').GraphicTask[]} */(tasksResponse.tasks);
                history=/** @type {import('../docs/project-graphics').GraphicActivity[]} */(activityResponse.activity);
                selectedVersion=requested?.id||detail.graphic.localization?.current_version_id||detail.graphic.current_source_version_id||'';
                detailLoading=false;
                if(!pending()&&(!background||statusKind!=='success'))message('');
                renderDetail(restore);return true;
            }catch(error){if(active&&ticket===generation)message(issue(error),'error');return false;}
            finally{if(ticket===generation){detailLoading=false;controls();if(refreshQueued){refreshQueued=false;refresh();}}}
        }
        /** @type {number|null} */
        let commentsLoading = null;
        async function moreComments(){
            if(detailLoading||!detail||comments.length>=commentsTotal||commentsLoading===generation)return;
            const id=detail.graphic.id,ticket=generation,offset=comments.length;
            commentsLoading=ticket;
            try{
                const result=await api.request(base+'/'+id+'/comments?limit=30&offset='+offset);
                if(!active||ticket!==generation||id!==selectedId||offset!==comments.length)return;
                if(!object(result)||!Array.isArray(result.comments)||!result.comments.every(comment)||!integer(result.total))throw invalid('Invalid comments page');
                comments=[...comments,...result.comments];commentsTotal=result.total;renderComments();
            }catch(error){
                if(active&&ticket===generation&&id===selectedId)message(issue(error),'error');
            }finally{
                if(commentsLoading===ticket)commentsLoading=null;
            }
        }
        /** @param {import('../docs/project-graphics').GraphicsCommand|undefined} command @param {File} [file] @param {string} [success] */
        async function mutate(command,file,success='saved'){
            if(writing||detailLoading||disposed)return null;
            const submitted=command||client.pending(),submittedAsset=submitted?.path.slice(base.length+1).split('/')[0];
            writing=true;controls();message('saving');
            try{
                const result=await client.run(command,file);
                if(result.graphic&&graphic(result.graphic)&&result.graphic.id===selectedId)detail=detail?{...detail,graphic:result.graphic}:detail;
                attemptFiles.delete(String(result.operation_id));
                if(submittedAsset===selectedId&&submitted?.path.endsWith('/comments')){commentDirty=false;field('comment-body').value='';}
                if(submitted?.path===base+'/'+selectedId){for(const id of metadataFields)draftBases.delete(id);metadataDirty=false;metadataFields.clear();metadataRevision=null;}
                // A status-only command must not discard unsaved text/notes.
                if(submittedAsset===selectedId&&submitted?.path===base+'/'+selectedId+'/localizations/'+selectedLocale
                    &&(Object.hasOwn(submitted.data,'target_text')||Object.hasOwn(submitted.data,'notes'))){
                    for(const id of localizationFields)draftBases.delete(id);
                    localizationDirty=false;localizationFields.clear();localizationRevision=null;localizationSource=null;
                }else if(submittedAsset===selectedId&&submitted?.path===base+'/'+selectedId+'/localizations/'+selectedLocale
                    &&Object.hasOwn(submitted.data,'status')&&localizationDirty
                    &&localizationRevision===submitted.data.expected_revision&&localizationSource===submitted.data.expected_source_version_id
                    &&graphic(result.graphic)&&result.graphic.current_source_version_id===localizationSource
                    &&result.graphic.localization?.locale===selectedLocale
                    &&result.graphic.localization.current_version_id===submitted.data.expected_version_id){
                    // Rebase only over our own acknowledged status change, not
                    // a later refresh that may contain somebody else's edits.
                    localizationRevision=result.graphic.localization.revision;
                }
                if(detail)saveDraft();
                if(active){
                    // Select an acknowledged upload in the first detail read. A
                    // queued live refresh then inherits the new version instead
                    // of resetting the preview to the previous selection.
                    const uploaded=submitted?.method==='POST'&&submitted.path===base+'/'+selectedId+'/versions'
                        &&version(result.version)&&result.version.graphic_id===selectedId
                        &&result.version.project_id===projectId?result.version:null;
                    const restore=!!uploaded&&uploaded.kind==='localized'&&uploaded.locale!==selectedLocale;
                    const read=selectedId?loadDetail(restore,selectedId,uploaded?.id??selectedVersion):loadList();
                    await Promise.all([loadTags(),read]);
                    message(success,'success');
                }
                return result;
            }catch(error){message(issue(error),'error');return null;}
            finally{writing=false;controls();if(active&&detail)renderReview();}
        }
        /** @param {string} next */
        async function changeStatus(next){
            const control=select('detail-status'),before=detail,option=Array.from(control.options).find(item=>item.value===next);
            if(!before||control.disabled||!option||option.disabled||!statuses.includes(next)){controls();return;}
            if(next===before.graphic.status)return;
            if(next==='approved'&&!await view.ScriptNekoDialogs.confirm(tr('statusApproveConfirm'),{tone:'warning'})){
                controls();return;
            }
            if(!active||detail!==before||writing||detailLoading||pending()){
                controls();return;
            }
            const current=before.graphic.localization;
            await mutate({path:base+'/'+before.graphic.id+'/localizations/'+selectedLocale,method:'PATCH',data:{
                operation_id:api.operationId(),status:next,expected_revision:current?.revision??0,
                expected_graphic_revision:before.graphic.revision,expected_source_version_id:before.graphic.current_source_version_id,
                expected_version_id:current?.current_version_id??null,expected_review_revision:current?.current_review_revision??null
            }},undefined,'statusSaved');
            controls();
        }
        /** @param {string[]} ids */async function assignTags(ids){if(!detail)return;await mutate({path:base+'/'+detail.graphic.id+'/tags',method:'PATCH',data:{operation_id:api.operationId(),expected_revision:detail.graphic.tag_revision,tag_ids:ids}},undefined,'tagsSaved');}
        /** @param {'approved'|'changes_requested'} state @param {string} [reason] */async function review(state,reason=''){const item=currentVersion(selectedVersion),before=detail;if(!item||!before||detailLoading)return;if(state==='changes_requested'&&!reason.trim()){message('reviewReasonRequired','error');document.getElementById('graphics-review-reason')?.focus();return;}if(state==='approved'&&!await view.ScriptNekoDialogs.confirm(tr('approveConfirm'),{tone:'warning'}))return;if(!active||detail!==before||writing)return;await mutate({path:base+'/'+before.graphic.id+'/versions/'+item.id+'/review',method:'POST',data:{operation_id:api.operationId(),expected_revision:item.review_revision,expected_source_version_id:before.graphic.current_source_version_id,state,reason}},undefined,'reviewSaved');}
        async function deleteVersion(){
            const before=detail,item=currentVersion(selectedVersion);
            if(!before||!item||item.kind==='source'||writing||detailLoading||pending()||!before.capabilities.can_edit
                ||item.review_state==='approved'&&!before.capabilities.can_review)return;
            if(!await view.ScriptNekoDialogs.confirm(tr('deleteVersionConfirm'),{tone:'danger'}))return;
            if(!active||detail!==before||selectedVersion!==item.id||writing||detailLoading||pending())return;
            const localized=before.localizations.find(value=>value.locale===item.locale);
            await mutate({path:base+'/'+before.graphic.id+'/versions/'+item.id+'/delete',method:'POST',data:{
                operation_id:api.operationId(),expected_revision:before.graphic.revision,
                expected_review_revision:item.review_revision,expected_localization_revision:localized?.revision??0
            }},undefined,'versionDeleted');
        }
        function renderQueue(){const list=el('import-queue');list.replaceChildren();for(const item of queue){const row=node('div','sn-graphics-import-item');row.dataset.state=item.state;row.append(node('strong','',item.file.name),node('small','',size(item.file.size)),node('span','',tr('upload.'+item.state)));list.append(row);}}
        async function uploadQueue(){if(importing||writing||pending()||!queue.length)return;importing=true;controls();try{for(const item of queue){if(item.state!=='queued')continue;item.state='uploading';renderQueue();const descriptor=await client.describeFile(item.file),command={path:base,method:/** @type {'POST'} */('POST'),data:{operation_id:item.operation_id,name:item.file.name},file:descriptor};attemptFiles.set(item.operation_id,item.file);const response=await mutate(command,item.file,'imported');if(response)item.state='complete';else{const saved=pending();item.state=saved?'uncertain':'failed';if(saved)break;}renderQueue();}if(queue.every(item=>item.state==='complete'))dialog('import-dialog').close();}catch(error){message(issue(error),'error');const current=queue.find(item=>item.state==='uploading');if(current)current.state='failed';renderQueue();}finally{importing=false;controls();}}
        /** @param {File} file @param {'source'|'localized'} kind @param {string} chosenLocale */
        async function saveVersion(file,kind,chosenLocale){
            if(!detail||writing||detailLoading||pending())return;
            const item=detail.graphic;writing=true;controls();let descriptor;
            try{descriptor=await client.describeFile(file);}catch(error){message(issue(error),'error');return;}
            finally{writing=false;controls();}
            if(!active||selectedId!==item.id)return;
            const data={operation_id:api.operationId(),expected_revision:item.revision,kind,locale:kind==='source'?sourceLocale:chosenLocale,...(kind==='localized'?{source_version_id:item.current_source_version_id}:{})};
            attemptFiles.set(data.operation_id,file);
            const result=await mutate({path:base+'/'+item.id+'/versions',method:'POST',data,file:descriptor},file,'versionSaved');
            if(result){
                inlineFiles.delete(item.id);renderInlineUpload();
                if(dialog('version-dialog').open)dialog('version-dialog').close();
                if(selectedId===item.id&&version(result.version))selectTab('translation');
            }
        }
        async function uploadVersion(){const file=input('version-file').files?.[0];if(file)await saveVersion(file,uploadKind,select('version-locale').value);}
        async function uploadInlineVersion(){const file=inlineFiles.get(selectedId);if(file)await saveVersion(file,'localized',targetLocale);}
        /** @param {'source'|'localized'} kind */function versionForm(kind){if(!detail||writing||detailLoading||pending())return;uploadKind=kind;pickers.get('version-locale')?.setValue(selectedLocale);input('version-file').value='';el('version-title').textContent=tr(kind==='source'?'uploadSource':'uploadVersion');el('version-locale-field').hidden=kind==='source';dialog('version-dialog').showModal();}
        function paintSelection(){const count=selectedGraphics.size;el('selection-count').textContent=count?tr('selectedCount',{count}):'';el('clear-selection').hidden=count===0;const rows=listing?.graphics||[],selected=rows.filter(item=>selectedGraphics.has(item.id)).length;input('select-page').checked=rows.length>0&&selected===rows.length;input('select-page').indeterminate=selected>0&&selected<rows.length;input('select-page').disabled=!rows.length;}
        function paintTaskForm(){const existing=select('task-action').value==='existing';el('task-new-fields').hidden=existing;el('task-existing-fields').hidden=!existing;input('task-name').required=!existing;/** @type {HTMLButtonElement} */(el('task-submit')).disabled=writing||detailLoading||!!pending()||(existing&&!existingTaskId);el('task-submit').textContent=tr(existing?'linkExisting':'createTask');el('task-selected').textContent=existingTaskId?tr('selectedTask',{title:existingTaskTitle}):tr('chooseTask');}
        /** @param {string|null} [commentId] */function openTaskForm(commentId=null){if(!detail)return;existingTaskId=0;existingTaskTitle='';taskOffset=0;taskChoices=[];input('task-search').value='';select('task-action').value='new';dialog('task-dialog').dataset.commentId=commentId||'';field('task-name').value=tr('taskDefault',{name:detail.graphic.name});field('task-body').value=detail.graphic.description;dialog('task-dialog').showModal();paintTaskForm();}
        async function findTasks(){if(!active||!dialog('task-dialog').open||select('task-action').value!=='existing')return;const ticket=++taskTicket,id=selectedId;el('task-results').setAttribute('aria-busy','true');try{const query=new URLSearchParams({limit:'20',offset:String(taskOffset),status:'all',category:'all',q:input('task-search').value.trim()});const result=await api.request('/api/v1/projects/'+projectId+'/tasks?'+query);if(!active||ticket!==taskTicket||id!==selectedId||!dialog('task-dialog').open)return;if(!object(result)||result.success!==true||!Array.isArray(result.tasks)||!integer(result.total)||result.limit!==20||result.offset!==taskOffset||result.tasks.length>20||!result.tasks.every(item=>object(item)&&integer(item.id)&&item.id>0&&text(item.title)&&['todo','in_progress','resolved'].includes(String(item.status))))throw invalid('Invalid task choices');taskChoices=/** @type {import('../docs/project-graphics').GraphicsTaskChoice[]} */(result.tasks);taskTotal=result.total;renderTaskChoices();}catch(error){if(ticket===taskTicket){el('task-results').replaceChildren(node('p','sn-graphics-empty',tr(issue(error))));el('task-pagination').replaceChildren();}}finally{if(ticket===taskTicket)el('task-results').setAttribute('aria-busy','false');}}
        function renderTaskChoices(){const list=el('task-results');list.replaceChildren();if(!taskChoices.length)list.append(node('p','sn-graphics-empty',tr('noTaskMatches')));for(const item of taskChoices){const choose=button('','sn-graphics-task-choice');choose.setAttribute('aria-pressed',String(item.id===existingTaskId));choose.append(node('strong','',item.title),node('small','','#'+item.id+' · '+t('v3.tasks.'+({todo:'toDo',in_progress:'inProgress',resolved:'resolved'}[item.status]||'toDo'))));choose.addEventListener('click',()=>{existingTaskId=item.id;existingTaskTitle=item.title;renderTaskChoices();paintTaskForm();});list.append(choose);}const pages=el('task-pagination');pages.replaceChildren();if(taskTotal>20){const previous=button(tr('previous')),next=button(tr('next'));previous.disabled=taskOffset===0;next.disabled=taskOffset+taskChoices.length>=taskTotal;previous.addEventListener('click',()=>{taskOffset=Math.max(0,taskOffset-20);void findTasks();});next.addEventListener('click',()=>{taskOffset+=20;void findTasks();});pages.append(previous,node('span','',tr('page',{page:Math.floor(taskOffset/20)+1,pages:Math.ceil(taskTotal/20)})),next);}}
        async function createTask(){if(!detail||writing||detailLoading||pending())return;const existing=select('task-action').value==='existing';if(existing&&!existingTaskId)return;const related=dialog('task-dialog').dataset.commentId||null;const data={operation_id:api.operationId(),version_id:input('task-version').checked?selectedVersion:null,comment_id:related,...(existing?{task_id:existingTaskId}:{task:{title:field('task-name').value,body:field('task-body').value,category:'other',assigned_to:detail.graphic.assigned_to,assign_everyone:detail.graphic.assigned_to===null,priority:'normal'}})};const result=await mutate({path:base+'/'+detail.graphic.id+'/tasks',method:'POST',data},undefined,'taskSaved');if(result){dialog('task-dialog').close();selectTab('tasks');}}
        function paintExportForm(){const scope=select('export-scope').value,approved=select('export-mode').value==='approved';el('export-language-field').hidden=!approved;el('export-originals-field').hidden=!approved;const options=Array.from(select('export-scope').options);for(const option of options)option.disabled=option.value==='selected'?!selectedGraphics.size:option.value==='current'?!detail:false;el('export-count').textContent=scope==='selected'?tr('selectedCount',{count:selectedGraphics.size}):scope==='current'?detail?.graphic.name||'':tr('exportAllHint');/** @type {HTMLButtonElement} */(el('export-submit')).disabled=exporting||(scope==='selected'&&!selectedGraphics.size)||(scope==='current'&&!detail);}
        /** @param {boolean} [current] */function openExportForm(current=false){if(exporting||!active)return;select('export-scope').value=current?'current':selectedGraphics.size?'selected':'all';select('export-mode').value='approved';input('export-originals').checked=false;pickers.get('export-locale')?.setValue(selectedLocale);paintExportForm();dialog('export-dialog').showModal();}
        async function exportGraphics(){if(exporting||!active)return;const scope=select('export-scope').value,graphicIds=scope==='selected'?Array.from(selectedGraphics):scope==='current'&&detail?[detail.graphic.id]:[];if(scope!=='all'&&!graphicIds.length)return;const deliveryLocale=select('export-locale').value,mode=select('export-mode').value,includeOriginals=mode==='approved'&&input('export-originals').checked;exporting=true;controls();message('exporting');try{const response=await api.raw(base+'/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({locale:deliveryLocale,graphic_ids:graphicIds,mode,include_originals:includeOriginals}),redirect:'error'});if(!response.ok){let error;try{error=await response.json();}catch{}throw Object.assign(new Error('Graphics export failed'),{code:object(error)?error.code:'http_error',uncertain:false,safeMessage:object(error)&&text(error.error)&&error.error.length<=1000?error.error:''});}if(!(response.headers.get('Content-Type')||'').includes('application/zip'))throw invalid('Invalid graphics delivery archive');const blob=await response.blob(),url=view.URL.createObjectURL(blob),link=node('a');link.href=url;link.download='graphics-'+deliveryLocale+'_scriptneko.zip';link.hidden=true;document.body.append(link);link.click();link.remove();view.setTimeout(()=>view.URL.revokeObjectURL(url),60000);dialog('export-dialog').close();const missing=Number(response.headers.get('X-ScriptNeko-Graphics-Missing')||'0');if(Number.isSafeInteger(missing)&&missing>0)message('exportMissing','warning',{count:missing});else message('exported','success');}catch(error){if(object(error)&&text(error.safeMessage)&&error.safeMessage)message('exportProblem','error',{reason:error.safeMessage});else message(issue(error),'error');}finally{exporting=false;controls();}}
        function showList(){if(detail)saveDraft();selectedId='';detail=null;++generation;detailLoading=false;refreshQueued=false;selectedLocale=targetLocale;disposePreviews();el('detail-view').hidden=true;el('list-view').hidden=false;const url=new URL(view.location.href),hash=new URLSearchParams(url.hash.slice(1));hash.delete('graphic');hash.delete('version');url.hash=hash.toString();view.history.pushState(null,'',url);void loadList();}
        for(const [name,role]of /** @type {Array<[string,'source'|'target']>} */([['version-locale','target'],['export-locale','target']])){select(name).value=role==='source'?sourceLocale:targetLocale;pickers.set(name,view.ScriptNekoLanguagePicker.mount(select(name),{role}));}
        listeners.push(references.bind(el('workspace-content')));
        const commentComposer=references.mountComposer({container:el('comment-tools'),input:/** @type {HTMLTextAreaElement} */(field('comment-body'))});
        listen(el('previous'),'click',()=>void navigateGraphic(-1));listen(el('next'),'click',()=>void navigateGraphic(1));
        listen(el('inline-version-form'),'submit',event=>{event.preventDefault();void uploadInlineVersion();});
        listen(input('inline-version-file'),'change',()=>{const file=input('inline-version-file').files?.[0];if(file)inlineFiles.set(selectedId,file);else inlineFiles.delete(selectedId);renderInlineUpload();controls();});
        const drop=el('inline-version-drop');
        listen(drop,'dragover',event=>{event.preventDefault();drop.classList.add('is-dragging');});
        listen(drop,'dragleave',()=>drop.classList.remove('is-dragging'));
        listen(drop,'drop',event=>{
            event.preventDefault();drop.classList.remove('is-dragging');
            const files=/** @type {DragEvent} */(event).dataTransfer?.files;
            if(input('inline-version-file').disabled||!files?.length)return;
            if(files.length!==1){message('oneEditedFile','error');return;}
            inlineFiles.set(selectedId,files[0]);renderInlineUpload();controls();
        });
        for(const name of ['source','version']){
            const viewport=el(name+'-viewport');
            listen(viewport,'pointerdown',event=>{const pointer=/** @type {PointerEvent} */(event);imagePointers.set(name,{x:pointer.clientX,y:pointer.clientY,onImage:event.target===el(name+'-image'),dragged:false});},{capture:true});
            listen(viewport,'pointermove',event=>{const pointer=/** @type {PointerEvent} */(event),start=imagePointers.get(name);if(start&&Math.hypot(pointer.clientX-start.x,pointer.clientY-start.y)>=5)start.dragged=true;},{capture:true});
            listen(viewport,'pointercancel',()=>imagePointers.delete(name));
            listen(viewport,'click',event=>{const mouse=/** @type {MouseEvent} */(event),start=imagePointers.get(name);imagePointers.delete(name);if(start?.onImage&&!start.dragged&&Math.hypot(mouse.clientX-start.x,mouse.clientY-start.y)<5)openFullscreen(/** @type {'source'|'version'} */(name));});
        }
        listen(el('fullscreen-close'),'click',closeFullscreen);
        listen(dialog('fullscreen-dialog'),'close',()=>{if(!dialog('fullscreen-dialog').open)closeFullscreen();});
        listen(document,'keydown',event=>{
            if(!(event instanceof view.KeyboardEvent)||event.defaultPrevented||event.isComposing||event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||!active||!detail||el('detail-view').hidden)return;
            const statusShortcut=/^[1-5]$/.test(event.key);
            if(!statusShortcut&&event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;
            const target=event.target;
            if(target instanceof view.Element&&target.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="tablist"]'))return;
            const lightbox=dialog('fullscreen-dialog');
            if(Array.from(document.querySelectorAll('dialog[open]')).some(box=>box!==lightbox))return;
            if(target instanceof view.Element&&target.closest('dialog')&&!lightbox.open)return;
            if(statusShortcut){
                if(event.repeat)return;
                event.preventDefault();void changeStatus(statuses[Number(event.key)-1]);return;
            }
            event.preventDefault();void navigateGraphic(event.key==='ArrowLeft'?-1:1);
        });
        listen(view,'resize',()=>{sizeAdvancedFilters();if(active&&detail){renderPreview();scheduleLayout();}if(active&&listing&&!el('list-view').hidden)renderPagination();});
        listen(el('filter-form'),'submit',event=>{event.preventDefault();cancelSearch();closeAdvancedFilters();offset=0;void loadList();});
        listen(el('clear-filters'),'click',()=>{
            input('search').value='';input('tag').value='';select('status').value='all';select('assignee').value='all';select('archived').value='false';select('sort').value='updated';
            cancelSearch();closeAdvancedFilters(true);offset=0;void loadList();
        });
        listen(el('filter-form'),'click',event=>{
            if(!(event.target instanceof view.Element))return;
            const quick=event.target.closest('[data-graphics-status]');
            if(quick instanceof view.HTMLButtonElement){cancelSearch();select('status').value=quick.dataset.graphicsStatus||'all';closeAdvancedFilters(true);offset=0;void loadList();}
        });
        listen(input('search'),'input',()=>{cancelSearch();searchTimer=view.setTimeout(()=>{searchTimer=null;offset=0;void loadList();},350);});
        for(const name of ['status','assignee','sort','archived'])listen(select(name),'change',()=>{cancelSearch();offset=0;void loadList();});
        listen(select('page-size'),'change',()=>{
            const next=Number(select('page-size').value);
            if(!pageSizes.includes(next)){select('page-size').value=String(pageSize);return;}
            if(next===pageSize)return;
            cancelSearch();pageSize=next;offset=0;el('pagination').replaceChildren();void loadList();
        });
        listen(el('back'),'click',showList);
        listen(el('import'),'click',()=>{closeFileMenu(true);openImport();});
        listen(input('import-files'),'change',()=>queueImport(Array.from(input('import-files').files||[])));
        listen(el('import-form'),'submit',event=>{event.preventDefault();void uploadQueue();});
        listen(el('delete-version'),'click',()=>void deleteVersion());listen(el('upload-source'),'click',()=>versionForm('source'));
        listen(el('version-form'),'submit',event=>{event.preventDefault();void uploadVersion();});
        listen(el('new-task'),'click',()=>openTaskForm());listen(el('task-form'),'submit',event=>{event.preventDefault();void createTask();});
        listen(select('version-select'),'change',()=>void chooseVersion(select('version-select').value));
        listen(el('comments-more'),'click',()=>void moreComments());
        listen(el('comment-form'),'submit',event=>{event.preventDefault();if(detail)void mutate({path:base+'/'+detail.graphic.id+'/comments',method:'POST',data:{operation_id:api.operationId(),body:field('comment-body').value,version_id:input('comment-version').checked?selectedVersion:null}},undefined,'commentSaved');});
        listen(el('metadata-form'),'submit',event=>{event.preventDefault();if(detail&&metadataFields.size&&!mergeDialog)void mutate({path:base+'/'+detail.graphic.id,method:'PATCH',data:{operation_id:api.operationId(),expected_revision:metadataRevision??detail.graphic.revision,...Object.fromEntries(Object.entries(metadataNames).filter(([id])=>metadataFields.has(id)).map(([id,name])=>[name,id==='detail-assignee'?(field(id).value?Number(field(id).value):null):field(id).value]))}},undefined,'detailsSaved');});
        listen(el('localization-disclosure'),'toggle',()=>{
            if(el('localization-disclosure').hasAttribute('open'))el('localization-form').scrollIntoView({block:'nearest'});
        });
        listen(el('localization-form'),'submit',event=>{event.preventDefault();if(detail&&localizationFields.size&&!mergeDialog)void mutate({path:base+'/'+detail.graphic.id+'/localizations/'+selectedLocale,method:'PATCH',data:{operation_id:api.operationId(),expected_revision:localizationRevision??detail.graphic.localization?.revision??0,expected_source_version_id:localizationSource??detail.graphic.current_source_version_id,...(localizationFields.has('target-text')?{target_text:field('target-text').value}:{}),...(localizationFields.has('localization-notes')?{notes:field('localization-notes').value}:{})}},undefined,'textSaved');});
        for(const name of ['detail-status','fullscreen-status'])listen(select(name),'change',()=>void changeStatus(select(name).value));
        for(const name of ['status-shortcuts','fullscreen-status-shortcuts'])listen(el(name),'click',event=>{
            if(!(event.target instanceof view.Element))return;
            const control=event.target.closest('[data-graphics-set-status]');
            if(control instanceof view.HTMLButtonElement&&!control.disabled)void changeStatus(control.dataset.graphicsSetStatus||'');
        });
        for(const [name,kind]of [['metadata-form','metadata'],['localization-form','localization'],['comment-form','comment']])listen(el(name),'input',event=>{
            if(!detail||!(event.target instanceof view.HTMLElement))return;
            const id=event.target.id.replace(/^graphics-/,'');
            if(kind==='comment')commentDirty=true;
            else{
                const values=formValues(detail.graphic);
                if(!Object.hasOwn(values,id))return;
                if(!metadataFields.has(id)&&!localizationFields.has(id))draftBases.set(id,values[id]);
                if(kind==='metadata'){
                    metadataRevision??=detail.graphic.revision;metadataDirty=true;metadataFields.add(id);
                }else{
                    localizationRevision??=detail.graphic.localization?.revision??0;
                    localizationSource??=detail.graphic.current_source_version_id;localizationDirty=true;localizationFields.add(id);
                }
            }
            saveDraft();
        });
        listen(el('tags-form'),'submit',async event=>{event.preventDefault();if(!detail||writing||detailLoading||pending())return;const name=input('tags-input').value.trim();if(!name)return;let selected=tags.find(item=>item.name.toLocaleLowerCase()===name.toLocaleLowerCase());if(!selected){const result=await mutate({path:base+'/tags',method:'POST',data:{operation_id:api.operationId(),name,color:'purple'}},undefined,'tagsSaved');if(result?.tag&&tag(result.tag))selected=result.tag;}if(selected&&detail){await assignTags([...new Set([...detail.graphic.tags.map(item=>item.id),selected.id])]);input('tags-input').value='';}});
        listen(el('archive'),'click',async()=>{const before=detail;if(!before||!await view.ScriptNekoDialogs.confirm(tr(before.graphic.archived?'restoreConfirm':'archiveConfirm'),{tone:'warning'})||detail!==before||!active)return;await mutate({path:base+'/'+before.graphic.id+'/archive',method:'POST',data:{operation_id:api.operationId(),expected_revision:before.graphic.revision,archived:!before.graphic.archived}},undefined,'saved');});
        listen(el('export'),'click',()=>{closeFileMenu(true);openExportForm();});listen(el('detail-export'),'click',()=>openExportForm(true));listen(el('export-form'),'submit',event=>{event.preventDefault();void exportGraphics();});for(const name of ['export-scope','export-mode'])listen(select(name),'change',paintExportForm);
        listen(input('select-page'),'change',()=>{for(const item of listing?.graphics||[])if(input('select-page').checked)selectedGraphics.add(item.id);else selectedGraphics.delete(item.id);renderList();});listen(el('clear-selection'),'click',()=>{selectedGraphics.clear();renderList();});
        listen(select('task-action'),'change',()=>{paintTaskForm();if(select('task-action').value==='existing')void findTasks();else ++taskTicket;});listen(input('task-search'),'input',()=>{if(taskSearchTimer!==null)view.clearTimeout(taskSearchTimer);taskSearchTimer=view.setTimeout(()=>{taskSearchTimer=null;taskOffset=0;void findTasks();},300);});listen(dialog('task-dialog'),'close',()=>{++taskTicket;if(taskSearchTimer!==null)view.clearTimeout(taskSearchTimer);taskSearchTimer=null;});
        listen(el('ai-image'),'click',()=>{const chosen=currentVersion(selectedVersion);if(chosen&&detail)document.dispatchEvent(new view.CustomEvent('editor:assistant-graphic-image',{detail:{graphicId:detail.graphic.id,versionId:chosen.id,name:detail.graphic.name}}));});
        listen(view,'ai-assistant:enabled',()=>view.setTimeout(controls,0));
        listen(document,'v3:graphics-changed',refresh);
        listen(el('image-ai'),'click',()=>openImageEditor());
        listen(el('local-editor'),'click',openLocalEditor);
        listen(document,'project-presence:changed',event=>{if(event instanceof view.CustomEvent&&event.detail?.project_id===projectId&&active)renderAiPresence();});
        listen(el('retry'),'click',async()=>{const saved=pending();if(!saved||saved==='invalid')return;const result=await mutate(undefined,attemptFiles.get(String(saved.data.operation_id)),'saved');if(result){const queued=queue.find(item=>item.operation_id===result.operation_id);if(queued){queued.state='complete';renderQueue();void uploadQueue();}}});
        listen(el('reload'),'click',()=>void reloadDraft());
        listen(el('workspace-content'),'click',event=>{if(!(event.target instanceof view.Element))return;const close=event.target.closest('[data-graphics-dialog-close]');if(close)close.closest('dialog')?.close();const tab=event.target.closest('[data-graphics-tab]');if(tab instanceof view.HTMLElement)selectTab(tab.dataset.graphicsTab||'comments');const full=event.target.closest('[data-graphics-fullscreen]');if(full instanceof view.HTMLElement)openFullscreen(full.dataset.graphicsFullscreen==='source'?'source':'version');const preview=event.target.closest('[data-graphics-preview]');if(preview instanceof view.HTMLElement){previewMode=preview.dataset.graphicsPreview||'version';renderPreview();}const mode=event.target.closest('[data-graphics-view]');if(mode instanceof view.HTMLElement)changeView(mode.dataset.graphicsView);});
        const tabControls=el('detail-view').querySelector('[role="tablist"]');if(tabControls)listen(tabControls,'keydown',event=>{if(!(event instanceof view.KeyboardEvent)||!(event.target instanceof view.HTMLButtonElement))return;const tabs=Array.from(tabControls.querySelectorAll('button')),index=tabs.indexOf(event.target);let destination=index;if(event.key==='ArrowRight')destination=(index+1)%tabs.length;else if(event.key==='ArrowLeft')destination=(index+tabs.length-1)%tabs.length;else if(event.key==='Home')destination=0;else if(event.key==='End')destination=tabs.length-1;else return;event.preventDefault();selectTab(tabs[destination].dataset.graphicsTab||'comments');tabs[destination].focus();});
        listen(document,'i18n:changed',()=>{if(listing){if(!detail)memberOptions(listing.members);renderList();}if(detail)renderDetail();renderQueue();message(statusKey,statusKind,statusValues);});
        listen(document,'project:graphics-enabled-changed',event=>{if(!disposed&&!authorityStale&&event instanceof view.CustomEvent&&event.detail?.project_id===projectId&&typeof event.detail?.enabled==='boolean'&&typeof event.detail?.revision==='string'&&/^[a-f0-9]{64}$/.test(event.detail.revision)){allowed=event.detail.enabled;if(!allowed)suspend();else if(document.documentElement.dataset.v3Tab==='graphics')open();}});
        listen(document,'module-access:stale',event=>{if(event instanceof view.CustomEvent&&event.detail?.project_id===projectId){authorityStale=true;allowed=false;suspend();}});
        listen(view,'graphics:changed',event=>{if(event instanceof view.CustomEvent&&event.detail?.project_id===projectId)refresh();});
        listen(view,'popstate',()=>{if(!active)return;const hash=new URLSearchParams(view.location.hash.slice(1)),id=hash.get('graphic');if(hash.get('tab')==='graphics'){if(identity(id)&&(id!==selectedId||detailLoading))void openGraphic(id,false,hash.get('version')||'');else if(!id){++generation;detailLoading=false;selectedId='';detail=null;el('detail-view').hidden=true;el('list-view').hidden=false;void loadList();}}});
        listen(view,'beforeunload',event=>{if(writing||pending()||queue.some(item=>item.state==='queued'||item.state==='uploading')){event.preventDefault();/** @type {BeforeUnloadEvent} */(event).returnValue='';}});
        function refresh(){if(!active||disposed)return;if(detailLoading){refreshQueued=true;return;}if(metadataDirty||localizationDirty||el('comments-list').querySelector('.sn-graphics-comment-edit')){message('remoteChange','warning');controls();return;}void loadTags();if(selectedId)void loadDetail(false,selectedId,selectedVersion,selectedLocale,true);else void loadList();}
        function open(){
            if(active||disposed||!allowed)return;
            active=true;
            const hash=new URLSearchParams(view.location.hash.slice(1)),id=hash.get('graphic'),ticket=++generation;
            // Restore the selected detail before allowing a pending write to
            // replay; otherwise its refresh can replace the intended detail.
            detailLoading=identity(id);observeLayout();controls();message(statusKey,statusKind,statusValues);
            void loadTags().then(()=>{
                if(!active||ticket!==generation)return;
                if(identity(id))void openGraphic(id,false,hash.get('version')||'');
                else{el('detail-view').hidden=true;el('list-view').hidden=false;void loadList();}
            });
        }
        function suspend(){
            mergeDialog?.close();
            if(detail)saveDraft();active=false;detailLoading=false;refreshQueued=false;closeFileMenu();closeAdvancedFilters();imageEditor?.close();localEditor?.close();nativePreview?.close();references.close();layoutObserver.disconnect();
            if(layoutFrame)view.cancelAnimationFrame(layoutFrame);layoutFrame=0;++generation;++listGeneration;
            cancelSearch();
            if(messageTimer!==null)view.clearTimeout(messageTimer);messageTimer=null;
            ++taskTicket;if(taskSearchTimer!==null)view.clearTimeout(taskSearchTimer);taskSearchTimer=null;closeFullscreen();
            for(const name of ['import','version','task','export'])if(dialog(name+'-dialog').open)dialog(name+'-dialog').close();disposePreviews();
        }
        function dispose(){if(disposed)return;suspend();disposed=true;imageEditor?.dispose();localEditor?.dispose();nativePreview?.dispose();commentComposer.dispose();references.dispose();for(const composer of editComposers.splice(0))composer.dispose();for(const off of listeners.splice(0))off();for(const picker of pickers.values())picker.dispose();}
        function scopeSnapshot(){const query=listingQuery();query.delete('locale');return {graphic_ids:Array.from(selectedGraphics).sort(),filters:Object.fromEntries(query.entries())};}
        function navigationReady(){return !writing&&!pending()&&!metadataDirty&&!localizationDirty&&!commentDirty&&!el('comments-list').querySelector('.sn-graphics-comment-edit');}
        /** @param {string} graphicId */
        async function navigate(graphicId){if(!allowed||disposed||!navigationReady())return false;if(!active)open();return await openGraphic(graphicId)===true;}
        controls();return Object.freeze({open,suspend,refresh,dispose,scopeSnapshot,navigationReady,navigate});
    }
    /** @type {import('../docs/project-graphics').GraphicsController|null} */let instance=null;
    function init(){
        if(instance)return instance;
        const document=root.document;if(!document?.getElementById('graphics-workspace-content')||!root.scriptNekoApi)return null;
        const bootstrap=document.getElementById('scriptneko-editor-bootstrap');if(!bootstrap)return null;
        const config=JSON.parse(bootstrap.textContent||'{}');if(config.isLoggedIn!==true||config.guestLinkOnly===true)return null;
        const scope=root.ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
        instance=create({document,window:root,api:root.scriptNekoApi,projectId:config.PROJECT_ID,sourceLocale:config.SOURCE_LOCALE,targetLocale:config.TARGET_LOCALE,enabled:config.GRAPHICS_ENABLED===true,isAdmin:config.IS_ADMIN===true,storage:root.sessionStorage,storageKey:root.ScriptNekoBrowserScope.key(scope,'project-graphics',1),t:(key,values)=>root.I18N.t(key,values)});
        const gallerySelected=()=>document.documentElement.dataset.v3Tab==='graphics'&&new URLSearchParams(root.location.hash.slice(1)).get('graphics_view')!=='ai';
        const sync=()=>{if(gallerySelected())instance?.open();else instance?.suspend();};
        document.addEventListener('v3:tab-changed',sync);
        root.addEventListener('graphics-ai:visibility',event=>{if(event instanceof root.CustomEvent&&event.detail?.project_id===config.PROJECT_ID)sync();});
        root.addEventListener('pagehide',()=>instance?.suspend());root.addEventListener('pageshow',sync);sync();
        return instance;
    }
    if(typeof module!=='undefined')module.exports={createCommandClient,create,validators:{graphic,version,localization,tag}};
    else{root.ScriptNekoProjectGraphics=Object.freeze({create,createCommandClient,init});root.document.addEventListener('editor:ready',init,{once:true});if(root.document.documentElement.dataset.editorReady==='true')init();}
})(/** @type {Window & typeof globalThis & import('../docs/project-graphics').GraphicsRuntime} */(globalThis));
