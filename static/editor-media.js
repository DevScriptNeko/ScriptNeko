/* Media owns attachments, drawing attempts and speaker inventory; selection is read-only. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-media.d.ts').MediaResult} Result */
    /** @typedef {{entryId:number,operation:string,blob:Blob}} UploadAttempt */
    /** @typedef {{operation:string,entryId:number,pending:Promise<Result>|null}} DeleteAttempt */
    /** @param {import('../docs/editor-media.d.ts').MediaPorts} ports
     * @returns {import('../docs/editor-media.d.ts').MediaController} */
    function create(ports) {
        const {document, window, t, toast} = ports;
        const lifetime = ports.createLifetime();
        /** @param {string} id */
        function element(id) {
            const node = document.getElementById(id);
            if (!node) throw new Error('Missing media control: ' + id);
            return node;
        }
        /** @param {string} id */ const input = id => /** @type {HTMLInputElement} */ (element(id));
        /** @param {string} id */ const image = id => /** @type {HTMLImageElement} */ (element(id));
        const canvas = () => /** @type {HTMLCanvasElement} */ (element('draw-canvas'));
        /** @type {Array<() => void>} */ let attachmentListeners = [];
        /** @type {Array<() => void>} */ let avatarListeners = [];
        /** @type {Array<() => void>} */ let thumbListeners = [];
        /** @param {Array<() => void>} releases */ const releaseAll = releases => { for (const release of releases.splice(0)) release(); };
        /** @param {EventTarget} node @param {() => void} action @param {Array<() => void>} releases */
        function click(node, action, releases) {
            const current = lifetime.ticket();
            releases.push(lifetime.listen(node, 'click', () => { if (current()) action(); }));
        }
        /** @type {import('../docs/editor-media.d.ts').Attachment[]} */ let attachments = [];
        let galleryIndex = 0, readGeneration = 0;
        /** @type {import('../docs/image-viewport.d.ts').ImageViewport|null} */ let galleryViewport = null;
        /** @type {HTMLElement|null} */ let galleryOpener = null;
        /** @type {number|null} */ let attachmentEntry = null;
        /** @type {Map<number,DeleteAttempt>} */ const deletes = new Map();
        /** @param {number} entryId @param {number} [id] */
        const attachmentPath = (entryId, id) => `/entries/${entryId}/attachments${id === undefined ? '' : '/' + id}`;
        /** @param {import('../docs/editor-media.d.ts').Attachment} row */
        const attachmentUrl = row => `/api/v1/projects/${encodeURIComponent(ports.projectId)}${attachmentPath(row.entry_id,row.id)}/content`;
        /** @param {import('../docs/editor-media.d.ts').Attachment} row */
        const attachmentThumbnailUrl = row => `/api/v1/projects/${encodeURIComponent(ports.projectId)}${attachmentPath(row.entry_id,row.id)}/thumbnail`;

        /** @param {number} entryId */
        async function loadAttachments(entryId) {
            if (!lifetime.current() || ports.selection().entryId !== entryId) return;
            if (attachmentEntry !== entryId) {
                attachmentEntry = entryId; attachments = []; closeGallery(); renderAttachments(); renderThumb();
            }
            const current = lifetime.ticket(), generation = ++readGeneration, token = ports.selection().token;
            const response = await ports.request(attachmentPath(entryId));
            if (!current() || generation !== readGeneration || token !== ports.selection().token) return;
            const valid = response.success === true && Array.isArray(response.attachments) && response.attachments.every(row =>
                Number.isSafeInteger(row.id) && row.id > 0 && row.entry_id === entryId);
            if (!valid) {
                attachments = []; renderThumb(); closeGallery(); releaseAll(attachmentListeners);
                const list = element('attach-list'); list.replaceChildren();
                const message = document.createElement('p'); message.setAttribute('role','status');
                message.textContent = response.error || t('attachments.loadError');
                if(!response.error)message.dataset.i18n='attachments.loadError';
                const retry = document.createElement('button'); retry.className = 'btn-editor';retry.dataset.i18n='avatars.retry';retry.textContent = t('avatars.retry');
                click(retry, () => void loadAttachments(entryId), attachmentListeners); list.append(message,retry);
                element('attach-count').style.display = 'none'; return;
            }
            const selected = attachments[galleryIndex]?.id;
            attachments = response.attachments || [];
            renderAttachments(); renderThumb();
            if (element('attach-gallery-modal').style.display !== 'none') {
                if (!attachments.length) closeGallery();
                else { galleryIndex = Math.max(0,attachments.findIndex(row => row.id === selected)); renderGallery(); }
            }
        }
        function renderAttachments() {
            if (!lifetime.current()) return;
            releaseAll(attachmentListeners);
            const list = element('attach-list'), count = element('attach-count');
            count.textContent = attachments.length ? String(attachments.length) : '';
            count.style.display = attachments.length ? '' : 'none';
            if (!attachments.length) {
                const empty=document.createElement('p');empty.style.color='var(--muted)';empty.style.fontSize='12px';empty.dataset.i18n='editor.noAttachments';empty.textContent=t('editor.noAttachments');list.replaceChildren(empty);return;
            }
            list.replaceChildren();
            attachments.forEach((row, index) => {
                const item = document.createElement('div'); item.className = 'attach-thumb-item';
                const open = document.createElement('button'); open.type = 'button'; open.className = 'attach-thumb-open'; open.id = `attachment-open-${row.id}`;
                open.dataset.i18nAriaLabel='attachments.viewNumber';open.dataset.i18nValues=JSON.stringify({index:index+1,total:attachments.length});open.setAttribute('aria-label',t('attachments.viewNumber',{index:index+1,total:attachments.length}));
                const img = document.createElement('img'); img.src = attachmentThumbnailUrl(row); img.alt = ''; img.loading='lazy'; img.decoding='async'; open.append(img);
                click(open, () => openGallery(index), attachmentListeners); item.append(open);
                const caption = document.createElement('div');caption.className='attach-thumb-caption';
                caption.dataset.i18n='attachments.viewNumber';caption.dataset.i18nValues=JSON.stringify({index:index+1,total:attachments.length});
                caption.textContent=t('attachments.viewNumber',{index:index+1,total:attachments.length});item.append(caption);
                if (ports.isAdmin) {
                    const remove = document.createElement('button'); remove.className = 'attach-thumb-del'; remove.textContent = '✕';
                    remove.disabled = !!deletes.get(row.id)?.pending;
                    remove.dataset.i18nAriaLabel='attachments.deleteNumber';remove.dataset.i18nValues=JSON.stringify({index:index+1,total:attachments.length});remove.setAttribute('aria-label',t('attachments.deleteNumber',{index:index+1,total:attachments.length}));
                    click(remove, () => void deleteAttachment(row.id), attachmentListeners); item.append(remove);
                }
                list.append(item);
            });
        }
        function renderThumb() {
            if (!lifetime.current()) return;
            releaseAll(thumbListeners);
            const thumb = image('entry-attach-thumb');
            if (!attachments.length) { thumb.style.display = 'none'; return; }
            // This owner supplies pointer and keyboard activation. Older theme
            // markup also carries an inline action, which would open twice and
            // replace the actual launcher with the gallery's Close control.
            thumb.removeAttribute('onclick');
            thumb.src = attachmentThumbnailUrl(attachments[attachments.length-1]); thumb.decoding='async'; thumb.setAttribute('role','button'); thumb.tabIndex = 0;
            thumb.dataset.i18nAriaLabel='editor.viewAttachments';thumb.setAttribute('aria-label',t('editor.viewAttachments'));
            click(thumb, () => openGallery(attachments.length-1), thumbListeners);
            const current = lifetime.ticket();
            thumbListeners.push(lifetime.listen(thumb,'keydown', event => {
                const key = /** @type {KeyboardEvent} */ (event);
                if (current() && (key.key === 'Enter' || key.key === ' ')) { key.preventDefault(); key.stopPropagation(); thumb.click(); }
            }));
            thumb.style.display = '';
        }
        /** @param {number} [index] */
        function openGallery(index = 0) {
            if (!lifetime.current() || !attachments.length) return;
            galleryOpener = document.activeElement instanceof window.HTMLElement ? document.activeElement : null;
            const modal=element('attach-gallery-modal');
            // The attachment list can refresh while the gallery is open. Both
            // modal coordinators resolve this stable launcher after replacement.
            if(galleryOpener?.id)modal.dataset.returnFocusId=galleryOpener.id;
            else delete modal.dataset.returnFocusId;
            galleryIndex = Math.max(0,Math.min(index,attachments.length-1)); modal.style.display = 'flex'; renderGallery();
            const close=modal.querySelector('.modal-close');if(close instanceof window.HTMLElement)close.focus();
        }
        function closeGallery() {
            galleryViewport?.dispose(); galleryViewport = null;
            if (lifetime.current()) {
                const modal=element('attach-gallery-modal'),wasOpen=modal.style.display!=='none';modal.style.display = 'none';
                image('attach-gallery-img').removeAttribute('src');if(wasOpen&&galleryOpener?.isConnected)galleryOpener.focus({preventScroll:true});
            }
            galleryOpener=null;
        }
        /** @param {number} delta */
        function stepGallery(delta) {
            if (!lifetime.current() || !attachments.length) return;
            galleryIndex = (galleryIndex + delta + attachments.length) % attachments.length; renderGallery();
        }
        function renderGallery() {
            const row = attachments[galleryIndex]; if (!row || !lifetime.current()) return;
            galleryViewport?.dispose(); galleryViewport=null;
            const img=image('attach-gallery-img'),box=element('attach-gallery-modal');
            img.alt=t('attachments.viewNumber',{index:galleryIndex+1,total:attachments.length});img.src = attachmentUrl(row); element('attach-gallery-counter').textContent = `${galleryIndex+1} / ${attachments.length}`;
            const viewport=box.querySelector('.sn-image-viewport'),toolbar=box.querySelector('.sn-image-controls');
            if(!(viewport instanceof window.HTMLElement)||!(toolbar instanceof window.HTMLElement))throw new Error('Missing image viewport controls');
            galleryViewport=ScriptNekoImageViewport.create({document,window,viewport,image:img,toolbar,t});
        }
        /** @param {Result|null|undefined} response @param {string} operation @param {number} [attachmentId] */
        function receipt(response, operation, attachmentId) {
            if (!response || typeof response.success !== 'boolean' || (response.success &&
                (response.operation_id !== operation || !Number.isSafeInteger(response.attachment_id) ||
                /** @type {number} */ (response.attachment_id) <= 0 || (attachmentId !== undefined && response.attachment_id !== attachmentId)))) {
                return {success:false, uncertain:true, error:t(attachmentId === undefined ? 'attachments.resolveUpload' : 'attachments.retryDelete')};
            }
            return response;
        }
        /** @param {number} attachmentId */
        async function deleteAttachment(attachmentId) {
            const row = attachments.find(item => item.id === attachmentId);
            if (!lifetime.current() || !row || deletes.get(attachmentId)?.pending) return;
            const selection = ports.selection().token, ticket = lifetime.ticket();
            if (!await ports.confirm(t('editor.deleteAttachmentConfirm')) || !ticket() || selection !== ports.selection().token ||
                !attachments.some(item=>item.id===row.id && item.entry_id===row.entry_id) || deletes.get(attachmentId)?.pending) return;
            const current = lifetime.ticket();
            const attempt = deletes.get(attachmentId) || {operation:ports.operationId(),entryId:row.entry_id,pending:null};
            deletes.set(attachmentId,attempt);
            const pending = ports.request(attachmentPath(attempt.entryId,attachmentId),'DELETE',{operation_id:attempt.operation})
                .then(response => receipt(response,attempt.operation,attachmentId))
                .catch(() => ({success:false,uncertain:true,error:t('attachments.retryDelete')}))
                .then(response => {
                    attempt.pending = null;
                    if (response.success || !response.uncertain) deletes.delete(attachmentId);
                    return response;
                });
            attempt.pending = pending; renderAttachments();
            const response = await pending;
            if (current()) await finishDelete(attempt.entryId,response);
        }
        /** @param {number} entryId @param {Result} response */
        async function finishDelete(entryId,response) {
            if (!lifetime.current()) return;
            if (ports.selection().entryId === entryId) {
                if (response.success) await loadAttachments(entryId); else renderAttachments();
            }
            if (response.success) void ports.refreshFiles(); else toast(response.error || t('attachments.retryDelete'),'err');
        }
        async function deleteCurrent() { const row = attachments[galleryIndex]; if (row) await deleteAttachment(row.id); }

        /** @type {CanvasRenderingContext2D|null} */ let drawContext = null;
        /** @type {ImageData[]} */ let drawHistory = [];
        let drawing = false, drawTool = 'pen', drawGeneration = 0;
        /** @type {{entryId:number}|null} */ let drawSession = null;
        /** @type {UploadAttempt|null} */ let drawAttempt = null;
        /** @type {Promise<Result>|null} */ let drawPending = null;
        /** @type {{owner:{entryId:number},response:Result}|null} */ let drawOutcome = null;
        /** @type {{file:File,entryId:number}|null} */ let pendingImage = null;
        /** @type {(() => void)|null} */ let releaseImage = null;
        /** @type {Set<number>} */ const pointerCaptures = new Set();
        /** @type {{box:HTMLDivElement,field:HTMLInputElement,mount:()=>void,commit:()=>void,cancel:()=>void}|null} */ let textEditor = null;
        /** @param {HTMLInputElement} field */
        function upload(field) { const file = field.files?.[0]; field.value = ''; if (file) openDrawing(file); }
        /** @param {File} file */
        function openDrawing(file) {
            if (!lifetime.current()) return;
            if (drawPending || drawAttempt) { element('draw-modal').style.display = 'flex'; toast(t('attachments.resolveUpload'),'err'); return; }
            const entryId = ports.selection().entryId; if (!entryId) return;
            const generation = ++drawGeneration, current = lifetime.ticket(), selection = ports.selection().token;
            releaseImage?.(); pendingImage = {file,entryId};
            const url = window.URL.createObjectURL(file), img = new window.Image();
            const release = lifetime.own(() => {img.onload = img.onerror = null; window.URL.revokeObjectURL(url); if (releaseImage === release) releaseImage = null;});
            releaseImage = release;
            img.onload = () => {
                release();
                if (!current() || generation !== drawGeneration || selection !== ports.selection().token) {pendingImage = null; return;}
                pendingImage = null; textEditor?.cancel(); drawSession = {entryId}; drawOutcome = null;
                let width = img.naturalWidth, height = img.naturalHeight;
                if (width > 1600 || height > 1600) { const scale = Math.min(1600/width,1600/height); width = Math.round(width*scale); height = Math.round(height*scale); }
                const target = canvas();
                const zoom=document.getElementById('draw-zoom');
                target.style.removeProperty('width');
                if(zoom){
                    zoom.setAttribute('aria-pressed','false');
                    zoom.onclick=()=>{
                        textEditor?.commit();
                        const enlarged=zoom.getAttribute('aria-pressed')!=='true';
                        zoom.setAttribute('aria-pressed',String(enlarged));
                        if(enlarged)target.style.width='100%';
                        else target.style.removeProperty('width');
                    };
                }
                target.width = width; target.height = height; drawContext = target.getContext('2d');
                if (!drawContext) {toast(t('avatars.uploadError'),'err'); return;}
                drawContext.drawImage(img,0,0,width,height); drawHistory = []; setTool('pen'); element('draw-modal').style.display = 'flex'; drawingBusy();
            };
            img.onerror = () => {release(); if (current() && generation === drawGeneration) {pendingImage = null; toast(t('avatars.uploadError'),'err');}};
            img.src = url;
        }
        /** @param {'pen'|'text'} tool */
        function setTool(tool) {
            if (!lifetime.current()) return;
            drawTool = tool; element('draw-tool-pen').classList.toggle('active',tool==='pen'); element('draw-tool-text').classList.toggle('active',tool==='text');
            canvas().style.cursor = tool === 'text' ? 'text' : 'crosshair';
        }
        /** @param {PointerEvent} event */
        function position(event) {const target = canvas(), rect = target.getBoundingClientRect(); return {x:(event.clientX-rect.left)*(target.width/rect.width),y:(event.clientY-rect.top)*(target.height/rect.height)};}
        function rememberDrawing() {
            if (!drawContext) return;
            drawHistory.push(drawContext.getImageData(0,0,canvas().width,canvas().height)); if (drawHistory.length > 25) drawHistory.shift();
        }
        /** @param {PointerEvent} event */
        function pointerDown(event) {
            if (!lifetime.current() || drawAttempt || drawPending || !drawContext) return;
            event.preventDefault(); if (drawTool === 'text') {startTextInput(event); return;}
            rememberDrawing(); drawing = true; const point = position(event);
            drawContext.strokeStyle = input('draw-color').value; drawContext.lineWidth = Number(input('draw-size').value); drawContext.lineCap = 'round'; drawContext.lineJoin = 'round';
            drawContext.beginPath(); drawContext.moveTo(point.x,point.y);
            try {canvas().setPointerCapture(event.pointerId); pointerCaptures.add(event.pointerId);} catch {}
        }
        /** @param {PointerEvent} event */
        function pointerMove(event) {if (!lifetime.current() || !drawing || !drawContext) return; const point = position(event); drawContext.lineTo(point.x,point.y); drawContext.stroke();}
        function pointerUp() {drawing = false; releasePointers();}
        function releasePointers() {for (const id of pointerCaptures) {try {canvas().releasePointerCapture(id);} catch {}} pointerCaptures.clear();}
        function undo() {if (!lifetime.current() || drawAttempt || drawPending || !drawContext) return; const previous = drawHistory.pop(); if (previous) drawContext.putImageData(previous,0,0);}
        /** @param {PointerEvent} event */
        function startTextInput(event) {
            textEditor?.commit();
            const wrap = element('draw-canvas-wrap'), wrapRect = wrap.getBoundingClientRect(), rect = canvas().getBoundingClientRect();
            const scale = canvas().width/rect.width, clickX = event.clientX, clickY = event.clientY, size = input('draw-font-size');
            let fontSize = Math.max(8,parseInt(size.value,10)||32), resizing = false, resizeStartY = 0, resizeStartSize = fontSize, done = false, mounted = false;
            /** @type {Array<() => void>} */ const releases = [];
            const box = document.createElement('div'); box.className = 'draw-text-editor'; box.style.left = (clickX-wrapRect.left)+'px'; box.style.top = (clickY-wrapRect.top)+'px';
            if (window.matchMedia('(max-width: 1024px)').matches) {const width = Math.min(180,wrap.clientWidth-32); box.style.width = width+'px'; box.style.left = Math.max(8,Math.min(clickX-wrapRect.left,wrap.clientWidth-width-16))+'px';}
            const field = document.createElement('input'); field.type = 'text'; field.className = 'draw-text-input'; field.style.fontSize = (fontSize/scale)+'px';
            const handle = document.createElement('div'); handle.className = 'draw-text-resize-handle';handle.dataset.i18nTitle='editor.drawResizeHint';handle.title = t('editor.drawResizeHint');
            box.append(field,handle); wrap.append(box);
            const cleanup = () => {releaseAll(releases); try {handle.releasePointerCapture(handlePointer);} catch {} box.remove(); if (textEditor?.box === box) textEditor = null;};
            let handlePointer = -1;
            const commit = () => {
                if (done) return; done = true; const value = field.value.trim(); cleanup(); if (!value || !drawContext) return;
                rememberDrawing(); drawContext.fillStyle = input('draw-color').value; drawContext.font = `bold ${fontSize}px sans-serif`; drawContext.textBaseline = 'top'; drawContext.fillText(value,(clickX-rect.left)*scale,(clickY-rect.top)*scale);
            };
            const cancel = () => {if (!done) {done = true; cleanup();}};
            const mount = () => {
                if (done || mounted || !lifetime.current()) return;
                releaseAll(releases); mounted = true; const current = lifetime.ticket(); releases.push(lifetime.own(() => {mounted = false; resizing = false; try {handle.releasePointerCapture(handlePointer);} catch {}}));
                releases.push(lifetime.listen(handle,'pointerdown',event => {if (!current()) return; const pointer = /** @type {PointerEvent} */ (event); pointer.preventDefault(); pointer.stopPropagation(); resizing = true; resizeStartY = pointer.clientY; resizeStartSize = fontSize; handlePointer = pointer.pointerId; try {handle.setPointerCapture(handlePointer);} catch {}}));
                releases.push(lifetime.listen(handle,'pointermove',event => {if (!current() || !resizing) return; fontSize = Math.max(8,Math.min(400,Math.round(resizeStartSize+(/** @type {PointerEvent} */ (event).clientY-resizeStartY)*scale))); field.style.fontSize = (fontSize/scale)+'px'; size.value = String(Math.round(fontSize));}));
                releases.push(lifetime.listen(handle,'pointerup',() => {resizing = false;}));
                releases.push(lifetime.listen(size,'input',() => {if (!current()) return; fontSize = Math.max(8,Math.min(400,parseInt(size.value,10)||fontSize)); field.style.fontSize = (fontSize/scale)+'px';}));
                releases.push(lifetime.listen(field,'keydown',event => {const key = /** @type {KeyboardEvent} */ (event); if (!current()) return; if (key.key === 'Enter') {key.preventDefault(); commit();} else if (key.key === 'Escape') {key.preventDefault(); cancel();}}));
                releases.push(lifetime.listen(field,'blur',() => {if (current()) releases.push(lifetime.timeout(() => {if (!resizing && !done) commit();},120));}));
            };
            textEditor = {box,field,mount,commit,cancel}; mount(); field.focus();
        }
        function drawingBusy() {
            if (!lifetime.current()) return;
            const modal = element('draw-modal'); modal.setAttribute('aria-busy',String(!!drawPending));
            modal.querySelectorAll('button,input').forEach(node => {
                const control = /** @type {HTMLButtonElement|HTMLInputElement} */ (node), action = node.getAttribute('onclick');
                control.disabled = action === 'ScriptNekoEditor.actions.saveDrawing()' || action === 'ScriptNekoEditor.actions.cancelDraw()' ? !!drawPending : !!drawAttempt || !!drawPending;
            });
            const save = modal.querySelector('[onclick="ScriptNekoEditor.actions.saveDrawing()"]');
            if (save instanceof window.HTMLElement) {save.dataset.i18n = drawAttempt && !drawPending ? 'attachments.retryUpload' : 'editor.uploadImage'; save.textContent = t(save.dataset.i18n);}
            canvas().style.pointerEvents = drawAttempt || drawPending ? 'none' : '';
        }
        function discardDrawing() {
            ++drawGeneration; pendingImage = null; releaseImage?.(); drawSession = null; drawAttempt = null; drawOutcome = null;
            textEditor?.cancel(); pointerUp(); drawContext = null; drawHistory = [];
            if (lifetime.current()) {element('draw-modal').style.display = 'none'; drawingBusy();}
        }
        async function cancelDrawing() {
            if (!lifetime.current() || drawPending) return;
            const session=drawSession,attempt=drawAttempt,current=lifetime.ticket();
            if(attempt && (!await ports.confirm(t('attachments.discardUpload')) || !current() || drawPending || drawSession!==session || drawAttempt!==attempt))return;
            discardDrawing();
        }
        async function saveDrawing() {
            if (!lifetime.current() || drawPending || !drawSession) return;
            const owner = drawSession, current = lifetime.ticket();
            if (!drawAttempt) textEditor?.commit();
            const pending = (async () => {
                if (!drawAttempt) {
                    const blob = await new Promise(resolve => canvas().toBlob(resolve,'image/png'));
                    if (!blob) return {success:false,error:t('avatars.uploadError')};
                    drawAttempt = {entryId:owner.entryId,operation:ports.operationId(),blob};
                }
                const attempt = drawAttempt, body = new window.FormData(); body.append('file',attempt.blob,'drawing.png'); body.append('operation_id',attempt.operation);
                return receipt(await ports.request(attachmentPath(attempt.entryId),'POST',null,{body,timeoutMs:30000}),attempt.operation);
            })().catch(() => ({success:false,uncertain:true,error:t('attachments.resolveUpload')})).then(response => {
                if (response.success || !response.uncertain) drawAttempt = null;
                drawPending = null; drawOutcome = {owner,response}; return response;
            });
            drawPending = pending; drawingBusy();
            const response = await pending; if (current()) await finishDrawing(owner,response);
        }
        /** @param {{entryId:number}} owner @param {Result} response */
        async function finishDrawing(owner,response) {
            if (!lifetime.current() || drawSession !== owner) return;
            drawOutcome = null;
            if (response.success) {
                discardDrawing(); toast(t('editor.imageUploaded'),'ok'); void ports.refreshFiles();
                if (ports.selection().entryId === owner.entryId) await loadAttachments(owner.entryId);
            } else {toast(response.error || t('avatars.uploadError'),'err'); drawingBusy();}
        }

        /** @type {Map<string,import('../docs/editor-media.d.ts').Speaker>} */ const speakers = new Map();
        /** @type {Map<string,import('../docs/editor-media.d.ts').CharacterPortrait>} */ const portraitCharacters = new Map();
        /** @type {Map<string,Promise<Result>>} */ const avatarUploads = new Map();
        /** @type {Map<string,{file:File;revision:string;operation:string}>} */ const portraitAttempts = new Map();
        let avatarGeneration = 0, avatarRevision = 0, avatarsOpen = false;
        /** @type {string|null} */ let selectedAvatarCharacter=null;
        /** @type {string[]} */ let sourceSpeakers=[];
        let avatarSelectionMounted=false;
        /** @type {HTMLDivElement|null} */ let characterTooltip=null;
        /** @type {HTMLSpanElement|null} */ let genderBadge=null;
        /** @type {(() => void)|null} */ let tooltipClose=null;
        let tooltipPinned=false, tooltipSpeaker='', tooltipToken='';
        /** @returns {import('../docs/editor-media.d.ts').CharacterPortrait|undefined} */
        function dialogueCharacter() {
            const id=speakers.get(tooltipSpeaker)?.character_id;
            return id?portraitCharacters.get(id):undefined;
        }
        function mountGenderBadge() {
            const avatar=image('dlg-avatar'),portrait=document.createElement('span'),badge=document.createElement('span');
            portrait.className='sn-dialogue-portrait';badge.id='dlg-character-gender';badge.className='sn-dialogue-gender';
            badge.hidden=true;badge.setAttribute('role','img');avatar.before(portrait);portrait.append(avatar,badge);genderBadge=badge;
            lifetime.own(()=>{portrait.before(avatar);portrait.remove();genderBadge=null;});
        }
        /** @param {import('../docs/editor-media.d.ts').CharacterPortrait|undefined} character
         * @param {HTMLSpanElement|null} badge */
        function renderGenderBadge(character,badge=genderBadge) {
            if(!badge)return;
            // Only an explicit, unique dialogue binding supplies this annotation.
            // Narrator and neutral/unmapped/ambiguous speakers have no gender icon.
            const matches=tooltipSpeaker ? [...portraitCharacters.values()].filter(row=>row.speakers.includes(tooltipSpeaker)) : [];
            const known=matches.length===1 && matches[0].id===character?.id && (character.gender==='M' || character.gender==='F');
            badge.hidden=!known;
            if(!known){badge.textContent='';for(const name of ['aria-label','title','data-i18n-aria-label','data-i18n-title','data-gender'])badge.removeAttribute(name);return;}
            const key=character.gender==='F'?'v3.character.genderFemale':'v3.character.genderMale';
            badge.dataset.gender=character.gender;badge.textContent=character.gender==='F'?'♀':'♂';
            badge.dataset.i18nAriaLabel=key;badge.dataset.i18nTitle=key;
            badge.setAttribute('aria-label',t(key));badge.title=t(key);
        }
        function hideCharacterTooltip() {
            tooltipClose?.();tooltipClose=null;tooltipPinned=false;
            if(characterTooltip)characterTooltip.hidden=true;
            const avatar=image('dlg-avatar');avatar.removeAttribute('aria-describedby');
            if(avatar.hasAttribute('aria-expanded'))avatar.setAttribute('aria-expanded','false');
        }
        function positionCharacterTooltip() {
            if(!characterTooltip || characterTooltip.hidden)return;
            const bounds=image('dlg-avatar').getBoundingClientRect(),width=characterTooltip.offsetWidth,height=characterTooltip.offsetHeight;
            characterTooltip.style.left=Math.max(12,Math.min(bounds.left,window.innerWidth-width-12))+'px';
            const top=bounds.bottom+8+height<=window.innerHeight-12?bounds.bottom+8:bounds.top-height-8;
            characterTooltip.style.top=Math.max(12,Math.min(top,window.innerHeight-height-12))+'px';
        }
        function showCharacterTooltip() {
            tooltipClose?.();tooltipClose=null;
            const character=dialogueCharacter();
            if(!lifetime.current() || !characterTooltip || !character?.desc.trim())return;
            const heading=document.createElement('strong');heading.className='sn-character-tooltip-name';heading.textContent=character.name || tooltipSpeaker || t('v3.settingsDesign.narrator');
            const description=document.createElement('p');description.className='sn-character-tooltip-description';description.textContent=character.desc;
            const portrait=characterTooltip.querySelector('img') || document.createElement('img');
            portrait.className='sn-character-tooltip-portrait';portrait.alt='';portrait.width=128;portrait.height=160;portrait.decoding='async';portrait.draggable=false;
            const portraitUrl=characterPortraitUrl(character.id);
            // Keep the decoded thumbnail on repeated hover/focus, including its
            // placeholder after an error. A new portrait revision can retry.
            if(portrait.dataset.portraitUrl!==portraitUrl){
                portrait.dataset.portraitUrl=portraitUrl;
                portrait.onerror=()=>{portrait.onerror=null;portrait.src=ports.placeholderAvatar;};
                portrait.src=portraitUrl;
            }
            const portraitWrap=document.createElement('span');portraitWrap.className='sn-character-tooltip-portrait-wrap';
            const badge=document.createElement('span');badge.className='sn-dialogue-gender sn-character-tooltip-gender';badge.setAttribute('role','img');
            renderGenderBadge(character,badge);portraitWrap.append(portrait,badge);
            const copy=document.createElement('div');copy.className='sn-character-tooltip-copy';copy.append(heading,description);
            characterTooltip.replaceChildren(portraitWrap,copy);characterTooltip.hidden=false;
            const avatar=image('dlg-avatar');avatar.setAttribute('aria-describedby',characterTooltip.id);avatar.setAttribute('aria-expanded','true');
            positionCharacterTooltip();
        }
        function deferCharacterTooltipClose() {
            if(tooltipPinned || document.activeElement===image('dlg-avatar'))return;
            tooltipClose?.();tooltipClose=lifetime.timeout(hideCharacterTooltip,120);
        }
        function mountCharacterTooltip() {
            const avatar=image('dlg-avatar'),tooltip=document.createElement('div');
            tooltip.id='dlg-character-tooltip';tooltip.className='sn-character-tooltip';tooltip.setAttribute('role','tooltip');tooltip.hidden=true;
            characterTooltip=tooltip;document.body.append(tooltip);
            lifetime.own(()=>{hideCharacterTooltip();tooltip.remove();characterTooltip=null;});
            lifetime.listen(avatar,'pointerenter',event=>{if(/** @type {PointerEvent} */(event).pointerType!=='touch')showCharacterTooltip();});
            lifetime.listen(avatar,'pointerleave',deferCharacterTooltipClose);
            lifetime.listen(tooltip,'pointerenter',()=>{tooltipClose?.();tooltipClose=null;});
            lifetime.listen(tooltip,'pointerleave',deferCharacterTooltipClose);
            lifetime.listen(avatar,'focus',showCharacterTooltip);
            lifetime.listen(avatar,'blur',deferCharacterTooltipClose);
            lifetime.listen(avatar,'click',()=>{
                if(!dialogueCharacter()?.desc.trim())return;
                if(tooltipPinned)hideCharacterTooltip();else{tooltipPinned=true;showCharacterTooltip();}
            });
            lifetime.listen(avatar,'keydown',event=>{
                const key=/** @type {KeyboardEvent} */(event);
                if(key.key==='Enter' || key.key===' '){key.preventDefault();key.stopPropagation();avatar.click();}
            });
            lifetime.listen(document,'keydown',event=>{if(/** @type {KeyboardEvent} */(event).key==='Escape')hideCharacterTooltip();});
            lifetime.listen(document,'pointerdown',event=>{if(event.target!==avatar && event.target instanceof window.Node && !tooltip.contains(event.target))hideCharacterTooltip();});
            lifetime.listen(window,'scroll',event=>{if(!(event.target instanceof window.Node) || !tooltip.contains(event.target))hideCharacterTooltip();},true);
            lifetime.listen(window,'resize',positionCharacterTooltip);
        }
        /** @param {string} characterId */
        const portraitPath=characterId=>'/characters/'+encodeURIComponent(characterId)+'/portrait';
        /** @param {string} characterId */
        function characterPortraitUrl(characterId) {
            const character=portraitCharacters.get(characterId);
            return character?.portrait ? `/api/v1/projects/${encodeURIComponent(ports.projectId)}${portraitPath(characterId)}/thumbnail?revision=${encodeURIComponent(character.portrait.revision)}` : ports.placeholderAvatar;
        }
        function publishCharactersSpeakers() {
            document.dispatchEvent(new window.CustomEvent('v3:characters-speakers',{detail:{names:[...sourceSpeakers],avatars:Object.fromEntries([...portraitCharacters.keys()].map(id=>[id,characterPortraitUrl(id)]))}}));
        }
        function renderSelectedAvatar() {
            if(!avatarsOpen || !document.getElementById('v3-config-character-list'))return;
            const list=document.getElementById('avatar-list');if(!list)return;
            let visible=false;
            for(const row of list.querySelectorAll('.avatar-row')){
                if(!(row instanceof window.HTMLElement))continue;
                row.hidden=row.dataset.characterId !== selectedAvatarCharacter;visible ||= !row.hidden;
            }
            let empty=list.querySelector('.sn-character-avatar-empty');
            if(!empty){empty=document.createElement('p');empty.className='sn-character-avatar-empty v3-field-help';empty.setAttribute('role','status');empty.setAttribute('data-i18n','v3.character.saveBeforePortrait');list.append(empty);}
            if(empty instanceof window.HTMLElement){empty.hidden=visible;empty.textContent=t('v3.character.saveBeforePortrait');}
        }
        function mountAvatarSelection() {
            if(avatarSelectionMounted || !lifetime.current())return;
            avatarSelectionMounted=true;lifetime.own(()=>{avatarSelectionMounted=false;});
            mountGenderBadge();
            mountCharacterTooltip();
            lifetime.listen(document,'v3:characters-selected',event=>{
                const detail=/** @type {CustomEvent<import('../docs/editor-media').CharactersSelection>} */(event).detail;
                if(!detail || (detail.id !== null && typeof detail.id !== 'string'))return;
                selectedAvatarCharacter=detail.id;renderSelectedAvatar();
            });
            lifetime.listen(document,'i18n:changed',()=>{renderSelectedAvatar();renderEntryAvatar();});
            lifetime.listen(document,'v3:characters-speakers-request',publishCharactersSpeakers);
            lifetime.listen(document,'v3:tab-changed',event=>{
                const detail=/** @type {CustomEvent<{tab:string}>} */(event).detail;
                if(detail?.tab!=='editor')hideCharacterTooltip();
                if(detail?.tab==='characters')void openAvatars();else closeAvatars();
            });
            if(document.documentElement.dataset.v3Tab==='characters')void openAvatars();
            lifetime.listen(document,'project:enriched',event=>{
                const detail=/** @type {CustomEvent<{project_id:string}>} */(event).detail;
                if(detail?.project_id===ports.projectId){++avatarRevision;void (avatarsOpen && ports.isAdmin?loadAvatars():loadAvatarCache());}
            });
            lifetime.listen(document,'v3:project-configuration-saved',event=>{
                const detail=/** @type {CustomEvent<{projectId:string}>} */(event).detail;
                if(detail?.projectId===ports.projectId){++avatarRevision;void (avatarsOpen && ports.isAdmin?loadAvatars():loadAvatarCache());}
            });
        }
        mountAvatarSelection();
        async function requestPortraits() {
            const [speakerResult,characterResult]=await Promise.all([ports.request('/speakers'),ports.request('/characters')]);
            if(!speakerResult.success)return speakerResult;if(!characterResult.success)return characterResult;
            if(!Array.isArray(speakerResult.speakers) || !speakerResult.speakers.every(row=>row &&
                typeof row.speaker==='string' && typeof row.has_avatar==='boolean' && typeof row.id==='string' && /^[a-f0-9]{64}$/.test(row.id)
                && (row.character_id===null || typeof row.character_id==='string' && /^[a-f0-9]{32}$/.test(row.character_id)))
                || !Array.isArray(characterResult.characters) || !characterResult.characters.every(row=>row && typeof row.name==='string' && typeof row.desc==='string'
                    && ['M','F','N'].includes(row.gender) && Array.isArray(row.speakers) && row.speakers.every(name=>typeof name==='string')
                    && typeof row.id==='string' && /^[a-f0-9]{32}$/.test(row.id) && (row.portrait===null || row.portrait && /^[a-f0-9]{64}$/.test(row.portrait.revision))))
                return {success:false,error:t('avatars.loadError')};
            return {success:true,speakers:speakerResult.speakers,characters:characterResult.characters};
        }
        /** @param {Result} response */
        function cachePortraits(response) {
            if(!response.speakers || !response.characters)return;
            speakers.clear();portraitCharacters.clear();
            response.speakers.forEach(row=>speakers.set(row.speaker,Object.freeze({...row})));
            response.characters.forEach(row=>portraitCharacters.set(row.id,Object.freeze({...row})));
            sourceSpeakers=response.speakers.map(row=>row.speaker);publishCharactersSpeakers();renderEntryAvatar();
        }
        async function loadAvatarCache() {
            if(!lifetime.current())return;
            const current=lifetime.ticket(),revision=avatarRevision,response=await requestPortraits();
            if(current() && revision===avatarRevision && response.success)cachePortraits(response);
        }
        /** @param {string} speaker */
        function avatarUrl(speaker) {const row=speakers.get(speaker);return row?.character_id?characterPortraitUrl(row.character_id):ports.placeholderAvatar;}
        /** @param {string} speaker */
        function renderAvatar(speaker) {
            if(!lifetime.current())return;
            const token=ports.selection().token;
            if(speaker!==tooltipSpeaker || token!==tooltipToken)hideCharacterTooltip();
            tooltipSpeaker=speaker;tooltipToken=token;
            const avatar=image('dlg-avatar'),character=dialogueCharacter();avatar.src=avatarUrl(speaker);
            renderGenderBadge(character);
            if(character?.desc.trim()) {
                avatar.setAttribute('role','button');avatar.tabIndex=0;
                avatar.setAttribute('aria-label',t('v3.characters.profile')+': '+(character.name || speaker || t('v3.settingsDesign.narrator')));
                avatar.setAttribute('aria-controls','dlg-character-tooltip');avatar.setAttribute('aria-expanded',String(!!characterTooltip && !characterTooltip.hidden));
                if(characterTooltip && !characterTooltip.hidden)showCharacterTooltip();
            } else {
                hideCharacterTooltip();for(const attribute of ['role','tabindex','aria-label','aria-controls','aria-expanded'])avatar.removeAttribute(attribute);
            }
        }
        function renderEntryAvatar() {renderAvatar(ports.selection().speaker);}
        async function openAvatars() {if(!lifetime.current())return;avatarsOpen=true;if(ports.isAdmin)await loadAvatars();else await loadAvatarCache();}
        function closeAvatars() {avatarsOpen=false;++avatarGeneration;releaseAll(avatarListeners);}
        async function loadAvatars() {
            if(!lifetime.current() || !avatarsOpen)return;
            const current=lifetime.ticket(),generation=++avatarGeneration,revision=avatarRevision,response=await requestPortraits();
            if(!current() || !avatarsOpen || generation!==avatarGeneration)return;
            if(revision!==avatarRevision)return loadAvatars();
            releaseAll(avatarListeners);const list=element('avatar-list');list.replaceChildren();
            if(!response.success || !response.characters){
                const message=document.createElement('p');message.setAttribute('role','status');message.textContent=response.error || t('avatars.loadError');
                const retry=document.createElement('button');retry.className='btn-editor';retry.textContent=t('avatars.retry');click(retry,()=>void loadAvatars(),avatarListeners);list.append(message,retry);return;
            }
            cachePortraits(response);
            for(const character of response.characters){
                const row=document.createElement('div');row.className='avatar-row';row.dataset.characterId=character.id;
                const img=document.createElement('img');img.className='avatar-row-img';img.alt='';img.loading='lazy';img.decoding='async';img.src=characterPortraitUrl(character.id);
                avatarListeners.push(lifetime.listen(img,'error',()=>{if(current())img.src=ports.placeholderAvatar;},{once:true}));
                const name=document.createElement('span');name.className='avatar-row-name';name.textContent=name.title=character.name;
                const label=document.createElement('label'),caption=document.createElement('span'),actionKey=character.portrait?'avatars.replace':'avatars.upload';
                caption.dataset.i18n=actionKey;caption.textContent=t(actionKey);label.className='btn-editor avatar-upload-btn';label.tabIndex=0;label.setAttribute('role','button');label.setAttribute('aria-label',t(character.portrait?'avatars.replaceFor':'avatars.uploadFor',{speaker:character.name}));label.append(caption);
                const field=document.createElement('input');field.type='file';field.accept='image/png,image/jpeg,image/webp,image/gif';field.style.display='none';field.disabled=avatarUploads.has(character.id) || portraitAttempts.has(character.id);
                avatarListeners.push(lifetime.listen(field,'change',()=>{if(current())void uploadAvatar(character.id,field);}));
                avatarListeners.push(lifetime.listen(label,'keydown',event=>{const key=/** @type {KeyboardEvent} */(event);if(!current() || (key.key!=='Enter' && key.key!==' '))return;key.preventDefault();if(!field.disabled)field.click();}));
                label.append(field);const status=document.createElement('span');status.className='avatar-upload-status';status.setAttribute('role','status');row.append(img,name,label,status);list.append(row);
                if(portraitAttempts.has(character.id))finishAvatar(character.id,{success:false,uncertain:true,error:t('v3.character.portraitUncertain')});
            }
            publishCharactersSpeakers();renderSelectedAvatar();
        }
        /** @param {string} characterId @param {HTMLInputElement|null} [field] */
        async function uploadAvatar(characterId,field=null) {
            const character=portraitCharacters.get(characterId),file=portraitAttempts.get(characterId)?.file || field?.files?.[0];
            if(!lifetime.current() || !file || !character || avatarUploads.has(characterId))return;
            const current=lifetime.ticket();if(field){field.disabled=true;field.parentElement?.setAttribute('aria-disabled','true');}
            const pending=(async()=>{
                let attempt=portraitAttempts.get(characterId);
                if(!attempt){
                    const metadata=await ports.request(portraitPath(characterId));
                    if(!metadata.success || typeof metadata.revision!=='string' || !/^[a-f0-9]{64}$/.test(metadata.revision))return {success:false,error:metadata.error || t('avatars.loadError')};
                    attempt={file,revision:metadata.revision,operation:ports.operationId()};portraitAttempts.set(characterId,attempt);
                }
                const body=new window.FormData();body.append('file',attempt.file);body.append('revision',attempt.revision);body.append('operation_id',attempt.operation);
                const result=await ports.request(portraitPath(characterId),'PUT',null,{body});
                if(result.success && (result.operation_id!==attempt.operation || result.character_id!==characterId || typeof result.revision!=='string' || !result.portrait))return {success:false,uncertain:true,error:t('v3.character.portraitUncertain')};
                if(result.success){++avatarRevision;portraitCharacters.set(characterId,{...character,portrait:/** @type {import('../docs/editor-media.d.ts').Portrait} */(result.portrait)});}
                if(result.success || !result.uncertain)portraitAttempts.delete(characterId);
                return result;
            })().catch(()=>({success:false,uncertain:true,error:t('v3.character.portraitUncertain')})).finally(()=>avatarUploads.delete(characterId));
            avatarUploads.set(characterId,pending);const result=await pending;
            if(current()){if(field){field.value='';field.disabled=portraitAttempts.has(characterId);}finishAvatar(characterId,result);}
        }
        /** @param {string} characterId @param {Result} response */
        function finishAvatar(characterId,response) {
            if(!lifetime.current())return;
            if(response.success){publishCharactersSpeakers();renderEntryAvatar();}
            if(!avatarsOpen)return;
            const row=[...document.querySelectorAll('#avatar-list .avatar-row')].find(row=>row instanceof window.HTMLElement && row.dataset.characterId===characterId);
            if(!row)return;
            const img=row.querySelector('img'),field=row.querySelector('input'),status=row.querySelector('[role="status"]');
            if(response.success && img){img.src=characterPortraitUrl(characterId);const currentCharacter=portraitCharacters.get(characterId);row.querySelector('label')?.setAttribute('aria-label',t('avatars.replaceFor',{speaker:currentCharacter?.name || ''}));const caption=row.querySelector('label > span');if(caption instanceof window.HTMLElement){caption.dataset.i18n='avatars.replace';caption.textContent=t('avatars.replace');}}
            const uploadLabel=row.querySelector('label');uploadLabel?.setAttribute('aria-disabled',String(avatarUploads.has(characterId) || portraitAttempts.has(characterId)));
            if(field instanceof window.HTMLInputElement)field.disabled=avatarUploads.has(characterId) || portraitAttempts.has(characterId);
            if(status){
                status.replaceChildren();if(!response.success)status.textContent=response.uncertain?t('v3.character.portraitUncertain'):response.error || t('avatars.uploadError');
                if(portraitAttempts.has(characterId)){
                    const retry=document.createElement('button');retry.type='button';retry.className='btn-editor';retry.textContent=t('avatars.retry');click(retry,()=>void uploadAvatar(characterId),avatarListeners);status.append(retry);
                }
            }
        }
        function suspend() {++readGeneration; ++avatarGeneration; drawing = false; releasePointers(); closeGallery(); lifetime.suspend();}
        function resume() {
            if (lifetime.current()) return;
            lifetime.resume();mountAvatarSelection(); textEditor?.mount(); drawingBusy(); renderAttachments(); renderThumb();
            const current = lifetime.ticket(), selected = ports.selection().entryId;
            if (selected) void loadAttachments(selected);
            if (pendingImage && selected === pendingImage.entryId) openDrawing(pendingImage.file); else pendingImage = null;
            if (drawOutcome) void finishDrawing(drawOutcome.owner,drawOutcome.response);
            else if (drawPending && drawSession) {const owner = drawSession; void drawPending.then(response => {if (current()) void finishDrawing(owner,response);});}
            if (avatarsOpen && ports.isAdmin) void loadAvatars(); else void loadAvatarCache();
            for (const [speaker,pending] of avatarUploads) void pending.then(response => {if (current()) finishAvatar(speaker,response);});
            for (const attempt of deletes.values()) if (attempt.pending) void attempt.pending.then(response => {if (current()) void finishDelete(attempt.entryId,response);});
        }
        function dispose() {++readGeneration; ++avatarGeneration; drawing = false; releasePointers(); closeGallery(); lifetime.dispose(); textEditor?.cancel(); pendingImage = null; drawContext = null; drawHistory = []; avatarsOpen = false;}
        return Object.freeze({loadAttachments,upload,openDrawing,setTool,pointerDown,pointerMove,pointerUp,undo,cancelDrawing,saveDrawing,
            openGallery,closeGallery,stepGallery,deleteCurrent,loadAvatarCache,renderAvatar,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoEditorMedia:Object.freeze({create})});
})(globalThis);
