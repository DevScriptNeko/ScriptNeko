/* Native game intake. Codecs and game profiles belong to installed plugins. */
/** @param {typeof globalThis} root @param {()=>import('../docs/game-assets').GameAssetsModule} factory */
(function(root,factory){
    'use strict';
    const api=factory();
    if(typeof module==='object' && module.exports)module.exports=api;
    else {
        const host=/** @type {import('../docs/game-assets').GameAssetsRuntime} */(/** @type {unknown} */(root));
        host.ScriptNekoGameAssets=api.mount({document:host.document,api:host.scriptNekoApi,
            bridge:host.ScriptNekoWizardBridge,translate:(key,values)=>host.t(key,values),
            EventSource:host.EventSource,crypto:host.crypto,Worker:host.Worker,
            workerUrl:/** @type {HTMLScriptElement|null} */(host.document.currentScript)?.src
                ?new URL('game-assets-detection-worker.js',/** @type {HTMLScriptElement} */(host.document.currentScript).src).href
                :'/static/game-assets-detection-worker.js'});
    }
})(typeof globalThis==='object'?globalThis:this,function(){
    'use strict';
    const OWNER='game_assets';
    const ID=/^[a-f0-9]{32}$/;
    const SHA=/^[a-f0-9]{64}$/;
    const PROFILE_ID=/^[a-z][a-z0-9_-]{0,63}:[a-z][a-z0-9_-]{0,63}$/;
    const VERSION=/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$/;
    const MAX_GAME_SOURCES=8192,PART_BYTES=8388608,MAX_SOURCE_BYTES=16*1024**3;
    const ACTIVE_STATES=['receiving','preparing','cancelling'];
    /** @type {Readonly<Record<string,string>>} */
    const PHASE_LABELS=Object.freeze({upload:'gameAssets.phase.upload',copy_original:'gameAssets.phase.copy_original',
        extract:'gameAssets.phase.extract',complete:'gameAssets.phase.complete',uploading:'gameAssets.phase.uploading',
        preparing:'gameAssets.phase.preparing',publishing:'gameAssets.phase.publishing',
        seal:'gameAssets.phase.verifying_upload',verifying_upload:'gameAssets.phase.verifying_upload'});
    /** @param {unknown} value @returns {value is string} */
    const identity=value=>typeof value==='string' && ID.test(value);
    /** @param {unknown} value @returns {value is Record<string, unknown>} */
    const object=value=>value!==null && typeof value==='object' && !Array.isArray(value);
    /** @param {unknown} value @param {number} maximum @returns {value is string} */
    const unicode=(value,maximum)=>typeof value==='string' && value.length<=maximum*2
        && value.isWellFormed() && Array.from(value).length<=maximum && !value.includes('\x00');
    /** @param {unknown} value @returns {value is string} */
    const sourceName=value=>unicode(value,1024) && !!value && new TextEncoder().encode(value).byteLength<=1024
        && !/[\\:\x00-\x1f\x7f*?<>|"]/.test(value) && value.split('/').every(part=>part && part!=='.' && part!=='..'
            && part.length<=255 && !/[ .]$/.test(part) && !/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(part));
    /** @param {string} value */
    const portableName=value=>value.normalize('NFC').toLocaleLowerCase('en-US');
    /** @param {string} value */
    const basename=value=>value.split('/').at(-1) || '';
    /** Canonical LanguagePair tags; the server validates the same contract.
     * @param {unknown} value @returns {value is string} */
    const languageTag=value=>typeof value==='string' && value.length<=128 && /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value)
        && value===value.split('-').map((part,index)=>index===0?part.toLowerCase():part.length===2?part.toUpperCase()
            :part.length===4?part.replace(/[A-Za-z]+/g,letters=>letters[0].toUpperCase()+letters.slice(1).toLowerCase()):part.toLowerCase()).join('-');
    /** @param {unknown} value @returns {boolean} */
    const languagePair=value=>object(value) && languageTag(value.source_locale) && languageTag(value.target_locale);
    /** @param {unknown} value @returns {value is import('../docs/game-assets').GameAssetImportKinds} */
    const validImportKinds=value=>Array.isArray(value) && (value.length===1 && ['dialogue','image'].includes(value[0])
        || value.length===2 && value[0]==='dialogue' && value[1]==='image');
    /** @param {import('../docs/game-assets').GameAssetImportKinds} left @param {import('../docs/game-assets').GameAssetImportKinds} right */
    const sameImportKinds=(left,right)=>left.length===right.length && left.every((kind,index)=>kind===right[index]);
    /** @param {import('../docs/game-assets').GameAssetProfile} profile @param {string} source @param {import('../docs/game-assets').GameAssetImportKinds} kinds */
    const sourceLocaleAllowed=(profile,source,kinds)=>!kinds.includes('dialogue') || !profile.source_locales?.length || profile.source_locales.includes(source);
    /** @param {string} code @param {string} [message] */
    const failure=(code,message=code)=>Object.assign(new Error(message),{code});
    /** @param {unknown} value */
    function problem(value) {
        if(!object(value))return {};
        return {code:typeof value.code==='string'?value.code:undefined,
            status:typeof value.status==='number'?value.status:undefined,
            uncertain:value.uncertain===true,message:typeof value.message==='string'?value.message:undefined};
    }
    /** @param {unknown} value @returns {value is import('../docs/game-assets').GameAssetProfile} */
    function validProfile(value) {
        const profile=/** @type {Partial<import('../docs/game-assets').GameAssetProfile>} */(value);
        return object(value) && typeof profile.profile_id==='string' && PROFILE_ID.test(profile.profile_id)
            && typeof profile.version==='string' && profile.version.length<=100 && VERSION.test(profile.version)
            && (profile.auto_enable===undefined || typeof profile.auto_enable==='boolean')
            && (profile.import_kinds===undefined || Array.isArray(profile.import_kinds) &&
                (profile.import_kinds.length===0 || validImportKinds(profile.import_kinds)))
            && unicode(profile.name,500) && !!profile.name.trim()
            && unicode(profile.engine,500) && !!profile.engine.trim() && unicode(profile.edition,500) && !!profile.edition.trim()
            && (profile.vndb_id===undefined || typeof profile.vndb_id==='string' && /^v[1-9][0-9]*$(?![\s\S])/.test(profile.vndb_id))
            && (profile.source_locales===undefined || Array.isArray(profile.source_locales)
                && profile.source_locales.length>0 && profile.source_locales.length<=64
                && profile.source_locales.every(languageTag) && new Set(profile.source_locales).size===profile.source_locales.length)
            && (profile.description===undefined || unicode(profile.description,4000))
            && Array.isArray(profile.sources) && profile.sources.length>0 && profile.sources.length<=MAX_GAME_SOURCES
            && profile.sources.reduce((total,source)=>total+(object(source) && Array.isArray(source.files)?source.files.length:1),0)<=MAX_GAME_SOURCES
            && profile.sources.every(source=>object(source) && sourceName(source.name)
                && (source.sha256===undefined || source.sha256===null || typeof source.sha256==='string' && SHA.test(source.sha256)))
            && profile.sources.every(source=>source.files===undefined && source.package===undefined || object(source.package)
                && typeof source.package.codec_id==='string' && PROFILE_ID.test(source.package.codec_id)
                && typeof source.package.version==='string' && source.package.version.length<=100 && VERSION.test(source.package.version)
                && Array.isArray(source.files) && source.files.length>=1 && source.files.length<=MAX_GAME_SOURCES
                && source.files.every(file=>object(file) && sourceName(file.name)
                    && (file.sha256===undefined || file.sha256===null || typeof file.sha256==='string' && SHA.test(file.sha256))) && source.files.some(file=>file.name===source.name))
            && new Set(profile.sources.map(source=>portableName(source.name))).size===profile.sources.length
            && profileSources(profile).length<=MAX_GAME_SOURCES
            && new Set(profileSources(profile).map(source=>portableName(source.name))).size===profileSources(profile).length
            && object(profile.availability) && typeof profile.availability.read==='boolean'
            && typeof profile.availability.write==='boolean';
    }
    /** @param {unknown} response @param {boolean} [offers] @returns {import('../docs/game-assets').GameAssetProfile[]} */
    function profileList(response,offers=false) {
        if(!object(response) || response.success===false || !Array.isArray(response.items) || response.items.length>10000
            || !response.items.every(validProfile) || response.items.some(profile=>profile.profile_id.startsWith('vn_auto:') || (offers
                ?profile.auto_enable!==available(profile):profile.auto_enable===true))
            || new Set(response.items.map(profile=>profile.profile_id)).size!==response.items.length)throw failure('gameAssets.invalidProfiles');
        return response.items;
    }
    /** @param {import('../docs/game-assets').GameAssetProfile} profile */
    const available=profile=>profile.availability.read && profile.availability.write;
    /** @param {import('../docs/game-assets').GameAssetProfile[]} current @param {import('../docs/game-assets').GameAssetProfile[]} offers */
    function withOffers(current,offers) {
        if(!offers.length)return current;
        const merged=new Map(current.map(profile=>[profile.profile_id,profile]));
        for(const offer of offers){
            const active=merged.get(offer.profile_id);
            if(!active || !available(active))merged.set(offer.profile_id,offer);
        }
        return [...merged.values()];
    }
    /** Descriptive metadata never affects archive matching or import availability.
     * @param {import('../docs/game-assets').GameAssetProfile} profile @param {(key:string)=>string} translate */
    function profileMetadata(profile,translate) {
        const values={platform:['pc','windows','linux','macos','android','ios','console','other'],
            distribution:['steam','gog','epic','microsoft_store','itch_io','retail','standalone','other']};
        return /** @type {const} */(['platform','distribution']).map(kind=>{
            const code=values[kind].includes(profile[kind] || '')?profile[kind]:'unknown';
            return {kind,code,label:translate('gameProfileMetadata.'+kind+'.'+code),title:translate('gameProfileMetadata.'+kind)};
        });
    }
    /** @param {Partial<Pick<import('../docs/game-assets').GameAssetProfile,'sources'>>} profile @returns {Array<{name:string;sha256?:string|null}>} */
    function profileSources(profile) {return (profile.sources || []).flatMap(source=>source.files || [source]);}
    /** @param {import('../docs/game-assets').GameAssetProfile} profile @param {string[]} names */
    function completePackages(profile,names) {
        const chosen=new Set(names);
        if(profile.sources.some(source=>source.files?.some(file=>chosen.has(file.name)) && !source.files.every(file=>chosen.has(file.name))))
            throw failure('gameAssets.packageIncomplete');
    }
    /** After verifying the whole folder, omit only sources known to be
     * exclusively for a deselected role. Mixed archives and packages stay whole.
     * @param {import('../docs/game-assets').GameAssetProfile} profile @param {File[]} files
     * @param {import('../docs/game-assets').GameAssetImportKinds} kinds */
    function scopedFiles(profile,files,kinds) {
        if(kinds.length!==1)return files;
        const skip=kinds[0]==='dialogue'?'image':'dialogue',omit=new Set();
        for(const source of profile.sources){
            if(Array.isArray(source.rules) && source.rules.length && source.rules.every(rule=>rule?.kind===skip))
                for(const member of source.files || [source])omit.add(member.name);
        }
        return files.filter(file=>!omit.has(file.name));
    }
    /** @returns {import('../docs/game-assets').GameAssetDraft} */
    function emptyDraft() {
        return {schema_version:3,enabled:false,profile_id:'',profile_version:'',operation_id:null,import_kinds:['dialogue','image'],
            import_id:null,name:'',folder:'',source_locale:'',target_locale:'',files:[],state:'selection',inspection:null,requires_upload:false};
    }
    /** @param {unknown} candidate @returns {candidate is import('../docs/game-assets').GameAssetDraft} */
    function validDraft(candidate) {
        const value=/** @type {Partial<import('../docs/game-assets').GameAssetDraft>} */(candidate);
        return !!(object(candidate) && Object.keys(candidate).length===Object.keys(emptyDraft()).length
            && Object.keys(emptyDraft()).every(key=>Object.hasOwn(value,key)) && value.schema_version===3 && validImportKinds(value.import_kinds)
            && typeof value.enabled==='boolean' && ['profile_id','profile_version','name','folder'].every(key=>typeof candidate[key]==='string')
            && (value.source_locale==='' && value.target_locale==='' || languagePair(value))
            && (value.operation_id===null || identity(value.operation_id))
            && (value.import_id===null || identity(value.import_id) && value.import_id===value.operation_id)
            && typeof value.state==='string' && ['selection','submitted',...ACTIVE_STATES,'ready','failed','cancelled'].includes(value.state)
            && typeof value.requires_upload==='boolean' && (!value.requires_upload || identity(value.operation_id))
            && (value.inspection===null || object(value.inspection) && Object.keys(value.inspection).length===2
                && Number.isSafeInteger(value.inspection.dialogue) && value.inspection.dialogue>=0
                && Number.isSafeInteger(value.inspection.image) && value.inspection.image>=0)
            && Array.isArray(value.files) && value.files.length<=MAX_GAME_SOURCES
            && value.files.every(file=>object(file) && Object.keys(file).length===3
                && sourceName(file.name)
                && Number.isSafeInteger(file.size) && file.size>=0 && Number.isSafeInteger(file.last_modified) && file.last_modified>=0)
            && value.files.reduce((total,file)=>total+file.size,0)<=MAX_SOURCE_BYTES
            && (!value.operation_id || value.enabled && value.profile_id && value.profile_version && value.name && value.folder && value.files.length>0 && languagePair(value)));
    }
    /** @param {unknown} candidate @param {string} id @param {import('../docs/game-assets').GameAssetLanguagePair} [languages] @param {import('../docs/game-assets').GameAssetImportKinds} [importKinds] @returns {import('../docs/game-assets').GameAssetReceipt} */
    function snapshot(candidate,id,languages,importKinds) {
        const value=/** @type {Partial<import('../docs/game-assets').GameAssetReceipt>} */(candidate);
        if(!object(candidate) || !languagePair(value) || !validImportKinds(value.import_kinds) || value.import_id!==id || typeof value.can_cancel!=='boolean'
            || typeof value.state!=='string' || ![...ACTIVE_STATES,'ready','failed','cancelled'].includes(value.state)
            || value.kind!==undefined && value.kind!=='import'
            || value.requires_upload!==undefined && typeof value.requires_upload!=='boolean')throw failure('gameAssets.invalidReceipt');
        if(value.source_transport!==undefined && !['browser','library'].includes(value.source_transport)
            || value.source_transport==='library' && value.requires_upload===true)throw failure('gameAssets.invalidReceipt');
        if(languages && (value.source_locale!==languages.source_locale || value.target_locale!==languages.target_locale))throw failure('gameAssets.invalidReceipt');
        if(importKinds && !sameImportKinds(value.import_kinds,importKinds))throw failure('gameAssets.invalidReceipt');
        if(value.inspection!==undefined && value.inspection!==null && (!object(value.inspection)
            || !validImportKinds(value.inspection.import_kinds) || !sameImportKinds(value.inspection.import_kinds,value.import_kinds)
            || !Number.isSafeInteger(value.inspection.dialogue) || value.inspection.dialogue<0
            || !Number.isSafeInteger(value.inspection.image) || value.inspection.image<0
            || !value.import_kinds.includes('dialogue') && value.inspection.dialogue!==0
            || !value.import_kinds.includes('image') && value.inspection.image!==0))throw failure('gameAssets.invalidReceipt');
        if(value.upload!==undefined && !validUpload(value.upload) || value.state==='receiving' && !validUpload(value.upload))throw failure('gameAssets.invalidReceipt');
        if(value.state==='ready' && (!object(value.project) || !ID.test(value.project.id)
            || typeof value.project.folder!=='string' || typeof value.project.name!=='string'
            || !Array.isArray(value.files) || !value.files.every(file=>typeof file==='string')
            || !Array.isArray(value.templates) || !value.templates.every(name=>typeof name==='string')))throw failure('gameAssets.invalidReceipt');
        return /** @type {import('../docs/game-assets').GameAssetReceipt} */(value);
    }
    /** @param {unknown} candidate @returns {candidate is import('../docs/game-assets').GameAssetUpload} */
    function validUpload(candidate) {
        const value=/** @type {Partial<import('../docs/game-assets').GameAssetUpload>} */(candidate);
        if(!object(candidate) || value.part_size!==PART_BYTES || typeof value.sealed!=='boolean'
            || !Array.isArray(value.sources) || !value.sources.length || value.sources.length>MAX_GAME_SOURCES
            || !Number.isSafeInteger(value.total_bytes) || !Number.isSafeInteger(value.received_bytes))return false;
        let total=0,received=0;
        const names=new Set();
        for(const source of value.sources) {
            if(!object(source) || !sourceName(source.name) || names.has(portableName(source.name))
                || !Number.isSafeInteger(source.size) || source.size<1 || source.size>MAX_SOURCE_BYTES
                || !Array.isArray(source.parts) || source.parts.length>Math.ceil(source.size/PART_BYTES))return false;
            names.add(portableName(source.name));const offsets=new Set();let bytes=0;
            for(const part of source.parts) {
                if(!object(part) || !Number.isSafeInteger(part.position) || part.position<0 || part.position>=source.size
                    || part.position%PART_BYTES!==0 || offsets.has(part.position)
                    || part.size!==Math.min(PART_BYTES,source.size-part.position)
                    || typeof part.sha256!=='string' || !SHA.test(part.sha256))return false;
                offsets.add(part.position);bytes+=part.size;
            }
            // sealed records the accepted command. Durable chunks may need
            // repair after interruption; only available parts count as bytes.
            if(source.received_bytes!==bytes)return false;
            total+=source.size;received+=bytes;
        }
        return total<=MAX_SOURCE_BYTES && value.total_bytes===total && value.received_bytes===received;
    }
    /** @param {import('../docs/game-assets').GameAssetClientPorts} ports @returns {import('../docs/game-assets').GameAssetClient} */
    function createClient({api,EventSource,crypto=globalThis.crypto,hashPart,delay}) {
        /** @param {number} milliseconds @param {AbortSignal} [signal] */
        async function pause(milliseconds,signal) {
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
            /** @type {number|undefined} */ let timer;
            /** @type {(()=>void)|undefined} */ let abort;
            const cancelled=signal && new Promise((_,reject)=>{
                abort=()=>reject(signal.reason || failure('gameAssets.detached'));
                signal.addEventListener('abort',abort,{once:true});
            });
            try{
                const waiting=delay?delay(milliseconds):new Promise(resolve=>{timer=setTimeout(resolve,milliseconds);});
                await(cancelled?Promise.race([waiting,cancelled]):waiting);
            }finally{
                if(timer!==undefined)clearTimeout(timer);
                if(abort)signal?.removeEventListener('abort',abort);
            }
        }
        /** @param {ArrayBuffer} data */
        const digest=hashPart || (async data=>{
            if(!crypto?.subtle)throw failure('gameAssets.hashUnavailable');
            const bytes=new Uint8Array(await crypto.subtle.digest('SHA-256',data));
            return Array.from(bytes,value=>value.toString(16).padStart(2,'0')).join('');
        });
        async function profiles() {
            return profileList(await api.request('/api/v1/game-assets/profiles'));
        }
        /** @param {string} importId @param {import('../docs/game-assets').GameAssetReadOptions} [options] */
        async function wait(importId,{onProgress=()=>{},signal,languages,import_kinds:importKinds,source_transport:transport}={}) {
            if(!ID.test(importId))throw failure('gameAssets.invalidReceipt');
            if(languages) {
                if(!languagePair(languages))throw failure('gameAssets.invalidReceipt');
                languages={source_locale:languages.source_locale,target_locale:languages.target_locale};
            }
            if(importKinds!==undefined) {
                if(!validImportKinds(importKinds))throw failure('gameAssets.invalidReceipt');
                importKinds=[...importKinds];
            }
            const path='/api/v1/game-assets/imports/'+importId;
            let latest=snapshot(await api.request(path,{signal}),importId,languages,importKinds);
            transport ||= latest.source_transport || 'browser';
            if((latest.source_transport || 'browser')!==transport)throw failure('gameAssets.invalidReceipt');
            importKinds ||= [...latest.import_kinds];
            /** @param {unknown} candidate */
            function receive(candidate){
                const next=snapshot(candidate,importId,languages,importKinds);
                if((next.source_transport || 'browser')!==transport)throw failure('gameAssets.invalidReceipt');
                if(next.revision!==undefined && latest.revision!==undefined && next.revision<latest.revision)return;
                latest=next;onProgress(latest);
            }
            onProgress(latest);
            if(latest.requires_upload || !ACTIVE_STATES.includes(latest.state))return latest;
            if(typeof EventSource==='function')return new Promise((resolve,reject)=>{
                const stream=new EventSource(path+'/events');
                const stop=()=>{stream.close();signal?.removeEventListener('abort',abort);};
                const abort=()=>{stop();reject(signal?.reason || failure('gameAssets.detached'));};
                if(signal?.aborted)return abort();
                signal?.addEventListener('abort',abort,{once:true});
                stream.addEventListener('progress',event=>{
                    try {
                        receive(JSON.parse((/** @type {MessageEvent<string>} */(event)).data));
                        if(latest.requires_upload || !ACTIVE_STATES.includes(latest.state)){stop();resolve(latest);}
                    } catch(error){stop();reject(error);}
                });
                stream.addEventListener('revoked',()=>{stop();reject(failure('gameAssets.connectionLost'));});
                stream.addEventListener('error',()=>{
                    // EventSource reconnects with Last-Event-ID. No timer polls
                    // run alongside a healthy or reconnecting event stream.
                    onProgress({...latest,reconnecting:true});
                    if(stream.readyState===2){stop();reject(failure('gameAssets.connectionLost'));}
                });
            });
            // Browsers without SSE use bounded backoff, never a fixed 1 s loop.
            let interval=2000;
            while(ACTIVE_STATES.includes(latest.state) && !latest.requires_upload) {
                await pause(interval,signal);const previous=latest.revision;
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
                receive(await api.request(path,{signal}));
                interval=latest.revision===previous ? Math.min(interval*2,30000) : 2000;
            }
            return latest;
        }
        /** @param {import('../docs/game-assets').GameAssetPlan} plan @param {import('../docs/game-assets').GameAssetReadOptions} [options] */
        async function importFiles(plan,{onProgress=()=>{},signal}={}) {
            if(!ID.test(plan.operation_id) || !validProfile(plan.profile) || plan.profile.profile_id.startsWith('vn_auto:') || !plan.profile.availability.read
                || !plan.profile.availability.write || !Array.isArray(plan.files) || !plan.files.length || plan.files.length>MAX_GAME_SOURCES)throw failure('gameAssets.selectProfile');
            const languages={source_locale:plan.source_locale,target_locale:plan.target_locale};
            if(!languagePair(languages))throw failure('gameAssets.sameSelection');
            if(!validImportKinds(plan.import_kinds))throw failure('gameAssets.sameSelection');
            const importKinds=[...plan.import_kinds];
            if(!sourceLocaleAllowed(plan.profile,languages.source_locale,importKinds))throw failure('gameAssets.sourceLocaleMismatch');
            if(plan.files.some(file=>!object(file) || !sourceName(file.name)))throw failure('gameAssets.wrongArchives');
            const allowed=new Set(profileSources(plan.profile).map(source=>source.name));
            const names=plan.files.map(file=>portableName(file.name));
            if(new Set(names).size!==names.length || plan.files.some(file=>!allowed.has(file.name)
                || !Number.isSafeInteger(file.size) || file.size<1 || file.size>MAX_SOURCE_BYTES || typeof file.slice!=='function'))throw failure('gameAssets.wrongArchives');
            completePackages(plan.profile,plan.files.map(file=>file.name));
            if(plan.files.reduce((total,file)=>total+file.size,0)>MAX_SOURCE_BYTES)throw failure('gameAssets.wrongArchives');
            const path='/api/v1/game-assets/imports/'+plan.operation_id;
            let received=snapshot(await api.request('/api/v1/game-assets/imports',{method:'POST',signal,
                json:{name:plan.name,folder:plan.folder,profile_id:plan.profile.profile_id,profile_version:plan.profile.version,
                    source_locale:languages.source_locale,target_locale:languages.target_locale,import_kinds:importKinds,
                    ...(typeof plan.videos==='boolean'?{videos:plan.videos}:{}),operation_id:plan.operation_id,files:plan.files.map(file=>({name:file.name,size:file.size}))}}),plan.operation_id,languages,importKinds);
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
            if(received.source_transport==='library')throw failure('gameAssets.invalidReceipt');
            onProgress({...received,uploading:received.state==='receiving'});
            if(received.state!=='receiving')return ACTIVE_STATES.includes(received.state)?wait(plan.operation_id,{onProgress,signal,languages,import_kinds:importKinds}):received;
            const upload=received.upload;
            if(!upload || upload.sources.length!==plan.files.length || upload.sources.some(source=>!plan.files.some(file=>file.name===source.name && file.size===source.size)))throw failure('gameAssets.invalidReceipt');
            /** @param {File} file @param {number} position */
            const readPart=async(file,position)=>{
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
                const end=Math.min(file.size,position+PART_BYTES),data=await file.slice(position,end).arrayBuffer();
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
                if(data.byteLength!==end-position || data.byteLength>PART_BYTES)throw failure('gameAssets.invalidReceipt');
                const hash=await digest(data);
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
                if(typeof hash!=='string' || !SHA.test(hash))throw failure('gameAssets.hashUnavailable');
                return {data,hash};
            };
            // Check every previously accepted part before filling any gap. A
            // changed reselected file must not leave a mixed, immutable upload.
            let verified=0;
            for(const file of plan.files) {
                const source=upload.sources.find(source=>source.name===file.name);
                if(!source)throw failure('gameAssets.invalidReceipt');
                for(const previous of [...source.parts].sort((left,right)=>left.position-right.position)) {
                    const {hash}=await readPart(file,previous.position);
                    if(previous.sha256!==hash)throw failure('gameAssets.changedArchive');
                    verified+=previous.size;
                    onProgress({...received,uploading:true,progress:{phase:'verifying_upload',done:verified,total:upload.received_bytes,source_name:file.name}});
                }
            }
            for(const file of plan.files) {
                const source=upload.sources.find(source=>source.name===file.name);
                if(!source)throw failure('gameAssets.invalidReceipt');
                const parts=new Map(source.parts.map(part=>[part.position,part]));
                for(let position=0;position<file.size;position+=PART_BYTES) {
                    if(parts.has(position))continue;
                    const {data,hash}=await readPart(file,position);
                    onProgress({...received,uploading:true});
                    const name=file.name.split('/').map(encodeURIComponent).join('/');
                    const acknowledged=/** @type {import('../docs/game-assets').GameAssetPartReceipt} */(await api.request(path+'/sources/'+name+'/parts/'+position,{method:'PUT',body:data,
                        headers:{'Content-Type':'application/octet-stream','X-Part-SHA256':hash},timeoutMs:0,signal}));
                    if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
                    if(!object(acknowledged) || acknowledged.import_id!==plan.operation_id || acknowledged.kind!=='import'
                        || !['receiving','preparing','ready'].includes(acknowledged.state) || !Number.isSafeInteger(acknowledged.revision)
                        || acknowledged.revision<0 || !object(acknowledged.part) || acknowledged.part.source_name!==file.name
                        || acknowledged.part.position!==position || acknowledged.part.sha256!==hash || acknowledged.part.size!==data.byteLength)
                        throw failure('gameAssets.invalidReceipt');
                    if(acknowledged.state!=='receiving')return wait(plan.operation_id,{onProgress,signal,languages,import_kinds:importKinds});
                    const current=received.upload;
                    if(!current)throw failure('gameAssets.invalidReceipt');
                    const sources=current.sources.map(item=>item.name!==file.name?item:{...item,
                        received_bytes:item.received_bytes+data.byteLength,
                        parts:[...item.parts,{position,size:data.byteLength,sha256:hash}]});
                    received={...received,revision:acknowledged.revision,
                        upload:{...current,sources,received_bytes:current.received_bytes+data.byteLength}};
                    onProgress({...received,uploading:true});
                }
            }
            received=snapshot(await api.request(path+'/seal',{method:'POST',json:{},timeoutMs:0,signal}),plan.operation_id,languages,importKinds);
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
            onProgress(received);
            return ACTIVE_STATES.includes(received.state)?wait(plan.operation_id,{onProgress,signal,languages,import_kinds:importKinds}):received;
        }
        /** @param {import('../docs/game-assets').GameAssetLibraryPlan} plan @param {import('../docs/game-assets').GameAssetReadOptions} [options] */
        async function importLibrary(plan,{onProgress=()=>{},signal}={}) {
            const languages={source_locale:plan.source_locale,target_locale:plan.target_locale};
            if(!identity(plan.operation_id) || !identity(plan.selection_id) || !languagePair(languages) || !validImportKinds(plan.import_kinds)
                || typeof plan.name!=='string' || !plan.name.trim() || typeof plan.folder!=='string' || !plan.folder)
                throw failure('gameAssets.sameSelection');
            const importKinds=[...plan.import_kinds];
            const body={selection_id:plan.selection_id,operation_id:plan.operation_id,name:plan.name,folder:plan.folder,
                ...languages,import_kinds:importKinds,...(typeof plan.videos==='boolean'?{videos:plan.videos}:{})};
            const received=snapshot(await api.request('/api/v1/local-game-library/imports',
                {method:'POST',json:body,timeoutMs:0,signal}),plan.operation_id,languages,importKinds);
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detached');
            if(received.source_transport!=='library')throw failure('gameAssets.invalidReceipt');
            onProgress(received);
            return ACTIVE_STATES.includes(received.state)
                ?wait(plan.operation_id,{onProgress,signal,languages,import_kinds:importKinds,source_transport:'library'}):received;
        }
        /** @param {string} importId @param {import('../docs/game-assets').GameAssetReadOptions} [options] */
        async function cancel(importId,{onProgress=()=>{},signal,languages,import_kinds:importKinds,source_transport:transport}={}) {
            if(!identity(importId) || languages!==undefined && !languagePair(languages)
                || importKinds!==undefined && !validImportKinds(importKinds)
                || transport!==undefined && !['browser','library'].includes(transport))throw failure('gameAssets.invalidReceipt');
            const value=snapshot(await api.request('/api/v1/game-assets/imports/'+importId+'/cancel',
                {method:'POST',json:{},signal}),importId,languages,importKinds);
            if(transport && (value.source_transport || 'browser')!==transport)throw failure('gameAssets.invalidReceipt');
            onProgress(value);
            return ACTIVE_STATES.includes(value.state)?wait(importId,{onProgress,signal,languages,import_kinds:importKinds,source_transport:transport}):value;
        }
        return Object.freeze({profiles,importFiles,importLibrary,resume:wait,cancel});
    }
    /** @param {import('../docs/game-assets').GameAssetHashPorts} ports @returns {import('../docs/game-assets').GameAssetFileHasher} */
    function createFileHasher({Worker,workerUrl}) {
        /** File is immutable; weak keys do not retain an abandoned directory. */
        const cache=new WeakMap();
        /** @type {Worker|null} */let worker=null;
        /** @type {{id:number,resolve:(value:string)=>void,reject:(error:unknown)=>void,progress:(done:number,total:number)=>void}|null} */let pending=null;
        let sequence=0;
        function close() {worker?.terminate();worker=null;}
        function cancel() {const current=pending;pending=null;close();current?.reject(failure('gameAssets.detectionCancelled'));}
        /** @param {File} file @param {import('../docs/game-assets').GameAssetHashOptions} [options] */
        async function hashFile(file,{signal,onProgress=()=>{}}={}) {
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detectionCancelled');
            if(!Number.isSafeInteger(file.size) || file.size<1 || file.size>MAX_SOURCE_BYTES || typeof file.slice!=='function')throw failure('gameAssets.wrongArchives');
            const previous=cache.get(file);
            if(previous && previous.size===file.size && previous.lastModified===file.lastModified) {
                onProgress(file.size,file.size);return previous.sha256;
            }
            if(pending)throw failure('gameAssets.selectionLocked');
            if(!Worker || !workerUrl)throw failure('gameAssets.hashUnavailable');
            const id=++sequence;
            const sha256=await new Promise((resolve,reject)=>{
                const abort=()=>{if(pending?.id===id){pending=null;close();}reject(signal?.reason || failure('gameAssets.detectionCancelled'));};
                const finish=()=>signal?.removeEventListener('abort',abort);
                pending={id,resolve:value=>{finish();resolve(value);},reject:error=>{finish();reject(error);},progress:onProgress};
                try {
                    if(!worker) {
                        worker=new Worker(workerUrl);
                        worker.onmessage=event=>{
                            const value=event.data,current=pending;
                            if(!current || !object(value) || value.id!==current.id)return;
                            if(typeof value.sha256==='string' && SHA.test(value.sha256)) {pending=null;current.resolve(value.sha256);}
                            else if(value.error===true) {pending=null;close();current.reject(failure('gameAssets.hashUnavailable'));}
                            else if(typeof value.done==='number' && typeof value.total==='number' && Number.isSafeInteger(value.done) && Number.isSafeInteger(value.total)
                                && value.done>=0 && value.done<=value.total && value.total<=MAX_SOURCE_BYTES) {
                                try {current.progress(value.done,value.total);}
                                catch(error){pending=null;close();current.reject(error);}
                            }
                        };
                        worker.onerror=()=>{const current=pending;pending=null;close();current?.reject(failure('gameAssets.hashUnavailable'));};
                        worker.onmessageerror=()=>{const current=pending;pending=null;close();current?.reject(failure('gameAssets.hashUnavailable'));};
                    }
                    signal?.addEventListener('abort',abort,{once:true});
                    worker.postMessage({id,file});
                } catch(_) {pending=null;close();finish();reject(failure('gameAssets.hashUnavailable'));}
            });
            if(signal?.aborted)throw signal.reason || failure('gameAssets.detectionCancelled');
            cache.set(file,{size:file.size,lastModified:file.lastModified,sha256});return sha256;
        }
        return Object.freeze({hashFile,cancel,dispose:cancel});
    }
    /** @param {File[]} files @param {boolean} directory */
    function inputIndex(files,directory) {
        if(!Array.isArray(files) || files.length>250000)throw failure('gameAssets.wrongArchives');
        /** @type {Map<string,{file:File,path:string}>} */const index=new Map();
        for(const file of files) {
            const raw=directory?file.webkitRelativePath:file.name;
            if(typeof raw!=='string' || !sourceName(raw) || directory && !raw.includes('/'))throw failure('gameAssets.wrongArchives');
            const path=directory?raw.slice(raw.indexOf('/')+1):raw,key=portableName(path);
            if(index.has(key))throw failure('gameAssets.ambiguousArchives');
            index.set(key,{file,path});
        }
        return index;
    }
    /** @param {unknown} response @param {ReturnType<typeof inputIndex>} index */
    function matchingAnchors(response,index) {
        if(!object(response) || response.success!==true || !Array.isArray(response.items) || response.items.length>10000)
            throw failure('gameAssets.invalidProfiles');
        /** @type {import('../docs/game-assets').GameAssetDiscoveryEntry[]} */
        const entries=response.items;
        const ids=new Set(),wanted=new Set();
        for(const entry of entries){
            if(!object(entry) || typeof entry.profile_id!=='string' || !PROFILE_ID.test(entry.profile_id) || ids.has(entry.profile_id)
                || typeof entry.version!=='string' || entry.version.length>100 || !VERSION.test(entry.version) || !sourceName(entry.anchor))
                throw failure('gameAssets.invalidProfiles');
            ids.add(entry.profile_id);wanted.add(portableName(entry.anchor));
        }
        const found=new Set();
        for(const path of index.keys()){
            if(found.size===wanted.size)break;
            for(let start=0;start!==-1;){
                const suffix=path.slice(start);
                if(wanted.has(suffix))found.add(suffix);
                const slash=path.indexOf('/',start);
                start=slash<0?-1:slash+1;
            }
        }
        return entries.filter(entry=>found.has(portableName(entry.anchor)));
    }
    /** Count skipped siblings with the same extension in the directories named by the profile.
     * No additional file is opened, retained or sent to the server.
     * @param {ReturnType<typeof inputIndex>} index @param {import('../docs/game-assets').GameAssetProfile} profile
     * @param {string} root */
    function skippedImages(index,profile,root) {
        /** @type {Set<string>} */const counts=new Set();
        const selected=new Set();
        /** @param {string} path */
        const key=path=>path.slice(0,path.lastIndexOf('/')+1)+path.slice(path.lastIndexOf('.'));
        for(const source of profile.sources){
            if(!source.rules?.some(rule=>rule.kind==='image'))continue;
            for(const file of source.files || [source]){
                const path=portableName((root?root+'/':'')+file.name);
                if(!/\.(?:g00|png|bmp|webp|jpg|jpeg|dds)$/.test(path))continue;
                selected.add(path);counts.add(key(path));
            }
        }
        if(!counts.size)return 0;
        let omitted=0;
        for(const path of index.keys())if(!selected.has(path)&&counts.has(key(path)))omitted++;
        return omitted;
    }
    /** Finds portable relative roots, never an executable name or fuzzy basename.
     * @param {ReturnType<typeof inputIndex>} index @param {import('../docs/game-assets').GameAssetProfile[]} profiles */
    function recipeCandidates(index,profiles) {
        const required=new Set(profiles.flatMap(profile=>profileSources(profile).map(source=>portableName(source.name))));
        /** @type {Map<string,Set<string>>} */const rootsBySource=new Map();
        for(const {path} of index.values()) {
            const parts=path.split('/');
            for(let offset=0;offset<parts.length;offset++) {
                const suffix=portableName(parts.slice(offset).join('/'));
                if(!required.has(suffix))continue;
                const roots=rootsBySource.get(suffix) || new Set();roots.add(parts.slice(0,offset).join('/'));rootsBySource.set(suffix,roots);
            }
        }
        /** @type {Array<import('../docs/game-assets').GameAssetCandidate & {files:Map<string,File>}>} */const candidates=[];
        for(const profile of profiles) {
            if(!validProfile(profile) || !available(profile) && profile.auto_enable!==false)continue;
            const sources=profileSources(profile),roots=new Set(sources.flatMap(source=>[...(rootsBySource.get(portableName(source.name)) || [])]));
            if(roots.size>256)throw failure('gameAssets.ambiguousArchives');
            for(const root of roots) {
                const mapped=new Map(),missing=[];
                for(const source of sources) {
                    const found=index.get(portableName((root?root+'/':'')+source.name));
                    if(found)mapped.set(source.name,found.file);else missing.push(source.name);
                }
                candidates.push({profile_id:profile.profile_id,version:profile.version,root,confirmed:false,
                    missing,fingerprint_count:0,files:mapped});
            }
        }
        return candidates.sort((left,right)=>left.missing.length-right.missing.length || right.files.size-left.files.size
            || left.profile_id.localeCompare(right.profile_id) || left.root.localeCompare(right.root));
    }
    /** @param {File[]} files @param {import('../docs/game-assets').GameAssetProfile[]} profiles
     * @param {import('../docs/game-assets').GameAssetDetectionOptions} options @param {ReturnType<typeof inputIndex>} [index]
     * @returns {Promise<import('../docs/game-assets').GameAssetDetection>} */
    async function detectProfiles(files,profiles,{directory=false,signal,hashFile,onProgress=()=>{},resolve},index) {
        if(profiles.some(profile=>!validProfile(profile) || profile.profile_id.startsWith('vn_auto:')))throw failure('gameAssets.invalidProfiles');
        if(signal?.aborted)throw signal.reason || failure('gameAssets.detectionCancelled');
        const candidates=recipeCandidates(index || inputIndex(files,directory),profiles);
        const complete=candidates.filter(candidate=>candidate.missing.length===0);
        // A file shared by several editions is hashed once. If a candidate fails
        // early, discard its remaining work only when no other edition needs it.
        const byEdition=new Map(profiles.map(p=>[p.profile_id+'@'+p.version,profileSources(p)]));
        /** @type {Map<File,number>} */const pending=new Map();
        let plannedBytes=0,checkedBytes=0,filesDone=0;
        for(const candidate of complete)for(const source of byEdition.get(candidate.profile_id+'@'+candidate.version) || []){
            const file=candidate.files.get(source.name);
            if(!source.sha256 || !file || file.size<1 || file.size>MAX_SOURCE_BYTES)continue;
            if(!pending.has(file))plannedBytes+=file.size;
            pending.set(file,(pending.get(file) || 0)+1);
        }
        for(const candidate of complete) {
            const declared=byEdition.get(candidate.profile_id+'@'+candidate.version);
            if(!declared)continue;
            const sources=declared.filter(source=>source.sha256).sort((left,right)=>
                (candidate.files.get(left.name)?.size || 0)-(candidate.files.get(right.name)?.size || 0));
            let matches=true;
            for(const source of sources) {
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detectionCancelled');
                const file=candidate.files.get(source.name);
                if(!file || file.size<1 || file.size>MAX_SOURCE_BYTES){matches=false;candidate.mismatch=source.name;break;}
                const actual=await hashFile(file,{signal,onProgress:(done,total)=>{
                    if(!pending.has(file) || signal?.aborted)return;
                    onProgress({name:source.name,done,total,checkedBytes:checkedBytes+done,plannedBytes,
                        filesDone:filesDone+Number(done===total),filesTotal:filesDone+pending.size});
                }});
                if(signal?.aborted)throw signal.reason || failure('gameAssets.detectionCancelled');
                if(typeof actual!=='string' || !SHA.test(actual))throw failure('gameAssets.hashUnavailable');
                if(pending.delete(file)){checkedBytes+=file.size;filesDone++;}
                if(actual!==source.sha256){matches=false;candidate.mismatch=source.name;break;}
                candidate.fingerprint_count++;
            }
            // Every source needs a published fingerprint to confirm an exact
            // edition. Path-only/partial fingerprints remain manual choices.
            if(!matches)for(const source of sources){
                const file=candidate.files.get(source.name);
                if(!file)continue;
                const uses=pending.get(file);
                if(uses===1){pending.delete(file);plannedBytes-=file.size;}
                else if(uses)pending.set(file,uses-1);
            }
            candidate.confirmed=matches && sources.length===declared.length && sources.length>0;
        }
        const matches=complete.filter(c=>c.confirmed);
        const unavailable=new Map(profiles.filter(p=>!available(p)).map(p=>[p.profile_id,p.availability.reason || 'unavailable']));
        for(const candidate of matches){
            const reason=unavailable.get(candidate.profile_id);
            if(reason){candidate.blocked=reason;candidate.confirmed=false;}
        }
        const eligible=matches.filter(c=>c.confirmed);
        const hidden=eligible.length>1 && resolve?await resolve(eligible):new Set();
        signal?.throwIfAborted();
        const confirmed=eligible.filter(c=>!hidden.has(c)),chosen=confirmed.length===1?confirmed[0]:null;
        const status=chosen?'confirmed':confirmed.length>1?'ambiguous':complete.some(candidate=>{
            const declared=byEdition.get(candidate.profile_id+'@'+candidate.version) || [];
            return candidate.fingerprint_count===declared.filter(source=>source.sha256).length && declared.some(source=>!source.sha256);
        })?'unverified':'no_match';
        const publicCandidates=candidates.filter(c=>!hidden.has(c)).map(({files:_,...candidate})=>candidate);
        return {matched:!!chosen,status,candidates:publicCandidates,...(chosen?{profile_id:chosen.profile_id,root:chosen.root}:{}),
            selected_files:chosen?.files.size || 0,ignored_files:files.length-(chosen?.files.size || 0)};
    }
    /** @param {File[]} files @param {import('../docs/game-assets').GameAssetProfile} profile @param {{root?:string}} [options] @returns {File[]} */
    function selectDirectoryFiles(files,profile,{root}={}) {
        if(!validProfile(profile) || !Array.isArray(files))throw failure('gameAssets.selectProfile');
        const candidates=recipeCandidates(inputIndex(files,true),[profile]),exact=candidates.find(candidate=>candidate.root==='');
        const complete=candidates.filter(candidate=>!candidate.missing.length);
        const options=root===undefined?(complete.length?complete:exact?[exact]:candidates):candidates.filter(candidate=>candidate.root===root);
        if(options.length>1)throw failure('gameAssets.ambiguousArchives');
        const chosen=[...(options[0]?.files || [])].map(([name,file])=>file.name===name?file:new File([file],name,{type:file.type,lastModified:file.lastModified}));
        if(!chosen.length)throw failure('gameAssets.chooseProfileDirectory');
        completePackages(profile,chosen.map(file=>file.name));
        return chosen.sort((left,right)=>left.name<right.name?-1:left.name>right.name?1:0);
    }
    /** Reuse the library loading layout, keeping the manual picker and its FileList intact.
     * @param {Document} document @param {HTMLElement} output @param {(key:string)=>string} text */
    function manualProgress(document,output,text) {
        const manual=document.getElementById('np-manual-source'),controls=document.getElementById('np-input-controls');
        if(!manual || !controls)return null;
        const home=document.createComment('Game detection result');
        output.before(home);
        const panel=document.createElement('section'),copy=document.createElement('div'),title=document.createElement('h3');
        const count=document.createElement('div'),ratio=document.createElement('bdi'),bar=document.createElement('progress');
        panel.className='sn-game-library-progress sn-manual-progress';panel.dataset.mode='game';
        panel.id='np-detection-progress';panel.hidden=true;
        copy.className='sn-library-loading-copy';count.className='sn-library-kicker';
        title.id='np-detection-title';title.setAttribute('role','status');
        bar.setAttribute('aria-labelledby',title.id);
        ratio.className='sn-detection-ratio';ratio.setAttribute('aria-hidden','true');
        copy.append(count,title,ratio,bar);panel.append(copy);
        const picture=document.querySelector('#np-library-progress picture');
        if(picture)panel.append(picture.cloneNode(true));
        controls.before(panel);
        const reading=document.getElementById('np-input-reading');
        if(reading){if(picture)reading.append(picture.cloneNode(true));controls.before(reading);}
        function hide(){
            if(panel.hidden)return;
            panel.hidden=true;home.after(output);output.setAttribute('aria-live','polite');
        }
        /** @param {string|null} key @param {import('../docs/game-assets').GameAssetDetectionProgress} [progress] */
        const paint=(key,progress)=>{
            if(manual.hidden || !['gameAssets.detecting','gameAssets.detectionProgress','gameAssets.activating'].includes(key || '')){
                hide();return;
            }
            const opening=panel.hidden;
            if(opening){
                // Announce stage changes once. The progress element supplies
                // the continuous value without reading every chunk aloud.
                output.setAttribute('aria-live','off');title.after(output);panel.hidden=false;
            }
            const heading=progress?text('gameLibrary.hashing'):output.textContent;
            if(title.textContent!==heading)title.textContent=heading;
            output.hidden=!progress;
            if(progress){
                const {checkedBytes,plannedBytes,filesDone,filesTotal}=progress;
                count.textContent=text('editor.files')+' · '+filesDone+' / '+filesTotal;
                bar.max=plannedBytes;bar.value=checkedBytes;
                const percent=Math.floor(100*checkedBytes/plannedBytes);
                ratio.textContent=percent===0 && checkedBytes>0?'<1%':percent+'%';
            }else{
                count.textContent=text('wizard.step.files');ratio.textContent='';bar.removeAttribute('value');
            }
            if(opening)panel.scrollIntoView({block:'nearest',inline:'nearest'});
        };
        return paint;
    }

    /** @param {import('../docs/game-assets').GameAssetsMountPorts} ports @returns {Readonly<import('../docs/game-assets').GameAssetsWizard>|null} */
    function mount({document,api,bridge,translate,EventSource,crypto,hashPart,Worker,workerUrl,hashFile}) {
        if(!document.getElementById('np-game-assets'))return null;
        /** @template {keyof import('../docs/game-assets').GameAssetElements} K @param {K} id @returns {import('../docs/game-assets').GameAssetElements[K]} */
        const node=id=>{const value=document.getElementById(id);if(!value)throw new Error('Missing game import control: '+id);return /** @type {import('../docs/game-assets').GameAssetElements[K]} */(value);};
        const client=createClient({api,EventSource,crypto,hashPart});
        const hasher=createFileHasher({Worker,workerUrl});
        const directorySupported='webkitdirectory' in node('np-game-directory');
        const sourcePickers=document.createElement('div');sourcePickers.className='sn-game-import-source-pickers';
        sourcePickers.hidden=true;node('np-game-file-list').before(sourcePickers);
        const status=node('np-game-status'),statusPosition=document.createComment('Native import status');
        status.before(statusPosition);
        // Keep the original file input, progress element and cancellation handler alive.
        const wizard=status.closest('.sn-project-wizard'),grid=wizard?.querySelector('.sn-wizard-source-grid');
        const panel=document.createElement('section'),progressLayer=document.createElement('div');
        panel.id='np-archive-progress';panel.className='sn-wizard-manual-panel';panel.hidden=true;
        progressLayer.className='sn-game-library-progress sn-manual-progress';
        progressLayer.dataset.mode='game';
        const picture=grid && document.querySelector('#np-library-progress picture');
        if(picture)progressLayer.append(picture.cloneNode(true));
        panel.append(progressLayer);grid?.append(panel);
        const ratio=document.createElement('bdi'),count=document.createElement('div');
        count.className='sn-archive-count';count.hidden=true;
        ratio.className='sn-detection-ratio';ratio.hidden=true;
        const label=node('np-game-status-text'),meter=node('np-game-progress');
        meter.setAttribute('aria-labelledby',label.id);
        meter.before(count,ratio);
        const cancelControls=document.createElement('div'),cancelButton=document.createElement('button');
        cancelControls.className='sn-game-import-status-actions';cancelControls.hidden=true;
        cancelButton.type='button';cancelButton.className='btn btn-secondary';cancelButton.dataset.nativeImportCancel='';
        cancelControls.append(cancelButton);status.append(cancelControls);
        /** @param {boolean} active */
        function placeStatus(active) {
            const host=document.getElementById('np-library-actions');
            const inline=active && wizard?.getAttribute('data-file-source')==='library' && host;
            const actions=inline || status;
            if(cancelControls.parentElement!==actions)actions.append(cancelControls);
            const manual=active && !!grid && !inline;
            if(manual===!panel.hidden)return;
            status.classList.toggle('sn-library-loading-copy',manual);
            panel.hidden=!manual;
            if(manual){
                progressLayer.prepend(status);
                requestAnimationFrame(()=>{if(!panel.hidden)panel.scrollIntoView({block:'nearest',inline:'nearest'});});
            }else{
                statusPosition.after(status);
                ratio.hidden=count.hidden=true;
            }
        }
        /** @type {import('../docs/game-assets').GameAssetProfile[]} */let profiles=[];
        let draft=emptyDraft();
        /** @type {File[]} */let files=[];
        let disabled=false,locked=false,loadVersion=0,loadFailed=false;
        /** @type {AbortController|null} */let request=null;
        /** @type {AbortController|null} */let cancelRequest=null;
        /** Retain the result for the original upload promise, including a completion race. */
        /** @type {Promise<import('../docs/game-assets').GameAssetReceipt>|null} */let cancellationTask=null;
        /** @type {Promise<import('../docs/game-assets').GameAssetProfile[]>|null} */let loadPromise=null;
        /** @type {import('../docs/game-assets').GameAssetStatus|null} */let lastStatus=null;
        /** @type {AbortController|null} */let detectionRequest=null;
        /** @type {import('../docs/game-assets').GameAssetDetection|null} */let detection=null;
        /** Browser-local handles only; never persisted or uploaded wholesale. */
        /** @type {{files:File[],directory:boolean,offers?:import('../docs/game-assets').GameAssetProfile[]}|null} */let selectedInput=null;
        /** Short-lived local grant, never a path and never persisted in a draft. */
        /** @type {import('../docs/game-library').GameLibrarySelection|null} */let localSelection=null;
        let inputVersion=0;
        /** @param {string} key @param {Record<string,string|number>} [values] */
        const text=(key,values)=>translate(key,values);
        /** @param {import('../docs/game-assets').GameAssetProfile} profile */
        const sourceLocaleMessage=profile=>text('aiTeam.kind.dialogues')+' · '+text('graphics.sourceLanguage')+' — '+text('v3.formatEditor.required')+': '+(profile.source_locales || []).join(', ');
        const selected=()=>localSelection?.vn_profile?.profile_id===draft.profile_id && localSelection.vn_profile.version===draft.profile_version
            ? localSelection.vn_profile : profiles.find(profile=>profile.profile_id===draft.profile_id && profile.version===draft.profile_version);
        /** @param {string} target */
        const needsVNRescan=target=>draft.enabled && !draft.operation_id && !!localSelection?.vn_profile
            && localSelection.vn_target_locale!==target;
        /** @param {import('../docs/game-assets').GameAssetProfile|undefined} profile */
        const needsSourcePickers=profile=>!!profile && new Set(profileSources(profile).map(source=>portableName(basename(source.name)))).size!==profileSources(profile).length;
        /** @param {string} key @param {Record<string,string|number>} [values] @param {boolean} [floating] */
        const setStatus=(key,values,floating=false)=>{
            placeStatus(floating);
            status.hidden=false;ratio.hidden=count.hidden=true;
            node('np-game-status-text').textContent=text(key,values);
        };
        function paintCancel() {
            const pending=draft.state==='cancelling',active=!!request && !request.signal.aborted;
            cancelControls.hidden=!!cancelRequest || !draft.import_id || ['ready','failed','cancelled'].includes(draft.state) || !active && !pending;
            cancelButton.disabled=!!cancelRequest || !pending && lastStatus?.can_cancel!==true;
            cancelButton.textContent=text(cancelRequest?'gameAssets.cancelling':pending?'gameAssets.retryCancel':'gameAssets.cancelImport');
        }
        const output=document.getElementById('np-game-detection-status');
        const paintProgress=output && manualProgress(document,output,text);
        const estimate=typeof createGameProgress==='function'?createGameProgress(document.documentElement.lang):null;
        /** @param {string|null} key @param {Record<string,string|number>} [values] @param {import('../docs/game-assets').GameAssetDetectionProgress} [progress] */
        function detectionStatus(key,values,progress) {
            if(!output)return;
            delete output.dataset.issue;
            output.dataset.stage=key || '';
            output.hidden=!key;output.textContent=key?text(key,values):'';
            if(progress && estimate){
                const timing=estimate('checksum',progress.checkedBytes,progress.plannedBytes);
                if(timing.includes('≈'))output.textContent+=' · '+timing.slice(timing.indexOf('≈'));
            }else if(key==='gameAssets.detecting')estimate?.('',0,0);
            paintProgress?.(key,progress);
        }
        /** @param {import('../docs/game-assets').GameAssetDetection} result
         * @param {import('../docs/game-assets').GameAssetProfile[]} choices */
        function explainFolder(result,choices) {
            if(!output || !result.game_folder || result.matched)return;
            const matches=result.candidates.filter(c=>c.confirmed);
            const duplicates=new Set(matches.map(c=>c.root)).size>1;
            if(!duplicates && result.status!=='no_match')return;
            const blocked=result.candidates.find(c=>c.blocked);
            const issue=duplicates?'gameAssets.multipleRoots':blocked?.blocked==='read_only'?'gameAssets.readOnly':
                blocked?.blocked==='disabled'?'gameAssets.activationFailed':blocked?'gameAssets.unavailable':'gameAssets.folderMismatch';
            const closest=blocked || [...result.candidates].sort((a,b)=>b.fingerprint_count-a.fingerprint_count)[0];
            const label=choices.find(p=>p.profile_id===closest?.profile_id)?.name;
            result.folder_issue=issue;
            detectionStatus(issue);
            output.dataset.issue='true';
            const detail=document.createElement('span');
            detail.textContent=duplicates?[...new Set(matches.map(c=>c.root).filter(Boolean))].slice(0,3).join(' · ')
                :blocked?label || '':closest?.mismatch?text('gameLibrary.sourceMismatch')+' · '+closest.mismatch
                :closest?.missing.length?text('v3.translator.missing')+' · '+closest.missing.slice(0,3).join(' · ')
                    +(closest.missing.length>3?' (+'+(closest.missing.length-3)+')':''):'';
            if(detail.textContent)output.append(detail);
            const pick=document.getElementById('np-input-pick-directory');
            if(pick && directorySupported){
                const retry=document.createElement('button');retry.type='button';retry.className='btn btn-secondary';
                retry.textContent=text('gameAssets.chooseDirectory');
                retry.addEventListener('click',()=>pick.click());output.append(retry);
            }
            output.scrollIntoView?.({block:'nearest'});
        }
        /** @param {import('../docs/game-assets').GameAssetProfile} profile @param {number} [omitted] */
        function showScope(profile,omitted=0) {
            if(!output || !profile.import_kinds?.length)return;
            const info=document.createElement('span');
            info.className='sn-game-scope';
            const labels=profile.import_kinds.map(kind=>text(kind==='dialogue'?'wizard.intake.dialogue':'wizard.intake.image'));

            info.textContent=labels.join('  ·  ');
            output.append(info);
            if(omitted){
                const warning=document.createElement('strong');
                warning.className='sn-scope-warning';
                warning.textContent=text('wizard.feedback.omitted',{count:omitted});
                output.append(warning);
            }
        }
        function cancelDetection() {
            inputVersion++;
            if(detectionRequest){detectionRequest.abort(failure('gameAssets.detectionCancelled'));detectionRequest=null;detectionStatus(null);}
        }
        document.addEventListener('wizard:closing',()=>{if(detectionRequest)cancelDetection();});
        /** @param {number} bytes */
        const size=bytes=>{const unit=bytes>=1024**3?'GB':bytes>=1024**2?'MB':bytes>=1024?'KB':'B';
            return new Intl.NumberFormat(document.documentElement.lang || 'en',{maximumFractionDigits:1}).format(bytes/(unit==='GB'?1024**3:unit==='MB'?1024**2:unit==='KB'?1024:1))+' '+unit;};
        async function persist() {
            if(!(await bridge.write(OWNER,draft)))throw failure('wizard.draft.storage');
        }
        /** @param {import('../docs/game-assets').GameAssetImportKinds} importKinds */
        async function setImportKinds(importKinds,{detected=false}={}) {
            if(!validImportKinds(importKinds))throw failure('gameAssets.sameSelection');
            if(sameImportKinds(draft.import_kinds,importKinds))return true;
            if(draft.operation_id)throw failure('gameAssets.sameSelection');
            if((disabled && !detected) || locked || request || detectionRequest)throw failure('gameAssets.selectionLocked');
            const previous=draft.import_kinds,next=[...importKinds];
            draft.import_kinds=next;
            try{await persist();}
            catch(error){if(draft.import_kinds===next)draft.import_kinds=previous;throw error;}
            document.dispatchEvent(new CustomEvent('game-assets:state'));return true;
        }
        function profileOptions() {
            const filter=node('np-game-search').value.trim().toLocaleLowerCase();
            const control=node('np-game-profile');control.replaceChildren();
            const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent=text('gameAssets.selectProfile');control.append(placeholder);
            for(const profile of withOffers(profiles,selectedInput?.offers || [])) {
                const metadata=profileMetadata(profile,key=>text(key));
                if(profile.profile_id!==draft.profile_id && filter && ![profile.name,profile.engine,profile.edition,
                    ...metadata.flatMap(detail=>[detail.label,detail.code])].join(' ').toLocaleLowerCase().includes(filter))continue;
                const option=document.createElement('option');option.value=profile.profile_id;
                option.textContent=profile.name+(profile.edition?' · '+profile.edition:'')+' · '+metadata.map(detail=>detail.label).join(' / ');
                option.disabled=!profile.availability.read || !profile.availability.write;
                if(option.disabled)option.textContent+=' · '+text('gameAssets.unavailable');
                control.append(option);
            }
            if(localSelection?.vn_profile && selected()===localSelection.vn_profile){
                // Describe the current grant without exposing a reusable catalog option.
                const current=document.createElement('option');current.value=draft.profile_id;current.disabled=true;
                current.textContent=localSelection.vn_profile.name+' · '+text('gameLibrary.coverageUnknown');
                control.append(current);
            }else if(draft.profile_id && !selected()) {
                const absent=document.createElement('option');absent.value=draft.profile_id;absent.disabled=true;
                absent.textContent=text('gameAssets.profileUnavailable');control.append(absent);
            }
            control.value=draft.profile_id;
        }
        function render() {
            const profile=selected(),pending=!!draft.operation_id;
            node('np-game-assets').hidden=profiles.length===0 && !selectedInput?.offers?.length && !draft.enabled;
            node('np-game-enabled').checked=draft.enabled;
            node('np-game-enabled').disabled=disabled || locked || pending || !!detectionRequest;
            node('np-game-fields').hidden=!draft.enabled;
            node('np-standard-import').hidden=draft.enabled;
            for(const id of /** @type {const} */(['np-game-search','np-game-profile']))node(id).disabled=disabled || locked || pending || !!detectionRequest || !draft.enabled;
            // An unconfirmed upload can be reselected after reopening. Its
            // profile and intent stay frozen; the server verifies source bytes.
            for(const id of /** @type {const} */(['np-game-files','np-game-choose','np-game-directory','np-game-choose-directory']))node(id).disabled=disabled || locked || !!detectionRequest || !!draft.import_id && !draft.requires_upload || !draft.enabled;
            node('np-game-choose').disabled ||= !profile || !profile.availability.read || !profile.availability.write;
            node('np-game-choose-directory').disabled=node('np-game-choose').disabled;
            node('np-game-choose-directory').hidden=!directorySupported;
            node('np-game-choose').hidden=needsSourcePickers(profile);
            if(localSelection)for(const id of /** @type {const} */(['np-game-choose','np-game-choose-directory']))node(id).hidden=true;
            const help=node('np-game-profile-help');help.replaceChildren();
            if(!profile && draft.enabled)help.textContent=text('wizard.feedback.profileAction');
            if(profile) {
                const release=document.createElement('div');release.className='sn-profile-release-meta';
                for(const detail of profileMetadata(profile,key=>text(key))) {
                    const badge=document.createElement('span');badge.className='sn-profile-release-badge';badge.dataset.profileMetadata=detail.kind;
                    badge.dataset.metadataValue=detail.code;badge.textContent=detail.label;badge.title=detail.title+': '+detail.label;
                    badge.setAttribute('aria-label',badge.title);release.append(badge);
                }
                help.append(release);
                const readiness=document.createElement('span');readiness.className='sn-game-import-readiness';
                readiness.textContent=text(localSelection?.vn_profile?'gameLibrary.vnLimits':
                    profile.availability.read && profile.availability.write?'gameAssets.roundtrip':'gameAssets.unavailable');help.append(readiness);
                const description=document.createElement('p');description.className='form-help';description.textContent=profile.description || '';help.append(description);
                if(profile.source_locales?.length) {
                    const languages=document.createElement('p');languages.className='form-help';
                    languages.textContent=sourceLocaleMessage(profile);
                    help.append(languages);
                }
                const names=document.createElement('small');names.textContent=profileSources(profile).length>32
                    ?text('gameAssets.expectedSourceCount',{count:profileSources(profile).length})
                    :text('gameAssets.expectedFiles',{files:profileSources(profile).map(source=>source.name).join(', ')});help.append(names);
                node('np-game-files').accept=[...new Set(profileSources(profile).map(source=>'.'+source.name.split('.').pop()))].join(',');
            }
            sourcePickers.replaceChildren();sourcePickers.hidden=!!localSelection || !needsSourcePickers(profile) || directorySupported && !!profile && profileSources(profile).length>64;
            if(profile && !sourcePickers.hidden)for(const source of pending?draft.files:profileSources(profile)) {
                const row=document.createElement('label'),path=document.createElement('span'),input=document.createElement('input'),button=document.createElement('button');
                row.className='sn-game-import-source-picker';path.textContent=source.name;
                input.type='file';input.hidden=true;input.accept='.'+source.name.split('.').pop();
                button.type='button';button.className='btn btn-secondary btn-sm';button.textContent=text('gameAssets.chooseSource');
                button.setAttribute('aria-label',text('gameAssets.chooseArchive',{source:source.name}));
                button.disabled=node('np-game-choose').disabled;input.disabled=button.disabled;
                input.setAttribute('aria-label',text('gameAssets.chooseArchive',{source:source.name}));
                button.addEventListener('click',()=>input.click());
                input.addEventListener('change',()=>{const file=input.files?.[0];if(file)chooseSource(file,source.name).catch(error=>setStatus(problem(error).code || 'gameAssets.failed'));});
                row.append(path,input,button);sourcePickers.append(row);
            }
            const list=node('np-game-file-list');list.replaceChildren();
            for(const file of draft.files) {
                const row=document.createElement('li'),name=document.createElement('span'),weight=document.createElement('small');
                name.textContent=file.name;weight.textContent=size(file.size);row.append(name,weight);list.append(row);
            }
            node('np-game-retry').hidden=!pending || ['ready','cancelling','cancelled'].includes(draft.state);
            node('np-game-new-attempt').hidden=!['failed','cancelled'].includes(draft.state);
            node('np-game-new-attempt').disabled=disabled || locked;
            if(pending)node('np-game-assets').open=true;
            if(lastStatus)progress(lastStatus);
            else if(draft.state==='cancelling'){setStatus('gameAssets.cancelUnconfirmed',undefined,true);node('np-game-progress').hidden=true;}
            else if(draft.state==='cancelled'){setStatus('gameAssets.cancelled');node('np-game-progress').hidden=true;}
            const ended=!!draft.operation_id && ['failed','cancelled'].includes(draft.state);
            const retry=node('np-game-new-attempt');
            if(ended && status.dataset.ended!=='true') {
                status.dataset.ended='true';
                requestAnimationFrame(()=>{if(!retry.hidden && retry.isConnected)retry.scrollIntoView({block:'end'});});
            }
            if(!ended)delete status.dataset.ended;
            paintCancel();
        }
        /** @param {import('../docs/game-assets').GameAssetStatus} value */
        function progress(value) {
            lastStatus=value;
            if(object(value.inspection) && Number.isSafeInteger(value.inspection.dialogue) && value.inspection.dialogue>=0
                && Number.isSafeInteger(value.inspection.image) && value.inspection.image>=0)
                draft.inspection={dialogue:value.inspection.dialogue,image:value.inspection.image};
            const current=/** @type {import('../docs/game-assets').GameAssetProgress} */(value.state==='receiving' && value.upload && (!value.progress?.phase || value.progress.phase==='upload')
                ? {phase:'upload',done:value.upload.received_bytes,total:value.upload.total_bytes}
                : object(value.progress)?value.progress:{});
            const phase=typeof current.phase==='string'?current.phase:'preparing';
            // The transfer counter belongs to one stage, never to the import as a whole.
            const boundary=typeof current.total==='number' && current.total>0 && current.done===current.total;
            const caption=boundary && phase==='upload' && value.state==='receiving'
                ?'gameAssets.phase.verifying_upload'
                :boundary && phase==='seal'?'gameAssets.phase.preparing'
                :Object.hasOwn(PHASE_LABELS,phase)?PHASE_LABELS[phase]:PHASE_LABELS.preparing;
            if(value.state==='failed') {
                setStatus('gameAssets.failed');
                const error=document.createElement('small');error.textContent=typeof value.error!=='string' && value.error?.code==='unsupported_filesystem'
                    ?text('project.unsupportedFilesystem'):typeof value.error==='string'?value.error: value.error?.message || '';
                node('np-game-status-text').append(error);
            } else setStatus(value.state==='cancelling'?'gameAssets.cancelling':value.state==='cancelled'?'gameAssets.cancelled'
                :value.uncertain?'gameAssets.connectionLost':value.reconnecting?'gameAssets.reconnecting':value.state==='ready'?'gameAssets.ready'
                : value.requires_upload && !value.uploading?'gameAssets.reselectArchives':caption,undefined,
                (!!request && !request.signal.aborted || !!cancelRequest || draft.state==='cancelling') && ACTIVE_STATES.includes(value.state));
            const bytes=phase==='seal' || phase==='upload' || phase==='uploading' || phase==='verifying_upload';
            const amount=/** @param {number} n */n=>bytes?size(n):n.toLocaleString();
            const bar=node('np-game-progress');bar.hidden=!['receiving','preparing'].includes(value.state) || !!value.uncertain || !!value.requires_upload && !value.uploading;
            let timing='';
            if(!bar.hidden && typeof current.done==='number' && typeof current.total==='number' && Number.isSafeInteger(current.done) && Number.isSafeInteger(current.total) && current.total>0 && current.done>=0 && current.done<current.total) {
                bar.max=current.total;bar.value=current.done;
                ratio.hidden=panel.hidden;
                timing=estimate?.(phase,current.done,current.total) || '';
                ratio.textContent=timing.split(' · ')[0] || Math.floor(current.done*100/current.total)+'%';
                if(!ratio.hidden && timing.includes('%'))timing=timing.split(' · ').slice(1).join(' · ');
                const detail=amount(current.done)+' / '+amount(current.total)+(timing?' · '+timing:'');
                if(panel.hidden)label.append(document.createTextNode(' · '+detail));
                else {count.hidden=false;count.textContent=detail;}
            } else {
                bar.removeAttribute('value');
                if(phase!=='copy_original')estimate?.('',0,0);
            }
            if(!panel.hidden && value.state==='cancelling')bar.hidden=false;
            if(typeof current.member_name==='string') {
                const member=document.createElement('small');member.textContent=[current.source_name,current.member_name].filter(name=>typeof name==='string').join(' · ');
                node('np-game-status-text').append(member);
            }
            if(value.state==='cancelled' && object(value.project)) {
                const kept=document.createElement('small');kept.textContent=text('gameAssets.cancelledProjectKept');node('np-game-status-text').append(kept);
            }
            if(value.can_cancel===false && ['receiving','preparing'].includes(value.state)) {
                const finishing=document.createElement('small');finishing.textContent=text('gameAssets.finalizing');node('np-game-status-text').append(finishing);
            }
            paintCancel();
            const host=document.getElementById('np-library-actions');
            if(host && cancelControls.parentElement===host){
                const label=node('np-game-status-text').firstChild?.textContent || text(caption);
                const eta=timing.includes('≈')?' · '+timing.slice(timing.indexOf('≈')):'';
                const counter=bar.hidden || !bar.hasAttribute('value')?'':amount(bar.value)+' / '+amount(bar.max)+eta;
                document.dispatchEvent(new CustomEvent('game-library:stage',{detail:{
                    label,counter,done:bar.value,total:counter?bar.max:0
                }}));
            }
        }
        /** The paths (including any nested root) stay in the browser. The host
         * receives only IDs of published anchors that occur in this directory.
         * @param {ReturnType<typeof inputIndex>} index @param {AbortSignal} signal */
        async function discover(index,signal) {
            try{
                const anchors=matchingAnchors(await api.request('/api/v1/game-assets/profiles?discover=1',{signal}),index);
                const active=new Set(profiles.filter(available).map(profile=>profile.profile_id));
                const wanted=anchors.filter(entry=>!active.has(entry.profile_id)),offers=[];
                for(let offset=0;offset<wanted.length;offset+=256){
                    signal.throwIfAborted();
                    const batch=new Map(wanted.slice(offset,offset+256).map(entry=>[entry.profile_id,entry]));
                    const response=await api.request('/api/v1/game-assets/profiles/candidates',{
                        method:'POST',signal,json:{profile_ids:[...batch.keys()]}});
                    if(!object(response) || response.success!==true)throw failure('gameAssets.invalidProfiles');
                    const items=profileList(response,true);
                    if(items.length!==batch.size)throw failure('gameAssets.invalidProfiles');
                    for(const profile of items){
                        const entry=batch.get(profile.profile_id);
                        if(!entry || entry.version!==profile.version ||
                            !profileSources(profile).some(source=>source.name===entry.anchor))throw failure('gameAssets.invalidProfiles');
                        offers.push(profile);
                    }
                }
                return {offers,anchored:anchors.length>0,anchors};
            }catch(error){
                signal.throwIfAborted();
                if(problem(error).code==='gameAssets.invalidProfiles')throw error;
                throw failure('gameAssets.profilesFailed');
            }
        }
        /** Only send known profile IDs after local verification. Roots, file names and bytes stay local.
         * @param {import('../docs/game-assets').GameAssetCandidate[]} matches
         * @param {import('../docs/game-assets').GameAssetDiscoveryEntry[]} anchors
         * @param {import('../docs/game-assets').GameAssetProfile[]} choices @param {AbortSignal} signal */
        async function resolveEditions(matches,anchors,choices,signal) {
            /** @typedef {import('../docs/game-assets').GameAssetCandidate} Match */
            /** @type {Set<Match>} */const hidden=new Set();
            const pinned=new Map(anchors.map(a=>[a.profile_id,a.version]));
            const definitions=new Map(choices.map(p=>[p.profile_id,p]));
            /** @type {Map<string,Match[]>} */const roots=new Map();
            for(const match of matches){
                if(pinned.get(match.profile_id)!==match.version)continue;
                const list=roots.get(match.root) || [];list.push(match);roots.set(match.root,list);
            }
            const rows=[...roots.values()].filter(row=>row.length>1);
            if(!rows.length || rows.length>256 || rows.reduce((n,row)=>n+row.length,0)>4096)return hidden;
            const groups=rows.map(row=>row.map(m=>m.profile_id));
            const reply=await api.request('/api/v1/game-assets/profiles/resolve',{method:'POST',signal,json:{groups}});
            signal.throwIfAborted();
            if(!object(reply) || reply.success!==true || !Array.isArray(reply.suppressed) || reply.suppressed.length!==groups.length)
                throw failure('gameAssets.invalidProfiles');
            const locale=/** @type {HTMLSelectElement|null} */(document.getElementById('np-source-locale'))?.value;
            for(const [i,row] of rows.entries()){
                const ids=reply.suppressed[i];
                if(!Array.isArray(ids) || ids.length>=row.length || new Set(ids).size!==ids.length || ids.some(id=>!groups[i].includes(id)))
                    throw failure('gameAssets.invalidProfiles');
                for(const match of row)if(ids.includes(match.profile_id))hidden.add(match);
                // Narrow only when the user's scope or language distinguishes complete profiles.
                // Missing metadata is never evidence against a competing edition.
                const current=row.filter(m=>!hidden.has(m));
                const byScope=current.every(m=>definitions.get(m.profile_id)?.import_kinds?.length)
                    ?current.filter(m=>draft.import_kinds.every(k=>definitions.get(m.profile_id)?.import_kinds?.includes(k))):[];
                const scoped=byScope.length?byScope:current;
                const byLocale=locale && draft.import_kinds.includes('dialogue') &&
                    scoped.every(m=>definitions.get(m.profile_id)?.source_locales?.length)
                    ?scoped.filter(m=>definitions.get(m.profile_id)?.source_locales?.includes(locale)):[];
                const keep=new Set(byLocale.length?byLocale:scoped);
                for(const match of current)if(!keep.has(match))hidden.add(match);
            }
            return hidden;
        }
        /** @param {import('../docs/game-assets').GameAssetProfile} offer
         * @param {import('../docs/game-assets').GameAssetDetection} result @param {AbortSignal} signal */
        async function activate(offer,result,signal) {
            const confirmed=result.candidates.filter(c=>c.confirmed && c.profile_id===offer.profile_id && c.version===offer.version);
            if(!offer.auto_enable || confirmed.length!==1)throw failure('gameAssets.ambiguousArchives');
            signal.throwIfAborted();
            if(locked || draft.operation_id)throw failure('gameAssets.selectionLocked');
            detectionStatus('gameAssets.activating',{name:offer.name});
            try{
                const response=await api.request('/api/v1/game-assets/profiles/activate',{method:'POST',signal,
                    json:{profile_id:offer.profile_id,profile_version:offer.version}});
                signal.throwIfAborted();
                if(!object(response) || response.success!==true)throw failure('gameAssets.activationFailed');
                const items=profileList(response),active=items.find(item=>item.profile_id===offer.profile_id && item.version===offer.version);
                // Authorization changed. The exact edition and the complete set
                // of bytes we verified must still describe the same profile.
                const pinned=new Map(profileSources(offer).map(file=>[file.name,file.sha256]));
                if(!active || !available(active) || profileSources(active).length!==pinned.size
                    || profileSources(active).some(file=>!file.sha256 || file.sha256!==pinned.get(file.name)))
                    throw failure('gameAssets.activationFailed');
                ++loadVersion;loadFailed=false;profiles=items;loadPromise=Promise.resolve(items);
                return active;
            }catch{
                signal.throwIfAborted();
                throw failure('gameAssets.activationFailed');
            }
        }
        async function load(strict=false) {
            const version=++loadVersion;
            const requestProfiles=client.profiles().then(items=>{if(version===loadVersion){loadFailed=false;profiles=items;profileOptions();render();document.dispatchEvent(new CustomEvent('game-assets:state'));}return items;})
            loadPromise=requestProfiles.catch(()=>{if(version===loadVersion){loadFailed=true;if(draft.enabled)setStatus('gameAssets.profilesFailed');}return [];});
            if(strict)try{return await requestProfiles;}catch{throw failure('gameAssets.profilesFailed');}
            return loadPromise;
        }
        /** @param {import('../docs/game-assets').GameAssetDraft|null} [value] @param {{import_kinds?:import('../docs/game-assets').GameAssetImportKinds}} [options] */
        function reset(value=null,{import_kinds:importKinds}={}) {
            estimate?.('',0,0);
            if(value!==null && !validDraft(value))throw failure('gameAssets.invalidDraft');
            if(importKinds!==undefined && (!validImportKinds(importKinds) || value!==null && !sameImportKinds(value.import_kinds,importKinds)))throw failure('gameAssets.sameSelection');
            cancelDetection();hasher.cancel();detection=null;selectedInput=null;localSelection=null;detectionStatus(null);
            request?.abort(failure('gameAssets.detached'));request=null;
            cancelRequest?.abort(failure('gameAssets.detached'));cancelRequest=null;cancellationTask=null;
            placeStatus(false);
            draft=value===null?emptyDraft():structuredClone(value);files=[];lastStatus=null;
            if(value===null && importKinds!==undefined)draft.import_kinds=[...importKinds];
            node('np-game-files').value='';node('np-game-directory').value='';node('np-game-search').value='';node('np-game-status').hidden=true;
            node('np-game-assets').open=draft.enabled;profileOptions();render();void load();
        }
        async function chooseEnabled() {
            if(disabled || locked || draft.operation_id)return;
            cancelDetection();draft.enabled=node('np-game-enabled').checked;render();await persist();
            document.dispatchEvent(new CustomEvent('game-assets:state'));
        }
        async function chooseProfile() {
            if(disabled || locked || draft.operation_id || detectionRequest)return;
            cancelDetection();
            localSelection=null;
            let profile=withOffers(profiles,selectedInput?.offers || []).find(item=>item.profile_id===node('np-game-profile').value);
            draft.profile_id='';draft.profile_version='';
            draft.files=[];files=[];node('np-game-files').value='';node('np-game-directory').value='';lastStatus=null;node('np-game-status').hidden=true;
            let selectionError='';
            if(profile?.auto_enable){
                if(!detection || !selectedInput?.directory)throw failure('gameAssets.selectProfile');
                const controller=new AbortController();detectionRequest=controller;
                render();document.dispatchEvent(new CustomEvent('game-assets:state'));
                try {
                    await persist();
                    profile=await activate(profile,detection,controller.signal);
                    controller.signal.throwIfAborted();
                } catch(error) {
                    if(controller.signal.aborted)return;
                    profile=undefined;selectionError=problem(error).code || 'gameAssets.activationFailed';
                } finally {
                    if(detectionRequest===controller){detectionRequest=null;render();document.dispatchEvent(new CustomEvent('game-assets:state'));}
                }
            }
            draft.profile_id=profile?.profile_id || '';draft.profile_version=profile?.version || '';
            if(profile && selectedInput) {
                try {
                    const complete=detection?.candidates.filter(candidate=>candidate.profile_id===profile?.profile_id && !candidate.missing.length) || [];
                    const confirmed=complete.filter(candidate=>candidate.confirmed);
                    const root=confirmed.length===1?confirmed[0].root:complete.length===1?complete[0].root:undefined;
                    files=mapInput(selectedInput.files,profile,selectedInput.directory,root);
                    draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
                } catch(error) {selectionError=problem(error).code || 'gameAssets.wrongArchives';setStatus(selectionError);}
            }
            // Manual selection is a choice, not fresh fingerprint evidence.
            // The original detection candidates remain available as facts.
            detectionStatus(selectionError || (profile?'gameAssets.profileSelected':null),profile?{name:profile.name,count:files.length}:undefined);
            profileOptions();render();await persist();document.dispatchEvent(new CustomEvent('game-assets:state'));
            if(profile && files.length && selectedInput?.directory && detection?.candidates.some(c=>c.confirmed && c.profile_id===profile?.profile_id))
                document.dispatchEvent(new CustomEvent('game-assets:folder-profile'));
        }
        /** @param {File[]} input @param {import('../docs/game-assets').GameAssetProfile} profile @param {boolean} directory @param {string} [root] */
        function mapInput(input,profile,directory,root) {
            if(directory)return selectDirectoryFiles(input,profile,{root});
            const sources=profileSources(profile),result=[];
            for(const file of input) {
                const exact=sources.find(source=>source.name===file.name),matches=exact?[exact]:sources.filter(source=>basename(source.name)===file.name);
                if(matches.length>1)throw failure('gameAssets.ambiguousArchives');
                if(matches.length===1)result.push(bindSource(file,matches[0].name));
            }
            if(new Set(result.map(file=>portableName(file.name))).size!==result.length)throw failure('gameAssets.ambiguousArchives');
            completePackages(profile,result.map(file=>file.name));return result;
        }
        /** @param {File[]} input @param {import('../docs/game-assets').GameAssetInputOptions} [options] */
        async function selectInputFiles(input,{directory=false,signal}={}) {
            if(disabled || locked || draft.operation_id || request)throw failure('gameAssets.selectionLocked');
            cancelDetection();
            localSelection=null;
            const controller=new AbortController(),version=inputVersion;
            detectionRequest=controller;
            const abort=()=>controller.abort(signal?.reason || failure('gameAssets.detectionCancelled'));
            if(signal?.aborted)abort();else signal?.addEventListener('abort',abort,{once:true});
            const inputSnapshot=[...input];
            // A new local choice replaces the old unsubmitted selection even
            // when reading paths or hashing later fails. Never leave old bytes
            // importable under the UI label of a failed replacement folder.
            draft={...emptyDraft(),import_kinds:[...draft.import_kinds]};files=[];selectedInput=null;lastStatus=null;detection=null;
            node('np-game-files').value='';node('np-game-directory').value='';node('np-game-status').hidden=true;
            profileOptions();detectionStatus('gameAssets.detecting');render();document.dispatchEvent(new CustomEvent('game-assets:state'));
            try {
                await persist();
                if(controller.signal.aborted || version!==inputVersion)throw controller.signal.reason || failure('gameAssets.detectionCancelled');
                if(loadPromise)await loadPromise;else if(!profiles.length)await load();
                controller.signal.throwIfAborted();
                if(directory && loadFailed)await load(true);
                controller.signal.throwIfAborted();
                const index=inputIndex(inputSnapshot,directory);
                const {offers,anchored,anchors}=directory?await discover(index,controller.signal):{offers:[],anchored:false,anchors:[]};
                const choices=withOffers(profiles,offers);
                const result=await detectProfiles(inputSnapshot,choices,{directory,signal:controller.signal,hashFile:hashFile || hasher.hashFile,
                    resolve:matches=>resolveEditions(matches,anchors,choices,controller.signal),
                    onProgress:progress=>{
                        if(version===inputVersion && detectionRequest===controller && !controller.signal.aborted)
                            detectionStatus('gameAssets.detectionProgress',{done:size(progress.checkedBytes),total:size(progress.plannedBytes)},progress);
                    }},index);
                if(controller.signal.aborted || version!==inputVersion)throw controller.signal.reason || failure('gameAssets.detectionCancelled');
                if(locked || draft.operation_id)throw failure('gameAssets.selectionLocked');
                // Some games use very common names such as 0.txt. An unrelated
                // text-only folder with no matching digest is still a valid import.
                const textOnly=inputSnapshot.every(file=>/\.txt$/i.test(file.name));
                if(directory && (result.candidates.some(c=>c.confirmed || c.blocked || c.fingerprint_count>0)
                    || !textOnly && (anchored || result.status==='no_match' && result.candidates.some(c=>!c.missing.length))))result.game_folder=true;
                let profile=choices.find(profile=>profile.profile_id===result.profile_id);
                if(profile?.auto_enable && result.matched)profile=await activate(profile,result,controller.signal);
                if(controller.signal.aborted || version!==inputVersion)throw controller.signal.reason || failure('gameAssets.detectionCancelled');
                if(locked || draft.operation_id)throw failure('gameAssets.selectionLocked');
                const confirmed=new Set(result.candidates.filter(c=>c.confirmed).map(c=>c.profile_id));
                selectedInput={files:inputSnapshot,directory,offers:offers.filter(offer=>confirmed.has(offer.profile_id))};
                detection=result;files=[];draft.files=[];draft.enabled=result.matched;
                draft.profile_id=profile?.profile_id || '';draft.profile_version=profile?.version || '';
                if(profile && result.matched) {
                    files=mapInput(inputSnapshot,profile,directory,result.root);
                    draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
                    detectionStatus('gameAssets.detected',{name:profile.name,count:files.length});
                    showScope(profile,directory?skippedImages(index,profile,result.root || ''):0);
                } else detectionStatus(result.status==='ambiguous'?'gameAssets.detectionAmbiguous':result.status==='unverified'?'gameAssets.detectionUnverified':
                    result.game_folder?'gameAssets.folderMismatch':'gameAssets.detectionNoMatch',
                    {count:result.candidates.filter(candidate=>candidate.confirmed).length});
                explainFolder(result,choices);
                if (output && result.status==='ambiguous' && !result.folder_issue) {
                    const options=document.createElement('div');
                    options.className='sn-matching-editions';
                    for (const offer of choices.filter(p=>confirmed.has(p.profile_id))) {
                        const pick=document.createElement('button');
                        pick.className='btn btn-secondary';pick.type='button';
                        pick.textContent=[offer.name,offer.edition].filter(Boolean).join(' · ');
                        pick.addEventListener('click',async()=>{
                            if(disabled || locked || detectionRequest || draft.operation_id || detection!==result)return;
                            try {
                                node('np-game-search').value='';
                                profileOptions();
                                node('np-game-profile').value=offer.profile_id;
                                if(node('np-game-profile').value!==offer.profile_id)return;
                                draft.enabled=true;
                                await chooseProfile();
                            } catch(error) {detectionStatus(problem(error).code || 'gameAssets.activationFailed');}
                        });
                        options.append(pick);
                    }
                    output.append(options);
                    output.scrollIntoView?.({block:'nearest'});
                }
                lastStatus=null;node('np-game-status').hidden=true;profileOptions();await persist();
                if(version!==inputVersion || controller.signal.aborted)throw controller.signal.reason || failure('gameAssets.detectionCancelled');
                node('np-game-assets').open=!result.matched && result.status!=='no_match';
                return result;
            } catch(error) {
                if(version===inputVersion && !controller.signal.aborted)detectionStatus(problem(error).code || 'gameAssets.failed');
                throw error;
            } finally {
                signal?.removeEventListener('abort',abort);
                if(detectionRequest===controller){
                    if(controller.signal.aborted)detectionStatus(null);
                    detectionRequest=null;render();document.dispatchEvent(new CustomEvent('game-assets:state'));
                }
            }
        }
        /** @param {import('../docs/game-library').GameLibrarySelection} selection */
        async function selectLibrarySelection(selection) {
            if(disabled || locked || draft.operation_id || request || detectionRequest)throw failure('gameAssets.selectionLocked');
            if(!object(selection) || !identity(selection.selection_id) || !identity(selection.installation_id)
                || typeof selection.profile_id!=='string' || !PROFILE_ID.test(selection.profile_id)
                || typeof selection.profile_version!=='string' || !VERSION.test(selection.profile_version)
                || !unicode(selection.name,500) || !selection.name.trim()
                || !['confirmed','ambiguous','unverified'].includes(selection.status)
                || !Array.isArray(selection.files) || !selection.files.length || selection.files.length>MAX_GAME_SOURCES)
                throw failure('gameAssets.invalidReceipt');
            const chosen=structuredClone(selection);
            const transient=chosen.vn_profile;
            if(chosen.profile_id.startsWith('vn_auto:')?(
                chosen.status!=='unverified' || !languageTag(chosen.vn_target_locale) || !validProfile(transient) || transient.auto_enable
                || transient.profile_id!==chosen.profile_id || transient.version!==chosen.profile_version
                || transient.sources.some(source=>source.rules!==undefined && (!Array.isArray(source.rules)
                    || source.rules.some(rule=>!object(rule) || !['dialogue','image'].includes(rule.kind)))))
                :transient!==undefined || chosen.vn_target_locale!==undefined)throw failure('gameAssets.invalidReceipt');
            cancelDetection();const version=inputVersion,controller=new AbortController();detectionRequest=controller;
            try {
                // The wizard may have cached the catalog before Steam enabled the recipe.
                if(loadPromise)await loadPromise;
                if(controller.signal.aborted || version!==inputVersion)throw failure('gameAssets.detectionCancelled');
                if(!transient && !profiles.some(entry=>entry.profile_id===chosen.profile_id && entry.version===chosen.profile_version
                    && entry.availability.read && entry.availability.write)){
                    await load(true);
                }
                if(controller.signal.aborted || version!==inputVersion)throw failure('gameAssets.detectionCancelled');
                const profile=transient || profiles.find(item=>item.profile_id===chosen.profile_id && item.version===chosen.profile_version);
                if(!profile || !profile.availability.read || !profile.availability.write)throw failure('gameAssets.profileUnavailable');
                const required=profileSources(profile),allowed=new Set(required.map(source=>source.name));
                if(chosen.files.length!==required.length || chosen.files.some(file=>!object(file) || !sourceName(file.name) || !allowed.has(file.name)
                    || !Number.isSafeInteger(file.size) || file.size<1 || file.size>MAX_SOURCE_BYTES
                    || !Number.isSafeInteger(file.last_modified) || file.last_modified<0)
                    || new Set(chosen.files.map(file=>portableName(file.name))).size!==chosen.files.length
                    || chosen.files.reduce((total,file)=>total+file.size,0)>MAX_SOURCE_BYTES)throw failure('gameAssets.invalidReceipt');
                completePackages(profile,chosen.files.map(file=>file.name));
                localSelection=chosen;selectedInput=null;files=[];lastStatus=null;
                draft={...emptyDraft(),import_kinds:[...draft.import_kinds],enabled:true,
                    profile_id:chosen.profile_id,profile_version:chosen.profile_version,files:structuredClone(chosen.files)};
                detection={matched:chosen.status==='confirmed',status:chosen.status,
                    profile_id:chosen.profile_id,root:'',selected_files:chosen.files.length,ignored_files:0,
                    candidates:[{profile_id:chosen.profile_id,version:chosen.profile_version,root:'',confirmed:chosen.status==='confirmed',missing:[],fingerprint_count:required.filter(source=>source.sha256).length}]};
                node('np-game-files').value='';node('np-game-directory').value='';node('np-game-status').hidden=true;
                node('np-game-assets').open=false;profileOptions();render();
                detectionStatus(transient?'gameLibrary.vnSelected':chosen.status==='confirmed'?'gameAssets.detected':'gameAssets.profileSelected',{name:profile.name,count:chosen.files.length});
                showScope(profile);
                await persist();
                if(controller.signal.aborted || version!==inputVersion)throw failure('gameAssets.detectionCancelled');
                document.dispatchEvent(new CustomEvent('game-assets:state'));
            } finally {
                if(detectionRequest===controller){detectionRequest=null;render();document.dispatchEvent(new CustomEvent('game-assets:state'));}
            }
        }
        async function chooseFiles(directory=false) {
            if(disabled || locked || draft.import_id && !draft.requires_upload)return;
            localSelection=null;
            const profile=selected();if(!profile)throw failure('gameAssets.selectProfile');
            cancelDetection();detection=null;detectionStatus(null);
            selectedInput={files:Array.from(node(directory?'np-game-directory':'np-game-files').files || []),directory};
            let chosen=directory?selectDirectoryFiles(Array.from(node('np-game-directory').files || []),profile):Array.from(node('np-game-files').files || []).map(file=>{
                const sources=profileSources(profile);
                const exact=sources.find(source=>source.name===file.name);
                const matches=exact?[exact]:sources.filter(source=>basename(source.name)===file.name);
                if(matches.length>1)throw failure('gameAssets.ambiguousArchives');
                if(matches.length!==1)throw failure('gameAssets.wrongArchives');
                return bindSource(file,matches[0].name);
            });
            const allowed=new Set(profileSources(profile).map(source=>source.name));
            const names=chosen.map(file=>portableName(file.name));
            if(chosen.length>MAX_GAME_SOURCES || new Set(names).size!==names.length || chosen.some(file=>!allowed.has(file.name)))throw failure('gameAssets.wrongArchives');
            if(draft.operation_id) {
                if(directory && chosen.length>draft.files.length)chosen=scopedFiles(profile,chosen,draft.import_kinds);
                const byName=new Map(chosen.map(file=>[file.name,file]));
                if(chosen.length!==draft.files.length || draft.files.some(file=>byName.get(file.name)?.size!==file.size))throw failure('gameAssets.sameSelection');
                files=draft.files.map(file=>{const selected=byName.get(file.name);if(!selected)throw failure('gameAssets.sameSelection');return selected;});
            } else {
                files=chosen;
                draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
            }
            if(!draft.operation_id){lastStatus=null;node('np-game-status').hidden=true;}
            render();await persist();document.dispatchEvent(new CustomEvent('game-assets:state'));
        }
        /** @param {File} file @param {string} name */
        function bindSource(file,name) {
            if(!sourceName(name) || file.name!==name && file.name!==basename(name))throw failure('gameAssets.wrongArchives');
            // A File built from a Blob retains the same bytes without reading
            // them. Its name is the explicitly selected profile source path.
            return file.name===name?file:new File([file],name,{type:file.type,lastModified:file.lastModified});
        }
        /** @param {File} file @param {string} name */
        async function chooseSource(file,name) {
            if(disabled || locked || draft.import_id && !draft.requires_upload)return;
            localSelection=null;
            const profile=selected();if(!profile || !profileSources(profile).some(source=>source.name===name))throw failure('gameAssets.wrongArchives');
            const selectedFile=bindSource(file,name),byName=new Map(files.map(file=>[file.name,file]));
            if(draft.operation_id && !draft.files.some(file=>file.name===name && file.size===selectedFile.size))throw failure('gameAssets.sameSelection');
            byName.set(name,selectedFile);
            files=(draft.operation_id?draft.files:profileSources(profile)).flatMap(source=>{const file=byName.get(source.name);return file?[file]:[];});
            if(!draft.operation_id){
                draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
                lastStatus=null;node('np-game-status').hidden=true;
            }
            render();await persist();
        }
        /** @param {{name:string,folder:string,source_locale:string,target_locale:string,import_kinds:import('../docs/game-assets').GameAssetImportKinds,videos?:boolean}} values */
        async function importFiles({name,folder,source_locale,target_locale,import_kinds:importKinds,videos}) {
            if(!draft.enabled)throw failure('gameAssets.selectProfile');
            const languages={source_locale,target_locale};
            if(!languagePair(languages) || !validImportKinds(importKinds) || !sameImportKinds(draft.import_kinds,importKinds))throw failure('gameAssets.sameSelection');
            importKinds=[...importKinds];
            if(loadPromise)await loadPromise;
            if(!sameImportKinds(draft.import_kinds,importKinds))throw failure('gameAssets.sameSelection');
            if(needsVNRescan(target_locale))throw failure('gameAssets.vnRescan');
            if(draft.state==='cancelling') {
                const cancelled=await cancelImport();
                if(cancelled.state==='ready')return cancelled;
                throw failure(cancelled.state==='failed'?'gameAssets.failed':'gameAssets.cancelled');
            }
            request?.abort(failure('gameAssets.detached'));request=new AbortController();
            const controller=request,signal=controller.signal,libraryAttempt=!!localSelection;
            document.dispatchEvent(new CustomEvent('game-assets:state'));
            try {
            if(draft.operation_id) {
                if(name!==draft.name || folder!==draft.folder || source_locale!==draft.source_locale || target_locale!==draft.target_locale)throw failure('gameAssets.sameSelection');
                try {
                    const value=await client.resume(draft.operation_id,{signal,onProgress:progress,languages:draft,import_kinds:draft.import_kinds});
                    draft.import_id=draft.operation_id;draft.state=value.state;draft.requires_upload=value.requires_upload===true;await persist();
                    if(!draft.requires_upload) {
                        if(value.state==='failed')throw failure(typeof value.error!=='string' && value.error?.code==='unsupported_filesystem'
                            ?'project.unsupportedFilesystem':'gameAssets.failed',typeof value.error!=='string' && value.error?.code==='unsupported_filesystem'
                            ?text('project.unsupportedFilesystem'):typeof value.error==='string'?value.error:value.error?.message);
                        if(value.state==='cancelled')throw failure('gameAssets.cancelled');
                        return value;
                    }
                    render();
                } catch(error) {
                    if(problem(error).status!==404)throw error;
                }
                if(!localSelection && (files.length!==draft.files.length || files.some((file,index)=>file.name!==draft.files[index].name
                    || file.size!==draft.files[index].size)))throw failure('gameAssets.reselectArchives');
            }
            const profile=selected();
            if(!profile || !profile.availability.read || !profile.availability.write)throw failure('gameAssets.selectProfile');
            if(!sourceLocaleAllowed(profile,source_locale,importKinds)) {
                throw failure('gameAssets.sourceLocaleMismatch',sourceLocaleMessage(profile));
            }
            if(!files.length && !localSelection)throw failure('gameAssets.chooseFiles');
            if(!draft.operation_id) {
                if(selectedInput?.directory && detection?.candidates.some(c=>c.confirmed && c.profile_id===profile.profile_id)){
                    const scoped=scopedFiles(profile,files,importKinds);
                    if(!scoped.length)throw failure('gameAssets.chooseFiles');
                    files=scoped;
                    draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
                }
                draft.operation_id=api.operationId();draft.name=name;draft.folder=folder;
                draft.source_locale=source_locale;draft.target_locale=target_locale;
                draft.state='submitted';await persist();render();
            }
            progress({state:'preparing',progress:{phase:'uploading'}});
            try {
                const plan={operation_id:draft.operation_id,name:draft.name,folder:draft.folder,...(typeof videos==='boolean'?{videos}:{}),
                    source_locale:draft.source_locale,target_locale:draft.target_locale,import_kinds:draft.import_kinds};
                const options={signal,onProgress:/** @param {import('../docs/game-assets').GameAssetReceipt} value */value=>{
                    draft.import_id=draft.operation_id;if(draft.state!=='cancelling')draft.state=value.state;draft.requires_upload=value.requires_upload===true;progress(value);
                }};
                const result=localSelection?await client.importLibrary({...plan,selection_id:localSelection.selection_id},options)
                    :await client.importFiles({...plan,profile,files},options);
                draft.import_id=draft.operation_id;draft.state=result.state;draft.requires_upload=result.requires_upload===true;await persist();
                if(result.state==='failed')throw failure(typeof result.error!=='string' && result.error?.code==='unsupported_filesystem'
                    ?'project.unsupportedFilesystem':'gameAssets.failed',typeof result.error!=='string' && result.error?.code==='unsupported_filesystem'
                    ?text('project.unsupportedFilesystem'):typeof result.error==='string'?result.error:result.error?.message);
                if(result.state==='cancelled')throw failure('gameAssets.cancelled');
                files=[];node('np-game-files').value='';render();return result;
            } catch(error) {
                const cause=problem(error);
                if(libraryAttempt && !draft.import_id && !cause.uncertain && cause.status!==undefined && !signal.aborted) {
                    // A rejected/expired grant may never have allocated a native
                    // operation. Only a canonical 404 proves it is safe to let
                    // the user choose again; an unavailable read or lost ACK
                    // must keep the durable intent and its source lock.
                    let absent=false;
                    try {
                        snapshot(await api.request('/api/v1/game-assets/imports/'+draft.operation_id,{signal}),
                            draft.operation_id,draft,draft.import_kinds);
                    } catch(probe) {absent=problem(probe).status===404;}
                    if(absent && request===controller && !signal.aborted) {
                        localSelection=null;selectedInput=null;files=[];detection=null;lastStatus=null;
                        draft={...emptyDraft(),import_kinds:[...draft.import_kinds]};
                        detectionStatus(null);profileOptions();await persist();render();
                    }
                }
                if(!libraryAttempt && !draft.import_id && !cause.uncertain && cause.status!==undefined
                    && ([400,413,422].includes(cause.status) || cause.code==='unsupported_filesystem')) {
                    draft.operation_id=null;draft.state='selection';await persist();render();
                }
                const failedProfile=cause.code==='source_locale' ? selected() : null;
                if(failedProfile?.source_locales?.length)
                    throw failure('gameAssets.sourceLocaleMismatch',sourceLocaleMessage(failedProfile));
                if(cause.code==='unsupported_filesystem')
                    throw failure('project.unsupportedFilesystem',text('project.unsupportedFilesystem'));
                throw error;
            }
            } catch(error) {
                if(signal.aborted && problem(signal.reason).code==='gameAssets.cancelled' && cancellationTask) {
                    const cancelled=await cancellationTask;
                    if(cancelled.state==='ready')return cancelled;
                    throw failure(cancelled.state==='failed'?'gameAssets.failed':'gameAssets.cancelled');
                }
                let cause=problem(error);
                if((libraryAttempt || lastStatus?.source_transport==='library') && !signal.aborted && cause.code!=='project.unsupportedFilesystem'
                    && (!cause.code?.startsWith('gameAssets.') || cause.code==='gameAssets.failed')) {
                    const key=cause.status===404?'gameLibrary.selectionExpired'
                        :['source_changed','source_fingerprint','profile_changed','version'].includes(cause.code || '')?'gameLibrary.sourceChanged':'gameLibrary.importFailed';
                    error=Object.assign(new Error(text(key),{cause:error}),cause,{code:key,message:text(key)});
                    cause=problem(error);
                }
                if(!['gameAssets.detached','gameAssets.cancelled'].includes(cause.code || '') && !signal.aborted) {
                    if(['gameAssets.reselectArchives','gameAssets.changedArchive'].includes(cause.code || '')) {
                        lastStatus=null;node('np-game-progress').hidden=true;setStatus(cause.code || 'gameAssets.reselectArchives');
                    }
                    else progress(cause.uncertain ? {state:'preparing',uncertain:true} : {state:'failed',error:{message:cause.message}});
                }
                if(signal.aborted)throw signal.reason || failure('gameAssets.detached');
                throw error;
            } finally {if(request===controller){request=null;if(!cancelRequest && draft.state!=='cancelling')placeStatus(false);}document.dispatchEvent(new CustomEvent('game-assets:state'));}
        }
        async function performCancellation() {
            const identity=draft.operation_id,controller=new AbortController();
            if(!identity)throw failure('gameAssets.invalidReceipt');
            cancelRequest=controller;draft.state='cancelling';
            request?.abort(failure('gameAssets.cancelled'));
            progress({state:'cancelling',can_cancel:false});document.dispatchEvent(new CustomEvent('game-assets:state'));
            /** @param {import('../docs/game-assets').GameAssetReceipt} value */
            const receive=value=>{draft.state=value.state;draft.requires_upload=value.requires_upload===true;progress(value);};
            const options={signal:controller.signal,languages:{source_locale:draft.source_locale,target_locale:draft.target_locale},
                import_kinds:[...draft.import_kinds],onProgress:receive};
            try {
                // A reload must reconcile this cancellation before it can resume an upload.
                await persist();if(controller.signal.aborted)throw controller.signal.reason;
                let result;
                try {result=await client.cancel(identity,options);}
                catch(error) {
                    if(problem(error).code!=='publication_started')throw error;
                    // Publication won the race. Observe it instead of claiming cancellation.
                    result=await client.resume(identity,options);
                }
                receive(result);await persist();render();return result;
            } catch(error) {
                if(!controller.signal.aborted) {
                    draft.state='cancelling';lastStatus=null;node('np-game-progress').hidden=true;
                    setStatus('gameAssets.cancelUnconfirmed',undefined,true);
                    throw failure('gameAssets.cancelUnconfirmed');
                }
                throw controller.signal.reason || error;
            } finally {
                if(cancelRequest===controller){cancelRequest=null;if(draft.state!=='cancelling')placeStatus(false);paintCancel();}
                document.dispatchEvent(new CustomEvent('game-assets:state'));
            }
        }
        function cancelImport() {
            if(cancelRequest && cancellationTask)return cancellationTask;
            if(!draft.import_id || draft.import_id!==draft.operation_id || draft.state!=='cancelling' && lastStatus?.can_cancel!==true)
                return Promise.reject(failure('gameAssets.cancelUnavailable'));
            cancellationTask=performCancellation();return cancellationTask;
        }
        cancelButton.addEventListener('click',()=>{void cancelImport().catch(()=>{});});
        async function newAttempt() {
            if(disabled || locked || !['failed','cancelled'].includes(draft.state) || !draft.operation_id)return;
            const confirmed=await client.resume(draft.operation_id,{onProgress:progress,languages:draft,import_kinds:draft.import_kinds});
            if(!['failed','cancelled'].includes(confirmed.state))throw failure('gameAssets.invalidReceipt');
            const profile=selected(),candidate=detection?.candidates.find(c=>c.confirmed && c.profile_id===draft.profile_id);
            if(profile && selectedInput?.directory && candidate){
                files=mapInput(selectedInput.files,profile,true,candidate.root);
                draft.files=files.map(file=>({name:file.name,size:file.size,last_modified:file.lastModified}));
            }
            draft={...draft,operation_id:null,import_id:null,name:'',folder:'',source_locale:'',target_locale:'',state:'selection',inspection:null,requires_upload:false};
            await persist();lastStatus=null;node('np-game-status').hidden=true;render();
            document.dispatchEvent(new CustomEvent('game-assets:state'));
        }
        /** @param {keyof import('../docs/game-assets').GameAssetElements} id @param {string} event @param {()=>unknown} handler */
        const listen=(id,event,handler)=>node(id).addEventListener(event,()=>{Promise.resolve(handler()).catch(error=>setStatus(error.code?.startsWith('gameAssets.') ? error.code : 'gameAssets.failed'));});
        listen('np-game-enabled','change',chooseEnabled);listen('np-game-profile','change',chooseProfile);
        listen('np-game-files','change',chooseFiles);
        listen('np-game-directory','change',()=>chooseFiles(true));
        listen('np-game-new-attempt','click',newAttempt);
        node('np-game-search').addEventListener('input',profileOptions);
        node('np-game-choose').addEventListener('click',()=>node('np-game-files').click());
        node('np-game-choose-directory').addEventListener('click',()=>node('np-game-directory').click());
        bridge.onReady(OWNER,async(languages)=>{
            const value=bridge.read(OWNER);if(value===null)return true;
            if(!validDraft(value))throw failure('gameAssets.invalidDraft');
            if(!value.enabled)return true;
            if(!languagePair(languages) || value.source_locale!==languages.source_locale || value.target_locale!==languages.target_locale
                || !validImportKinds(languages.import_kinds) || !sameImportKinds(value.import_kinds,languages.import_kinds))throw failure('gameAssets.sameSelection');
            if(value.profile_id.startsWith('vn_auto:')){
                // A finished local import has a durable server receipt. The
                // short-lived scan itself is never restored or published.
                if(value.state!=='ready' || !value.import_id)return false;
                const receipt=await client.resume(value.import_id,{languages:value,import_kinds:value.import_kinds,source_transport:'library'});
                if(receipt.state!=='ready' || receipt.inspection?.profile_id!==value.profile_id
                    || receipt.inspection.profile_version!==value.profile_version)throw failure('gameAssets.invalidReceipt');
                return true;
            }
            await load();
            if(!profiles.some(item=>item.profile_id===value.profile_id && item.version===value.profile_version && item.availability.read && item.availability.write))throw failure('gameAssets.profileUnavailable');
            return value.state==='ready';
        });
        document.addEventListener('i18n:changed',()=>{profileOptions();render();});
        return Object.freeze({isEnabled:()=>draft.enabled,hasPending:()=>!!draft.operation_id,needsVNRescan,
            selectedProfileName:()=>draft.enabled?selected()?.name || '':'',
            selectedProfile:()=>{const profile=draft.enabled?selected():null;return profile
                ?{profile_id:profile.profile_id,version:profile.version,...(profile.source_locales?{source_locales:[...profile.source_locales]}:{}),...(profile.vndb_id?{vndb_id:profile.vndb_id}:{})}:null;},
            // Count physical source files for a role, including multi-file packages.
            // A mixed archive contributes once per supported role, never per rule.
            sourceCounts:()=>{
                const profile=draft.enabled?selected():null;
                if(!profile || !draft.files.length || !profile.sources.every(s=>Array.isArray(s.rules)))return null;
                const present=new Set(draft.files.map(f=>f.name)),counts={dialogue:0,image:0};
                for(const source of profile.sources){
                    const n=(source.files||[source]).filter(f=>present.has(f.name)).length;
                    if(source.rules?.some(r=>r.kind==='dialogue'))counts.dialogue+=n;
                    if(source.rules?.some(r=>r.kind==='image'))counts.image+=n;
                }
                return counts;
            },
            isGraphicsOnly:()=>draft.enabled && draft.state==='ready' && draft.inspection?.dialogue===0 && draft.inspection.image>0,
            isBusy:()=>request!==null && !request.signal.aborted || cancelRequest!==null && !cancelRequest.signal.aborted || detectionRequest!==null && !detectionRequest.signal.aborted,reset,importFiles,setImportKinds,cancelImport,
            selectInputFiles,selectLibrarySelection,cancelDetection,getDetection:()=>detection?structuredClone(detection):null,hashFile:hashFile || hasher.hashFile,
            detach(){cancelDetection();hasher.cancel();request?.abort(failure('gameAssets.detached'));request=null;cancelRequest?.abort(failure('gameAssets.detached'));cancelRequest=null;placeStatus(false);meter.hidden=true;status.hidden=true;},
            /** @param {import('../docs/game-assets').GameAssetReadOptions} [options] */
            resume:(options)=>identity(draft.operation_id)?client.resume(draft.operation_id,{...options,languages:draft,import_kinds:draft.import_kinds}):Promise.reject(failure('gameAssets.invalidReceipt')),
            /** @param {{busy:boolean,projectExists:boolean,finalizing:boolean,sourceLocked?:boolean}} values */
            sync({busy,projectExists,finalizing,sourceLocked=false}){disabled=!!busy;locked=!!projectExists || !!finalizing || !!sourceLocked;render();},
            /** @param {import('../docs/game-assets').GameAssetProject} project */
            async projectDraft(project) {
                /** @type {import('../docs/game-assets').GameAssetReceipt & {available?:boolean}} */let receipt;
                try {receipt=await api.request('/api/v1/projects/'+encodeURIComponent(project.id)+'/game-assets');}
                catch(error){if(problem(error).status===403)return null;throw error;}
                if(receipt.available===false)return null;
                snapshot(receipt,receipt.import_id);
                const inspection=receipt.inspection;
                if(receipt.state!=='ready' || !receipt.project || receipt.project.id!==project.id || !object(inspection)
                    || !Array.isArray(inspection.sources))throw failure('gameAssets.invalidReceipt');
                const value=/** @type {import('../docs/game-assets').GameAssetDraft} */({...emptyDraft(),enabled:true,profile_id:inspection.profile_id,profile_version:inspection.profile_version,
                    operation_id:receipt.import_id,import_id:receipt.import_id,name:project.name,folder:project.folder,
                    source_locale:receipt.source_locale,target_locale:receipt.target_locale,import_kinds:[...receipt.import_kinds],
                    files:inspection.sources.map(source=>({name:source.name,size:source.size,last_modified:0})),state:'ready',
                    inspection:{dialogue:inspection.dialogue,image:inspection.image}});
                if(!validDraft(value))throw failure('gameAssets.invalidDraft');
                return value;
            },
            readDraft:()=>structuredClone(draft),load});
    }
    return Object.freeze({createClient,createFileHasher,detectProfiles,mount,validProfile,validDraft,emptyDraft,selectDirectoryFiles});
});
