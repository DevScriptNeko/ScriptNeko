/* Ephemeral OS window registration. No secret or command is persisted. */
(function(root) {
    'use strict';
    function create({api, sendDisposal, setTitle, onError, schedule=setTimeout, cancel=clearTimeout}) {
        const base='/local-overlay-windows';
        let id=null, started=null, disposed=false, disposal='release', timer=null, busy=false;
        let style=null, move=null, pendingRetries=0;
        const valid = result => result?.success===true && result.window_id===id;
        const stopTimer=()=>{if(timer!==null) cancel(timer); timer=null;};
        function queue(delay=70) {
            if(disposed || busy || !id || timer!==null) return;
            timer=schedule(()=>{timer=null;void pump();},delay);
        }
        async function pump() {
            if(disposed || busy || !id) return;
            const body=style || move;
            if(!body) return;
            if(style) style=null; else move=null;
            busy=true;
            let result;
            try { result=await api(base+'/'+id,'POST',body); }
            catch { result={success:false,error:'Could not reach the server'}; }
            busy=false;
            if(disposed) return;
            if(!valid(result)) {
                // Only discovery may be retried. Latest user intent wins over an older setting.
                if(result?.code==='window_pending' && pendingRetries++<10) {
                    if(body.action==='style') style=style || body; else move=move || body;
                    queue(200); return;
                }
                onError(result?.error || 'Invalid window response');
            } else pendingRetries=0;
            queue();
        }
        function start() {
            if(started) return started;
            started=(async()=>{
                let result;
                try { result=await api(base,'POST',{}); }
                catch { result={success:false,error:'Could not register the window'}; }
                if(result?.success!==true || !/^[a-f0-9]{32}$/.test(result.window_id || '')
                    || result.title!==`ScriptNeko Overlay [${result.window_id}]`) {
                    if(!disposed) onError(result?.error || 'Invalid window registration');
                    return;
                }
                id=result.window_id;
                if(disposed) { sendDisposal(base+'/'+id,{action:disposal}); return; }
                setTitle(result.title); queue(0);
            })();
            return started;
        }
        return {
            start,
            style(opacity,frameless) { if(!disposed){style={action:'style',opacity,frameless};queue();} },
            move(x,y) { if(!disposed){move={action:'move',x,y};queue();} },
            dispose(action='release') {
                if(disposed) return;
                disposed=true; disposal=action; stopTimer(); style=move=null;
                if(id) sendDisposal(base+'/'+id,{action});
            },
        };
    }
    if(typeof module!=='undefined') module.exports={create};
    else root.ScriptNekoOverlayWindow=Object.freeze({create});
})(globalThis);
