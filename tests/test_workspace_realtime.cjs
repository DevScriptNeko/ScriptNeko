'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const local = createRequire(path.join(process.cwd(),'package.json'));
const acorn = local('acorn');
const Realtime = local('./static/editor-realtime.js');
const source = fs.readFileSync(require.resolve('../static/script.js'),'utf8');
const nodes = acorn.parse(source,{ecmaVersion:'latest',sourceType:'script'}).body;
const take = node => source.slice(node.start,node.end);
const ownerNode = nodes.find(node => node.type==='FunctionDeclaration' && node.id.name==='createStatusSocketOwner');
const handlerNode = nodes.find(node => node.type==='FunctionDeclaration' && node.id.name==='statusSocketHandlers');
const tick = async () => { for(let i=0;i<12;i++)await Promise.resolve(); };

function frame({hold=false,fail=false}={}) {
    const events = new Map(), target = {
        addEventListener(name,handler){if(!events.has(name))events.set(name,new Set());events.get(name).add(handler);},
        removeEventListener(name,handler){events.get(name)?.delete(handler);},
        dispatch(name,persisted){for(const handler of [...(events.get(name)||[])])handler({persisted});}
    };
    const sockets=[], closes=[], errors=[], imports=[];
    let resolver, snapshots=0, diagnosticRefresh=0, updates=0, invalidations=0;
    const origin='http://127.0.0.1:20300';
    const releasePorts={origin,fetch:(url,init)=>{closes.push({url,init});return Promise.resolve({ok:true});}};
    class RawFetch {constructor(options){this.options=options;}}
    function makeSocket(options) {
        const handlers=new Map(), own={options,handlers,connected:false,disconnects:0,connects:0,
            on(name,fn){if(!handlers.has(name))handlers.set(name,new Set());handlers.get(name).add(fn);},
            off(name,fn){handlers.get(name)?.delete(fn);},
            dispatch(name,data){for(const fn of [...(handlers.get(name)||[])])fn(data);},
            connect(){this.connected=true;++this.connects;this.dispatch('connect');},
            disconnect(){this.connected=false;++this.disconnects;}
        };
        const engine={id:'status_sid_'+sockets.length,opts:{secure:false,hostname:'127.0.0.1',port:20300,path:'/socket.io/'}};
        engine.transport={name:'polling',closes:0,close(){++this.closes;this.fetch?.doClose();}};
        if(options?.transports?.[0])engine.transport.fetch=new options.transports[0]({socket:engine});
        own.io={engine};sockets.push(own);return own;
    }
    const modulePromise=new Promise((resolve,reject)=>{resolver=()=>fail?reject(new Error('Synthetic optional module unavailable')):resolve({io:makeSocket,Fetch:RawFetch});});
    const load=async()=>{
        let io;
        const Fetch=await Realtime.loadPollingTransport({origin,scriptUrl:origin+'/static/script.js',
            importModule:url=>{imports.push(url);return modulePromise;},installIo:value=>{io=value;},...releasePorts});
        return {io,Fetch};
    };
    const context={window:target,console:{log(){},error:e=>errors.push(e)},Date,Promise,Map,Object,
        isProcessingRunning:false,etaStartTime:null,etaStartProgressSum:0,
        fetchStatusSnapshot(){++snapshots;},updateGlobalButtonUI(){++updates;},
        calculateTotalProgressSum:()=>42,invalidateProjectPresentation(){++invalidations;},
        document:{getElementById:()=>({textContent:'pending'})},translationDiagnostics:{refresh(){++diagnosticRefresh;}},
        io:makeSocket};
    vm.createContext(context);
    let owner;
    if(ownerNode){
        vm.runInContext(take(ownerNode)+'\n'+take(handlerNode),context);
        owner=context.createStatusSocketOwner({target,load,handlers:context.statusSocketHandlers(),
            release:socket=>Realtime.releasePollingTransport(socket,releasePorts),onError:error=>errors.push(error.message)});
    }else{
        // Execute the OLD production socket declaration and exact three production listeners.
        const declaration=nodes.find(n=>n.type==='VariableDeclaration' && n.declarations.some(x=>x.id.name==='socket'));
        const listeners=nodes.filter(n=>n.type==='ExpressionStatement'&&n.expression.type==='CallExpression'&&n.expression.callee.object?.name==='socket'&&n.expression.callee.property?.name==='on');
        vm.runInContext(take(declaration)+'\n'+listeners.map(take).join('\n'),context);
        owner={dispose(){}};
    }
    if(!hold)resolver();
    return {target,events,sockets,closes,errors,imports,owner,resolve:resolver,
        state:()=>({snapshots,updates,diagnosticRefresh,invalidations})};
}

