/* Versioned socket presence. An ACK is validated before enabling selection. */
(function(root){
    'use strict';
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const participant=value=>typeof value==='string'&&/^(user:[1-9][0-9]{0,15}|guest:[a-f0-9]{64})$/.test(value);
    const aiParticipant=value=>typeof value==='string'&&/^ai:[a-f0-9]{32}:(translator|proofreader|lore|coordinator|graphic_detector|graphic_editor|graphic_quality)$/.test(value);
    const latest=new Map();
    const snapshot=projectId=>latest.get(projectId)||[];
    const aiShape=u=>u.kind==='ai'&&aiParticipant(u.participant_id)&&['translator','proofreader','lore','coordinator','graphic_detector','graphic_editor','graphic_quality'].includes(u.role)
        &&u.participant_id.endsWith(':'+u.role)&&u.user_id===null&&u.is_admin===false
        &&(u.resource_kind==='dialogues'&&id(u.document_id)&&typeof u.file_key==='string'&&Array.isArray(u.entry_ids)&&u.entry_ids.length>=1&&u.entry_ids.length<=50
        &&new Set(u.entry_ids).size===u.entry_ids.length&&u.entry_ids.every(e=>Number.isSafeInteger(e)&&e>0)
        &&u.entry_id===(u.entry_ids.length===1?u.entry_ids[0]:null)&&u.graphic_ids===undefined&&u.graphic_id===undefined
        ||u.resource_kind==='graphics'&&u.document_id===null&&u.file_key===''&&u.entry_id===null&&Array.isArray(u.entry_ids)&&u.entry_ids.length===0
        &&Array.isArray(u.graphic_ids)&&u.graphic_ids.length>=1&&u.graphic_ids.length<=5&&u.graphic_ids.every(id)
        &&new Set(u.graphic_ids).size===u.graphic_ids.length&&u.graphic_id===(u.graphic_ids.length===1?u.graphic_ids[0]:null));
    function create({socket,projectId,onSnapshot,onJoined=()=>{},onError=()=>{}}){
        let generation=0,subscription=null,stream=null,self=null,revision=-1,selection=0;
        const waiting=new Map();
        function publish(users){
            const value=Object.freeze(users.map(user=>Object.freeze({...user,...(user.entry_ids?{entry_ids:Object.freeze([...user.entry_ids])}:{}),...(user.graphic_ids?{graphic_ids:Object.freeze([...user.graphic_ids])}:{})})));
            latest.set(projectId,value);onSnapshot(value);
            if(root.document&&root.CustomEvent)root.document.dispatchEvent(new root.CustomEvent('project-presence:changed',{detail:{project_id:projectId,users:value}}));
        }
        const call=(event,body)=>new Promise(resolve=>socket.timeout(5000).emit(event,body,(error,result)=>resolve(error?{success:false,code:'timeout'}:result)));
        const scope=data=>socket.connected&&id(subscription)&&data?.project_id===projectId&&data.stream_id===stream&&data.subscription_id===subscription;
        const snapshotShape=data=>data?.project_id===projectId&&id(data.stream_id)&&id(data.subscription_id)
            &&Number.isSafeInteger(data.revision)&&data.revision>=0&&Array.isArray(data.users)&&data.users.every(u=>
                u&&typeof u==='object'&&!Array.isArray(u)&&(participant(u.participant_id)&&u.kind===undefined&&u.role===undefined&&u.resource_kind===undefined&&u.entry_ids===undefined&&u.graphic_ids===undefined&&u.graphic_id===undefined||aiShape(u))&&typeof u.name==='string'&&/^#[a-f0-9]{6}$/i.test(u.color)
                &&typeof u.is_admin==='boolean'&&(u.user_id===null||Number.isSafeInteger(u.user_id))
                &&(u.file_key===null||typeof u.file_key==='string')&&(u.document_id===null||id(u.document_id))
                &&(u.entry_id===null||Number.isSafeInteger(u.entry_id)));
        function accept(data){
            if(!socket.connected||!snapshotShape(data))return;
            if(!subscription){
                if(waiting.size>=8)waiting.delete(waiting.keys().next().value);
                const prior=waiting.get(data.subscription_id);
                if(!prior||prior.revision<data.revision)waiting.set(data.subscription_id,data);
                return;
            }
            if(!scope(data)||data.revision<=revision)return;
            revision=data.revision;publish(data.users);
        }
        function disconnect(){++generation;subscription=stream=self=null;revision=-1;selection=0;waiting.clear();publish([]);}
        async function connect(){
            disconnect();const own=generation;
            const result=await call('presence.v1.join',{project_id:projectId});
            if(own!==generation||!socket.connected)return false;
            if(result?.success!==true||result.project_id!==projectId||!id(result.stream_id)||!id(result.subscription_id)
                ||!participant(result.participant_id)||!snapshotShape(result.snapshot)
                ||result.snapshot.subscription_id!==result.subscription_id||result.snapshot.stream_id!==result.stream_id){
                waiting.clear();onError(result?.error||'Could not join project presence');return false;
            }
            subscription=result.subscription_id;stream=result.stream_id;self=result.participant_id;
            accept(result.snapshot);if(waiting.has(subscription))accept(waiting.get(subscription));waiting.clear();onJoined();return true;
        }
        async function select(documentId,entryId=null){
            if(!subscription||!socket.connected||!id(documentId))return;
            const own=generation,sub=subscription,seq=++selection;
            const result=await call('presence.v1.select',{project_id:projectId,subscription_id:sub,
                selection_revision:seq,document_id:documentId,entry_id:entryId});
            if(own!==generation||seq!==selection)return;
            if(result?.success!==true||result.project_id!==projectId||result.subscription_id!==sub||result.selection_revision!==seq)
                onError(result?.error||'Could not update project presence');
        }
        async function wave(to){
            if(!subscription||!socket.connected||!participant(to))return false;
            const own=generation,sub=subscription;
            const result=await call('presence.v1.wave',{project_id:projectId,subscription_id:sub,to_participant_id:to});
            return own===generation&&result?.success===true&&result.project_id===projectId&&result.subscription_id===sub&&result.to_participant_id===to;
        }
        const projectEvent=data=>socket.connected&&data?.project_id===projectId;
        return {connect,disconnect,accept,select,wave,scope,projectEvent,get participantId(){return self;},
            get revision(){return revision;},get subscriptionId(){return subscription;},get streamId(){return stream;}};
    }
    if(typeof module!=='undefined')module.exports={create,snapshot};else root.ScriptNekoPresence=Object.freeze({create,snapshot});
})(globalThis);
