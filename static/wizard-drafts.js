/* One active wizard per installation/account. Historical content is opt-in only. */
(function(root, factory) {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScriptNekoWizardDrafts = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
    'use strict';
    const legacyKey = 'gtr_wizard_draft';
    const stringFields = ['name','folder','wizFolder','projectId','uploadId','configurationRevision','prompt','engine','storyContext'];
    const languageFields = ['source_locale','target_locale'];
    const fail = code => {throw Object.assign(new Error(code), {draftCode:code});};
    const object = value => value && typeof value === 'object' && !Array.isArray(value);
    function empty() {
        return {stage:'start', ...Object.fromEntries(stringFields.map(k => [k,''])), source_locale:'en', target_locale:'pl', importKinds:['dialogue','image'], graphicsCount:0, dialogueCount:0, files:[], templates:[], glossary:[], characters:[], mode:'manual', automation:{mode:'assisted',plan:null,operation_id:'',run_id:''}, access:'private', linkDays:30, tunnelRequested:false, members:[], uploadIntent:null, finalization:null, enrichmentBaseline:null, migrationReview:false, pluginDrafts:{}, speakerReview:null};
    }
    const automation = value => exact(value,['mode','plan','operation_id','run_id']) && ['assisted','madman'].includes(value.mode)
        && (value.plan===null || exact(value.plan,['preset','max_turns','max_tokens','max_cost_micros','max_seconds','max_output_tokens','max_input_bytes','cost_per_turn_micros','include_graphics','create_patch','allow_partial','enrich','provider','model','strict_cost'])
            && ['economy','balanced','thorough'].includes(value.plan.preset)
            && ['max_turns','max_tokens','max_cost_micros','max_seconds','max_output_tokens','max_input_bytes','cost_per_turn_micros'].every(key=>Number.isSafeInteger(value.plan[key])&&value.plan[key]>0)
            && ['include_graphics','create_patch','allow_partial','enrich','strict_cost'].every(key=>typeof value.plan[key]==='boolean')
            && ['provider','model'].every(key=>typeof value.plan[key]==='string'&&value.plan[key].length<=(key==='provider'?64:200)&&!/[\x00-\x1f]/.test(value.plan[key])))
        && ['operation_id','run_id'].every(key=>value[key]==='' || hex(value[key],32)) && (!value.run_id || !!value.operation_id);
    const exact = (value, fields) => object(value) && Object.keys(value).length === fields.length && fields.every(k => Object.hasOwn(value,k));
    const hex = (value, size) => typeof value === 'string' && new RegExp('^[a-f0-9]{'+size+'}$').test(value);
    const importKinds=value=>Array.isArray(value) && value.length>0 && value.length<=2
        && JSON.stringify(value)===JSON.stringify(['dialogue','image'].filter(kind=>value.includes(kind)));
    const sameKinds=(left,right)=>JSON.stringify(left)===JSON.stringify(right);
    const languageTag = value => typeof value==='string' && /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value)
        && value===value.split('-').map((part,index)=>index===0 ? part.toLowerCase() : part.length===2 ? part.toUpperCase() : part.length===4 ? part.replace(/[A-Za-z]+/g,letters=>letters[0].toUpperCase()+letters.slice(1).toLowerCase()) : part.toLowerCase()).join('-');
    const roles = value => Array.isArray(value) && value.length > 0 && new Set(value).size === value.length && value.every(role => ['translator','editor','proofreader'].includes(role));
    const accessPlan=value=>exact(value,['mode','linkDays','tunnelRequested']) && ['private','team','link'].includes(value.mode) && [7,30,90].includes(value.linkDays) && typeof value.tunnelRequested==='boolean' && (!value.tunnelRequested || value.mode==='link');
    const members = value => Array.isArray(value) && new Set(value.map(row=>row?.id)).size === value.length && value.every(row => exact(row,['id','roles']) && Number.isInteger(row.id) && row.id > 0 && roles(row.roles));
    const glossary = value => Array.isArray(value) && value.every(v => exact(v,['term','trans']) && typeof v.term === 'string' && typeof v.trans === 'string');
    const legacyCharacters = value => Array.isArray(value) && value.every(v => exact(v,['name','gender','desc']) && ['name','gender','desc'].every(k => typeof v[k] === 'string') && ['M','F','N'].includes(v.gender));
    const names = value => Array.isArray(value) && value.length <= 1000 && new Set(value).size === value.length && value.every(v=>typeof v==='string' && v.length<=512);
    const characters = value => Array.isArray(value) && new Set(value.map(v=>v?.id)).size===value.length && value.every(v => exact(v,['id','name','gender','desc','aliases','speakers','external_refs']) && hex(v.id,32) && ['name','gender','desc'].every(k => typeof v[k] === 'string') && ['M','F','N'].includes(v.gender) && names(v.aliases) && v.aliases.every(v=>v.trim()) && names(v.speakers) && Array.isArray(v.external_refs) && v.external_refs.every(ref=>exact(ref,['namespace','id']) && typeof ref.namespace==='string' && /^[a-z][a-z0-9_-]{0,63}$/.test(ref.namespace) && typeof ref.id==='string' && !!ref.id.trim()));
    function newCharacter(values={}) {
        const id=Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
        return {id,name:'',gender:'N',desc:'',aliases:[],speakers:[],external_refs:[],...values};
    }
    const baseline = value => value===null || (exact(value,['characters','glossary','storyContext']) && characters(value.characters) && glossary(value.glossary) && typeof value.storyContext==='string');
    const speakerReview = value => value===null || (exact(value,['recipeNames','sourceRevision'])
        && Array.isArray(value.recipeNames) && value.recipeNames.length>0
        && new Set(value.recipeNames).size===value.recipeNames.length
        && value.recipeNames.every(name=>typeof name==='string' && !!name.trim()) && hex(value.sourceRevision,64));
    function pluginDrafts(value) {
        if (!object(value) || Object.keys(value).length>32) return false;
        try {
            return Object.entries(value).every(([id,entry]) => /^[a-z][a-z0-9_-]{0,63}$/.test(id)
                && !['constructor','prototype','__proto__'].includes(id)
                && exact(entry,['data','suggestions']) && (entry.data===null || object(entry.data))
                && object(entry.suggestions) && Object.keys(entry.suggestions).every(key=>['name','prompt'].includes(key))
                && Object.entries(entry.suggestions).every(([key,text])=>typeof text==='string' && Array.from(text).length<=(key==='name'?200:100000))
                // SDK 2.21 native drafts contain up to 8192 source paths and
                // resumable receipts. Extensions retain their own 256 KiB cap.
                && new TextEncoder().encode(JSON.stringify(entry)).byteLength<=(id==='game_assets'?32768:256)*1024)
                && new TextEncoder().encode(JSON.stringify(Object.fromEntries(Object.entries(value).filter(([id])=>id!=='game_assets')))).byteLength<=1024*1024
                && new TextEncoder().encode(JSON.stringify(value)).byteLength<=33*1024*1024;
        } catch { return false; }
    }
    function nativeGraphicsOnly(draft) {
        const native=draft.pluginDrafts?.game_assets?.data;
        return object(native) && native.schema_version===3 && native.enabled===true && native.state==='ready'
            && hex(native.import_id,32) && native.import_id===native.operation_id
            && object(native.inspection) && native.inspection.dialogue===0
            && Number.isSafeInteger(native.inspection.image) && native.inspection.image>0;
    }
    function validFinalization(value, graphicsOnly=false) {
        if (value === null) return true;
        if (!exact(value,['stage','revision','configuration','members','accessPlan']) || !['configuration','access','finalize'].includes(value.stage) || !hex(value.revision,64) || !members(value.members) || !accessPlan(value.accessPlan)) return false;
        const config=value.configuration;
        return exact(config,['templates','engine','prompt','prompt_mode','source_locale','target_locale','glossary','characters','story_context'])
            && Array.isArray(config.templates) && (config.templates.length > 0 || graphicsOnly) && config.templates.every(v=>typeof v==='string')
            && typeof config.engine==='string' && typeof config.prompt==='string' && ['default','custom'].includes(config.prompt_mode)
            && languageFields.every(key=>languageTag(config[key]))
            && glossary(config.glossary) && characters(config.characters) && typeof config.story_context==='string';
    }
    function valid(d) {
        const native=d?.pluginDrafts?.game_assets?.data;
        const nativeScope=!native || native.schema_version===3 && importKinds(native.import_kinds) && sameKinds(native.import_kinds,d.importKinds);
        const nativeLanguages=!native?.operation_id || native.schema_version===3
            && languageFields.every(key=>languageTag(native[key]) && native[key]===d[key]
                && (!d.finalization || native[key]===d.finalization.configuration?.[key]));
        // Store only the preference and total. Never serialize media handles or local paths.
        const hasVideo=object(d) && Object.hasOwn(d,'videoSelection');
        return exact(d,[...Object.keys(empty()),...(hasVideo?['videoSelection']:[])])
            && (!hasVideo || (exact(d.videoSelection,['enabled','count','library']) && typeof d.videoSelection.enabled==='boolean'
                && typeof d.videoSelection.library==='boolean' && Number.isSafeInteger(d.videoSelection.count) && d.videoSelection.count>=0))
            && stringFields.every(k => typeof d[k] === 'string')
            && languageFields.every(key=>languageTag(d[key])) && nativeLanguages && nativeScope
            && importKinds(d.importKinds) && Number.isSafeInteger(d.graphicsCount) && d.graphicsCount>=0 && (!d.graphicsCount || !!d.projectId)
            && Number.isSafeInteger(d.dialogueCount) && d.dialogueCount>=0 && (!d.dialogueCount || !!d.projectId)
            && ['start','files','formats','glossary','enrichment','characters','mapping','ai','prompt','review'].includes(d.stage)
            && automation(d.automation) && ['manual','ai'].includes(d.mode) && ['private','team','link'].includes(d.access) && [7,30,90].includes(d.linkDays) && typeof d.tunnelRequested==='boolean' && (!d.tunnelRequested || d.access==='link') && members(d.members)
            && (!['characters','ai','prompt'].includes(d.stage) || d.mode==='ai') && (d.stage!=='mapping' || d.characters?.length>0)
            && ['projectId','uploadId'].every(k => !d[k] || /^[a-f0-9]{32}$/.test(d[k]))
            && (!d.wizFolder || !!d.projectId) && (['start','files'].includes(d.stage) || !!d.projectId)
            && ['files','templates'].every(k => Array.isArray(d[k]) && d[k].every(v => typeof v === 'string'))
            && glossary(d.glossary) && characters(d.characters) && baseline(d.enrichmentBaseline) && typeof d.migrationReview==='boolean' && pluginDrafts(d.pluginDrafts) && speakerReview(d.speakerReview)
            && (d.uploadIntent === null || (exact(d.uploadIntent,['name','folder','sha256','source_locale','target_locale','import_kinds'])
                && typeof d.uploadIntent.name==='string' && typeof d.uploadIntent.folder==='string' && hex(d.uploadIntent.sha256,64) && !!d.uploadId
                && importKinds(d.uploadIntent.import_kinds) && sameKinds(d.uploadIntent.import_kinds,d.importKinds)
                && languageFields.every(key=>languageTag(d.uploadIntent[key]) && (!!d.projectId || d.uploadIntent[key]===d[key]))))
            && validFinalization(d.finalization,nativeGraphicsOnly(d) || !!d.projectId && d.importKinds.includes('image') && d.dialogueCount===0 && d.graphicsCount>0) && (!d.finalization || (!!d.projectId && d.stage === 'review'
                && (d.mode==='ai' || (!d.finalization.configuration.engine && !d.finalization.configuration.prompt))
                && JSON.stringify(d.finalization.members) === JSON.stringify(d.access==='team' ? d.members : [])
                && d.finalization.accessPlan.mode===d.access && d.finalization.accessPlan.linkDays===d.linkDays && d.finalization.accessPlan.tunnelRequested===d.tunnelRequested));
    }
    function historicalFinalization(value, version) {
        if(value===null)return true;
        if(!exact(value,['stage','revision','configuration','members',...(version>=6?['accessPlan']:[])])
            || !['configuration','access','finalize'].includes(value.stage) || !hex(value.revision,64) || !members(value.members)
            || (version>=6 && !accessPlan(value.accessPlan)))return false;
        const config=value.configuration,key=version<7 && Object.hasOwn(config || {},'prompt_preset')?'prompt_preset':'prompt_mode';
        return exact(config,['templates','engine','prompt',key,'glossary','characters',...(version>2?['story_context']:[])])
            && Array.isArray(config.templates) && config.templates.length>0 && config.templates.every(name=>typeof name==='string')
            && typeof config.engine==='string' && typeof config.prompt==='string'
            && (version===7 ? ['default','custom'] : ['neutral','default','custom','legacy_en_pl']).includes(config[key])
            && glossary(config.glossary) && (version<=2?legacyCharacters(config.characters):characters(config.characters))
            && (version<=2 || typeof config.story_context==='string');
    }
    function migrateImportKinds(draft) {
        draft.dialogueCount=draft.projectId?draft.files.length:0;
        const native=draft.pluginDrafts?.game_assets?.data;
        if(draft.uploadIntent) {
            if(!exact(draft.uploadIntent,['name','folder','sha256']) || native?.operation_id)return fail('invalid');
            // Ordinary imports previously accepted text only and always sent
            // en/pl initially. Preserve that request, not the new both default.
            draft.importKinds=['dialogue'];
            draft.uploadIntent={...draft.uploadIntent,import_kinds:['dialogue'],source_locale:'en',target_locale:'pl'};
            if(!draft.projectId){draft.source_locale='en';draft.target_locale='pl';}
        }
        if(native) {
            if(native.schema_version!==2)return fail('invalid');
            const kinds=native.enabled?['dialogue','image']:draft.importKinds;
            draft.importKinds=[...kinds];
            draft.pluginDrafts.game_assets.data={...native,schema_version:3,import_kinds:[...kinds]};
            draft.graphicsCount=draft.projectId?native.inspection?.image || 0:0;
        }
        return draft;
    }
    function migrate(d, version) {
        // Files was introduced in version 10. Reject invented historical stages
        // before applying any of the older shape/command migrations.
        if(!object(d) || d.stage==='files')return fail('invalid');
        if(version===9) {
            if(Object.hasOwn(d,'automation') || !valid({...d,automation:empty().automation}))return fail('invalid');
            return {...JSON.parse(JSON.stringify(d)),automation:empty().automation};
        }
        if(version===8) {
            if(!exact(d,Object.keys(empty()).filter(key=>!['importKinds','graphicsCount','dialogueCount','automation'].includes(key))))return fail('invalid');
            return migrateImportKinds({...empty(),...JSON.parse(JSON.stringify(d))});
        }
        if(!historicalFinalization(d.finalization ?? null,version))return fail('invalid');
        const historicalFields=Object.keys(empty()).filter(key=>![...languageFields,'importKinds','graphicsCount','dialogueCount','automation'].includes(key));
        if(version>=6) {
            if(!exact(d,historicalFields))return fail('invalid');
            // Old commands never acquire newly introduced fields or replay with
            // changed payloads. Keep their editable data and require review.
            const migrated={...empty(),...JSON.parse(JSON.stringify(d))};
            if(migrated.finalization){migrated.finalization=null;migrated.migrationReview=true;migrated.stage='formats';}
            return migrateImportKinds(migrated);
        }
        let fields;
        if (version<=2) {
            fields=['step',...stringFields.filter(k=>k!=='storyContext'),'files','templates','glossary','characters'];
            if (version===2) fields.push('mode','access','members','uploadIntent','finalization');
        } else fields=version===5 ? historicalFields.filter(key=>!['linkDays','tunnelRequested'].includes(key)) : ['step',...historicalFields.filter(key=>!['stage','speakerReview','linkDays','tunnelRequested',...(version===3 ? ['pluginDrafts'] : [])].includes(key))];
        if (!exact(d,fields) || (version!==5 && (!Number.isInteger(d.step) || d.step<1 || d.step>(version===1 ? 6 : d.mode==='ai' ? 4 : 3))) || (version>=2 && !['private','team'].includes(d.access))) return fail('invalid');
        const {step,...content}=d;
        const stages=version===1 || d.mode==='manual' ? ['start','formats','review'] : ['start','formats','ai','review'];
        // Convert positions once. Current records always name their stable stage,
        // so conditional screens cannot silently reinterpret restored progress.
        const migrated={...empty(),...content,stage:version===5 ? d.stage : stages[(version===1 ? Math.min(step,3) : step)-1]};
        if (version<=2) {
            if (!legacyCharacters(d.characters)) return fail('invalid');
            migrated.characters=d.characters.map(c=>newCharacter(c));
            migrated.migrationReview=!!d.projectId;

        }
        if(migrated.finalization) {migrated.finalization=null;migrated.migrationReview=true;migrated.stage='formats';}
        migrateImportKinds(migrated);
        if (!valid(migrated)) return fail('invalid');
        // Original commands remain in the untouched source journal. Only
        // editable data is recovered; changed contracts require review.
        if (version<5 && migrated.characters.length && ['ai','review'].includes(migrated.stage) && !migrated.finalization) migrated.stage='formats';
        return migrated;
    }
    function migrateFilesStage(draft) {
        // Older Start screens owned both the form and the import. Move an
        // accepted operation or prepared native selection to its new screen,
        // preserving its exact identities, source digests and frozen payload.
        if(draft.stage==='start' && (draft.projectId || draft.uploadIntent || draft.pluginDrafts?.game_assets?.data?.enabled===true))draft.stage='files';
        return draft;
    }
    function create({storage, key, owner, lock}) {
        const identity = JSON.stringify(owner);
        let observed, observedVersion=11;
        function raw() {try {return storage.getItem(key);} catch (_) {return fail('storage');}}
        function read() {
            const value = raw();
            if (value === null) {observed = value; observedVersion=11; return null;}
            let record;
            try {record = JSON.parse(value);} catch (_) {return fail('invalid');}
            if (!exact(record,['version','owner','draft']) || ![1,2,3,4,5,6,7,8,9,10,11].includes(record.version) || JSON.stringify(record.owner) !== identity) return fail('invalid');
            if(record.version===10 && (Object.hasOwn(record.draft,'automation') || !exact(record.draft,Object.keys(empty()).filter(key=>key!=='automation'))))return fail('invalid');
            const draft=record.version===11 ? record.draft : record.version===10 ? {...record.draft,automation:empty().automation} : migrateFilesStage(migrate(record.draft,record.version));
            if (!valid(draft)) return fail('invalid');
            observed = value; observedVersion=record.version;
            return draft;
        }
        async function write(draft) {
            if (!valid(draft)) return fail('invalid');
            // Serialize check + replacement across tabs; a storage event alone is too late.
            const copy = JSON.parse(JSON.stringify(draft));
            if (!lock) return fail('unavailable');
            return lock(key, () => {
                if (observed === undefined || raw() !== observed) return fail('changed');
                const value = JSON.stringify({version:11, owner:JSON.parse(identity), draft:copy});
                try {storage.setItem(key, value);} catch (_) {return fail('storage');}
                observed = value; observedVersion=11;
            });
        }
        async function remove(expected) {
            if (!lock) return fail('unavailable');
            return lock(key, () => {
                if (expected === undefined || raw() !== expected) return false;
                try {storage.removeItem(key);} catch (_) {return fail('storage');}
                observed = null; observedVersion=11;
                return true;
            });
        }
        function legacy() {try {return storage.getItem(legacyKey);} catch (_) {return fail('storage');}}
        return {read, write, remove, raw, legacy, snapshot:() => observed,
            requiresLanguagePairRefresh:() => observedVersion<8};
    }
    // Recovery copies text, never project identity, uploaded files, revision or commands.
    function recover(raw) {
        let old;
        try {old = JSON.parse(raw);} catch (_) {return fail('invalid');}
        if (!object(old)) return fail('invalid');
        const draft = empty();
        for (const k of ['name','folder','prompt','engine','storyContext']) if (typeof old[k] === 'string') draft[k] = old[k];
        const templates = old.templates === undefined ? old.template : old.templates;
        draft.templates = (Array.isArray(templates) ? templates : [templates]).filter(v => typeof v === 'string');
        if (Array.isArray(old.glossary)) draft.glossary = old.glossary.filter(v => object(v) && typeof v.term === 'string' && typeof v.trans === 'string').map(({term,trans}) => ({term,trans}));
        if (Array.isArray(old.characters)) draft.characters = old.characters.filter(v => object(v) && ['name','gender','desc'].every(k => typeof v[k] === 'string') && ['M','F','N'].includes(v.gender)).map(({name,gender,desc}) => newCharacter({name,gender,desc}));
        return draft;
    }
    return {create, empty, recover, newCharacter};
});
