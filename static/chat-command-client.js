/* Account-owned chat commands. The original authorized HTTP target is part of the intent. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const exact=(value,keys)=>Store.object(value) && Object.keys(value).length===keys.length && keys.every(key=>Object.hasOwn(value,key));
    const positive=value=>Number.isSafeInteger(value) && value>0;
    function bounded(value,max) {
        if(typeof value!=='string' || !value.trim())return false;
        let count=0;
        for(const character of value) {
            const code=character.charCodeAt(0);
            if(++count>max || (character.length===1 && code>=0xd800 && code<=0xdfff))return false;
        }
        return true;
    }
    const members=value=>Array.isArray(value) && value.length<=500 && value.every(positive) && new Set(value).size===value.length;
    const clone=value=>JSON.parse(JSON.stringify(value));
    function freeze(value) {if(value && typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;}
    function validCommand(key,command,userId) {
        if(!exact(command,['path','method','body']) || !Store.object(command.body)
            || typeof command.body.operation_id!=='string' || !/^[A-Za-z0-9_-]{16,128}$/.test(command.body.operation_id)) return false;
        const path=/^\/api\/v1\/projects\/([a-f0-9]{32})\/chat\/(users|groups)(?:\/([1-9][0-9]*)(\/messages)?)?$/.exec(command.path);
        if(!path || (path[3] && !positive(Number(path[3])))) return false;
        const body=command.body;
        if(key==='create-group:'+path[1]) return path[2]==='groups' && !path[3] && command.method==='POST'
            && exact(body,['name','member_ids','operation_id']) && bounded(body.name,200) && members(body.member_ids);
        if(key===(path[2]==='users'?'user:':'group:')+path[3]) return !!path[4] && command.method==='POST'
            && (path[2]!=='users' || Number(path[3])!==userId)
            && exact(body,['body','operation_id']) && bounded(body.body,2000);
        if(key!=='manage-group:'+path[3] || path[2]!=='groups' || !path[3] || path[4] || !Store.revision(body.expected_revision)) return false;
        return command.method==='DELETE' ? exact(body,['expected_revision','operation_id']) : command.method==='PATCH'
            && exact(body,['name','member_ids','expected_revision','operation_id']) && bounded(body.name,200) && members(body.member_ids);
    }
    function createClient({request,storage,key,scope,id}) {
        const userId=Array.isArray(scope) && scope.length===2 && /^[1-9][0-9]*$/.test(scope[1]) ? Number(scope[1]) : null;
        const store=positive(userId) ? Store.create({storage,key,scope,validate:records=>Store.object(records)
            && Object.entries(records).every(([slot,command])=>validCommand(slot,command,userId))}) : null;
        const records=store?.records || {}, pending=new Set();
        Object.values(records).forEach(freeze);
        const persist=()=>store?.write(records) || false;
        const failure=()=>store?.failure() || {success:false,code:'invalid_identity',error:'Missing chat account owner'};
        const get=key=>records[key] ? Object.freeze({...records[key],pending:pending.has(key)}) : undefined;
        const commands=Object.freeze({get,keys:()=>Object.keys(records).values(),
            values:function*(){for(const key of Object.keys(records))yield get(key);},
            [Symbol.iterator]:function*(){for(const key of Object.keys(records))yield [key,get(key)];}});
        function validReceipt(command,result) {
            if(result.operation_id!==command.body.operation_id) return false;
            const conversation=/\/chat\/(users|groups)\/([1-9][0-9]*)\/messages$/.exec(command.path);
            if(conversation) {
                const message=result.message;
                return positive(message?.id) && message.from_user_id===userId && message.body===command.body.body.trim()
                    && message[conversation[1]==='groups'?'group_id':'to_user_id']===Number(conversation[2]);
            }
            return positive(result.group_id) && (command.path.endsWith('/chat/groups') || command.path.endsWith('/chat/groups/'+result.group_id));
        }
        async function run(key,path,method,body) {
            if(pending.has(key)) return null;
            if(!store) return failure();
            let command=records[key];
            if(command && command.method!==method) return {success:false,code:'pending_command',error:'Retry the previous operation first.'};
            if(!command) {
                command=freeze({path,method,body:{...clone(body),operation_id:id()}});
                if(!validCommand(key,command,userId)) return {success:false,code:'invalid',error:'Invalid chat command'};
                records[key]=command;
            }
            // A new form or a different project cannot change a previously saved intent.
            if(!persist()) return failure();
            pending.add(key);
            let result;
            try {
                result=await request(command.path,{method:command.method,json:clone(command.body)});
                if(!result || typeof result.success!=='boolean' || (result.success && !validReceipt(command,result)))
                    result={success:false,uncertain:true,error:'Missing valid acknowledgement. Retry the same command.'};
            } catch {result={success:false,uncertain:true,error:'Missing acknowledgement. Retry the same command.'};}
            if(result.success) {
                delete records[key];
                if(!persist()){records[key]=command;result={...failure(),uncertain:true};}
            }
            pending.delete(key);return result;
        }
        function discard(key) {
            if(pending.has(key))return {success:false,code:'pending_command'};
            const retained=records[key];
            if(!retained)return {success:false,code:'no_command'};
            delete records[key];
            if(!persist()){records[key]=retained;return failure();}
            return {success:true};
        }
        return {run,discard,commands,failure,durable:()=>!!store?.durable()};
    }
    if(typeof module!=='undefined')module.exports={createClient};
    else root.ScriptNekoChatCommands=Object.freeze({createClient});
})(globalThis);
