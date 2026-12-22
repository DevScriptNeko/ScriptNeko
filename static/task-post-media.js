/* Post media is local or served by the project-authorized attachment endpoints. */
(function (root) {
    'use strict';
    const REACTIONS = ['👍','❤️','😂','😮','😢','😡','🎉','🙏'];
    const EMOJI = ['😀','😊','😂','🥰','😍','😎','🤔','😮','😢','😡','👍','👎','❤️','🎉','🙏','✅','❌','✨','🔥','👀','💬','📌','🐱','🎮'];
    const MAX_FILE = 8 * 1024 * 1024, MAX_FILES = 20, MAX_TOTAL = 32 * 1024 * 1024;
    /** @param {import('../docs/task-post-media.d.ts').TaskPostMediaPorts} ports
     * @returns {import('../docs/task-post-media.d.ts').TaskPostMedia} */
    function create(ports) {
        const {document,window,listen} = ports;
        const references=window.ScriptNekoTextReferences.createEditor({document,window,users:ports.mentionUsers});
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const text=(key,values)=>window.ScriptNekoWorkspaceI18n.text(key,values);
        /** @type {Set<() => void>} */ const closePanels = new Set();
        /** @type {Set<() => void>} */ const disposers = new Set();
        /** @type {WeakMap<HTMLElement,() => void>} */const renderedReactions=new WeakMap();
        /** @type {Map<string,Set<() => void>>} */const groupDisposers=new Map();
        let controlIdentity=0;
        /** @param {string} group @param {() => void} action */
        function own(group,action){const entries=groupDisposers.get(group)||new Set();const dispose=()=>{action();entries.delete(dispose);disposers.delete(dispose);if(!entries.size)groupDisposers.delete(group);};entries.add(dispose);groupDisposers.set(group,entries);disposers.add(dispose);return dispose;}
        /** @param {string} label @param {string} [className] */
        function button(label,className='btn-editor') {
            const node=document.createElement('button');node.type='button';node.className=className;node.textContent=label;return node;
        }
        /** @param {HTMLElement} node @param {'smile'|'attachment'|'mention'|'like'|'file'|'image'|'download'} name */
        function icon(node,name){
            const paths={
                smile:['M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z','M7 14s1.5 3 5 3 5-3 5-3','M8 9h.01M16 9h.01'],
                attachment:['m8 15 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7l10-10a2 2 0 0 1 3 3L6 17'],
                mention:['M16 8v5a3 3 0 1 1-1-2','M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8'],
                like:['M7 10v11H3V10h4Z','M7 20h10a2 2 0 0 0 2-1.7L21 11a2 2 0 0 0-2-2h-5l1-5a2 2 0 0 0-3-2L7 10'],
                file:['M14 2H5v20h14V7l-5-5Z','M14 2v5h5'],
                image:['M3 3h18v18H3V3Z','m3 17 6-6 4 4 3-3 5 5','M8 7h.01'],
                download:['M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5'],
            };
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
            svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
            for(const value of paths[name]){const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',value);svg.append(path);}
            node.replaceChildren(svg);
        }
        /** @param {string} filename */
        function extension(filename) {return filename.includes('.')?(filename.split('.').pop()||'').slice(0,8).toUpperCase():text('tasks.mediaFile');}
        /** @param {string} filename */
        function fileTile(filename) {const tile=document.createElement('span');tile.className='sn-post-extension';icon(tile,'file');const label=document.createElement('span');label.textContent=extension(filename);tile.append(label);return tile;}
        /** @param {number} bytes */
        function fileSize(bytes){const unit=bytes>=1024*1024?'MiB':bytes>=1024?'KiB':'B',scale=unit==='MiB'?1024*1024:unit==='KiB'?1024:1;
            return text('tasks.attachmentSize',{size:new Intl.NumberFormat(document.documentElement.lang||'en',{maximumFractionDigits:1}).format(bytes/scale),unit});}
        /** @param {HTMLElement} container @param {HTMLTextAreaElement} input @param {string} group */
        function emojiEditor(container,input,group) {
            const existingMenu=container.querySelector('[data-emoji-menu]');
            const panel=existingMenu instanceof window.HTMLElement?existingMenu:document.createElement('div');
            if(!panel.parentElement){panel.className='sn-post-emoji-menu';panel.dataset.emojiMenu='';panel.hidden=true;panel.setAttribute('role','group');container.append(panel);}
            panel.setAttribute('aria-label',text('tasks.insertEmoji'));
            if(!panel.id)panel.id='sn-post-emoji-'+(++controlIdentity);
            let start=input.selectionStart,end=input.selectionEnd;
            const remember=()=>{start=input.selectionStart;end=input.selectionEnd;};
            for(const event of ['select','keyup','click','input'])listen(group,input,event,remember);
            const existingToggle=container.querySelector('[data-media-emoji]');
            const trigger=existingToggle instanceof window.HTMLButtonElement?existingToggle:button('','btn-editor sn-post-tool sn-post-icon-tool');
            trigger.classList.add('sn-post-icon-tool');
            icon(trigger,'smile');
            if(!trigger.parentElement){trigger.dataset.mediaEmoji='';container.prepend(trigger);}
            trigger.setAttribute('aria-label',text('tasks.insertEmoji'));trigger.title=text('tasks.insertEmoji');trigger.setAttribute('aria-expanded','false');
            trigger.setAttribute('aria-controls',panel.id);
            const close=()=>{panel.hidden=true;trigger.setAttribute('aria-expanded','false');};closePanels.add(close);
            panel.replaceChildren();
            for(const emoji of EMOJI){const item=button(emoji,'sn-post-emoji');item.dataset.emoji=emoji;item.setAttribute('aria-label',text('tasks.insertThisEmoji',{emoji}));
                listen(group,item,'click',()=>{if(input.disabled||input.readOnly)return;input.setRangeText(emoji,start,end,'end');start=end=input.selectionEnd;input.dispatchEvent(new window.Event('input',{bubbles:true}));close();input.focus();});panel.append(item);}
            listen(group,trigger,'click',()=>{if(input.disabled||input.readOnly)return;const opening=panel.hidden;for(const action of closePanels)action();panel.hidden=!opening;trigger.setAttribute('aria-expanded',String(opening));if(opening)panel.querySelector('button')?.focus();});
            listen(group,container,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'&&!panel.hidden){event.preventDefault();event.stopPropagation();close();trigger.focus();}});
            listen(group,document,'pointerdown',event=>{if(event.target instanceof window.Node&&!container.contains(event.target))close();});
            return own(group,()=>{close();closePanels.delete(close);});
        }
        /** @param {HTMLElement} container @param {HTMLTextAreaElement} input @param {HTMLButtonElement} trigger @param {string} group */
        function mentionEditor(container,input,trigger,group){
            const mounted=references.mountComposer({container,input,mentionTrigger:trigger,
                beforeOpen:()=>{for(const close of closePanels)close();}});
            closePanels.add(mounted.close);
            return own(group,()=>{mounted.dispose();closePanels.delete(mounted.close);});
        }
        /** @param {HTMLElement} container @param {HTMLTextAreaElement} input @param {string} group */
        function composer(container,input,group) {
            /** @type {Array<{file:File;url:string|null}>} */ let pending=[];
            let busy=false;
            const fileInput=document.createElement('input'),imageInput=document.createElement('input');
            fileInput.type=imageInput.type='file';fileInput.multiple=imageInput.multiple=true;fileInput.hidden=imageInput.hidden=true;
            fileInput.dataset.postFiles='';imageInput.dataset.postImages='';imageInput.accept='image/jpeg,image/png,image/gif,.jpg,.jpeg,.png,.gif';
            const tools=document.createElement('div');tools.className='sn-post-tools';
            const add=button('','btn-editor sn-post-tool sn-post-icon-tool');add.dataset.mediaAdd='';icon(add,'attachment');
            const images=button('','btn-editor sn-post-tool sn-post-icon-tool');images.dataset.mediaImages='';icon(images,'image');images.setAttribute('aria-label',text('tasks.addImages'));images.title=text('tasks.addImages');
            const mention=button('','btn-editor sn-post-tool sn-post-icon-tool');mention.dataset.mediaMention='';icon(mention,'mention');
            const staged=document.createElement('div');staged.className='sn-post-staged';staged.setAttribute('aria-label',text('tasks.pendingAttachments'));
            const hint=document.createElement('span');hint.className='sn-post-drop-hint';hint.textContent=text('tasks.dropFiles');
            const status=document.createElement('p');status.className='sn-post-media-status';status.setAttribute('role','status');
            tools.append(add,images,mention,hint);container.replaceChildren(tools,fileInput,imageInput,staged,status);
            container.classList.add('sn-post-composer');
            let mountedEmoji=/** @type {(() => void)|null} */(null);
            let mountedMentions=/** @type {(() => void)|null} */(null);
            const paint=()=>{
                staged.replaceChildren();
                pending.forEach((entry,index)=>{const row=document.createElement('div');row.className='sn-post-pending';row.dataset.pendingFile=String(index);
                    if(entry.url){const image=document.createElement('img');image.src=entry.url;image.alt='';image.loading='lazy';row.append(image);}else row.append(fileTile(entry.file.name));
                    const name=document.createElement('span');name.className='sn-post-filename';name.textContent=entry.file.name;name.title=entry.file.name;
                    const remove=button('×','sn-post-remove');remove.dataset.removeFile=String(index);remove.disabled=busy;remove.setAttribute('aria-label',text('tasks.removePendingAttachment',{name:entry.file.name}));row.append(name,remove);staged.append(row);
                });
                staged.hidden=!pending.length;
                for(const node of [add,images,fileInput,imageInput])node.disabled=busy;
                tools.querySelectorAll('button').forEach(node=>node.disabled=busy);
                container.setAttribute('aria-disabled',String(busy));
            };
            /** @param {ReadonlyArray<File>} files @param {boolean} [imagesOnly] */
            const append=(files,imagesOnly=false)=>{
                if(busy)return;
                let error='';
                for(const file of files){
                    if(imagesOnly&&(!/\.(jpe?g|png|gif)$/i.test(file.name)||!['image/jpeg','image/png','image/gif'].includes(file.type))){error=text('tasks.imageFilesOnly');continue;}
                    if(file.size>MAX_FILE){error=text('tasks.fileLimit');continue;}
                    if(pending.length>=MAX_FILES||pending.reduce((total,item)=>total+item.file.size,0)+file.size>MAX_TOTAL){error=text('tasks.attachmentBatchLimit');continue;}
                    if(pending.some(item=>item.file===file))continue;
                    // GIF animation starts only when an already saved thumbnail is explicitly opened.
                    const raster=/\.(png|jpe?g|webp|bmp)$/i.test(file.name)&&/^image\/(png|jpeg|webp|bmp)$/i.test(file.type);
                    const url=raster&&typeof window.URL.createObjectURL==='function'?window.URL.createObjectURL(file):null;
                    pending.push({file,url});
                }
                status.textContent=error;paint();
            };
            const remove=/** @param {number} index */index=>{const row=pending[index];if(!row||busy)return;if(row.url)window.URL.revokeObjectURL(row.url);pending.splice(index,1);paint();};
            const reset=()=>{for(const row of pending)if(row.url)window.URL.revokeObjectURL(row.url);pending=[];fileInput.value=imageInput.value='';status.textContent='';paint();};
            const mount=()=>{
                mountedEmoji?.();mountedEmoji=emojiEditor(tools,input,group);
                mountedMentions?.();mountedMentions=mentionEditor(tools,input,mention,group);
                add.setAttribute('aria-label',text('tasks.addAttachments'));add.title=text('tasks.addAttachments');images.setAttribute('aria-label',text('tasks.addImages'));images.title=text('tasks.addImages');hint.textContent=text('tasks.dropFiles');staged.setAttribute('aria-label',text('tasks.pendingAttachments'));
                listen(group,add,'click',()=>{if(!busy)fileInput.click();});listen(group,images,'click',()=>{if(!busy)imageInput.click();});
                listen(group,fileInput,'change',()=>{append(Array.from(fileInput.files||[]));fileInput.value='';});
                listen(group,imageInput,'change',()=>{append(Array.from(imageInput.files||[]),true);imageInput.value='';});
                listen(group,staged,'click',event=>{const target=event.target instanceof window.Element?event.target.closest('[data-remove-file]'):null;if(target instanceof window.HTMLElement)remove(Number(target.dataset.removeFile));});
                listen(group,container,'dragover',event=>{if(event instanceof window.DragEvent&&event.dataTransfer?.types.includes('Files')){event.preventDefault();if(!busy)container.classList.add('is-dragging');}});
                listen(group,container,'dragleave',event=>{if(event instanceof window.DragEvent&&!container.contains(event.relatedTarget instanceof window.Node?event.relatedTarget:null))container.classList.remove('is-dragging');});
                listen(group,container,'drop',event=>{if(!(event instanceof window.DragEvent))return;container.classList.remove('is-dragging');if(event.dataTransfer?.files.length){event.preventDefault();append(Array.from(event.dataTransfer.files));}});
                paint();
            };
            const suspend=()=>{container.classList.remove('is-dragging');};
            const dispose=()=>{mountedEmoji?.();mountedMentions?.();reset();disposers.delete(dispose);};disposers.add(dispose);
            return Object.freeze({get files(){return Object.freeze(pending.map(row=>row.file));},mount,reset,
                acknowledge:/** @param {ReadonlyArray<File>} files */files=>{const submitted=new Set(files);pending=pending.filter(row=>{if(!submitted.has(row.file))return true;if(row.url)window.URL.revokeObjectURL(row.url);return false;});paint();},
                setBusy:/** @param {boolean} value */value=>{busy=value;paint();},suspend,dispose});
        }
        let preview=/** @type {HTMLDialogElement|null} */(null),previewGroup='';
        /** @type {(() => void)|null} */ let releasePreview=null;
        function closePreview(){const release=releasePreview;releasePreview=null;release?.();previewGroup='';}
        /** @param {string} filename @param {string} previewUrl @param {string} downloadUrl @param {string} group */
        function showPreview(filename,previewUrl,downloadUrl,group){
            if(!preview){preview=document.createElement('dialog');preview.className='sn-post-preview';document.body.append(preview);}
            closePreview();preview.replaceChildren();
            const header=document.createElement('div');header.className='sn-post-preview-header';const title=document.createElement('strong');title.textContent=filename;title.id='sn-post-preview-title';preview.setAttribute('aria-labelledby',title.id);
            const close=button('×','btn-editor sn-post-preview-close');close.setAttribute('aria-label',text('tasks.closePreview'));header.append(title,close);
            const image=document.createElement('img');image.alt=filename;image.src=previewUrl;
            const error=document.createElement('p');error.hidden=true;error.setAttribute('role','status');error.textContent=text('tasks.imagePreviewFailed');
            const viewport=document.createElement('div');viewport.className='sn-image-viewport';viewport.append(image,error);
            const footer=document.createElement('div');footer.className='sn-post-preview-footer';
            const toolbar=document.createElement('div');toolbar.className='sn-image-controls';
            const download=document.createElement('a');download.className='btn-editor';download.href=downloadUrl;download.download=filename;download.textContent=text('tasks.downloadAttachment');
            footer.append(toolbar,download);preview.append(header,viewport,footer);
            previewGroup=group;
            const opener=document.activeElement instanceof window.HTMLElement?document.activeElement:null,events=new window.AbortController();
            close.addEventListener('click',closePreview,{signal:events.signal});preview.addEventListener('cancel',closePreview,{signal:events.signal});
            preview.addEventListener('click',event=>{if(event.target===preview)closePreview();},{signal:events.signal});
            image.addEventListener('error',()=>{image.hidden=true;error.hidden=false;},{signal:events.signal});
            preview.showModal();
            const viewer=ScriptNekoImageViewport.create({document,window,viewport,image,toolbar,t:text});
            releasePreview=own(group,()=>{events.abort();viewer.dispose();image.removeAttribute('src');if(preview?.open)preview.close();if(opener?.isConnected)opener.focus({preventScroll:true});});
            close.focus();
        }
        /** @param {HTMLElement} container @param {number} taskId @param {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskAttachment>>} files @param {string} group @param {(id:number)=>void} remove */
        function attachments(container,taskId,files,group,remove){
            container.replaceChildren();container.className='sn-post-attachments';container.hidden=!files.length;
            for(const file of files){const tile=document.createElement('div');tile.className='sn-post-attachment';tile.dataset.attachmentId=String(file.id);
                const gif=file.media_type==='image/gif'||(!file.media_type&&/\.gif$/i.test(file.filename));
                const legacyImage=!file.media_type&&/\.(png|jpe?g|webp|gif|bmp)$/i.test(file.filename);
                if(file.is_image||legacyImage){const open=button('','sn-post-attachment-preview');open.dataset.previewAttachment=String(file.id);open.dataset.mediaType=file.media_type||(gif?'image/gif':'');open.setAttribute('aria-label',text(gif?'tasks.playGif':'tasks.previewImage',{name:file.filename}));
                    const image=document.createElement('img');image.src=ports.attachmentUrl(taskId,file.id).replace(/\/content$/,'/thumbnail');image.alt='';image.loading='lazy';image.decoding='async';image.width=image.height=112;open.append(image);
                    if(gif){const marker=document.createElement('span');marker.className='sn-post-gif-marker';marker.textContent='▶ GIF';open.append(marker);}
                    // Pre-V44 attachment rows have no MIME metadata. Their thumbnail endpoint
                    // verifies the bytes; a misleading filename remains a normal download.
                    listen(group,image,'error',()=>{const fallback=document.createElement('a');fallback.className='sn-post-attachment-preview';fallback.href=ports.attachmentUrl(taskId,file.id);fallback.download=file.filename;fallback.setAttribute('aria-label',text('tasks.downloadNamedAttachment',{name:file.filename}));fallback.append(fileTile(file.filename));open.replaceWith(fallback);});
                    listen(group,open,'click',()=>showPreview(file.filename,ports.attachmentUrl(taskId,file.id).replace(/\/content$/,'/preview'),ports.attachmentUrl(taskId,file.id),group));tile.append(open);
                }else {const icon=document.createElement('a');icon.className='sn-post-attachment-preview';icon.href=ports.attachmentUrl(taskId,file.id);icon.download=file.filename;icon.setAttribute('aria-label',text('tasks.downloadNamedAttachment',{name:file.filename}));icon.append(fileTile(file.filename));tile.append(icon);}
                const link=document.createElement('a');link.className='sn-post-filename';link.href=ports.attachmentUrl(taskId,file.id);link.download=file.filename;link.textContent=file.filename;link.title=file.filename;
                const size=document.createElement('small');size.textContent=fileSize(file.size);
                const footer=document.createElement('div');footer.className='sn-post-attachment-footer';icon(footer,file.is_image||legacyImage?'image':'file');
                const copy=document.createElement('div');copy.className='sn-post-attachment-copy';copy.append(link,size);
                const download=document.createElement('a');download.className='sn-post-attachment-open';download.href=ports.attachmentUrl(taskId,file.id);download.download=file.filename;download.setAttribute('aria-label',text('tasks.downloadNamedAttachment',{name:file.filename}));download.title=text('tasks.downloadNamedAttachment',{name:file.filename});icon(download,'download');
                footer.append(copy,download);tile.append(footer);
                if(file.can_delete){const action=button('×','sn-post-remove');action.setAttribute('aria-label',text('tasks.deleteNamedAttachment',{name:file.filename}));action.dataset.deleteAttachment=String(file.id);listen(group,action,'click',()=>remove(file.id));tile.append(action);}container.append(tile);
            }
        }
        /** @param {HTMLElement} container @param {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskGraphicLink>>} links @param {string} group */
        function graphics(container,links,group){
            for(const link of links){
                const file=link.media;
                // Construct same-origin authorized URLs from validated identities;
                // never accept an arbitrary media URL from a task's content.
                if(!file||![file.project_id,link.graphic_id,file.version_id].every(value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value))||
                    !['image/png','image/jpeg'].includes(file.mime)||typeof file.filename!=='string'||!Number.isSafeInteger(file.size)||file.size<1)continue;
                const base=`/api/v1/projects/${file.project_id}/graphics/${link.graphic_id}/versions/${file.version_id}`;
                const tile=document.createElement('div');tile.className='sn-post-attachment';tile.dataset.graphicMedia=link.graphic_id;tile.dataset.graphicVersion=file.version_id;
                const open=button('','sn-post-attachment-preview');open.dataset.previewGraphic=link.graphic_id;open.setAttribute('aria-label',text('tasks.previewImage',{name:file.filename}));
                const image=document.createElement('img');image.src=base+'/thumbnail';image.alt='';image.loading='lazy';image.decoding='async';image.width=image.height=112;open.append(image);
                listen(group,image,'error',()=>{open.replaceChildren(fileTile(file.filename));open.disabled=true;open.setAttribute('aria-label',text('tasks.imagePreviewFailed'));});
                listen(group,open,'click',()=>showPreview(file.filename,base+'/preview',base+'/download',group));tile.append(open);
                const downloadUrl=base+'/download',name=document.createElement('a');name.className='sn-post-filename';name.href=downloadUrl;name.download=file.filename;name.textContent=file.filename;name.title=link.name;
                const size=document.createElement('small');size.textContent=fileSize(file.size);
                const copy=document.createElement('div');copy.className='sn-post-attachment-copy';copy.append(name,size);
                const footer=document.createElement('div');footer.className='sn-post-attachment-footer';icon(footer,'image');
                const download=document.createElement('a');download.className='sn-post-attachment-open';download.href=downloadUrl;download.download=file.filename;download.setAttribute('aria-label',text('tasks.downloadNamedAttachment',{name:file.filename}));icon(download,'download');
                footer.append(copy,download);tile.append(footer);container.append(tile);
            }
            container.hidden=!container.childElementCount;
        }
        /** @param {HTMLElement} container @param {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskReaction>>} aggregates @param {string} group @param {Parameters<import('../docs/task-post-media.d.ts').TaskPostMedia['reactions']>[3]} options */
        function reactions(container,aggregates,group,options){
            renderedReactions.get(container)?.();
            /** @type {Array<() => void>} */const closures=[];
            let alive=true,leaveTimer=0;
            const cancelLeave=()=>{if(leaveTimer){window.clearTimeout(leaveTimer);leaveTimer=0;}};
            const dispose=own(group,()=>{alive=false;cancelLeave();for(const close of closures){close();closePanels.delete(close);}renderedReactions.delete(container);});
            renderedReactions.set(container,dispose);
            container.replaceChildren();container.className='sn-post-reactions';container.setAttribute('aria-label',text('tasks.postReactions'));
            /** @type {Map<string,Readonly<import('../docs/editor-tasks.d.ts').TaskReaction>>} */const byType=new Map(aggregates.map(row=>[row.reaction,row]));
            const popular=REACTIONS.reduce((current,reaction)=>(byType.get(reaction)?.count||0)>(byType.get(current)?.count||0)?reaction:current,'👍');
            const selected=REACTIONS.find(reaction=>byType.get(reaction)?.mine)||popular,mine=Boolean(byType.get(selected)?.mine);
            const total=REACTIONS.reduce((sum,reaction)=>sum+(byType.get(reaction)?.count||0),0);
            const cell=document.createElement('span');cell.className='sn-post-reaction-cell sn-post-reaction-control';
            const primary=button('','sn-post-reaction sn-post-reaction-primary'),glyph=document.createElement('span');glyph.className='sn-post-reaction-glyph';glyph.setAttribute('aria-hidden','true');
            if(selected==='👍'&&!byType.get('👍')?.count)icon(glyph,'like');else glyph.textContent=selected;
            primary.append(glyph);primary.dataset.reaction=selected;primary.dataset.reactionPrimary='';primary.setAttribute('aria-label',text('tasks.reactWith',{reaction:selected,count:byType.get(selected)?.count||0}));primary.setAttribute('aria-description',text('tasks.reactionPickerHelp'));primary.setAttribute('aria-pressed',String(mine));primary.setAttribute('aria-haspopup','menu');primary.setAttribute('aria-expanded','false');primary.title=text('tasks.chooseReaction');primary.disabled=!options.canReact||options.busy;
            const picker=document.createElement('div');picker.className='sn-post-reaction-picker';picker.dataset.reactionPicker='';picker.id='sn-post-reaction-picker-'+(++controlIdentity);picker.setAttribute('popover','manual');picker.setAttribute('role','menu');picker.setAttribute('aria-label',text('tasks.chooseReaction'));primary.setAttribute('aria-controls',picker.id);
            /** @param {HTMLElement} panel @param {HTMLButtonElement} anchor @param {number} maximumWidth @param {number} maximumHeight */
            function popover(panel,anchor,maximumWidth,maximumHeight){
                /** @type {Array<() => void>} */let openListeners=[];
                const close=()=>{cancelLeave();for(const off of openListeners)off();openListeners=[];if(panel.matches(':popover-open'))panel.hidePopover();anchor.setAttribute('aria-expanded','false');};closePanels.add(close);closures.push(close);
                const position=()=>{
                    if(!panel.matches(':popover-open'))return;
                    const viewport=window.visualViewport,leftEdge=(viewport?.offsetLeft||0)+8,topEdge=(viewport?.offsetTop||0)+8;
                    const width=viewport?.width||window.innerWidth,height=viewport?.height||window.innerHeight;
                    panel.style.maxWidth=Math.max(0,Math.min(maximumWidth,width-16))+'px';panel.style.maxHeight=Math.max(0,Math.min(maximumHeight,height-16))+'px';panel.style.right=panel.style.bottom='auto';
                    const bounds=panel.getBoundingClientRect(),trigger=anchor.getBoundingClientRect(),rightEdge=leftEdge+width-16,bottomEdge=topEdge+height-16;
                    panel.style.left=Math.max(leftEdge,Math.min(trigger.left,rightEdge-bounds.width))+'px';
                    const above=trigger.top-bounds.height-6,below=trigger.bottom+6,preferred=above>=topEdge?above:below+bounds.height<=bottomEdge?below:above;
                    panel.style.top=Math.max(topEdge,Math.min(preferred,bottomEdge-bounds.height))+'px';
                };
                /** @param {EventTarget} target @param {string} type @param {(event:Event)=>void} action @param {boolean} [capture] */
                const listenWhileOpen=(target,type,action,capture=false)=>{target.addEventListener(type,action,capture);openListeners.push(()=>target.removeEventListener(type,action,capture));};
                const open=()=>{
                    cancelLeave();if(!alive||!cell.isConnected)return;
                    if(!panel.matches(':popover-open')){
                        for(const action of closePanels)if(action!==close)action();
                        panel.showPopover();
                        listenWhileOpen(document,'pointerdown',event=>{if(event.target instanceof window.Node&&!cell.contains(event.target))close();},true);
                        listenWhileOpen(document,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();anchor.focus({preventScroll:true});close();}},true);
                        // A paged names list owns its own scrolling; the post scroller moves
                        // the trigger and deliberately dismisses either top-layer panel.
                        // A scroll that brought the trigger into view may be delivered after opening.
                        const {scrollX,scrollY}=window;
                        listenWhileOpen(document,'scroll',event=>{
                            if(event.target===document&&window.scrollX===scrollX&&window.scrollY===scrollY)return;
                            if(!(event.target instanceof window.Node)||!panel.contains(event.target))close();
                        },true);
                        listenWhileOpen(window,'resize',close);
                        if(window.visualViewport){listenWhileOpen(window.visualViewport,'resize',close);listenWhileOpen(window.visualViewport,'scroll',close);}
                    }
                    position();anchor.setAttribute('aria-expanded','true');
                };
                listen(group,panel,'pointerenter',cancelLeave);
                return {open,close,position};
            }
            const pickerPanel=popover(picker,primary,380,230);
            /** @type {Array<HTMLButtonElement>} */const choices=[];
            const focusChoice=/** @param {number} index */index=>{const enabled=choices.filter(item=>!item.disabled);if(!enabled.length)return;const chosen=enabled[(index+enabled.length)%enabled.length];for(const item of choices)item.tabIndex=item===chosen?0:-1;chosen.focus({preventScroll:true});};
            for(const reaction of REACTIONS){const aggregate=byType.get(reaction),item=button(reaction,'sn-post-reaction sn-post-reaction-option');item.dataset.reaction=reaction;item.dataset.reactionOption=reaction;item.setAttribute('role','menuitemradio');item.setAttribute('aria-label',text('tasks.reactWith',{reaction,count:aggregate?.count||0}));item.setAttribute('aria-checked',String(aggregate?.mine||false));item.title=text('tasks.reactWith',{reaction,count:aggregate?.count||0});item.disabled=!options.canReact||options.busy;item.tabIndex=reaction===selected?0:-1;
                listen(group,item,'focus',()=>{for(const other of choices)other.tabIndex=other===item?0:-1;});
                listen(group,item,'click',()=>{primary.focus({preventScroll:true});pickerPanel.close();options.change(aggregate?.mine?null:reaction);});choices.push(item);picker.append(item);
            }
            const openPicker=/** @param {boolean} focus */focus=>{if(primary.disabled)return;pickerPanel.open();if(focus)focusChoice(Math.max(0,choices.findIndex(item=>item.dataset.reactionOption===selected)));};
            let touchClick=false;
            listen(group,primary,'pointerdown',event=>{touchClick=event instanceof window.PointerEvent&&event.pointerType==='touch';});
            listen(group,primary,'pointerenter',event=>{if(!(event instanceof window.PointerEvent)||event.pointerType!=='touch')openPicker(false);});
            listen(group,primary,'click',()=>{if(touchClick){touchClick=false;openPicker(true);return;}pickerPanel.close();options.change(mine?null:selected);});
            listen(group,primary,'keydown',event=>{if(event instanceof window.KeyboardEvent&&(event.key==='ArrowDown'||event.key==='ArrowUp')){event.preventDefault();touchClick=false;openPicker(true);}});
            listen(group,picker,'keydown',event=>{if(!(event instanceof window.KeyboardEvent))return;const enabled=choices.filter(item=>!item.disabled),current=Math.max(0,enabled.indexOf(/** @type {HTMLButtonElement} */(document.activeElement)));
                if(['ArrowRight','ArrowDown','ArrowLeft','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();focusChoice(event.key==='Home'?0:event.key==='End'?enabled.length-1:current+(['ArrowLeft','ArrowUp'].includes(event.key)?-1:1));}
            });
            cell.append(primary,picker);
            if(total){
                const toggle=button(String(total),'sn-post-reaction-names');toggle.dataset.reactionNames='';toggle.setAttribute('aria-label',text('tasks.showPostReactionUsers',{count:total}));toggle.setAttribute('aria-expanded','false');
                const names=document.createElement('div');names.className='sn-post-reaction-users';names.dataset.reactionUsers='';names.id='sn-post-reaction-users-'+(++controlIdentity);names.tabIndex=-1;names.setAttribute('popover','manual');names.setAttribute('role','region');names.setAttribute('aria-label',text('tasks.postReactions'));toggle.setAttribute('aria-controls',names.id);
                const namesPanel=popover(names,toggle,260,260);
                for(const reaction of REACTIONS){const aggregate=byType.get(reaction);if(!aggregate?.count)continue;
                    const section=document.createElement('section');section.className='sn-post-reaction-users-group';section.dataset.namesFor=reaction;
                    const heading=document.createElement('strong');heading.className='sn-post-reaction-users-heading';heading.textContent=reaction+' · '+aggregate.count;heading.setAttribute('aria-label',text('tasks.reactionBy',{reaction}));
                    const list=document.createElement('ul');for(const user of aggregate.users){const row=document.createElement('li');row.textContent=user.username;list.append(row);}section.append(heading,list);
                    if(aggregate.users_truncated){const more=button(text('tasks.moreReactionUsers'),'sn-post-reaction-more');more.dataset.reactionUsersMore=reaction;section.append(more);let offset=aggregate.users.length,loading=false;
                        listen(group,more,'click',()=>{if(loading)return;const focused=document.activeElement===more;if(focused)names.focus({preventScroll:true});loading=true;more.disabled=true;void options.users(reaction,offset).then(result=>{if(!alive||!cell.isConnected)return;if(!result.success){more.textContent=text('tasks.retry');return;}for(const user of result.users){const row=document.createElement('li');row.textContent=user.username;list.append(row);}offset=result.offset+result.users.length;more.hidden=offset>=result.total;namesPanel.position();}).catch(()=>{if(alive)more.textContent=text('tasks.retry');}).finally(()=>{loading=false;more.disabled=false;if(alive&&focused&&!more.hidden&&names.matches(':popover-open')&&document.activeElement===names)more.focus({preventScroll:true});});});
                    }
                    names.append(section);
                }
                listen(group,toggle,'pointerenter',event=>{if(!(event instanceof window.PointerEvent)||event.pointerType!=='touch')namesPanel.open();});
                listen(group,toggle,'focus',namesPanel.open);listen(group,toggle,'click',namesPanel.open);cell.append(toggle,names);
            }
            listen(group,cell,'pointerenter',cancelLeave);
            listen(group,cell,'pointerleave',event=>{if(!cell.contains(document.activeElement)&&!(event instanceof window.PointerEvent&&event.pointerType==='touch')){cancelLeave();leaveTimer=window.setTimeout(()=>{for(const close of closures)close();},100);}});
            listen(group,cell,'focusout',event=>{if(!(event instanceof window.FocusEvent)||!cell.contains(event.relatedTarget instanceof window.Node?event.relatedTarget:null))for(const close of closures)close();});
            container.append(cell);
        }
        return Object.freeze({composer,emojiEditor,attachments,graphics,reactions,release:/** @param {string} group */group=>{for(const dispose of groupDisposers.get(group)||[])dispose();if(previewGroup===group)closePreview();},suspend(){for(const close of closePanels)close();closePreview();},dispose(){for(const dispose of disposers)dispose();disposers.clear();groupDisposers.clear();closePanels.clear();closePreview();preview?.remove();preview=null;references.dispose();}});
    }
    Object.assign(root,{ScriptNekoTaskPostMedia:create});
})(globalThis);
