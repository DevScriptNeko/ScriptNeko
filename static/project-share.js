/* One project-link authority; opening the dialog only reads current access. */
(function(root,factory){
    'use strict';
    const feature=factory();
    if(typeof module==='object'&&module.exports)module.exports=feature;
    else {
        root.ScriptNekoProjectShare=feature;
        const start=()=>{
            let config;
            try {config=JSON.parse(root.document.getElementById('scriptneko-editor-bootstrap')?.textContent||'null');} catch {return;}
            if(!config?.IS_ADMIN)return;
            root.ScriptNekoProjectShareView=feature.mount({document:root.document,window:root,api:root.scriptNekoApi,
                projectId:config.PROJECT_ID,folder:config.FOLDER,translate:(key,values)=>root.t(key,values)});
        };
        if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});else start();
    }
})(/** @type {Window & typeof globalThis & {t(key:string,values?:Record<string,string>):string}} */ (globalThis),function(){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    /** @param {string} code */ const fail=code=>Object.assign(new Error(code),{code});
    /** @param {Parameters<import('../docs/project-share').ShareModule['createAccessClient']>[0]} ports */
    function createAccessClient({request,projectId}){
        if(!/^[a-f0-9]{32}$/.test(projectId))throw fail('invalid_acknowledgement');
        const path='/api/v1/projects/'+projectId+'/guest-access';
        /** @param {unknown} value @returns {Readonly<import('../docs/project-share').SharePolicy>} */
        function validate(value){
            const fields=['success','project_id','allow_guest_edit','download_allow_user','download_allow_guest','has_password','revision'];
            if(!object(value)||Object.keys(value).length!==fields.length||!fields.every(key=>Object.hasOwn(value,key))
                ||value.success!==true||value.project_id!==projectId||typeof value.revision!=='string'||!/^[a-f0-9]{64}$/.test(value.revision)
                ||!['allow_guest_edit','download_allow_user','download_allow_guest','has_password'].every(key=>typeof value[key]==='boolean'))throw fail('invalid_acknowledgement');
            return Object.freeze(/** @type {import('../docs/project-share').SharePolicy} */ (/** @type {unknown} */ (value)));
        }
        /** @param {{signal?:AbortSignal}} [options] */ const read=async options=>validate(await request(path,options));
        /** @param {import('../docs/project-share').SharePolicy} previous @param {boolean} enabled @param {string} [password] */
        async function save(previous,enabled,password){
            validate(previous);
            if(typeof enabled!=='boolean'||password!==undefined&&(typeof password!=='string'||Array.from(password).length<15||Array.from(password).length>1024))throw fail('invalid_password');
            return validate(await request(path,{method:'PATCH',json:{revision:previous.revision,allow_guest_edit:enabled,
                download_allow_user:previous.download_allow_user,download_allow_guest:previous.download_allow_guest,...(password!==undefined?{password}:{})}}));
        }
        return Object.freeze({read,save});
    }
    /** @param {import('../docs/project-share').ShareMountPorts} ports @returns {import('../docs/project-share').ShareView|null} */
    function mount(ports){
        const {document,window,api,projectId,folder,translate:t}=ports;
        const node=/** @param {string} id */ id=>document.getElementById(id);
        const candidate=node('project-share-dialog'),trigger=node('project-share-toggle');
        if(!(candidate instanceof window.HTMLDialogElement)||!trigger||typeof folder!=='string'||!folder)return null;
        const dialog=/** @type {HTMLDialogElement} */(candidate);
        const input=/** @param {string} id */ id=>/** @type {HTMLInputElement} */(node(id));
        const mode=()=>/** @type {HTMLSelectElement} */(node('project-share-access')).value;
        const links=ports.links||ScriptNekoProjectLinks.createClient({request:(path,options)=>api.request(path,options),origin:window.location.origin,t});
        const access=createAccessClient({request:(path,options)=>api.request(path,options),projectId});
        const releases=/** @type {Array<()=>void>} */([]);
        let generation=0,disposed=false,pending=false,loading=false;
        /** @type {AbortController|null} */ let reading=null;
        /** @type {Readonly<import('../docs/project-share').SharePolicy>|null} */ let policy=null;
        /** @type {Readonly<import('../docs/project-link-client').ProjectLinkState>|null} */ let link=null;
        /** @type {Readonly<import('../docs/project-link-client').CreatedProjectLink>|null} */ let secret=null;
        /** @type {Readonly<import('../docs/project-link-client').TunnelState>|null} */ let tunnel=null;
        /** @type {HTMLElement|null} */ let opener=null;
        const available=()=>!disposed&&dialog.open;
        const current=()=>{const own=generation;return()=>available()&&own===generation;};
        const status=/** @param {string} value */ value=>{const element=node('project-share-status');if(element)element.textContent=value;};
        const cloudflare=()=>dialog.dataset.cloudflareEnabled==='true'&&input('project-share-cloudflare')?.checked===true;
        function clearResult(){secret=null;input('project-share-url').value='';node('project-share-result')?.setAttribute('hidden','');}
        /** @param {unknown} error */ function errorText(error){
            const code=error instanceof Error&&'code' in error?String(error.code):'';
            if(code==='conflict')return t('projectShare.conflict');
            if(code==='invalid_password')return t('editor.guestPasswordLength');
            if(code==='secure_transport_required')return t('v3.sharing.insecureOrigin');
            if(['plugin_disabled','plugin_not_found','unavailable','not_found'].includes(code))return t('projectShare.tunnelUnavailable');
            return t('projectShare.failed');
        }
        function busy(){
            const blocked=pending||loading;
            dialog.setAttribute('aria-busy',String(blocked));
            dialog.querySelectorAll('input,select,button').forEach(element=>{
                if(element instanceof window.HTMLInputElement||element instanceof window.HTMLSelectElement||element instanceof window.HTMLButtonElement){
                    if(element.id==='project-share-close')return;
                    element.disabled=blocked||(!policy&&element.id!=='project-share-reload'&&element.id!=='project-share-copy');
                }
            });
            const password=input('project-share-password').value;
            const validPassword=mode()!=='password'||(!password&&policy?.has_password)||Array.from(password).length>=15&&Array.from(password).length<=1024;
            const submit=/** @type {HTMLButtonElement} */(node('project-share-submit'));submit.disabled=blocked||!policy||!link||!validPassword;
        }
        function render(){
            const selected=mode();
            node('project-share-days-row')?.toggleAttribute('hidden',selected!=='link');
            node('project-share-password-row')?.toggleAttribute('hidden',selected!=='password');
            node('project-share-people-row')?.toggleAttribute('hidden',selected!=='members');
            const help=node('project-share-access-help');
            if(help)help.textContent=t(selected==='link'?'projectShare.linkHelp':selected==='password'?'projectShare.passwordAccessHelp':'projectShare.membersHelp');
            node('project-share-revoke')?.toggleAttribute('hidden',!policy||!link||!policy.allow_guest_edit&&!link.expires_at);
            const passwordHint=node('project-share-password-help');
            if(passwordHint){
                const key=policy?.has_password?'projectShare.passwordHelp':'projectShare.passwordRequired';
                passwordHint.dataset.i18n=key;
                passwordHint.textContent=t(key);
            }
            const summary=node('project-share-current');
            if(summary)summary.textContent=link?.enabled?t('projectShare.activeLink',{date:new Intl.DateTimeFormat(document.documentElement.lang||'en',{dateStyle:'medium'}).format(new Date(link.expires_at||''))}):policy?.allow_guest_edit?t(policy.has_password?'projectShare.activePassword':'projectShare.activeOpen'):t('projectShare.activeMembers');
            busy();
        }
        function changed(){document.dispatchEvent(new window.CustomEvent('project:sharing-changed',{detail:{projectId}}));}
        async function refresh(){
            if(!available()||pending)return;
            reading?.abort();++generation;const controller=new window.AbortController(),valid=current();reading=controller;loading=true;clearResult();busy();status(t('common.loading'));
            try{
                const [freshPolicy,freshLink]=await Promise.all([access.read({signal:controller.signal}),links.read(projectId,{signal:controller.signal})]);
                if(!valid())return;
                policy=freshPolicy;link=freshLink;
                /** @type {HTMLSelectElement} */(node('project-share-access')).value=freshLink.enabled?'link':freshPolicy.allow_guest_edit&&freshPolicy.has_password?'password':'members';
                if(dialog.dataset.cloudflareEnabled==='true'){
                    try {const state=await links.statusTunnel({signal:controller.signal});if(valid())tunnel=state;} catch {if(valid())tunnel=null;}
                }
                if(valid()){status('');render();}
            }catch(error){if(valid()&&!controller.signal.aborted){policy=null;link=null;status(errorText(error));}}
            finally{if(reading===controller){reading=null;loading=false;if(available())busy();}}
        }
        /** @param {()=>boolean} valid */ async function publicOrigin(valid){
            if(!cloudflare())return window.location.origin;
            if(!valid())throw fail('detached');
            // A tunnel may have stopped since the dialog opened. Never hand
            // out the cached address without checking the current plugin state.
            tunnel=await links.statusTunnel();
            if(!valid())throw fail('detached');
            if(tunnel?.status==='running'&&tunnel.url)return tunnel.url;
            status(t('projectShare.tunnelStarting'));
            // A transport failure is never retried as another start command.
            tunnel=await links.startTunnel();
            for(let count=0;count<40&&valid();count++){
                if(tunnel?.status==='running'&&tunnel.url)return tunnel.url;
                if(!tunnel||tunnel.status==='error'||tunnel.status==='stopped')throw fail('unavailable');
                await new Promise(resolve=>window.setTimeout(resolve,ports.pollDelay??1500));
                if(!valid())throw fail('detached');
                tunnel=await links.statusTunnel();
            }
            throw fail('unavailable');
        }
        /** @param {string} origin */ function ordinaryUrl(origin){return origin+'/editor/'+encodeURIComponent(folder)+'/?project_id='+projectId;}
        /** @param {string} origin @param {boolean} privateLink */ function showResult(origin,privateLink){
            const value=privateLink&&secret?links.url(secret,origin):ordinaryUrl(origin);
            input('project-share-url').value=value;node('project-share-result')?.removeAttribute('hidden');
            node('project-share-secret')?.toggleAttribute('hidden',!privateLink);
            node('project-share-local')?.toggleAttribute('hidden',new URL(origin).protocol==='https:');
            status(t('projectShare.saved'));
        }
        /** @param {boolean} [revoke] */ async function submit(revoke=false){
            if(!available()||pending||loading||!policy||!link)return;
            const selected=revoke?'members':mode(),password=input('project-share-password').value;
            if(selected==='password'&&(!password&&!policy.has_password||password&&(Array.from(password).length<15||Array.from(password).length>1024))){status(t('editor.guestPasswordLength'));return;}
            const valid=current();pending=true;busy();
            try {
                if((link.expires_at||policy.allow_guest_edit)&&!await (ports.confirm||window.ScriptNekoDialogs.confirm)(t(revoke?'projectShare.revokeConfirm':'projectShare.replaceConfirm')))return;
                if(!valid())return;
                clearResult();status(t('projectShare.saving'));
                // Disable the former open/password entrance before issuing a new capability.
                policy=await access.save(policy,selected==='password',selected==='password'&&password?password:undefined);changed();
                if(!valid())return;
                input('project-share-password').value='';
                const freshLink=await links.read(projectId);link=freshLink;
                if(!valid())return;
                if(selected==='link'){
                    const days=Number(/** @type {HTMLSelectElement} */(node('project-share-days')).value);
                    if(days!==7&&days!==30&&days!==90)throw fail('invalid_acknowledgement');
                    const created=await links.create(projectId,freshLink.revision,days);changed();
                    if(!valid())return;
                    link=created;secret=created;
                }else if(freshLink.expires_at){
                    link=await links.revoke(projectId,freshLink.revision);changed();
                    if(!valid())return;
                }
                // Link commands change the policy revision even when its flags stay the same.
                policy=await access.read();
                if(!valid())return;
                if(revoke){/** @type {HTMLSelectElement} */(node('project-share-access')).value='members';status(t('projectShare.revoked'));render();return;}
                const origin=await publicOrigin(valid);
                if(valid()){render();showResult(origin,selected==='link');changed();}
            }catch(error){
                if(valid()){clearResult();policy=null;link=null;status(errorText(error));}
            }finally{pending=false;if(available())busy();}
        }
        async function copy(){
            const value=input('project-share-url').value;if(!available()||!value)return;
            try{await window.navigator.clipboard.writeText(value);if(available())status(t('projectShare.copied'));}
            catch{if(available()){input('project-share-url').focus();input('project-share-url').select();status(t('projectShare.copyManually'));}}
        }
        async function open(){
            if(disposed||dialog.open)return;
            opener=document.activeElement instanceof window.HTMLElement?document.activeElement:null;++generation;dialog.showModal();
            if(pending){status(t('projectShare.waitForCommand'));busy();return;}
            await refresh();
        }
        function close(){
            ++generation;reading?.abort();reading=null;loading=false;policy=null;link=null;tunnel=null;clearResult();input('project-share-password').value='';
            if(dialog.open)dialog.close();
            if(opener?.isConnected)opener.focus({preventScroll:true});
        }
        /** @param {EventTarget|null} target @param {string} name @param {EventListener} callback */
        function listen(target,name,callback){if(!target)return;target.addEventListener(name,callback);releases.push(()=>target.removeEventListener(name,callback));}
        listen(trigger,'click',()=>void open());listen(node('project-share-close'),'click',close);
        listen(node('project-share-form'),'submit',event=>{event.preventDefault();void submit();});
        listen(node('project-share-reload'),'click',()=>void refresh());listen(node('project-share-revoke'),'click',()=>void submit(true));listen(node('project-share-copy'),'click',()=>void copy());
        listen(node('project-share-access'),'change',()=>{clearResult();render();});listen(node('project-share-password'),'input',busy);
        listen(node('project-share-cloudflare'),'change',clearResult);
        listen(node('project-share-people'),'click',()=>{
            if(!available()||pending||loading||!policy)return;
            close();document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'settings'}}));
            node('project-settings-tab-team')?.click();
        });
        listen(dialog,'cancel',event=>{event.preventDefault();close();});listen(dialog,'close',()=>{if(!dialog.open&&(policy||secret))close();});
        listen(window,'pagehide',close);
        function dispose(){if(disposed)return;close();disposed=true;releases.splice(0).forEach(release=>release());}
        return Object.freeze({open,close,dispose});
    }
    return Object.freeze({createAccessClient,mount});
});