test('actual workspace status owner releases its own matched transport and ignores stale epochs without blocking core startup',async info=>{
    const evidence=[];
    {
        const f=frame();await tick();assert.equal(f.sockets.length,1);
        const old=f.sockets[0];old.dispatch('global_status',{is_processing:false});old.dispatch('file_update',{key:'job'});
        assert.deepEqual([...old.handlers.keys()].sort(),['connect','file_update','global_status']);
        const before=f.state();f.target.dispatch('pagehide',false);await tick();
        evidence.push({scenario:'normal-close',closes:f.closes.length,disconnects:old.disconnects,
            handlers:[...old.handlers.values()].reduce((n,set)=>n+set.size,0),pageListeners:[...f.events.values()].reduce((n,set)=>n+set.size,0)});
        assert.equal(f.closes.length,1,'a departing homepage must deliver its owned polling CLOSE');
        assert.equal(old.disconnects,1);assert.equal(old.io.engine.transport.closes,1);
        for(const set of old.handlers.values())assert.equal(set.size,0);
        old.dispatch('file_update',{key:'stale'});assert.deepEqual(f.state(),before);
        assert.deepEqual(f.closes[0].init,{method:'POST',credentials:'same-origin',mode:'same-origin',cache:'no-store',keepalive:true,
            headers:{'Content-Type':'text/plain;charset=UTF-8'},body:'1'});
        assert.match(f.closes[0].url,/\/socket\.io\/\?EIO=4&transport=polling&sid=status_sid_0$/);
        assert.deepEqual(f.imports,[ 'http://127.0.0.1:20300/static/socket.io.esm.min.js' ]);
        assert.equal(old.options.forceNew,true);assert.equal(old.options.autoConnect,false);assert.equal(old.options.withCredentials,true);assert.equal(old.options.upgrade,false);
        assert.equal(f.state().snapshots,3);assert.equal(f.state().diagnosticRefresh,1);assert.equal(f.state().updates,1);
    }
    {
        const f=frame({hold:true});let ordinaryStartup=0;++ordinaryStartup;
        f.target.dispatch('pagehide',false);f.resolve();await tick();
        evidence.push({scenario:'departed-before-module',sockets:f.sockets.length,ordinaryStartup});
        assert.equal(f.sockets.length,0);assert.equal(ordinaryStartup,1);assert.deepEqual(f.errors,[]);
    }
    {
        const f=frame({hold:true});f.target.dispatch('pagehide',true);f.target.dispatch('pageshow',true);f.resolve();await tick();
        assert.equal(f.sockets.length,1);assert.equal(f.sockets[0].connects,1);
        for(let i=0;i<20;i++){
            const old=f.sockets.at(-1),before=f.state();f.target.dispatch('pagehide',true);f.target.dispatch('pagehide',true);
            old.dispatch('global_status',{is_processing:false});assert.deepEqual(f.state(),before);
            f.target.dispatch('pageshow',true);f.target.dispatch('pageshow',true);await tick();
            assert.equal(f.sockets.length,i+2);assert.equal(old.disconnects,1);
            assert.equal(f.sockets.at(-1).connects,1);for(const set of old.handlers.values())assert.equal(set.size,0);
        }
        f.target.dispatch('pagehide',false);f.owner.dispose();await tick();
        evidence.push({scenario:'20-persisted-cycles',sockets:f.sockets.length,closes:f.closes.length,errors:f.errors});
        assert.equal(f.closes.length,21);assert.deepEqual(f.errors,[]);
        for(const set of f.events.values())assert.equal(set.size,0);
    }
    {
        const f=frame({fail:true});await tick();assert.equal(f.sockets.length,0);assert.equal(f.errors.length,1);
        f.target.dispatch('pagehide',false);await tick();
        evidence.push({scenario:'optional-module-failure',sockets:f.sockets.length,errors:f.errors.length});
    }
    info.diagnostic(JSON.stringify({sourceSHA256:crypto.createHash('sha256').update(source).digest('hex'),evidence,
        limitation:'Actual extracted production owner/three callbacks + actual shared loader/release; synthetic module and socket. Not browser rendering, real network delivery, or native timing proof.'}));
});
