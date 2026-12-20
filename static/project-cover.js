/* Independent cover resource. One immutable File/CAS command survives tab changes. */
(function(root) {
    'use strict';
    /** @param {import('../docs/project-cover').CoverPorts} ports */
    function create({document,window,api,projectId,isAdmin,t}) {
        const section=document.getElementById('v3-project-cover');
        if(!section)throw new Error('Missing project cover section');
        /** @param {string} id */
        const node=id=>{const element=document.getElementById(id);if(!element)throw new Error('Missing cover control: '+id);return element;};
        const image=/** @type {HTMLImageElement} */(node('v3-cover-image'));
        const file=isAdmin?/** @type {HTMLInputElement} */(node('v3-cover-file')):null;
        /** @type {import('../docs/project-cover').CoverState|null} */let snapshot=null;
        /** @type {import('../docs/project-cover').CoverAttempt|null} */let attempt=null;
        /** @type {File|null} */let selected=null;
        /** @type {Promise<void>|null} */let writing=null;
        let active=false,disposed=false,generation=0,reading=false,preparing=false,preview='',statusKey='',statusKind='';
        /** @type {Array<()=>void>} */const subscriptions=[];
        const endpoint='/api/v1/projects/'+encodeURIComponent(projectId)+'/cover';
        const revision=/** @param {unknown} value */value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
        /** @param {unknown} value @param {import('../docs/project-cover').CoverAttempt|null} [command] @returns {import('../docs/project-cover').CoverState} */
        function validate(value,command=null) {
            const result=/** @type {Partial<import('../docs/project-cover').CoverState>|null} */(value);
            const cover=result?.cover;
            if(!result || result.success!==true || result.project_id!==projectId || !revision(result.revision) ||
                (cover!==null && (!cover || !revision(cover.revision) || cover.revision!==result.revision ||
                    !revision(cover.sha256) || !['image/png','image/jpeg','image/webp','image/gif'].includes(cover.mime) ||
                    !Number.isInteger(cover.size) || cover.size<1 || cover.size>5242880)) ||
                (command && (result.operation_id!==command.operation_id ||
                    (command.file ? cover?.sha256!==command.digest || cover.size!==command.file.size : cover!==null)))) {
                throw Object.assign(new Error('Invalid project cover response'),{code:'invalid_response',uncertain:true});
            }
            return /** @type {import('../docs/project-cover').CoverState} */(result);
        }
        function revokePreview(){if(preview)window.URL.revokeObjectURL(preview);preview='';}
        function render() {
            if(!active || disposed)return;
            const source=preview || (snapshot?.cover?endpoint+'/thumbnail?revision='+snapshot.cover.revision:'');
            image.hidden=!source;
            if(source)image.src=source;else image.removeAttribute('src');
            node('v3-cover-empty').hidden=!!source;
            const message=node('v3-cover-status');message.textContent=statusKey?t('v3.cover.'+statusKey):'';message.dataset.kind=statusKind;
            section?.setAttribute('aria-busy',String(!!writing || reading || preparing));
            if(!isAdmin)return;
            const locked=!!writing || !!attempt || reading || !snapshot;
            if(file)file.disabled=locked;
            /** @param {string} id @param {boolean} disabled */const disable=(id,disabled)=>{/** @type {HTMLButtonElement} */(node(id)).disabled=disabled;};
            disable('v3-cover-save',locked || !selected);
            disable('v3-cover-remove',locked || !snapshot?.cover);
            disable('v3-cover-reload',!!writing || !!attempt || reading);
            node('v3-cover-retry').hidden=!attempt || !!writing || preparing;
        }
        /** @param {string} key @param {string} [kind] */function status(key,kind=''){statusKey=key;statusKind=kind;render();}
        /** @param {unknown} error */function problem(error) {
            const code=/** @type {{code?:string}} */(error)?.code;
            if(code==='conflict')return 'conflict';
            if(code==='too_large')return 'tooLarge';
            if(code==='invalid')return 'invalidImage';
            if(['forbidden','role_forbidden','sign_in_required','not_found'].includes(code || ''))return 'accessDenied';
            return 'failed';
        }
        async function load() {
            if(disposed || !active || reading || writing || attempt)return;
            reading=true;const ticket=++generation;status('loading');
            try {const result=validate(await api.request(endpoint));if(disposed || !active || ticket!==generation)return;snapshot=result;status(selected?'selected':'');}
            catch(error){if(active && ticket===generation)status(problem(error),'error');}
            finally {if(ticket===generation){reading=false;render();}}
        }
        async function transmit() {
            if(!attempt || writing || preparing || disposed)return;
            const command=attempt;status('saving');
            writing=(async()=>{
                try {
                    const body=new window.FormData();
                    body.set('revision',command.revision);body.set('operation_id',command.operation_id);
                    if(command.file)body.set('file',command.file,command.file.name);
                    const result=validate(await api.request(endpoint,command.file?{method:'PUT',body}:{method:'DELETE',json:{revision:command.revision,operation_id:command.operation_id}}),command);
                    snapshot=result;attempt=null;selected=null;if(file)file.value='';revokePreview();status(command.file?'saved':'removed','success');
                    document.dispatchEvent(new window.CustomEvent('v3:project-cover-saved',{detail:{projectId,revision:result.revision}}));
                } catch(error) {
                    const uncertain=/** @type {{uncertain?:boolean}} */(error)?.uncertain===true;
                    if(!uncertain){attempt=null;if(/** @type {{code?:string}} */(error)?.code==='conflict')snapshot=null;}
                    status(uncertain?'uncertain':problem(error),'error');
                } finally {writing=null;render();}
            })();
            render();await writing;
        }
        /** @param {File|null} desired */async function save(desired) {
            if(!active || disposed || !snapshot || attempt || writing || reading)return;
            const before=snapshot.revision;
            // Freeze the File before the asynchronous digest; selecting another file
            // cannot turn the command into a different upload during preparation.
            attempt={file:desired,revision:before,operation_id:api.operationId(),digest:null};
            preparing=true;
            status('saving');render();
            try {
                const digest=desired?Array.from(new Uint8Array(await window.crypto.subtle.digest('SHA-256',await desired.arrayBuffer())),byte=>byte.toString(16).padStart(2,'0')).join(''):null;
                if(disposed){attempt=null;preparing=false;return;}
                attempt={file:desired,revision:before,operation_id:attempt.operation_id,digest};
                preparing=false;
                await transmit();
            } catch {attempt=null;preparing=false;status('failed','error');}
        }
        /** @param {EventTarget} target @param {string} event @param {EventListener} action */
        function listen(target,event,action){target.addEventListener(event,action);subscriptions.push(()=>target.removeEventListener(event,action));}
        if(isAdmin && file) {
            listen(file,'change',()=>{
                selected=file.files?.[0] || null;revokePreview();
                if(selected && (selected.size<1 || selected.size>5242880)){selected=null;file.value='';status('tooLarge','error');return;}
                if(selected)preview=window.URL.createObjectURL(selected);status(selected?'selected':'');
            });
            listen(node('v3-cover-form'),'submit',event=>{event.preventDefault();if(selected)void save(selected);});
            listen(node('v3-cover-remove'),'click',async()=>{const before=snapshot;if(before?.cover && await window.ScriptNekoDialogs.confirm(t('v3.cover.removeConfirm'),{tone:'danger'}) && active && !disposed && snapshot===before && !writing && !attempt)void save(null);});
            listen(node('v3-cover-retry'),'click',()=>void transmit());
            listen(node('v3-cover-reload'),'click',()=>void load());
        }
        listen(document,'i18n:changed',()=>render());
        listen(window,'beforeunload',event=>{if(attempt || writing){event.preventDefault();/** @type {BeforeUnloadEvent} */(event).returnValue='';}});
        function open(){if(disposed || active)return;active=true;render();void load();}
        function suspend(){active=false;reading=false;++generation;}
        function dispose(){suspend();disposed=true;revokePreview();for(const off of subscriptions.splice(0))off();}
        return Object.freeze({open,suspend,dispose});
    }
    let initialized=false;
    function init() {
        if(initialized || !root.document?.getElementById('v3-project-cover'))return;
        const bootstrap=root.document.getElementById('scriptneko-editor-bootstrap');
        if(!bootstrap || !root.scriptNekoApi)return;
        const config=JSON.parse(bootstrap.textContent || '{}');
        const instance=create({document:root.document,window:root,api:root.scriptNekoApi,projectId:config.PROJECT_ID,isAdmin:config.IS_ADMIN===true,t:key=>root.I18N.t(key)});
        initialized=true;
        root.document.addEventListener('v3:tab-changed',event=>{const detail=/** @type {CustomEvent} */(event).detail;const tab=typeof detail==='string'?detail:detail?.tab;if(tab==='settings')instance.open();else instance.suspend();});
        root.addEventListener('pagehide',()=>instance.suspend());
        root.addEventListener('pageshow',()=>{if(root.document.documentElement.dataset.v3Tab==='settings')instance.open();});
        if(root.document.documentElement.dataset.v3Tab==='settings')instance.open();
    }
    if(typeof module!=='undefined')module.exports={create};
    else {
        Object.assign(root,{ScriptNekoProjectCover:Object.freeze({create,init})});
        root.document.addEventListener('editor:ready',init,{once:true});
        if(root.document.documentElement.dataset.editorReady==='true')init();
    }
})(/** @type {Window & typeof globalThis & import('../docs/project-cover').CoverRuntime} */(globalThis));
