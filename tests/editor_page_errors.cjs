'use strict';

// On Windows WebKit, an editor fetch interrupted by a pending document
// navigation can surface as a pageerror. Playwright splits "http://" between
// the exception name and message. Match the complete diagnostic and caller.
function interruptedEditorFetch(error,origin,previous){
    const [diagnostic,caller='',...frames]=(error.stack||'').split('\n');
    const match=/^Fetch API cannot load (\S+) due to access control checks\.$/.exec(diagnostic);
    if(!match||!match[1].startsWith(origin+'/')||error.name!=='Fetch API cannot load http'||
        error.message!==diagnostic.slice('Fetch API cannot load http:/'.length))return false;
    const resource=match[1].slice(origin.length);
    if(/^\/socket\.io\/\?EIO=4&transport=polling&t=[\w-]+&sid=[\w-]+$/.test(resource))
        return caller.includes(origin+'/static/socket.io.esm.min.js:');
    if(resource==='/static/data/translation-languages.json')
        return caller.includes(origin+'/static/translation-language-picker.js:');
    if(resource==='/api/v1/notifications'){
        // Only a queued first-page read in the departing editor. Leave older
        // pages, notification commands and requests from other clients visible.
        const from=(frame,fn,script)=>frame?.trim().startsWith('at '+fn+' ('+origin+'/static/'+script+'.js:');
        return from(caller,'request','api-client')&&from(frames[0],'result','api-client')&&
            from(frames[1],'readPage','editor-notifications')&&
            frames.some(frame=>from(frame,'loadNotifications','editor-notifications'))&&
            frames.some(frame=>from(frame,'unknown','editor-lifetime'));
    }
    const api=/^\/api\/v1\/projects\/([a-f0-9]{32})(\/.*)?$/.exec(resource);
    if(!api||!caller.includes(origin+'/static/api-client.js:'))return false;
    const project=previous.searchParams.get('project_id');
    if(project&&project!==api[1])return false;
    return !api[2]||api[2]==='/files'||api[2]==='/local-devices/native-prepare'||
        api[2]==='/translation-batches?page=1&per_page=20&filter=all'||
        /^\/documents\/[a-f0-9]{32}\/entries\?limit=500&offset=0$/.test(api[2]);
}

function editorPageErrors(page,origin){
    const errors=[];
    let departure=null;
    if(page.context().browser().browserType().name()==='webkit'){
        page.on('request',request=>{
            if(!request.isNavigationRequest()||request.frame()!==page.mainFrame())return;
            const previous=new URL(page.url()),next=new URL(request.url());
            departure=previous.origin===origin&&previous.pathname.startsWith('/editor/')&&
                next.origin===origin&&(next.pathname==='/'||next.pathname.startsWith('/editor/'))
                ?{request,previous,indices:[]}:null;
        });
        page.on('requestfailed',request=>{if(departure?.request===request)departure=null;});
        page.on('response',response=>{
            if(departure?.request!==response.request())return;
            // Until the new document succeeds all errors remain visible, even
            // if navigation fails or a test ends while it is still pending.
            if(response.status()===200)for(const index of departure.indices.reverse())errors.splice(index,1);
            departure=null;
        });
    }
    page.on('pageerror',error=>{
        if(departure&&interruptedEditorFetch(error,origin,departure.previous))departure.indices.push(errors.length);
        errors.push(error.message);
    });
    return errors;
}

module.exports={editorPageErrors};
