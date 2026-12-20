/* Resource ownership; browser integration is a separate gate. */
const test = require('node:test');
const assert = require('node:assert/strict');
const Lifetime = require('../static/editor-lifetime.js');

function clock() {
    let next = 0;
    const timers = new Map();
    return {
        timers,
        setTimeout(callback) { const id = ++next; timers.set(id, {callback, repeating: false}); return id; },
        setInterval(callback) { const id = ++next; timers.set(id, {callback, repeating: true}); return id; },
        clearTimeout(id) { timers.delete(id); }, clearInterval(id) { timers.delete(id); },
        fire() {
            for (const [id, timer] of [...timers]) {
                if (!timers.has(id)) continue;
                if (!timer.repeating) timers.delete(id);
                timer.callback();
            }
        },
    };
}

test('20 mount/dispose cycles leave one live listener and no old timers', () => {
    const target = new EventTarget(), scheduler = clock();
    let deliveries = 0, timerCallbacks = 0;
    for (let cycle = 0; cycle < 20; cycle++) {
        const owner = Lifetime.create(scheduler);
        owner.listen(target, 'delivery', () => deliveries++);
        owner.timeout(() => timerCallbacks++, 100);
        owner.interval(() => timerCallbacks++, 100);
        target.dispatchEvent(new Event('delivery'));
        assert.equal(deliveries, cycle + 1);
        owner.dispose(); owner.dispose();
        target.dispatchEvent(new Event('delivery'));
        scheduler.fire();
        assert.equal(deliveries, cycle + 1);
        assert.equal(timerCallbacks, 0);
        assert.equal(scheduler.timers.size, 0);
    }
});

test('cleanup retains the registration capture mode if caller options change', () => {
    const owner = Lifetime.create(clock()), target = new EventTarget(), options = {capture: true};
    let calls = 0;
    owner.listen(target, 'delivery', () => calls++, options);
    options.capture = false;
    target.dispatchEvent(new Event('delivery'));
    assert.equal(calls, 1);
    owner.dispose();
    target.dispatchEvent(new Event('delivery'));
    assert.equal(calls, 1);
});

test('late completion cannot replace a new view; committed receipt still settles', async () => {
    const scheduler = clock(), old = Lifetime.create(scheduler), current = old.ticket();
    let acknowledge;
    const completion = new Promise(resolve => { acknowledge = resolve; });
    const durable = {pending: 'same-operation'}, view = {text: 'new view'};
    const command = completion.then(receipt => {
        durable.pending = null; durable.receipt = receipt;
        if (current()) view.text = receipt.text;
    });
    old.dispose();
    const replacement = Lifetime.create(scheduler);
    acknowledge({text: 'old response', operation_id: 'same-operation'});
    await command;
    assert.equal(view.text, 'new view');
    assert.equal(durable.pending, null);
    assert.equal(durable.receipt.operation_id, 'same-operation');
    assert.equal(replacement.current(), true);
    replacement.dispose();
});

test('cleanup failure is isolated and cleanup cannot allocate into disposed owner', () => {
    const scheduler = clock(), released = [];
    let failures = 0;
    const owner = Lifetime.create(scheduler, () => failures++);
    owner.own(() => released.push('first'));
    owner.own(() => { owner.interval(() => {}, 1); });
    owner.own(() => released.push('last'));
    owner.dispose();
    assert.deepEqual(released, ['last', 'first']);
    assert.equal(failures, 1);
    assert.equal(scheduler.timers.size, 0);
    assert.throws(() => owner.listen(new EventTarget(), 'delivery', () => {}), /disposed/);
});

test('suspend/resume retains the owner and command intent while invalidating the previous epoch', () => {
    const target = new EventTarget(), scheduler = clock(), command = {operation_id: 'pending'};
    let deliveries = 0, owner = Lifetime.create(scheduler);
    const mount = () => owner.listen(target, 'delivery', () => deliveries++);
    mount(); const previous=owner.ticket(); owner.suspend(); owner.suspend();
    target.dispatchEvent(new Event('delivery'));
    assert.equal(deliveries, 0);
    assert.equal(owner.current(), false);
    assert.throws(() => mount(), /suspended/);
    owner.resume(); owner.resume(); mount();
    target.dispatchEvent(new Event('delivery'));
    assert.equal(deliveries, 1);
    assert.equal(command.operation_id, 'pending');
    assert.equal(previous(), false); assert.equal(owner.ticket()(), true);
    owner.dispose(); assert.throws(() => owner.resume(), /disposed/);
});

