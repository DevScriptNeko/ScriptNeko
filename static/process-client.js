/* ProcessOperations/v1: bounded, sequential polling; never retry a POST implicitly. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    class ProcessError extends Error {
        constructor(code, message) {super(message);this.code=code;}
    }
    function create({api, storage, key, scope, now=()=>performance.now(), sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)), timeout=90000}) {
        let running=null;
        const validId=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
        const validCommand=command=>Store.object(command)&&validId(command.instance_id)
            &&typeof command.operation_id==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(command.operation_id)
            &&Object.keys(command).sort().join(',')==='instance_id,operation_id';
        const valid=records=>Store.object(records)&&(!Object.keys(records).length
            ||Object.keys(records).join(',')==='restart'&&Store.object(records.restart)
                &&Object.keys(records.restart).sort().join(',')==='command,kind'
                &&records.restart.kind==='process-restart'&&validCommand(records.restart.command));
        const owner=Array.isArray(scope)&&scope.length===2&&Store.text(scope[0])&&/^[1-9][0-9]*$/.test(scope[1]);
        const store=owner?Store.create({storage,key,scope,validate:valid}):null;
        let records=store?.records||{};
        const readable=!!store?.durable();
        const copy=value=>JSON.parse(JSON.stringify(value));
        function pending() {
            if(!readable||!valid(records)||['draft_invalid','draft_changed'].includes(store.problem()))
                throw new ProcessError('storage','Pending restart owner or storage is invalid. Preserve the original record.');
            return records.restart?copy(records.restart.command):null;
        }
        function save(command) {
            pending();
            const next=command?{restart:{kind:'process-restart',command:copy(command)}}:{};
            // A temporary quota failure cannot generate a second intent on retry.
            if(command)records=next;
            if(!store.write(next))throw new ProcessError('storage','Cannot preserve restart intent. Keep this tab open and restore browser storage.');
            records=next;
        }
        function checked(state) {
            if(!validId(state?.instance_id)||typeof state.ready!=='boolean'||typeof state.restart_available!=='boolean'||
                !(state.restart===null||(typeof state.restart?.operation_id==='string'&&['accepted','failed'].includes(state.restart.state)))) {
                throw new ProcessError('invalid_response','Invalid process status');
            }
            return state;
        }
        async function execute(progress) {
            const deadline=now()+timeout;
            const options=()=>({timeoutMs:Math.max(1,Math.min(5000,deadline-now()))});
            const read=async()=>checked(await api.request('/api/v1/operations/process',options()));
            let command=pending();
            let state=await read();
            if(command&&state.instance_id!==command.instance_id&&state.ready) {save(null);return state;}
            if(!command) {
                if(!state.restart_available) throw new ProcessError('unsupported','Restart is managed by the external process supervisor.');
                if(state.restart) throw new ProcessError('conflict','A restart was already requested for this process.');
                command={instance_id:state.instance_id,operation_id:api.operationId()};
                save(command); // Persist before any side effect.
            }
            if(state.instance_id===command.instance_id) {
                if(state.restart?.state==='failed') throw new ProcessError('failed','Process replacement failed. Restart using the launcher or supervisor.');
                save(command); // Compare the authoritative record on every explicit retry.
                try {
                    const ack=await api.request('/api/v1/operations/restart',{...options(),method:'POST',json:command});
                    if(ack?.success!==true||ack.instance_id!==command.instance_id||ack.operation_id!==command.operation_id||
                        typeof ack.replayed!=='boolean'||!['accepted','failed'].includes(ack.state)) throw new ProcessError('invalid_response','Restart was not confirmed');
                    if(ack.state==='failed') throw new ProcessError('failed','Process replacement failed. Restart using the launcher or supervisor.');
                } catch(error) {
                    if(error.code==='failed'||[400,401,403,413].includes(error.status)) throw error;
                    // Lost ACK, unavailable server or process conflict: observe only.
                    // A retry is explicit and always retains the original instance ID.
                }
            }
            progress?.();
            while(now()<deadline) {
                await sleep(Math.min(500,Math.max(0,deadline-now())));
                if(now()>=deadline) break;
                try {state=await read();}
                catch(error) {
                    if([401,403].includes(error.status)) throw error;
                    continue;
                }
                if(state.instance_id!==command.instance_id&&state.ready) {save(null);return state;}
                if(state.instance_id===command.instance_id&&state.restart?.state==='failed') {
                    throw new ProcessError('failed','Process replacement failed. Restart using the launcher or supervisor.');
                }
            }
            throw new ProcessError('timeout','A ready new process was not confirmed. Check the launcher and configured port, then retry this check.');
        }
        function run(progress) {
            if(running) return running;
            running=execute(progress).finally(()=>{running=null;});return running;
        }
        return Object.freeze({run,pending});
    }
    const exported={create,ProcessError};
    if(typeof module!=='undefined') module.exports=exported;
    else root.ScriptNekoProcessClient=exported;
})(globalThis);