test('a queued timer from the previous epoch cannot fire after resume', () => {
    const scheduler=clock(), owner=Lifetime.create(scheduler);
    let calls=0;
    owner.timeout(()=>calls++,10); owner.interval(()=>calls++,10);
    const queued=[...scheduler.timers.values()].map(timer=>timer.callback);
    owner.suspend(); owner.resume(); owner.interval(()=>calls++,10);
    queued.forEach(callback=>callback()); assert.equal(calls,0);
    scheduler.fire(); assert.equal(calls,1); owner.dispose();
});

test('listener registration failure releases the attempted handler', () => {
    const owner=Lifetime.create(clock()), target=new EventTarget(), add=target.addEventListener;
    target.addEventListener=function(...args){add.apply(this,args);throw new Error('after attach');};
    let calls=0;
    assert.throws(()=>owner.listen(target,'delivery',()=>calls++),/after attach/);
    target.dispatchEvent(new Event('delivery')); assert.equal(calls,0); owner.dispose();
});

test('suspension aborts an old read while a resumed read and durable command settle independently', async () => {
    const owner=Lifetime.create(clock()), oldController=new AbortController();
    let oldReply, freshReply, commandReply;
    const old=owner.read(signal=>new Promise(resolve=>{
        oldReply=resolve;signal.addEventListener('abort',()=>resolve('cancelled'),{once:true});
    }),oldController);
    const command=new Promise(resolve=>{commandReply=resolve;});
    owner.suspend();assert.equal(oldController.signal.aborted,true);assert.equal(await old,'cancelled');
    owner.resume();const freshController=new AbortController();
    const fresh=owner.read(()=>new Promise(resolve=>{freshReply=resolve;}),freshController);
    oldReply('obsolete');assert.equal(freshController.signal.aborted,false);
    commandReply({operation_id:'original',committed:true});freshReply('fresh');
    assert.equal(await fresh,'fresh');assert.deepEqual(await command,{operation_id:'original',committed:true});
    owner.dispose();
});

test('owned reads preserve an upstream abort and release its listener after completion', async () => {
    const owner=Lifetime.create(clock()), upstream=new AbortController(), local=new AbortController();
    const reason=new Error('Caller cancelled');
    const result=owner.read(signal=>new Promise(resolve=>{
        signal.addEventListener('abort',()=>resolve(signal.reason),{once:true});
    }),local,upstream.signal);
    upstream.abort(reason);assert.equal(await result,reason);
    const completed=new AbortController();assert.equal(await owner.read(async()=>42,completed),42);
    assert.equal(completed.signal.aborted,true);
    const disposed=new AbortController();owner.dispose();
    await assert.rejects(owner.read(async()=>0,disposed),/disposed/);
    assert.equal(disposed.signal.aborted,false);
});

// Actual startup ownership across language, committed selection and page epochs.
(()=>{
const fs=require('node:fs'),vm=require('node:vm'),acorn=require('acorn'),crypto=require('node:crypto');
const Dialogue=require('../static/dialogue-controller.js');
const sourcePath=require.resolve('../static/dialogue-editor.js');
const source=fs.readFileSync(sourcePath,'utf8');
const body=acorn.parse(source,{ecmaVersion:'latest'}).body[0].expression.callee.body.body;
const take=node=>source.slice(node.start,node.end);
const fn=name=>body.find(node=>node.type==='FunctionDeclaration'&&node.id.name===name);
const pageHandler=name=>body.find(node=>node.type==='ExpressionStatement'&&node.expression.type==='CallExpression'
    &&node.expression.callee.object?.name==='editorPageBoundary'&&node.expression.callee.property?.name==='listen'
    &&node.expression.arguments[1]?.value===name).expression.arguments[2];
const imports=body.flatMap(node=>node.type==='VariableDeclaration'?node.declarations:[]).find(node=>node.id.name==='imports');
const refresh=imports.init.arguments[0].properties.find(node=>node.key.name==='refreshSelection').value;
const language=body.find(node=>node.type==='ExpressionStatement'&&node.expression.type==='UnaryExpression'
    &&node.expression.argument.type==='CallExpression'&&node.expression.argument.callee.property?.name==='then'
    &&node.expression.argument.callee.object?.object?.name==='I18N'
    &&node.expression.argument.callee.object?.property?.name==='ready');
const stateNames=new Set(['editorLanguageReady','editorCoreInitialized','startupSyncScheduled',
    'foregroundStartupOwner','startupSelectionGeneration','startupSelectionSuperseded','initialStartupEntryLink','startupEntryLinkRetired']);
const state=body.filter(node=>node.type==='VariableDeclaration'&&node.declarations.every(item=>stateNames.has(item.id.name))).map(take).join('\n');
const flush=async()=>{for(let i=0;i<16;++i)await Promise.resolve();};

function frame({holdResources=true,files=false,query='',lastDocument='previous'}={}) {
    const background=Lifetime.create(globalThis),boundary=Lifetime.create(globalThis);
    const dialogue=new Dialogue({drafts:{},send:async()=>({success:true})});
    const controls=new Map();
    const document=Object.assign(new EventTarget(),{documentElement:{dataset:{}},createElement:()=>({dataset:{}}),getElementById:id=>{if(!controls.has(id))controls.set(id,{innerHTML:'',dataset:{},textContent:'',value:'',getAttribute(){return null;},setAttribute(){},replaceChildren(...nodes){this.children=nodes;}});return controls.get(id);}});
    const location=new URL('http://localhost/editor/Fixture/?'+query+'#tab=editor');
    let finish,languageReady,events=0,coreStarts=0,syncStarts=0,resumedReads=0,manualRefreshes=0;
    const foregroundStartup=new Promise(resolve=>{finish=resolve;});
    const I18N={ready:new Promise(resolve=>{languageReady=resolve;})};
    const held=[],calls=[],selections=[],memory={document:lastDocument,entry:null};
    document.addEventListener('editor:ready',()=>{++events;});
    const choices=[{file_key:'requested.json',document_id:'requested'},{file_key:'previous.json',document_id:'previous'},
        {file_key:'manual.json',document_id:'manual'}];
    const entries={requested:[{id:17}],previous:[{id:5}],manual:[{id:88}]};
    const passive=Object.freeze({suspend(){},resume(){},dispose(){},start(){},entry(){},bind(){},render(){}});
    const context={document,window:{location},history:{state:null,replaceState(_state,_unused,url){location.href=new URL(String(url),location).href;}},
        URL,URLSearchParams,CustomEvent:class extends Event{},I18N,t:key=>key,
        editorBackground:background,editorPageBoundary:boundary,moduleAccessStale:false,
        moduleAllowed:name=>name==='dialogues'||name==='glossary',GUEST_LINK_ONLY:true,LOCAL_OVERLAY_ALLOWED:false,editorConfig:{isLoggedIn:true},
        dialogue,foregroundStartup,finishForegroundStartup:finish,resumeFileStartup:null,calls,
        loadGlossary:()=>holdResources?new Promise(resolve=>held.push(resolve)):Promise.resolve(),
        loadGroupsSidebar:async()=>{},loadFiles:async()=>({success:files}),
        captureDraft(){},flushSave(){},mountEditorBackground(){},
        refreshRestoredEditor:async()=>{++manualRefreshes;},refreshFilesAfterSync:async()=>{++resumedReads;},
        pollingTransport:null,editorRealtime:null,dialogueTags:null,queueMode:false,editDrafts:{pending:new Map(),get(){return null;},durable(){return null;}},
        _updateAdvFilterInfo(){},emitEntrySelection(){},loadHistory(){},loadComments(){},loadAttachments(){},fetchTM(){},rememberPosition(document,entry){memory.document=document;memory.entry=entry;},
        lsGet:key=>key==='last-document'?memory.document:null,
        showDialogue:index=>dialogue.select(index),
        selectFile:file=>{
            const generation=dialogue.beginFile(file),current=background.ticket();
            return new Promise(resolve=>selections.push({file:file.file_key,reply(success){
                if(success&&current()&&generation===dialogue.generation){dialogue.acceptFile(generation,entries[file.document_id]||[]);dialogue.select(0);}
                resolve(success);
            }}));
        }};
    for(const name of ['notificationPanel','imports','media','activity','projectSettings','statistics','personalNotes',
        'glossary','downloads','batch','tasks','hook','devices','preferences','suggestions','mobile','overlay',
        'editing','entryView','fileGroups','workflow','search','fileCatalogue','commentPanel','chat','presenceView'])context[name]=passive;
    context.preferences={...passive,start(){++coreStarts;},switchTab(){}};
    context.fileCatalogue={...passive,available:()=>files,snapshot:()=>choices};
    context.imports={...passive,startupSync:async()=>{++syncStarts;return {success:true};},resume(){void context.resumeRefresh();}};
    vm.createContext(context);
    vm.runInContext(`${state}\n${fn('retireInitialStartupEntryLink')?take(fn('retireInitialStartupEntryLink')):''}\n${take(fn('showDialogue'))}\n${take(fn('startEditor'))}\n${fn('initializeCurrentEditor')?take(fn('initializeCurrentEditor')):''}
        const actualStart=startEditor;
        startEditor=(...args)=>{const pending=actualStart(...args);calls.push(pending);return pending;};
        globalThis.hide=${take(pageHandler('pagehide'))};globalThis.show=${take(pageHandler('pageshow'))};
        globalThis.resumeRefresh=${take(refresh)};${take(language)}`,context);
    return {context,background,boundary,dialogue,document,held,calls,selections,location,memory,
        async language(){languageReady();await flush();},
        async releaseResources(){held.forEach(resolve=>resolve());await flush();},
        manual(){dialogue.beginFile(choices[2]);dialogue.acceptFile(dialogue.generation,entries.manual);context.showDialogue(0);},
        get events(){return events;},get coreStarts(){return coreStarts;},get syncStarts(){return syncStarts;},
        get resumedReads(){return resumedReads;},get manualRefreshes(){return manualRefreshes;}};
}

test('actual startup owns language, selection and resumed readiness without adopting old page work',async info=>{
    const observed=[];
    {
        const f=frame();await f.language();await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'current',starts:f.calls.length,core:f.coreStarts,sync:f.syncStarts,ready:f.events});
        f.context.hide({persisted:false});
    }
    {
        const f=frame();await f.language();f.context.hide({persisted:false});await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'disposed after language',ready:f.events});
    }
    {
        const f=frame();f.context.hide({persisted:false});await f.language();
        observed.push({scenario:'disposed before language',starts:f.calls.length,core:f.coreStarts,sync:f.syncStarts,ready:f.events});
    }
    {
        const f=frame();f.context.hide({persisted:true});f.context.show({persisted:true});
        const beforeLanguage=f.calls.length;await f.language();await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'restore before language',beforeLanguage,starts:f.calls.length,core:f.coreStarts,sync:f.syncStarts,ready:f.events});
        f.context.hide({persisted:false});
    }
    {
        const f=frame();f.context.hide({persisted:true});await f.language();
        const hidden={starts:f.calls.length,core:f.coreStarts,sync:f.syncStarts};
        f.context.show({persisted:true});await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'language settles hidden',hidden,starts:f.calls.length,core:f.coreStarts,sync:f.syncStarts,ready:f.events});
        f.context.hide({persisted:false});
    }
    {
        const f=frame();await f.language();f.context.hide({persisted:true});f.context.show({persisted:true});
        let settled=false;f.context.foregroundStartup.then(()=>{settled=true;});
        f.held[0]();await f.calls[0];await flush();
        const afterOld={ready:f.events,settled,resumedRead:f.resumedReads>0};
        await f.releaseResources();await Promise.all(f.calls);await flush();const starts=f.calls.length;
        f.context.hide({persisted:true});f.context.show({persisted:true});
        observed.push({scenario:'separate restored barrier',afterOld,starts,ready:f.events,sync:f.syncStarts,
            resumedRead:f.resumedReads>0,readyRestoreDoesNotRestart:f.calls.length===starts});
        f.context.hide({persisted:false});
    }
    {
        const f=frame({holdResources:false,files:true,query:'file=requested.json&entry=17&keep=literal'});
        await f.language();assert.equal(f.selections.length,1);
        const retainedWhileHeld=f.location.searchParams.get('file')==='requested.json'&&f.location.searchParams.get('entry')==='17';
        f.context.hide({persisted:true});f.context.show({persisted:true});f.selections[0].reply(false);await flush();
        assert.equal(f.selections.length,2);const restoredTarget=f.selections[1].file;
        const retainedAfterAbort=f.location.searchParams.get('file')==='requested.json'&&f.location.searchParams.get('entry')==='17';
        f.selections[1].reply(true);await Promise.all(f.calls);
        observed.push({scenario:'held deep link restores',retainedWhileHeld,retainedAfterAbort,restoredTarget,entry:f.dialogue.current?.id,
            fileParameter:f.location.searchParams.get('file'),entryParameter:f.location.searchParams.get('entry'),
            keep:f.location.searchParams.get('keep'),hash:f.location.hash,ready:f.events});
        f.context.hide({persisted:false});
    }
    {
        const f=frame({files:true,query:'file=requested.json&entry=17'});await f.language();f.manual();
        f.context.hide({persisted:true});f.context.show({persisted:true});await f.releaseResources();
        for(const selection of f.selections)selection.reply(true);await Promise.all(f.calls);
        observed.push({scenario:'manual selection survives unfinished restore',automaticSelections:f.selections.length,
            file:f.dialogue.file?.file_key,entry:f.dialogue.current?.id,ready:f.events,
            fileParameter:f.location.searchParams.get('file'),entryParameter:f.location.searchParams.get('entry')});
        f.context.hide({persisted:false});
    }
    {
        const f=frame({holdResources:false,files:true,query:'file=requested.json&entry=17'});await f.language();
        f.location.search='?file=future.json&entry=17&keep=newer';f.selections[0].reply(true);await Promise.all(f.calls);
        observed.push({scenario:'newer URL pair survives',file:f.location.searchParams.get('file'),entry:f.location.searchParams.get('entry'),keep:f.location.searchParams.get('keep')});
        f.context.hide({persisted:false});
    }
    {
        const f=frame({files:true,query:'file=requested.json&entry=17&keep=manual'});await f.language();
        f.manual();
        const afterCommit={file:f.location.searchParams.get('file'),entry:f.location.searchParams.get('entry'),keep:f.location.searchParams.get('keep')};
        f.context.hide({persisted:true});f.context.show({persisted:true});await f.releaseResources();await Promise.all(f.calls);
        const fresh=frame({holdResources:false,files:true,query:f.location.search.slice(1),lastDocument:f.memory.document});await fresh.language();
        const refreshTarget=fresh.selections[0]?.file;fresh.selections[0]?.reply(true);await Promise.all(fresh.calls);
        observed.push({scenario:'committed manual selection retires original pair before restore or refresh',afterCommit,refreshTarget});
        f.context.hide({persisted:false});fresh.context.hide({persisted:false});
    }
    {
        const f=frame({files:true,query:'file=requested.json&entry=17&keep=original'});await f.language();
        f.location.search='?file=future.json&entry=19&keep=newer';f.manual();
        f.context.hide({persisted:true});f.context.show({persisted:true});await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'committed manual selection preserves newer pair across restore',file:f.location.searchParams.get('file'),entry:f.location.searchParams.get('entry'),keep:f.location.searchParams.get('keep'),selected:f.dialogue.current?.id});
        f.context.hide({persisted:false});
    }
    {
        const f=frame({files:true,query:'file=requested.json&entry=17&keep=uncommitted'});await f.language();
        f.dialogue.beginFile({file_key:'manual.json',document_id:'manual'});
        f.context.hide({persisted:false});await f.releaseResources();await Promise.all(f.calls);
        observed.push({scenario:'uncommitted selection and disposal do not consume original pair',file:f.location.searchParams.get('file'),entry:f.location.searchParams.get('entry'),ready:f.events});
    }
    info.diagnostic(JSON.stringify({source:sourcePath,
        sha256:crypto.createHash('sha256').update(source).digest('hex'),observed}));
    assert.deepEqual(observed,[
        {scenario:'current',starts:1,core:1,sync:1,ready:1},
        {scenario:'disposed after language',ready:0},
        {scenario:'disposed before language',starts:0,core:0,sync:0,ready:0},
        {scenario:'restore before language',beforeLanguage:0,starts:1,core:1,sync:1,ready:1},
        {scenario:'language settles hidden',hidden:{starts:0,core:0,sync:0},starts:1,core:1,sync:1,ready:1},
        {scenario:'separate restored barrier',afterOld:{ready:0,settled:false,resumedRead:false},starts:2,ready:1,sync:1,resumedRead:true,readyRestoreDoesNotRestart:true},
        {scenario:'held deep link restores',retainedWhileHeld:true,retainedAfterAbort:true,restoredTarget:'requested.json',entry:17,fileParameter:null,entryParameter:null,keep:'literal',hash:'#tab=editor',ready:1},
        {scenario:'manual selection survives unfinished restore',automaticSelections:0,file:'manual.json',entry:88,ready:1,fileParameter:null,entryParameter:null},
        {scenario:'newer URL pair survives',file:'future.json',entry:'17',keep:'newer'},
        {scenario:'committed manual selection retires original pair before restore or refresh',afterCommit:{file:null,entry:null,keep:'manual'},refreshTarget:'manual.json'},
        {scenario:'committed manual selection preserves newer pair across restore',file:'future.json',entry:'19',keep:'newer',selected:88},
        {scenario:'uncommitted selection and disposal do not consume original pair',file:'requested.json',entry:'17',ready:0}
    ]);
});

})();
