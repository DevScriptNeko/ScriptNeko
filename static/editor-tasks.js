/* Task view owns forms, reads and resources; the existing task API owns commands. */
(function (root) {
    'use strict';
    /** @param {import('../docs/editor-tasks.d.ts').TasksPorts} ports
     * @returns {import('../docs/editor-tasks.d.ts').TasksController} */
    function create(ports) {
        const {api,lookupEntry,document,window,projectId,canAccess,isLoggedIn,getUsers,t,esc,fmtDate,toast} = ports;
        const lifetime = ports.createLifetime();
        const references=window.ScriptNekoTextReferences.createEditor({document,window,users:()=>getUsers().filter(user=>Boolean(user.is_active))});
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */ const ui=(key,values)=>window.ScriptNekoWorkspaceI18n.text(key,values);
        /** @typedef {import('../docs/editor-tasks.d.ts').TaskRow} Task */
        /** @param {Task} task */ function aiBadge(task) {
            const origin=task.ai_origin;
            if(!origin||!['translator','proofreader','lore','coordinator'].includes(origin.role))return '';
            const locale=/** @type {Window & typeof globalThis & import('../docs/workspace-i18n').WorkspaceI18nRuntime} */(window);
            return `<span class="task-label sn-task-ai-origin" title="${esc(locale.I18N.t('aiTeam.taskOrigin',{role:t('aiTeam.role.'+origin.role),provider:origin.provider||t('aiTeam.external')}))}">AI · ${esc(t('aiTeam.role.'+origin.role))}</span>`;
        }
        /** @typedef {import('../docs/editor-tasks.d.ts').TaskResult} Result */
        /** @typedef {import('../docs/editor-tasks.d.ts').ReplySelection} Selection */
        /** @param {string} id */ function element(id) {const node=document.getElementById(id);if(!node)throw new Error('Missing tasks control: '+id);return node;}
        /** @param {string} id */ function field(id) {return /** @type {HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement} */ (element(id));}
        /** @param {string} id */ function control(id) {return /** @type {HTMLButtonElement} */ (element(id));}
        /** @type {Map<string,Array<() => void>>} */ const listeners = new Map();
        /** @param {string} group */ function release(group) {for(const off of listeners.get(group)||[])off();listeners.delete(group);media.release(group);}
        /** @param {string} group @param {EventTarget} node @param {string} type @param {(event:Event) => void} action @param {boolean} [capture] */
        function listen(group,node,type,action,capture=false) {
            const current=lifetime.ticket(), entries=listeners.get(group)||[];
            entries.push(lifetime.listen(node,type,event=>{if(current())action(event);},capture));listeners.set(group,entries);
        }
        const media=window.ScriptNekoTaskPostMedia({document,window,listen,attachmentUrl:ports.attachmentUrl,
            mentionUsers:()=>getUsers().filter(user=>Boolean(user.is_active))});
        const newMedia=media.composer(element('tasks-new-media'),/** @type {HTMLTextAreaElement} */(field('tasks-new-body')),'compose-new');
        const replyMedia=media.composer(element('tasks-reply-media'),/** @type {HTMLTextAreaElement} */(field('tasks-comment-input')),'compose-reply');
        const editMedia=media.composer(element('tasks-edit-media'),/** @type {HTMLTextAreaElement} */(field('tasks-edit-body')),'compose-edit');
        function mountComposers(){for(const group of ['compose-new','compose-reply','compose-edit'])release(group);newMedia.mount();replyMedia.mount();editMedia.mount();}
        function mount() {
            if (!canAccess()) return;
            mountComposers();
            release('static');listen('static',element('tasks-refresh-btn'),'click',()=>void loadTasks());
            listen('static',element('tasks-comment-input'),'input',()=>rememberReplyDraft(true));
            const unbindBody=references.bind(element('tasks-detail-body')),unbindReplies=references.bind(element('tasks-comments-list'));
            const currentReferences=lifetime.ticket();lifetime.own(()=>{unbindBody();unbindReplies();});
            listen('static',element('tasks-comments-list'),'click',event=>{const link=event.target instanceof window.Element?event.target.closest('[data-task-entry]'):null;if(link instanceof window.HTMLElement&&currentReferences())void gotoTaskBodyRef(Number(link.dataset.taskEntry));});
            listen('static',element('tasks-comments-list'),'keydown',event=>{if(!(event instanceof window.KeyboardEvent)||!['Enter',' '].includes(event.key))return;const link=event.target instanceof window.Element?event.target.closest('[data-task-entry]'):null;if(link instanceof window.HTMLElement){event.preventDefault();link.click();}});
            listen('static',window,'graphics:changed',event=>{
                if(!(event instanceof window.CustomEvent)||!_currentTaskId||!detailTask?.graphic_links?.some(link=>link.graphic_id===event.detail?.graphic_id&&link.media.project_id===event.detail?.project_id))return;
                void loadTaskAttachments(_currentTaskId);
            });
            listen('static',document,'project:graphics-enabled-changed',event=>{
                if(!canAccess()||!(event instanceof window.CustomEvent)||event.detail?.project_id!==projectId||typeof event.detail?.revision!=='string'||!/^[a-f0-9]{64}$/.test(event.detail.revision)||typeof event.detail?.enabled!=='boolean'||!detailTask||!_currentTaskId)return;
                if(!event.detail.enabled){media.suspend();taskGraphicLinks=[];detailTask=Object.freeze({...detailTask,graphic_links:[]});renderPostResources(detailTask);renderTaskLinks(detailTask);renderTaskAttachments(_currentTaskId);}
                else void loadTaskAttachments(_currentTaskId);
            });
            const summary=/** @type {HTMLDetailsElement} */(element('tasks-summary-disclosure'));
            summary.open=ports.readPreference('tasks-summary-collapsed')!=='1';
            listen('static',summary,'toggle',()=>ports.writePreference('tasks-summary-collapsed',summary.open?'0':'1'));
            const linked=element('entry-tasks');
            listen('static',linked,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'&&linked instanceof window.HTMLDetailsElement&&linked.open){event.preventDefault();event.stopPropagation();linked.open=false;linked.querySelector('summary')?.focus();}});
            listen('static',document,'click',event=>{if(linked instanceof window.HTMLDetailsElement&&event.target instanceof window.Node&&!linked.contains(event.target))linked.open=false;});
            const retry=document.getElementById('tasks-detail-metadata-retry');if(retry)listen('static',retry,'click',()=>{const pending=_currentTaskId===null?null:metadataRetries.get(_currentTaskId);if(pending&&_currentTaskId!==null)void changeTask(_currentTaskId,pending,true);});
            for(const prefix of ['tasks-new','tasks-edit']){
                listen('static',field(prefix+'-title'),'input',()=>{if(field(prefix+'-title').value.trim())titleWarning(prefix,false);});
            }
            const close=document.getElementById('tasks-edit-close');if(close)listen('static',close,'click',()=>closeEditTask());
            const more=document.getElementById('tasks-more-filters');
            if(more instanceof window.HTMLDetailsElement){
                listen('static',more,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'&&more.open){event.preventDefault();event.stopPropagation();more.open=false;more.querySelector('summary')?.focus();}});
                listen('static',document,'click',event=>{if(event.target instanceof window.Node&&!more.contains(event.target))more.open=false;});
            }
            for(const id of ['tasks-priority-filter','tasks-assignee-filter','tasks-label-filter','tasks-due-filter','tasks-sort']) {
                const node=document.getElementById(id);if(node)listen('static',node,'change',()=>{_tasksPage=1;boardOffsets={todo:0,in_progress:0,resolved:0};void loadTasks();});
            }
            for(const mode of ['list','board']){const node=document.getElementById('tasks-view-'+mode);if(node)listen('static',node,'click',()=>{
                if(mode==='board' && _tasksStatusFilter==='unread'){toast(ui('tasks.unreadListOnly'),'err');return;}
                viewMode=mode;paintViewMode();void loadTasks();
            });}
            for(const [id,action] of /** @type {Array<[string,()=>void]>} */ ([
                
                ['tasks-detail-edit-btn',()=>openEditTask()],['tasks-edit-cancel',()=>closeEditTask()],
                ['tasks-edit-save',()=>void saveEditTask()],['tasks-edit-reload',()=>reloadEditTask()],
            ])){const node=document.getElementById(id);if(node)listen('static',node,'click',action);}
            listen('static',element('tasks-new-kind'),'change',()=>{element('tasks-new-poll').hidden=field('tasks-new-kind').value!=='poll';});
            for(const name of detailTabs){
                const tab=element('tasks-detail-tab-'+name);
                listen('static',tab,'click',()=>selectDetailTab(name));
                listen('static',tab,'keydown',event=>{
                    if(!(event instanceof window.KeyboardEvent))return;
                    const index=detailTabs.indexOf(name);
                    const target=event.key==='ArrowRight'?(index+1)%detailTabs.length:event.key==='ArrowLeft'?(index+detailTabs.length-1)%detailTabs.length:event.key==='Home'?0:event.key==='End'?detailTabs.length-1:null;
                    if(target===null)return;
                    event.preventDefault();selectDetailTab(detailTabs[target]);element('tasks-detail-tab-'+detailTabs[target]).focus();
                });
            }
            listen('static',element('tasks-attachments-refresh'),'click',()=>{if(_currentTaskId)void loadTaskAttachments(_currentTaskId);});
            for(const [id,focusId] of [['tasks-detail-set-due','tasks-edit-due'],['tasks-detail-add-checklist','tasks-edit-checklist']])listen('static',element(id),'click',()=>{
                openEditTask();if(editBase)field(focusId).focus();
            });
            listen('static',element('tasks-new-poll-add'),'click',()=>addPollOption());
            listen('static',element('tasks-new-poll-options'),'click',event=>{const button=event.target instanceof window.Element?event.target.closest('[data-remove-poll-option]'):null;if(button&&pollOptionInputs().length>2)button.closest('.sn-task-poll-editor-row')?.remove();paintPollEditor();});
            listen('static',element('tasks-activity-search'),'input',()=>{
                activitySearch=field('tasks-activity-search').value;cancelActivitySearch();++activityRequest;
                clearActivityRows();activityTimer=lifetime.timeout(()=>{activityTimer=null;refreshActivity();},150);
            });
            listen('static',element('tasks-activity-user'),'change',()=>{activityUser=field('tasks-activity-user').value;refreshActivity();});
            listen('static',element('tasks-activity-limit'),'change',()=>{activityLimit=Number(field('tasks-activity-limit').value);refreshActivity();});
            const dates=/** @type {HTMLDetailsElement} */ (element('tasks-activity-dates'));
            const dateSummary=dates.querySelector('summary'),datePanel=element('tasks-activity-date-panel');
            if(!(dateSummary instanceof window.HTMLElement)||!(datePanel instanceof window.HTMLElement))throw new Error('Missing task history date controls');
            datePanel.id='tasks-activity-date-panel';datePanel.setAttribute('popover','manual');datePanel.setAttribute('role','region');datePanel.setAttribute('aria-labelledby','tasks-activity-date-caption');dateSummary.setAttribute('aria-controls',datePanel.id);dateSummary.setAttribute('aria-expanded','false');
            /** @type {Array<() => void>} */let dateListeners=[];
            const closeDates=()=>{for(const off of dateListeners)off();dateListeners=[];if(datePanel.matches(':popover-open'))datePanel.hidePopover();dates.open=false;dateSummary.setAttribute('aria-expanded','false');};activityPanels.add(closeDates);
            const ownedDates=listeners.get('static')||[];ownedDates.push(lifetime.own(()=>{closeDates();activityPanels.delete(closeDates);}));listeners.set('static',ownedDates);
            const positionDates=()=>{
                const viewport=window.visualViewport,leftEdge=(viewport?.offsetLeft||0)+8,topEdge=(viewport?.offsetTop||0)+8;
                const width=viewport?.width||window.innerWidth,height=viewport?.height||window.innerHeight;
                datePanel.style.width=Math.max(0,Math.min(310,width-16))+'px';datePanel.style.maxHeight=Math.max(0,height-16)+'px';datePanel.style.overflowY='auto';datePanel.style.right=datePanel.style.bottom='auto';
                const anchor=dateSummary.getBoundingClientRect(),bounds=datePanel.getBoundingClientRect(),rightEdge=leftEdge+width-16,bottomEdge=topEdge+height-16;
                datePanel.style.left=Math.max(leftEdge,Math.min(anchor.right-bounds.width,rightEdge-bounds.width))+'px';
                const below=anchor.bottom+6,above=anchor.top-bounds.height-6,preferred=below+bounds.height<=bottomEdge?below:above>=topEdge?above:below;
                datePanel.style.top=Math.max(topEdge,Math.min(preferred,bottomEdge-bounds.height))+'px';
            };
            /** @param {EventTarget} target @param {string} type @param {(event:Event)=>void} action @param {boolean} [capture] */
            const listenDates=(target,type,action,capture=false)=>{dateListeners.push(lifetime.listen(target,type,event=>{if(lifetime.current())action(event);},capture));};
            const openDates=()=>{
                if(!lifetime.current()||!dates.isConnected)return;
                for(const dismiss of activityPanels)if(dismiss!==closeDates)dismiss();
                dates.open=true;
                if(!datePanel.matches(':popover-open')){
                    datePanel.showPopover();
                    listenDates(document,'pointerdown',event=>{if(event.target instanceof window.Node&&!dates.contains(event.target))closeDates();},true);
                    listenDates(document,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();closeDates();dateSummary.focus({preventScroll:true});}},true);
                    listenDates(document,'scroll',event=>{
                        if(event.target instanceof window.Node&&datePanel.contains(event.target))return;
                        // Resizing the workspace or opening a mobile date picker
                        // can scroll an ancestor while the date field is being edited.
                        if(datePanel.contains(document.activeElement))positionDates();else closeDates();
                    },true);
                    // A mobile date picker can resize the visual viewport while editing.
                    listenDates(window,'resize',positionDates);
                    if(window.visualViewport){listenDates(window.visualViewport,'resize',positionDates);listenDates(window.visualViewport,'scroll',positionDates);}
                }
                positionDates();dateSummary.setAttribute('aria-expanded','true');
            };
            listen('static',dateSummary,'click',event=>{event.preventDefault();if(dates.open)closeDates();else openDates();});
            listen('static',dates,'toggle',()=>{if(dates.open)openDates();else closeDates();});
            listen('static',element('tasks-activity-date-apply'),'click',()=>{applyActivityDates();if(!dates.open)closeDates();});
            listen('static',element('tasks-activity-date-clear'),'click',()=>{field('tasks-activity-from').value='';field('tasks-activity-to').value='';applyActivityDates();if(!dates.open)closeDates();});
            for(const [id,offset] of /** @type {Array<[string,()=>number|'last']>} */ ([
                ['first',()=>0],['prev',()=>Math.max(0,activityActual-activityLimit)],['next',()=>activityActual+activityLimit],['last',()=> 'last'],['refresh',()=>activityOffset]
            ]))listen('static',element('tasks-activity-'+id),'click',()=>{if(_currentTaskId)void loadTaskActivity(_currentTaskId,offset());});
            for(const type of ['popstate','hashchange'])listen('static',window,type,()=>{
                if(!docked()||!taskRoute())return;
                ensureTasksTab(false);const id=routeTask();
                if(id&&id!==_currentTaskId)void openTaskDetail(id);
                else if(!id&&_currentTaskId)showTasksListView();
            });
            listen('static',document,'v3:tab-changed',()=>{++navigationEpoch;});
            // A late save must not override a newer draft, navigation or manual scroll.
            for(const type of ['pointerdown','keydown','input','change','wheel','touchmove'])listen('static',document,type,()=>{if(detailTask&&activeView())++detailInteractionEpoch;});
            for(const type of ['pointerdown','keydown','input','change'])listen('static',document,type,()=>{if(activeView())++listInteractionEpoch;},true);
            for(const prefix of ['tasks-new','tasks-edit']){
                listen('static',element(prefix+'-add-label'),'click',()=>addWorkspaceLabel(prefix));
                listen('static',element(prefix+'-add-checklist'),'click',()=>addWorkspaceChecklist(prefix));
                for(const kind of ['label','checklist'])listen('static',element(prefix+'-'+kind+'-list'),'click',event=>{
                    const button=event.target instanceof window.Element?event.target.closest('[data-remove-task-item]'):null;
                    button?.closest('.v3-task-label-item,.v3-task-checklist-item')?.remove();
                });
            }
            listen('static',document,'i18n:changed',()=>{mountComposers();paintEntryTasks();renderTasksList();paintPollEditor();if(detailTask){renderWorkspaceDetail(detailTask);renderPostResources(detailTask);renderTaskAttachments(detailTask.id);renderTaskLinks(detailTask);renderPoll(detailTask);renderTaskDetailCategory(detailTask);const status=document.getElementById('tasks-detail-status');if(status instanceof window.HTMLSelectElement){status.setAttribute('aria-label',ui('tasks.status'));for(const option of status.options)option.textContent=taskStatusLabel(option.value);}void loadTaskActivity(detailTask.id);void loadTaskComments(detailTask.id);}paintActivityDates();paintBusy();});
        }
        /** @typedef {{promise:Promise<Result|null>, finish:(result:Result) => Promise<void>}} Observation */
        /** @type {Set<Observation>} */ const observations = new Set();
        /** @param {Observation} record @param {() => boolean} current */
        async function consume(record,current) {
            const result=await record.promise;
            if(!current()||!observations.delete(record)||!result)return;
            await record.finish(result);
        }
        /** @param {Promise<Result|null>} promise @param {(result:Result) => Promise<void>} finish */
        async function observe(promise,finish) {
            const record={promise,finish};observations.add(record);
            await consume(record,lifetime.ticket());
        }
        function paintBusy() {
            if(!canAccess() || !lifetime.current())return;
            const create=element('tasks-new-view').querySelector('.btn-editor-primary');
            const reply=element('tasks-detail-view').querySelector('.comment-form .btn-editor-primary');
            if(create instanceof window.HTMLButtonElement)create.disabled=writes.has('create');
            if(reply instanceof window.HTMLButtonElement)reply.disabled=writes.has('task:'+_currentTaskId);
            newMedia.setBusy(writes.has('create'));replyMedia.setBusy(writes.has('task:'+_currentTaskId));editMedia.setBusy(!!editBase&&writes.has('task:'+editBase.id));
            for(const id of ['tasks-edit-cancel','tasks-edit-reload'])control(id).disabled=!!editBase&&writes.has('task:'+editBase.id);
            control('tasks-detail-delete-btn').disabled=writes.has('task:'+_currentTaskId)||detailLoading||detailRefreshing;
            const unresolved=_currentTaskId!==null&&metadataRetries.has(_currentTaskId);
            for(const id of ['tasks-edit-save','tasks-detail-edit-btn','tasks-detail-set-due','tasks-detail-add-checklist']){const node=document.getElementById(id);if(node instanceof window.HTMLButtonElement)node.disabled=writes.has('task:'+_currentTaskId)||detailRefreshing||detailLoading||unresolved;}
            document.querySelectorAll('#tasks-detail-checklist input').forEach(node=>{if(node instanceof window.HTMLInputElement)node.disabled=!isLoggedIn()||writes.has('task:'+_currentTaskId)||detailRefreshing||detailLoading||unresolved;});
            document.querySelectorAll('#tasks-detail-view [data-delete-attachment],#tasks-detail-view [data-reaction]').forEach(node=>{if(node instanceof window.HTMLButtonElement)node.disabled=writes.has('task:'+_currentTaskId)||detailRefreshing||detailLoading||(node.hasAttribute('data-reaction')&&!isLoggedIn());});
            document.querySelectorAll('#tasks-detail-status-pills select,#tasks-detail-cat-pills select').forEach(node=>{if(node instanceof window.HTMLSelectElement)node.disabled=!isLoggedIn()||writes.has('task:'+_currentTaskId)||detailRefreshing||detailLoading||unresolved;});
            const retry=document.getElementById('tasks-detail-metadata-retry');if(retry instanceof window.HTMLButtonElement){retry.hidden=!unresolved;retry.disabled=writes.has('task:'+_currentTaskId)||detailRefreshing||detailLoading;}
            const status=document.getElementById('tasks-detail-metadata-status');if(status)status.textContent=unresolved?ui('tasks.metadataSaveUnconfirmed'):'';
            const poll=detailTask?.poll;
            for(const row of document.querySelectorAll('#tasks-list-body [data-task-id]')){
                const taskId=Number(/** @type {HTMLElement} */(row).dataset.taskId);
                row.querySelectorAll('[data-task-field]').forEach(node=>{if(node instanceof window.HTMLSelectElement)node.disabled=!isLoggedIn()||writes.has('task:'+taskId)||metadataRetries.has(taskId);});
                const retry=row.querySelector('[data-task-retry]');if(retry instanceof window.HTMLButtonElement)retry.disabled=writes.has('task:'+taskId);
                const edit=row.querySelector('[data-task-edit]');if(edit instanceof window.HTMLButtonElement)edit.disabled=writes.has('task:'+taskId)||metadataRetries.has(taskId);
            }
            document.querySelectorAll('#tasks-poll-options input').forEach(node=>{if(node instanceof window.HTMLInputElement)node.disabled=!poll?.can_vote||writes.has('task:'+_currentTaskId)||detailLoading||detailRefreshing;});
            document.querySelectorAll('#tasks-poll-actions button').forEach(node=>{if(node instanceof window.HTMLButtonElement)node.disabled=writes.has('task:'+_currentTaskId)||detailLoading||detailRefreshing;});
        }
        /** @param {string} id */ function form(id) {const node=element(id).closest('.comment-form');if(!(node instanceof window.HTMLElement))throw new Error('Missing task form');return node;}
        // ---- Tasks (mini-forum) ----

        /** @type {ReadonlyArray<Readonly<Task>>} */ let _tasksList = [];
        let listError = '', listLoading = false;
        const emptyCounts=()=>({total:0,open_count:0,relevant_unread:0,todo_count:0,in_progress_count:0,resolved_count:0,average_progress:0});
        let seenTasks = new Set(), listTotal = 0, counts = emptyCounts(), summaryLoaded=false;
        /** Selection is limited to the visible page and never survives a different query. @type {Set<number>} */const selectedTasks=new Set();
        let selectionQuery='',listInteractionEpoch=0;
        /** @type {Set<()=>void>} */const listPanels=new Set();
        /** @type {(() => void)|null} */ let searchTimer = null;
        function cancelSearch() {searchTimer?.();searchTimer=null;}
        let _tasksStatusFilter = 'all';
        let _tasksCategoryFilter = 'all';
        let _tasksSearch = '';
        let _tasksPage = 1;
        let tasksPerPage = 20;
        const BOARD_PAGE_SIZE=10;
        let viewMode='list';
        /** @type {Record<string,number>} */ let boardOffsets={todo:0,in_progress:0,resolved:0};
        /** @type {ReadonlyArray<{status:string;result:Result}>} */ let boardPages=[];
        /** @type {Readonly<Task>|null} */ let editBase=null;
        let activityOffset=/** @type {number|'last'} */ ('last'), activityRequest=0, detailRefreshing=false, detailLoading=false;
        const detailTabs=/** @type {const} */ (['discussion','attachments','history','links']);
        /** @type {typeof detailTabs[number]} */let detailTab='discussion';
        let attachmentsRequest=0;
        /** @type {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskAttachment>>|null} */let taskAttachments=null;
        /** @type {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskGraphicLink>>} */let taskGraphicLinks=[];
        let postResourceSignature='',taskAttachmentSignature='';
        let activityLimit=10,activityActual=0,activitySearch='',activityUser='',activityFrom='',activityTo='';
        /** @type {(()=>void)|null} */ let activityTimer=null;
        function cancelActivitySearch(){activityTimer?.();activityTimer=null;}
        /** @type {Map<string,{text:string;id:string}>} */ const pendingChecklistIds=new Map();
        let navigationEpoch=0;
        let detailInteractionEpoch=0;
        /** @type {{taskId:number;generation:number;signature:string;context:Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null}|null} */ let settledCreate=null;
        /** @type {number|null} */ let _currentTaskId = null;
        // Reply text belongs to this task in this project controller only. A new
        // record identifies newer typing even if its text matches an old send.
        /** @type {Map<number,Readonly<{text:string}>>} */ const replyDrafts=new Map();
        /** @param {boolean} [edited] */
        function rememberReplyDraft(edited=false) {
            if(_currentTaskId===null)return null;
            const text=field('tasks-comment-input').value;
            if(!text){replyDrafts.delete(_currentTaskId);return null;}
            const previous=replyDrafts.get(_currentTaskId);
            if(!edited&&previous?.text===text)return previous;
            const next=Object.freeze({text});replyDrafts.set(_currentTaskId,next);return next;
        }
        /** @param {number} taskId @param {Readonly<{text:string}>|null} sent */
        function confirmReplyDraft(taskId,sent) {
            if(_currentTaskId===taskId)rememberReplyDraft();
            if(!sent||replyDrafts.get(taskId)!==sent)return;
            replyDrafts.delete(taskId);
            if(_currentTaskId===taskId)field('tasks-comment-input').value='';
        }
        /** @param {number} taskId */
        function forgetReplyDraft(taskId) {
            replyDrafts.delete(taskId);
            if(_currentTaskId===taskId)field('tasks-comment-input').value='';
        }
        /** @type {Map<number,Readonly<Record<string,unknown>>>} */ const metadataRetries=new Map();
        /** @type {Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null} */ let _newTaskContext = null;
        let generation = 0, listRequest = 0, detailRequest = 0, commentsRequest = 0;
        /** @type {Readonly<Task>|null} */ let detailTask = null;
        /** @type {{taskId:number;action:'vote'|'close';payload:Readonly<Record<string,unknown>>}|null} */ let pollRetry=null;
        /** @type {Selection} */ let commentsSelection = {offset:'last'};
        /** @type {{request:number;promise:Promise<void>}|null} */ let commentsRead = null;
        const COMMENTS_PER_PAGE = 20;
        const commentsNav = element('tasks-comments-pagination');
        commentsNav.replaceChildren();
        commentsNav.hidden=true;
        commentsNav.className = 'tasks-pagination tasks-comments-pagination';
        /** @type {Set<string>} */ const writes = new Set();
        /** @type {Map<string,{signature:string,operation_id:string,payload:Readonly<Record<string,unknown>>,files:ReadonlyArray<File>}>} */ const drafts = new Map();
        /** @type {WeakMap<File,number>} */const fileIdentities=new WeakMap();let fileIdentity=0;
        /** @param {File} file */function fileKey(file){let value=fileIdentities.get(file);if(value===undefined){value=++fileIdentity;fileIdentities.set(file,value);}return value;}
        // This bounded projection is independent of the currently filtered task list.
        // Identity and lifetime checks prevent a late read from marking another dialogue.
        const LINKED_TASKS_PER_PAGE=5, LINKED_CACHE_LIMIT=64;
        /** @type {Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null} */ let linkedContext=null;
        /** @type {Result|null} */ let linkedPage=null;
        /** @type {Map<string,Result>} */ const linkedCache=new Map();
        let linkedRequest=0, linkedLoading=false, linkedError=false;
        /** @type {Promise<void>|null} */ let linkedRead=null;
        /** @param {Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null} context */
        function linkedIdentity(context){return context?JSON.stringify([context.document_id,context.entry_id]):'';}
        function paintEntryTasks(){
            if(!lifetime.current())return;
            release('linked');
            const details=/** @type {HTMLDetailsElement} */(element('entry-tasks'));
            const summary=details.querySelector('summary'),list=element('entry-tasks-list'),pages=element('entry-tasks-pages'),status=element('entry-tasks-status');
            const total=linkedPage?.total||0;
            details.hidden=!canAccess()||!linkedContext||(!total&&!linkedError);
            if(details.hidden)details.open=false;
            element('entry-tasks-count').textContent=linkedError?'?':String(total);
            summary?.setAttribute('aria-label',ui(linkedError?'tasks.linkedFailed':'tasks.linkedCount',{count:total}));
            list.setAttribute('aria-busy',String(linkedLoading));list.replaceChildren();pages.replaceChildren();
            status.textContent=linkedLoading?t('diagnostics.loading'):linkedError?ui('tasks.linkedFailed'):'';
            status.hidden=!linkedLoading&&!linkedError;
            if(linkedError){const retry=document.createElement('button');retry.type='button';retry.className='btn-editor';retry.textContent=t('tasks.retryReplies');listen('linked',retry,'click',()=>void readEntryTasks(linkedPage?.offset||0,true));pages.append(retry);return;}
            for(const task of linkedPage?.tasks||[]){
                const button=document.createElement('button');button.type='button';button.className='sn-entry-task';button.dataset.linkedTask=String(task.id);button.disabled=linkedLoading;
                const title=document.createElement('span');title.className='sn-entry-task-title';title.textContent=task.title;
                const badge=document.createElement('span');badge.className='task-status-badge '+task.status;badge.textContent=taskStatusLabel(task.status);
                button.append(title,badge);listen('linked',button,'click',()=>{details.open=false;void openTaskDetail(task.id);});list.append(button);
            }
            if(total>LINKED_TASKS_PER_PAGE){
                const offset=linkedPage?.offset||0;
                /** @param {string} key @param {number} target @param {boolean} disabled */
                const pageButton=(key,target,disabled)=>{const button=document.createElement('button');button.type='button';button.className='btn-editor';button.textContent=t('tasks.'+key);button.disabled=disabled||linkedLoading;listen('linked',button,'click',()=>void readEntryTasks(target));pages.append(button);};
                pageButton('previous',Math.max(0,offset-LINKED_TASKS_PER_PAGE),offset===0);
                const range=document.createElement('span');range.textContent=ui('tasks.linkedRange',{start:offset+1,end:Math.min(offset+LINKED_TASKS_PER_PAGE,total),total});pages.append(range);
                pageButton('next',offset+LINKED_TASKS_PER_PAGE,offset+LINKED_TASKS_PER_PAGE>=total);
            }
        }
        /** @param {number} [offset] @param {boolean} [force] */
        async function readEntryTasks(offset=0,force=false){
            if(!canAccess()||!lifetime.current()||!linkedContext)return;
            const context=linkedContext,key=linkedIdentity(context)+':'+offset,cached=linkedCache.get(key);
            if(cached&&!force){linkedPage=cached;linkedError=false;paintEntryTasks();return;}
            const current=lifetime.ticket(),request=++linkedRequest;
            linkedLoading=true;linkedError=false;paintEntryTasks();
            const query=new URLSearchParams({entry_id:String(context.entry_id),limit:String(LINKED_TASKS_PER_PAGE),offset:String(offset)});
            /** @type {Result} */ let result;
            try{result=await api('/tasks?'+query);}catch{result={success:false};}
            if(!current()||request!==linkedRequest||linkedIdentity(context)!==linkedIdentity(linkedContext))return;
            linkedLoading=false;
            if(!result.success||!result.tasks||!Number.isSafeInteger(result.total)||Number(result.total)<0||!Number.isSafeInteger(result.offset)||Number(result.offset)<0||Number(result.offset)%LINKED_TASKS_PER_PAGE!==0||result.limit!==LINKED_TASKS_PER_PAGE||result.tasks.length>LINKED_TASKS_PER_PAGE||result.tasks.some(task=>task.entry_id!==context.entry_id||!Number.isSafeInteger(task.id)||task.id<=0||typeof task.title!=='string'||!['todo','in_progress','resolved'].includes(task.status))){linkedError=true;paintEntryTasks();return;}
            linkedPage={...result,tasks:Object.freeze(result.tasks.map(task=>Object.freeze({...task})))};
            linkedCache.set(key,linkedPage);
            while(linkedCache.size>LINKED_CACHE_LIMIT)linkedCache.delete(linkedCache.keys().next().value||'');
            paintEntryTasks();
        }
        /** @param {Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null} context */
        function selectEntry(context){
            if(!canAccess()||!lifetime.current())return Promise.resolve();
            const identity=linkedIdentity(context);
            if(identity&&identity===linkedIdentity(linkedContext))return linkedRead||Promise.resolve();
            ++linkedRequest;linkedContext=context?Object.freeze({...context}):null;linkedPage=null;linkedLoading=false;linkedError=false;
            const details=/** @type {HTMLDetailsElement} */(element('entry-tasks'));details.open=false;paintEntryTasks();
            if(!context){linkedRead=null;return Promise.resolve();}
            const reading=readEntryTasks();linkedRead=reading;void reading.finally(()=>{if(linkedRead===reading)linkedRead=null;});return reading;
        }
        function invalidateEntryTasks(){
            linkedCache.clear();++linkedRequest;linkedRead=null;
            if(!canAccess()||!lifetime.current()||!linkedContext)return;
            const reading=readEntryTasks(linkedPage?.offset||0,true);linkedRead=reading;void reading.finally(()=>{if(linkedRead===reading)linkedRead=null;});
        }
        function leaveView() {
            const saved=document.getElementById('tasks-saved');if(saved)saved.textContent='';
            rememberReplyDraft();
            for(const close of listPanels)close();selectedTasks.clear();
            ++generation; ++detailRequest; ++commentsRequest; ++activityRequest;++attachmentsRequest;cancelActivitySearch();
            for(const close of activityPanels)close();
            release('detail');release('checklist');release('category');release('replies');release('activity');release('post-root');release('post-root-media');release('task-attachments');release('task-links');release('poll');media.suspend();postResourceSignature=taskAttachmentSignature='';
            taskAttachments=null;
            _currentTaskId = null; detailTask = null;detailLoading=false;
        }
        // An uncertain response retains its token until this payload succeeds or changes.
        /** @param {string} key @param {string} path @param {string} method @param {Readonly<Record<string,unknown>>} payload @param {ReadonlyArray<File>} [files] */
        async function mutate(key, path, method, payload,files=[]) {
            if (key === 'create' && payload.command_version !== 2) {
                return {success:false,code:'unsupported_command',error:ui('tasks.invalidContext')};
            }
            if (writes.has(key)) return null;
            // A retry keeps the original CAS base even if a resumed read saw newer data.
            // A definitive conflict releases that attempt for an explicitly reviewed command.
            const {expected_revision,...intent}=payload;
            const signature = JSON.stringify([path, method, intent,files.map(fileKey)]);
            const draftKey = key + (key === 'create' ? ':v2' : '') + ':' + method + path;
            let draft = drafts.get(draftKey);
            if (!draft || draft.signature !== signature) {
                draft = {signature, operation_id:ports.operationId(), payload:Object.freeze({...payload}),files:Object.freeze([...files])};
                drafts.set(draftKey, draft);
            }
            writes.add(key);paintBusy();
            try {
                const command={...draft.payload,operation_id:draft.operation_id};
                let result;
                if(draft.files.length){const data=new window.FormData();data.append('command',JSON.stringify(command));for(const file of draft.files)data.append('files',file,file.name);result=await ports.attachmentRequest(path,{method,body:data});}
                else result=await api(path,method,command);
                const id=Number(path.split('/')[2]);
                if(result.success && (result.operation_id!==draft.operation_id || !Number.isSafeInteger(result.task_id) || Number(result.task_id)<=0 ||
                    (key!=='create' && result.task_id!==id) ||
                    (path.endsWith('/comments') && (!Number.isSafeInteger(result.comment_id) || Number(result.comment_id)<=0)) ||
                    (path.includes('/attachments/') && result.attachment_id!==Number(path.split('/').at(-1))) ||
                    (method==='PATCH' && result.revision!==Number(draft.payload.expected_revision)+1) ||
                    (key==='create' && result.revision!==0) ||
                    (path.endsWith('/reactions') && result.comment_id!==(path.includes('/comments/')?Number(path.split('/')[4]):null)) ||
                    (path.endsWith('/reactions') && !Array.isArray(result.reactions)) ||
                    (draft.files.length && (!Array.isArray(result.attachment_ids)||result.attachment_ids.length!==draft.files.length||new Set(result.attachment_ids).size!==draft.files.length||result.attachment_ids.some(value=>!Number.isSafeInteger(value)||value<=0))) ||
                    (method!=='DELETE' && !path.endsWith('/comments') && !path.endsWith('/reactions') && (!Number.isSafeInteger(result.revision) || Number(result.revision)<0)))) {
                    return {success:false,code:'invalid_receipt',error:ui('tasks.invalidReceipt')};
                }
                if ((result.success || result.code==='conflict') && drafts.get(draftKey) === draft) drafts.delete(draftKey);
                if(result.success)invalidateEntryTasks();
                return result;
            } catch {return {success:false,error:ui('tasks.serverUnreachable')};}
            finally { writes.delete(key);paintBusy(); }
        }

        // Predefiniowane kategorie zadań z kolorami (etykiety przez i18n: tasks.cat.<key>)
        const TASK_CATEGORIES = ['translation','proofreading','testing','typo', 'code', 'story', 'ingame', 'other'];
        /** @param {string|null|undefined} cat */
        function taskCategoryLabel(cat) {return ['translation','proofreading','testing'].includes(cat||'')?ui('tasks.category.'+cat):t('tasks.cat.'+(cat||'other')); }
        /** @param {string|undefined} priority */ function priorityLabel(priority) {return ui('tasks.priority.'+(['low','normal','high','urgent'].includes(priority||'')?priority:'normal'));}
        function docked(){return element('tasks-modal').dataset.v3Panel==='tasks';}
        function activeView(){return lifetime.current()&&(!docked()||document.body.dataset.v3Tab==='tasks');}
        /** @param {boolean} [history] */function ensureTasksTab(history=true){if(docked()&&document.body.dataset.v3Tab!=='tasks')document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'tasks',history}}));}
        function routeTask(){const hash=new URLSearchParams(window.location.hash.slice(1)),raw=hash.get('task')??new URLSearchParams(window.location.search).get('task');const id=raw&&/^[1-9]\d*$/.test(raw)?Number(raw):0;return Number.isSafeInteger(id)&&id>0?id:null;}
        function taskRoute(){const hash=new URLSearchParams(window.location.hash.slice(1)),tab=hash.get('tab')||window.location.hash.slice(1);return tab==='tasks'||(!tab&&new URLSearchParams(window.location.search).has('task'));}
        /** @param {number|null} identity @param {boolean} [replace] */function taskURL(identity,replace=false){if(!docked()||!activeView())return;const url=new URL(window.location.href),query=new URLSearchParams(url.hash.slice(1));const changed=identity&&routeTask()!==identity;query.set('tab','tasks');if(identity)query.set('task',String(identity));else query.delete('task');url.searchParams.delete('task');url.hash=query.toString();window.history[changed&&!replace?'pushState':'replaceState'](null,'',url);}
        /** @param {string} prefix @param {boolean} invalid */
        function titleWarning(prefix,invalid){
            const title=field(prefix+'-title');
            title.setAttribute('aria-invalid',String(invalid));
            const warning=document.getElementById(prefix+'-warning');
            if(warning)warning.textContent=invalid?t('editor.tasksTitleRequired'):'';
            else if(invalid)toast(t('editor.tasksTitleRequired'),'err');
            if(invalid){title.focus();title.scrollIntoView({block:'center'});}
        }
        let savedTimer=0;
        /** @param {string} message */
        function taskSaved(message){
            const status=document.getElementById('tasks-saved');if(!status){toast(message,'ok');return;}
            window.clearTimeout(savedTimer);status.textContent=message;
            savedTimer=window.setTimeout(()=>{status.textContent='';},3500);
        }
        function paintViewMode(){for(const mode of ['list','board']){const node=document.getElementById('tasks-view-'+mode);node?.classList.toggle('active',viewMode===mode);node?.setAttribute('aria-pressed',String(viewMode===mode));}}
        function extraQuery(){const result=/** @type {Record<string,string>} */ ({});for(const [key,id] of [['priority','tasks-priority-filter'],['assignee','tasks-assignee-filter'],['label','tasks-label-filter'],['due','tasks-due-filter'],['sort','tasks-sort']]){const node=document.getElementById(id);if(node instanceof window.HTMLInputElement||node instanceof window.HTMLSelectElement)result[key]=node.value;}return result;}
        /** @param {string|null|undefined} cat */
        function taskCategoryChipHtml(cat) {
            cat = cat || 'other';
            return `<span class="task-cat-chip ${esc(cat)}">${esc(taskCategoryLabel(cat))}</span>`;
        }
        /** Initials identify a real username; they are not an invented profile image. @param {string|null|undefined} name */
        function personMarkHtml(name){const initials=(name||'').trim().split(/\s+/).filter(Boolean).slice(0,2).map(word=>Array.from(word)[0]).join('').toUpperCase();return initials?`<span class="v3-task-person-mark" aria-hidden="true">${esc(initials)}</span>`:'';}
        /** @param {Readonly<Task>} task */
        function assigneeHtml(task){return `<span class="v3-task-assignee">${task.assignee_username?personMarkHtml(task.assignee_username):''}<span>${esc(taskAssigneeLabel(task))}</span></span>`;}
        /** @param {HTMLElement|null} selectEl @param {string} selected @param {boolean} includeAll */
        function buildTaskCategoryOptions(selectEl, selected, includeAll) {
            if (!selectEl) return;
            let html = includeAll ? `<option value="all">${esc(t('tasks.allCategories'))}</option>` : '';
            html += TASK_CATEGORIES.map(c => `<option value="${c}">${esc(taskCategoryLabel(c))}</option>`).join('');
            selectEl.innerHTML = html;
            if (selectEl instanceof window.HTMLSelectElement) selectEl.value = selected;
        }
        /** @param {string} v */
        function setTasksSearch(v) {
            if(!canAccess() || !lifetime.current())return;
            _tasksSearch = (v || '').trim(); _tasksPage = 1;
            boardOffsets={todo:0,in_progress:0,resolved:0};
            if (listError) { renderTasksList(); return; }
            ++listRequest;
            listLoading = true; renderTasksList(); cancelSearch();
            searchTimer = lifetime.timeout(()=>{searchTimer=null;void loadTasks();},150);
        }
        /** @param {string} v */
        function setTasksCategoryFilter(v) { _tasksCategoryFilter = v; _tasksPage = 1;boardOffsets={todo:0,in_progress:0,resolved:0}; if (listError) {
            if(!canAccess() || !lifetime.current())return; renderTasksList(); return; } return loadTasks(); }
        /** @param {number} p */
        function gotoTasksPage(p) {
            if(!canAccess() || !lifetime.current())return; _tasksPage = Number.isFinite(p) ? Math.min(100001, Math.max(1, Math.floor(p))) : 1; return loadTasks(); }

        /** @param {string} status */
        function taskStatusLabel(status) {
            const labels=/** @type {Record<string,string>} */ ({todo: t('editor.tasksTodo'), in_progress: t('editor.tasksInProgress'), resolved: t('editor.tasksResolved')});return labels[status]||status;
        }

        /** @param {Readonly<Task>} task */
        function taskAssigneeLabel(task) {
            if (task.assign_everyone) return t('editor.tasksEveryone');
            if (task.assignee_username || task.assigned_to) return task.assignee_username || '?';
            return t('editor.tasksUnassigned');
        }

        /** @param {string|null|undefined} file_key @param {string|null|undefined} unit_id */
        function taskContextLabel(file_key, unit_id) {
            return `[${file_key}${unit_id ? ', ' + t('editor.tasksLine') + ': ' + unit_id : ''}]`;
        }

        /** @param {Readonly<Task>} task */
        function createTaskContextChip(task) {
            const chip = document.createElement('span'); chip.className = 'dlg-ref-link tasks-context-chip';
            chip.textContent = taskContextLabel(task.file_key, task.unit_id);
            chip.title = chip.textContent;
            listen('list',chip,'click',event=>{event.stopPropagation();gotoTaskContext(task.file_key,task.entry_id);});
            return chip;
        }

        async function openTasks() {
            if(!canAccess() || !lifetime.current())return;
            if(docked()&&document.body.dataset.v3Tab!=='tasks'){ensureTasksTab();return;}
            element('tasks-modal').style.display = 'flex';
            const requested=routeTask();
            if(docked()&&requested&&requested!==_currentTaskId){await openTaskDetail(requested);return;}
            if(await consumeSettledCreate())return;
            if(docked()&&(element('tasks-new-view').style.display!=='none'||_currentTaskId||editBase)){if(_currentTaskId)taskURL(_currentTaskId,true);await loadTasks();if(_currentTaskId&&!editBase)await renderTaskDetail();return;}
            _tasksPage = 1;
            showTasksListView();
            await loadTasks();
        }

        function closeTasks() {
            if(!canAccess() || !lifetime.current())return;
            if(docked()){
                if(document.body.dataset.v3Tab==='tasks')document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'editor'}}));
                ++navigationEpoch;element('tasks-modal').style.display='none';return;
            }
            leaveView();
            element('tasks-modal').style.display = 'none';
        }

        function showTasksListView() {
            if(!canAccess() || !lifetime.current())return;
            leaveView();
            buildTaskCategoryOptions(element('tasks-category-filter'), _tasksCategoryFilter, true);
            const searchEl = field('tasks-search');
            if (searchEl) searchEl.value = _tasksSearch;
            const people=document.getElementById('tasks-assignee-filter');if(people instanceof window.HTMLSelectElement){
                const selected=people.value,entries=getUsers();people.querySelectorAll('[data-task-person]').forEach(node=>node.remove());
                for(const user of entries){const option=document.createElement('option');option.value=String(user.id);option.dataset.taskPerson='true';option.textContent=user.username;people.append(option);}people.value=selected;
            }
            element('tasks-list-view').style.display = '';
            element('tasks-new-view').style.display = 'none';
            element('tasks-detail-view').style.display = 'none';
            const editing=document.getElementById('tasks-edit-view');if(editing)editing.style.display='none';editBase=null;taskURL(null);
            element('tasks-new-btn').style.display = isLoggedIn() ? '' : 'none';
        }

        async function loadTasks() {
            cancelSearch();
            if(!canAccess() || !lifetime.current())return;
            const current=lifetime.ticket(), request = ++listRequest;
            const query = new URLSearchParams({limit:String(viewMode==='board'?BOARD_PAGE_SIZE:tasksPerPage), offset:String((_tasksPage - 1) * tasksPerPage),
                status:_tasksStatusFilter, category:_tasksCategoryFilter, q:_tasksSearch,...extraQuery()});
            const identity=viewMode+':'+query;
            if(identity!==selectionQuery){selectedTasks.clear();selectionQuery=identity;}
            const focus=captureListFocus();
            listLoading = true; renderTasksList();
            if(viewMode==='board'){
                const statuses=_tasksStatusFilter==='all'?['todo','in_progress','resolved']:[_tasksStatusFilter];
                const pages=await Promise.all(statuses.map(async status=>{const options=new URLSearchParams(query);options.set('status',status);options.set('offset',String(boardOffsets[status]||0));return {status,result:await api('/tasks?'+options)};}));
                if(!current()||request!==listRequest)return;
                listLoading=false;const error=pages.find(page=>!page.result.success||!page.result.tasks||page.result.total===undefined||page.result.offset===undefined);
                if(error){listError=ui('tasks.boardFailed');boardPages=[];}
                else{listError='';boardPages=pages;listTotal=pages.reduce((sum,page)=>sum+(page.result.total||0),0);counts={...pages[0].result.counts||counts};summaryLoaded=true;for(const page of pages)boardOffsets[page.status]=page.result.offset||0;}
                renderTasksList();updateTasksBadge();return;
            }
            const r = await api('/tasks?' + query);
            if (!current() || request !== listRequest) return;
            listLoading = false;
            if (!r.success) {
                _tasksList = []; listTotal = 0; counts = emptyCounts();summaryLoaded=false;selectedTasks.clear();updateTasksBadge();
                listError = r.error && !/^(?:Request failed|Could not reach)/i.test(r.error) ? r.error : ui('tasks.unavailable'); renderTasksList(); return;
            }
            if(!r.tasks || !r.counts || r.total===undefined || r.offset===undefined){listError=ui('tasks.invalidPage');renderTasksList();return;}
            listError = ''; _tasksList = Object.freeze(r.tasks.map(task=>Object.freeze({...task}))); listTotal = r.total; counts = {...r.counts};summaryLoaded=true;
            _tasksPage = Math.floor(r.offset / tasksPerPage) + 1;
            for(const id of selectedTasks)if(!_tasksList.some(task=>task.id===id))selectedTasks.delete(id);
            seenTasks = new Set(_tasksList.filter(task => task.is_seen).map(task => task.id));
            renderTasksList(); updateTasksBadge();restoreListFocus(focus);
        }

        // Per-task "have I ever opened this one" tracking — a task stays flagged as
        // new/unread (both the card's own badge and, if relevant to me, the topbar
        // button) until its detail view is actually opened, not just glimpsed in the
        // list. The server owns this state; the Set is only the current page cache.
        /** @param {Readonly<Task>} task */
        function isTaskSeen(task) {
            return seenTasks.has(task.id);
        }

        /** @param {number} taskId */
        async function markTaskSeen(taskId) {
            if(!canAccess() || !lifetime.current())return;
            const current=lifetime.ticket(), owner=generation;
            const result = await api('/tasks/read-state', 'PUT', {task_ids:[taskId]});
            if(!current())return;
            if (result.success) {
                seenTasks.add(taskId);
                // Reading is monotone and idempotent. Refresh global counts and unread pages.
                void loadTasks();
            } else if(owner===generation && _currentTaskId===taskId) toast(result.error || t('tasks.readFailed'), 'err');
        }

        function updateTasksBadge() {
            const badge = element('tasks-badge');
            if (!badge) return;
            const openCount = counts.open_count;
            badge.textContent = String(openCount);
            badge.style.display = openCount ? '' : 'none';
            const hasRelevantUnread = counts.relevant_unread > 0;
            badge.classList.toggle('badge-unread', hasRelevantUnread);
        }

        /** @param {Element} el @param {string} status */
        function setTasksStatusFilter(el, status) {
            if(!canAccess() || !lifetime.current())return;
            _tasksStatusFilter = status;
            if(status==='unread')viewMode='list';paintViewMode();boardOffsets={todo:0,in_progress:0,resolved:0};
            _tasksPage = 1;
            document.querySelectorAll('#tasks-filter-pills .tasks-pill').forEach(p => p.classList.toggle('active', p === el));
            const select=document.getElementById('tasks-status-filter');if(select instanceof window.HTMLSelectElement)select.value=status;
            if (listError) { renderTasksList(); return; }
            return loadTasks();
        }

        /** @param {Readonly<Task>} task */
        function taskCardMarkup(task){
            const percent=Number(task.progress)||0;
            return `<span class="sn-task-record-top"><span class="task-status-badge ${esc(task.status)}">${esc(taskStatusLabel(task.status))}</span><span class="task-priority-badge ${esc(task.priority||'normal')}">${esc(priorityLabel(task.priority))}</span></span>
                <span class="task-card-title"><span class="v3-task-title-line"><strong>${esc(task.title)}</strong>${aiBadge(task)}${!isTaskSeen(task)?`<span class="task-new-badge">${esc(t('tasks.new'))}</span>`:''}</span></span>
                ${task.body?`<span class="sn-task-record-description">${esc(task.body)}</span>`:''}
                <span class="sn-task-record-tags">${taskCategoryChipHtml(task.category)}${(task.labels||[]).map(label=>'<span class="task-label">'+esc(label)+'</span>').join('')}</span>
                <span class="task-progress"><progress max="100" value="${percent}" aria-label="${esc(ui('tasks.taskProgress'))}"></progress><span>${percent}%</span></span>
                <span class="sn-task-record-footer">${assigneeHtml(task)}<span class="sn-task-record-date">${task.due_date?'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/></svg>'+esc(task.due_date):''}</span>${typeof task.comment_count==='number'?'<span class="sn-task-record-replies" aria-label="'+esc(ui('tasks.discussion'))+'"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 15H8l-5 5V3h18v12ZM7 7h10M7 11h6"/></svg>'+task.comment_count+'</span>':''}</span>`;
        }

        /** Compact list cells are separate from board cards and task details. @param {Readonly<Task>} task */
        function taskListRowMarkup(task) {
            const percent=Number(task.progress)||0;
            const icon=task.kind==='poll'?'<path d="M5 20V10m7 10V4m7 16v-7"/>':task.category==='code'?'<path d="m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16"/>':'<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M8 13h8M8 17h6"/>';
            /** @param {string} key @param {string} content @param {string} [extra] */
            const cell=(key,content,extra='')=>`<span class="v3-task-cell sn-task-list-${key} ${extra}" data-label="${esc(ui('tasks.'+key))}">${content}</span>`;
            /** @param {string} key @param {ReadonlyArray<string>} values @param {(value:string)=>string} label */
            const select=(key,values,label)=>`<span class="sn-task-control-wrap" data-control="${key}">${key==='status'?'<span class="sn-task-status-dot" aria-hidden="true"></span>':'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>'}<select class="sn-task-row-${key}" data-task-field="${key}" data-status="${esc(task.status)}" aria-label="${esc(ui('tasks.updateField',{field:ui('tasks.'+key),title:task.title}))}" ${!isLoggedIn()||writes.has('task:'+task.id)||metadataRetries.has(task.id)?'disabled':''}>${values.map(value=>`<option value="${value}" ${task[key==='status'?'status':'category']===value?'selected':''}>${esc(label(value))}</option>`).join('')}</select></span>`;
            return `<label class="sn-task-list-select"><input type="checkbox" data-task-select="${task.id}" aria-label="${esc(ui('tasks.selectTask',{title:task.title}))}" ${selectedTasks.has(task.id)?'checked':''} ${!isLoggedIn()||writes.has('read-selection')?'disabled':''}></label>`
                +cell('title',`<span class="sn-task-record-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${icon}</svg></span><span class="sn-task-title-copy"><span class="v3-task-title-line"><button type="button" class="sn-task-title-button" title="${esc(task.title)}"><strong>${esc(task.title)}</strong></button>${task.kind==='poll'?`<span class="task-label sn-task-poll-chip">${esc(ui('tasks.poll'))}</span>`:''}${aiBadge(task)}${!isTaskSeen(task)?`<span class="task-new-badge">${esc(t('tasks.new'))}</span>`:''}</span><span class="sn-task-list-meta-line"><span class="sn-task-list-metadata"><span class="task-priority-badge ${esc(task.priority||'normal')}">${esc(priorityLabel(task.priority))}</span>${(task.labels||[]).map(label=>`<span class="task-label" title="${esc(label)}">${esc(label)}</span>`).join('')}</span></span>${metadataRetries.has(task.id)?`<button type="button" class="btn-editor sn-task-retry-save" data-task-retry ${writes.has('task:'+task.id)?'disabled':''}>${esc(ui('tasks.retryListSave'))}</button>`:''}</span>`,'task-card-title')
                +cell('status',select('status',['todo','in_progress','resolved'],taskStatusLabel))
                +cell('category',select('category',TASK_CATEGORIES,taskCategoryLabel))
                +cell('assignee',task.assignee_username?assigneeHtml(task):`<span class="v3-task-assignee"><span class="v3-task-person-mark sn-task-person-empty" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3"/><path d="M5 21v-3a7 7 0 0 1 14 0v3"/></svg></span><span>${esc(taskAssigneeLabel(task))}</span></span>`)
                +cell('due',task.due_date?`<time datetime="${esc(task.due_date)}">${esc(task.due_date)}</time>`:'—')
                +cell('progress',task.kind==='poll'?`<span class="sn-task-poll-chip">${esc(ui('tasks.poll'))}</span>`:`<span class="task-progress"><progress max="100" value="${percent}" aria-label="${esc(ui('tasks.taskProgress'))}"></progress><span>${percent}%</span></span>`)
                +`<span class="sn-task-list-actions"><button type="button" class="sn-icon-button btn-editor" data-task-actions aria-label="${esc(ui('tasks.taskActions',{title:task.title}))}" aria-expanded="false"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></svg></button></span>`;
        }

        /** @returns {{id:string;field:string;epoch:number}|null} */
        function captureListFocus(){
            const focused=document.activeElement;
            if(!(focused instanceof window.HTMLElement))return null;
            if(element('tasks-pagination').contains(focused))return {id:'pagination',field:focused.matches('[data-task-page-size]')?'page_size':focused.dataset.taskPage||'info',epoch:listInteractionEpoch};
            if(!element('tasks-list-body').contains(focused))return null;
            const row=focused.closest('[data-task-id]');
            if(!(row instanceof window.HTMLElement))return null;
            const key=focused.dataset.taskField||(focused.matches('[data-task-retry]')?'retry':focused.matches('[data-task-actions]')?'actions':focused.matches('.sn-task-title-button')?'title':'row');
            return {id:row.dataset.taskId||'',field:key,epoch:listInteractionEpoch};
        }
        /** @param {ReturnType<typeof captureListFocus>} focus */
        function restoreListFocus(focus){
            if(!focus||focus.epoch!==listInteractionEpoch||!activeView()||_currentTaskId!==null||element('tasks-new-view').style.display!=='none'||(document.activeElement!==document.body&&document.activeElement!==null))return;
            if(focus.id==='pagination'){
                const pagination=element('tasks-pagination'),target=focus.field==='page_size'?pagination.querySelector('[data-task-page-size]'):Array.from(pagination.querySelectorAll('button')).find(button=>button.dataset.taskPage===focus.field&&!button.disabled)||pagination.querySelector('.tasks-page-info');
                if(target instanceof window.HTMLElement)target.focus({preventScroll:true});return;
            }
            const row=element('tasks-list-body').querySelector(`[data-task-id="${focus.id}"]`);
            if(!(row instanceof window.HTMLElement))return;
            const selectors=/** @type {Record<string,string>} */({retry:'[data-task-retry]',actions:'[data-task-actions]',title:'.sn-task-title-button',status:'[data-task-field="status"]',category:'[data-task-field="category"]'});
            const target=selectors[focus.field]?row.querySelector(selectors[focus.field]):row;
            if(target instanceof window.HTMLElement&&!target.matches(':disabled'))target.focus({preventScroll:true});
            else row.focus({preventScroll:true});
        }
        /** Inline commands use the same CAS revision and durable receipt as the detail form. @param {Readonly<Task>} task @param {Readonly<Record<string,unknown>>} changes @param {boolean} [retry] */
        async function changeListTask(task,changes,retry=false){
            if(!canAccess()||!isLoggedIn()||!lifetime.current()||writes.has('task:'+task.id)||(metadataRetries.has(task.id)&&!retry))return;
            const focus=captureListFocus();metadataRetries.set(task.id,Object.freeze({...changes}));
            await observe(mutate('task:'+task.id,`/tasks/${task.id}`,'PATCH',{...changes,expected_revision:task.revision}),async result=>{
                if(result.success||result.code==='conflict')metadataRetries.delete(task.id);
                if(!result.success)toast(result.error||t('common.error'),'err');
                await loadTasks();
                restoreListFocus(focus);
                if(_currentTaskId===task.id&&!editBase&&(result.success||result.code==='conflict'))await renderTaskDetail();
            });
        }
        function renderTaskSummary(){
            const summary=element('tasks-summary');summary.hidden=!summaryLoaded||!!listError;summary.setAttribute('aria-busy',String(listLoading));
            element('tasks-summary-disclosure').hidden=summary.hidden;
            if(summary.hidden)return;
            const entries=/** @type {const} */ ([['total','totalTasks',counts.total],['todo','toDo',counts.todo_count],['in_progress','inProgress',counts.in_progress_count],['resolved','resolved',counts.resolved_count],['average_progress','averageProgress',counts.average_progress]]);
            summary.innerHTML=entries.map(([metric,label,value])=>{
                const caption=`<span class="sn-task-summary-label">${esc(ui('tasks.'+label))}</span>`,number=`<strong class="sn-task-summary-value">${value}${metric==='average_progress'?'%':''}</strong>`;
                const icon=metric==='total'?'<span class="sn-task-summary-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg></span>':metric==='average_progress'?'':'<span class="sn-task-summary-dot" aria-hidden="true"></span>';
                const percent=counts.total?Math.round(value/counts.total*100):0;
                return `<div class="sn-task-summary-item" data-metric="${metric}">${icon}<div class="sn-task-summary-copy">${caption}${number}</div>${!['total','average_progress'].includes(metric)?`<div class="sn-task-summary-meter"><progress class="sn-task-summary-progress" max="100" value="${percent}" aria-label="${esc(ui('tasks.'+label))}"></progress><span>${percent}%</span></div>`:''}</div>`;
            }).join('');
        }
        function renderTaskSelection(){
            const host=element('tasks-list-view').querySelector('.sn-task-selection-tools');if(!(host instanceof window.HTMLElement))return;
            host.hidden=viewMode!=='list'||!isLoggedIn();host.replaceChildren();if(host.hidden)return;
            const label=document.createElement('label');label.className='sn-task-list-select';
            const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.dataset.taskSelectAll='true';checkbox.setAttribute('aria-label',ui('tasks.selectPage'));
            checkbox.checked=_tasksList.length>0&&_tasksList.every(task=>selectedTasks.has(task.id));checkbox.indeterminate=selectedTasks.size>0&&!checkbox.checked;
            checkbox.disabled=listLoading||!!listError||!_tasksList.length||writes.has('read-selection');label.append(checkbox);
            listen('list',checkbox,'change',()=>{selectedTasks.clear();if(checkbox.checked)for(const task of _tasksList)selectedTasks.add(task.id);renderTasksList();const current=element('tasks-list-view').querySelector('[data-task-select-all]');if(current instanceof window.HTMLInputElement)current.focus({preventScroll:true});});host.append(label);
            const count=document.createElement('span');count.className='sn-task-selected-count';count.setAttribute('role','status');count.textContent=selectedTasks.size?ui('tasks.selectedCount',{count:selectedTasks.size}):'';host.append(count);
            if(selectedTasks.size){const button=document.createElement('button');button.type='button';button.className='btn-editor';button.dataset.taskMarkRead='true';button.textContent=ui('tasks.markRead');button.disabled=listLoading||!!listError||writes.has('read-selection');listen('list',button,'click',()=>void markSelectedTasksSeen());host.append(button);}
        }
        async function markSelectedTasksSeen(){
            if(!canAccess()||!isLoggedIn()||!lifetime.current()||!selectedTasks.size||writes.has('read-selection'))return;
            const current=lifetime.ticket(),taskIds=[...selectedTasks];writes.add('read-selection');renderTasksList();
            try{const result=await api('/tasks/read-state','PUT',{task_ids:taskIds});if(!current())return;
                if(result.success){selectedTasks.clear();await loadTasks();}else toast(result.error||t('tasks.readFailed'),'err');
            }catch{if(current())toast(ui('tasks.serverUnreachable'),'err');}
            finally{writes.delete('read-selection');if(current())renderTasksList();}
        }
        /** A top-layer popover keeps row actions outside table clipping and closes with its owner. @param {HTMLElement} row @param {Readonly<Task>} task */
        function mountTaskRowMenu(row,task){
            const trigger=row.querySelector('[data-task-actions]');if(!(trigger instanceof window.HTMLButtonElement))return;
            const menu=document.createElement('div');menu.className='sn-task-row-menu';menu.setAttribute('popover','manual');menu.setAttribute('role','group');menu.setAttribute('aria-label',ui('tasks.taskActions',{title:task.title}));
            menu.id='task-row-menu-'+task.id;trigger.setAttribute('aria-controls',menu.id);row.querySelector('.sn-task-list-actions')?.append(menu);
            const close=()=>{if(menu.matches(':popover-open'))menu.hidePopover();trigger.setAttribute('aria-expanded','false');};listPanels.add(close);
            const owned=listeners.get('list')||[];owned.push(()=>{close();listPanels.delete(close);});listeners.set('list',owned);
            for(const action of ['open','edit']){
                if(action==='edit'&&!isLoggedIn())continue;
                const button=document.createElement('button');button.type='button';button.className='btn-editor';button.textContent=ui(action==='open'?'tasks.openTask':'tasks.editTask');if(action==='edit')button.dataset.taskEdit='true';button.disabled=action==='edit'&&(writes.has('task:'+task.id)||metadataRetries.has(task.id));
                listen('list',button,'click',()=>{close();const read=openTaskDetail(task.id),owner=generation,navigation=navigationEpoch;void read.then(result=>{if(action==='edit'&&result===true&&owner===generation&&navigation===navigationEpoch&&_currentTaskId===task.id&&activeView())openEditTask();});});menu.append(button);
            }
            listen('list',trigger,'click',()=>{
                if(menu.matches(':popover-open')){close();return;}
                for(const dismiss of listPanels)dismiss();menu.showPopover();trigger.setAttribute('aria-expanded','true');
                const anchor=trigger.getBoundingClientRect(),bounds=menu.getBoundingClientRect(),viewport=window.visualViewport;
                const left=(viewport?.offsetLeft||0)+8,top=(viewport?.offsetTop||0)+8,width=viewport?.width||window.innerWidth,height=viewport?.height||window.innerHeight;
                menu.style.left=Math.max(left,Math.min(anchor.right-bounds.width,left+width-16-bounds.width))+'px';menu.style.top=Math.max(top,Math.min(anchor.bottom+4,top+height-16-bounds.height))+'px';menu.querySelector('button')?.focus({preventScroll:true});
            });
            listen('list',document,'pointerdown',event=>{if(event.target instanceof window.Node&&!menu.contains(event.target)&&!trigger.contains(event.target))close();},true);
            listen('list',menu,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close();trigger.focus();}});
            listen('list',document,'scroll',event=>{if(event.target instanceof window.Node&&!menu.contains(event.target))close();},true);listen('list',window,'resize',close);
            if(window.visualViewport){listen('list',window.visualViewport,'resize',close);listen('list',window.visualViewport,'scroll',close);}
        }

        function renderTasksList() {
            if(!canAccess() || !lifetime.current())return;
            release('list');
            renderTaskSummary();renderTaskSelection();
            const headingKey=viewMode==='board'?'tasks.board':'tasks.listHeading';
            const title=element('tasks-table-heading');title.dataset.i18n='v3.'+headingKey;title.textContent=ui(headingKey);
            const jump=document.getElementById('tasks-jump');if(jump){jump.hidden=true;jump.replaceChildren();}
            const count= document.getElementById('tasks-list-count');if(count)count.textContent=ui('tasks.listCount',{count:listTotal});
            document.getElementById('tasks-more-filters')?.classList.toggle('has-active-filters',['tasks-priority-filter','tasks-due-filter'].some(id=>field(id).value!=='all')||!!field('tasks-label-filter').value.trim());
            const body = element('tasks-list-body');
            body.classList.toggle('tasks-board',viewMode==='board');
            const pag = element('tasks-pagination');
            const refresh = control('tasks-refresh-btn');
            if (refresh) { refresh.disabled = listLoading; refresh.setAttribute('aria-label', t('tasks.refresh')); }
            body.setAttribute('aria-busy', String(listLoading));
            body.classList.toggle('has-task-error',!!listError&&!listLoading);
            if (listLoading || listError) {
                body.textContent = listLoading ? t('common.loading') : listError;
                if (pag) {
                    pag.replaceChildren();
                    if (!listLoading) {
                        const retry = document.createElement('button'); retry.type = 'button';
                        retry.className = 'btn-editor'; retry.textContent = t('editor.groupRetry'); listen('list',retry,'click',()=>void loadTasks());
                        pag.append(retry);
                    }
                }
                return;
            }
            if (!listTotal) {
                body.innerHTML = `<p class="tasks-empty">${esc((_tasksSearch||_tasksStatusFilter!=='all'||_tasksCategoryFilter!=='all'||field('tasks-assignee-filter').value!=='all'||document.getElementById('tasks-more-filters')?.classList.contains('has-active-filters'))?ui('tasks.noMatches'):t('editor.tasksEmpty'))}</p>`;
                renderTasksPagination(0, 0); return;
            }
            if(viewMode==='board'){renderBoard(body,pag);return;}
            const totalPages = Math.ceil(listTotal / tasksPerPage);
            const pageItems = _tasksList;
            const knownLabels=document.getElementById('tasks-known-labels');if(knownLabels)knownLabels.replaceChildren(...[...new Set(pageItems.flatMap(task=>task.labels||[]))].sort().map(label=>{const option=document.createElement('option');option.value=label;return option;}));

            body.replaceChildren(...pageItems.map(task => {
                const card = document.createElement('div'); card.className = 'task-card v3-task-row sn-task-list-row';
                card.dataset.taskId=String(task.id);
                card.dataset.status = task.status;
                card.tabIndex = 0; card.setAttribute('role', 'group');
                card.setAttribute('aria-label', task.title);
                listen('list',card,'click',event=>{if(event.target instanceof window.Element&&!event.target.closest('button,input,select,a,label,[popover]'))void openTaskDetail(task.id);});
                listen('list',card,'keydown',event=>{
                    if (event instanceof window.KeyboardEvent && event.target === card && ['Enter', ' '].includes(event.key)) { event.preventDefault(); void openTaskDetail(task.id); }
                });
                card.innerHTML = taskListRowMarkup(task);
                const title=card.querySelector('.sn-task-title-button');if(title)listen('list',title,'click',()=>void openTaskDetail(task.id));
                if (task.file_key) card.querySelector('.sn-task-list-meta-line')?.prepend(createTaskContextChip(task));
                for(const select of card.querySelectorAll('[data-task-field]'))if(select instanceof window.HTMLSelectElement)listen('list',select,'change',()=>void changeListTask(task,{[select.dataset.taskField||'']:select.value}));
                const checkbox=card.querySelector('[data-task-select]');if(checkbox instanceof window.HTMLInputElement)listen('list',checkbox,'change',()=>{if(checkbox.checked)selectedTasks.add(task.id);else selectedTasks.delete(task.id);renderTasksList();const current=element('tasks-list-body').querySelector(`[data-task-select="${task.id}"]`);if(current instanceof window.HTMLInputElement)current.focus({preventScroll:true});});
                const retry=card.querySelector('[data-task-retry]');if(retry)listen('list',retry,'click',()=>{const changes=metadataRetries.get(task.id);if(changes)void changeListTask(task,changes,true);});
                mountTaskRowMenu(card,task);
                return card;
            }));
            const heading=document.createElement('div');heading.className='task-table-header v3-task-row';heading.setAttribute('aria-hidden','true');heading.append(document.createElement('span'));for(const label of ['title','status','category','assignee','due','progress']){const cell=document.createElement('span');cell.textContent=ui('tasks.'+(label==='title'?'titleAndFile':label));heading.append(cell);}heading.append(document.createElement('span'));body.prepend(heading);

            renderTasksPagination(totalPages, listTotal);
            paintBusy();
        }

        /** @param {HTMLElement} body @param {HTMLElement} pagination */ function renderBoard(body,pagination){
            body.replaceChildren();body.classList.add('tasks-board');pagination.replaceChildren();
            for(const page of boardPages){const result=page.result,column=document.createElement('section');column.className='tasks-board-column';
                const jump=document.getElementById('tasks-jump');
                if(boardPages.length>1&&jump){
                    const link=document.createElement('button');
                    jump.hidden=false;column.tabIndex=-1;link.type='button';link.className='btn-editor';
                    link.textContent=taskStatusLabel(page.status);jump.append(link);
                    listen('list',link,'click',()=>{column.focus({preventScroll:true});column.scrollIntoView({block:'start'});});
                }
                const heading=document.createElement('h3');heading.textContent=taskStatusLabel(page.status)+' · '+result.total;column.append(heading);
                for(const task of result.tasks||[]){
                    const card=document.createElement('button');card.type='button';card.className='task-card sn-task-record';card.title=task.title;card.innerHTML=taskCardMarkup(task);
                    listen('list',card,'click',()=>void openTaskDetail(task.id));column.append(card);
                }
                const total=result.total||0,offset=result.offset||0,nav=document.createElement('nav');nav.className='tasks-pagination';
                for(const [label,next] of /** @type {Array<[string,number]>} */ ([['‹',offset-BOARD_PAGE_SIZE],['›',offset+BOARD_PAGE_SIZE]])){const button=document.createElement('button');button.type='button';button.className='tasks-page-btn';button.textContent=label;button.setAttribute('aria-label',window.ScriptNekoWorkspaceI18n.text(label==='‹'?'tasks.previousBoardPage':'tasks.nextBoardPage',{status:taskStatusLabel(page.status)}));button.disabled=next<0||next>=total;listen('list',button,'click',()=>{boardOffsets[page.status]=next;void loadTasks();});nav.append(button);}
                const info=document.createElement('span');info.textContent=(total?Math.floor(offset/BOARD_PAGE_SIZE)+1:0)+' / '+Math.ceil(total/BOARD_PAGE_SIZE);nav.append(info);column.append(nav);body.append(column);
            }
        }

        /** @param {number} totalPages @param {number} count */
        function renderTasksPagination(totalPages, count) {
            const pag = element('tasks-pagination');
            if (!pag) return;
            const focused = pag.contains(document.activeElement) ? (document.activeElement instanceof window.HTMLElement ? document.activeElement.dataset.taskPage : null) : null;
            pag.replaceChildren();
            const results = document.createElement('span'); results.className = 'tasks-result-count'; results.setAttribute('role', 'status');
            results.textContent = t('tasks.results').replace('{count}', String(count)).replace('{total}', String(counts.total));
            pag.append(results);
            const label=document.createElement('label');label.className='sn-task-page-size';
            const caption=document.createElement('span');caption.textContent=ui('tasks.rowsPerPage');
            const select=document.createElement('select');select.dataset.taskPageSize='true';select.setAttribute('aria-label',ui('tasks.rowsPerPage'));
            for(const value of [10,20,50]){const option=document.createElement('option');option.value=String(value);option.textContent=String(value);select.append(option);}select.value=String(tasksPerPage);label.append(caption,select);pag.append(label);
            listen('list',select,'change',()=>{tasksPerPage=Number(select.value);_tasksPage=1;boardOffsets={todo:0,in_progress:0,resolved:0};void loadTasks();});
            if (totalPages <= 1) return;
            const current = _tasksPage;
            /** @param {string} key @param {string} text @param {number} target */
            const button = (key, text, target) => {
                const el = document.createElement('button'); el.type = 'button'; el.className = 'tasks-page-btn';
                el.dataset.taskPage = key; el.textContent = text; el.setAttribute('aria-label', t('tasks.' + key));
                el.disabled = target < 1 || target > totalPages || target === current;
                listen('list',el,'click',()=>void gotoTasksPage(target)); pag.append(el);
            };
            button('first', '«', 1); button('previous', '‹', current - 1);
            const info = document.createElement('span'); info.className = 'tasks-page-info'; info.tabIndex = -1;
            info.textContent = `${current} / ${totalPages}`; pag.append(info);
            button('next', '›', current + 1); button('last', '»', totalPages);
            if (focused) (Array.from(pag.querySelectorAll('button')).find(el => el.dataset.taskPage === focused && !el.disabled) || info).focus();
        }


        /** @param {HTMLElement} selectEl @param {string} selectedValue */
        function buildAssigneeOptions(selectEl, selectedValue) {
            let html = `<option value="everyone">🌐 ${esc(t('editor.tasksEveryone'))}</option>`;
            html += `<option value="">${esc(t('editor.tasksUnassigned'))}</option>`;
            html += getUsers().map(u => `<option value="${u.id}">${esc(u.username)}</option>`).join('');
            selectEl.innerHTML = html;
            if (selectEl instanceof window.HTMLSelectElement) selectEl.value = selectedValue;
        }

        /** @param {string} prefix @param {Readonly<Task>|null} task */
        function fillWorkspace(prefix,task){
            for(const [key,value] of /** @type {Array<[string,string]>} */ ([['priority',task?.priority||'normal'],['due',task?.due_date||''],['labels',''],['progress',String(task?.progress||0)],['checklist','']])){
                const node=document.getElementById(prefix+'-'+key);if(node instanceof window.HTMLInputElement||node instanceof window.HTMLTextAreaElement||node instanceof window.HTMLSelectElement)node.value=value;
            }
            pendingChecklistIds.delete(prefix);renderWorkspaceLabels(prefix,task?.labels||[]);renderWorkspaceChecklist(prefix,task?.checklist||[]);
        }
        /** Preserve original line endings when a native control normalizes an untouched value. @param {HTMLInputElement|HTMLTextAreaElement} input */function literalValue(input){return input.value===input.dataset.originalInputValue?input.dataset.originalText||'':input.value.trim();}
        /** @param {string} prefix */function workspaceLabels(prefix){return [...element(prefix+'-label-list').querySelectorAll('[data-task-label-value]')].map(node=>literalValue(/** @type {HTMLInputElement} */(node)));}
        /** @param {string} prefix */function workspaceChecklist(prefix){return [...element(prefix+'-checklist-list').children].map(row=>({id:/** @type {HTMLElement} */(row).dataset.checklistId||'',text:literalValue(/** @type {HTMLTextAreaElement} */(row.querySelector('[data-task-checklist-text]'))),done:/** @type {HTMLInputElement} */(row.querySelector('[data-task-checklist-done]')).checked}));}
        /** @param {string} key */function removeItemButton(key){const button=document.createElement('button');button.type='button';button.className='btn-editor sn-icon-button';button.dataset.removeTaskItem='true';window.ScriptNekoWorkspaceI18n.label(button,key,'aria-label');window.ScriptNekoWorkspaceI18n.label(button,key,'title');button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg>';return button;}
        /** @param {string} prefix @param {ReadonlyArray<string>} labels */function renderWorkspaceLabels(prefix,labels){
            const list=element(prefix+'-label-list');list.replaceChildren();
            for(const value of labels){const row=document.createElement('div'),input=document.createElement('input');row.className='v3-task-label-item';input.type='text';input.maxLength=40;input.dataset.taskLabelValue='true';input.value=value;input.dataset.originalText=value;input.dataset.originalInputValue=input.value;window.ScriptNekoWorkspaceI18n.label(input,'tasks.label','aria-label');row.append(input,removeItemButton('tasks.removeLabel'));list.append(row);}
        }
        /** @param {string} prefix @param {ReadonlyArray<Readonly<{id:string;text:string;done:boolean}>>} items */function renderWorkspaceChecklist(prefix,items){
            const list=element(prefix+'-checklist-list');list.replaceChildren();
            for(const item of items){const row=document.createElement('div'),toggle=document.createElement('label'),checkbox=document.createElement('input'),text=document.createElement('textarea');row.className='v3-task-checklist-item';row.dataset.checklistId=item.id;toggle.className='v3-task-checklist-toggle';checkbox.type='checkbox';checkbox.checked=item.done;checkbox.dataset.taskChecklistDone='true';window.ScriptNekoWorkspaceI18n.label(checkbox,'tasks.itemDone','aria-label');toggle.append(checkbox);text.rows=2;text.maxLength=200;text.dataset.taskChecklistText='true';text.value=item.text;text.dataset.originalText=item.text;text.dataset.originalInputValue=text.value;window.ScriptNekoWorkspaceI18n.label(text,'tasks.checklistText','aria-label');row.append(toggle,text,removeItemButton('tasks.removeChecklistItem'));list.append(row);}
        }
        /** @param {string} prefix */function pendingChecklist(prefix){const text=field(prefix+'-checklist').value.trim();if(!text)return null;let saved=pendingChecklistIds.get(prefix);if(!saved||saved.text!==text){saved={text,id:ports.operationId()};pendingChecklistIds.set(prefix,saved);}return {...saved,done:false};}
        /** @param {string} prefix */function addWorkspaceLabel(prefix){const value=field(prefix+'-labels').value.trim();if(!value)return;const labels=workspaceLabels(prefix);if(labels.length>=20){toast(ui('tasks.labelLimit'),'err');return;}renderWorkspaceLabels(prefix,[...labels,value]);field(prefix+'-labels').value='';}
        /** @param {string} prefix */function addWorkspaceChecklist(prefix){const item=pendingChecklist(prefix);if(!item)return;const items=workspaceChecklist(prefix);if(items.length>=50){toast(ui('tasks.checklistLimit'),'err');return;}renderWorkspaceChecklist(prefix,[...items,item]);field(prefix+'-checklist').value='';pendingChecklistIds.delete(prefix);}
        function pollOptionInputs(){return [...element('tasks-new-poll-options').querySelectorAll('input')];}
        function paintPollEditor(){pollOptionInputs().forEach((input,index)=>{input.setAttribute('aria-label',ui('tasks.pollOption',{number:index+1}));const label=input.closest('label')?.querySelector('span');if(label)label.textContent=ui('tasks.pollOption',{number:index+1});const button=input.closest('.sn-task-poll-editor-row')?.querySelector('button');if(button instanceof window.HTMLButtonElement)button.disabled=pollOptionInputs().length<=2;});control('tasks-new-poll-add').disabled=pollOptionInputs().length>=10;}
        /** @param {string} [value] */function addPollOption(value=''){if(pollOptionInputs().length>=10)return;const row=document.createElement('div'),label=document.createElement('label'),caption=document.createElement('span'),input=document.createElement('input');row.className='sn-task-poll-editor-row';input.type='text';input.maxLength=200;input.value=value;label.append(caption,input);const button=removeItemButton('tasks.pollRemoveOption');button.dataset.removePollOption='true';row.append(label,button);element('tasks-new-poll-options').append(row);paintPollEditor();}
        function newTaskPayload(){const assignee=field('tasks-new-assignee').value,kind=field('tasks-new-kind').value;return {command_version:2,kind,title:field('tasks-new-title').value.trim(),body:field('tasks-new-body').value.trim(),category:field('tasks-new-category').value||'other',assign_everyone:assignee==='everyone',assigned_to:assignee&&assignee!=='everyone'?Number(assignee):null,document_id:_newTaskContext?.document_id||null,entry_id:_newTaskContext?.entry_id||null,...readWorkspace('tasks-new'),...(kind==='poll'?{poll_options:pollOptionInputs().map(input=>input.value.trim())}:{})};}
        async function consumeSettledCreate(){
            if(!settledCreate||!activeView())return false;const saved=settledCreate;settledCreate=null;
            if(saved.generation!==generation||saved.context!==_newTaskContext||element('tasks-new-view').style.display==='none'||JSON.stringify(newTaskPayload())!==saved.signature)return false;
            _newTaskContext=null;await openTaskDetail(saved.taskId);return true;
        }
        /** @param {string} prefix */
        function readWorkspace(prefix){
            const value=/** @param {string} key */ key=>{const node=document.getElementById(prefix+'-'+key);return node instanceof window.HTMLInputElement||node instanceof window.HTMLTextAreaElement||node instanceof window.HTMLSelectElement?node.value:'';};
            const labels=workspaceLabels(prefix),checklist=workspaceChecklist(prefix),pendingLabel=value('labels').trim(),pendingItem=pendingChecklist(prefix);
            if(pendingLabel)labels.push(pendingLabel);if(pendingItem)checklist.push(pendingItem);
            return {priority:value('priority')||'normal',due_date:value('due')||null,labels,progress:Number(value('progress')),checklist};
        }

        /** @param {Readonly<import('../docs/editor-tasks.d.ts').TaskContext>|null} [context] */
        function openNewTaskForm(context) {
            if(!canAccess() || !lifetime.current())return;
            ensureTasksTab();
            leaveView();
            editBase=null;const edit=document.getElementById('tasks-edit-view');if(edit)edit.style.display='none';
            element('tasks-list-view').style.display = '';
            element('tasks-detail-view').style.display = 'none';
            element('tasks-new-view').style.display = '';
            titleWarning('tasks-new',false);field('tasks-new-title').value = '';
            field('tasks-new-body').value = '';newMedia.reset();
            field('tasks-new-kind').value='task';element('tasks-new-poll').hidden=true;element('tasks-new-poll-options').replaceChildren();addPollOption();addPollOption();
            buildTaskCategoryOptions(field('tasks-new-category'), 'other', false);
            buildAssigneeOptions(field('tasks-new-assignee'), 'everyone');
            fillWorkspace('tasks-new',null);taskURL(null);
            _newTaskContext = context ? Object.freeze({...context}) : null;
            const chip = element('tasks-new-context');
            if (_newTaskContext) {
                chip.style.display = '';
                chip.textContent = ui('tasks.relatedContext')+' · '+taskContextLabel(_newTaskContext.file_key, _newTaskContext.unit_id);
            } else {
                chip.style.display = 'none';
            }
            field('tasks-new-title').focus();paintBusy();
        }

        function closeNewTaskForm() {
            if(!canAccess() || !lifetime.current())return;
            _newTaskContext = null;
            showTasksListView();
        }

        async function submitNewTask() {
            if(!canAccess() || !lifetime.current()||writes.has('create'))return;
            const owner=generation,navigation=navigationEpoch,title=field('tasks-new-title').value.trim();
            if(!title){titleWarning('tasks-new',true);return;}
            const context=_newTaskContext;
            if(context && (typeof context.document_id!=='string'||!context.document_id)) {
                toast(ui('tasks.invalidContext'),'err');return;
            }
            const payload=newTaskPayload();
            if(payload.kind==='poll'&&(!payload.poll_options?.every(value=>value)||new Set(payload.poll_options.map(value=>value.normalize('NFKC').toLocaleLowerCase())).size!==payload.poll_options.length)){toast(ui('tasks.pollInvalidOptions'),'err');return;}
            const submitted=JSON.stringify(payload),files=newMedia.files;
            await observe(mutate('create','/tasks','POST',payload,files),async r=>{
                if(!r.success){toast(r.error||ui('tasks.error'),'err');return;}
                
                if(owner===generation&&r.task_id){newMedia.acknowledge(files);settledCreate={taskId:r.task_id,generation:owner,context,signature:submitted};if(navigation===navigationEpoch&&activeView()){await consumeSettledCreate();if(_currentTaskId===r.task_id)taskSaved(t('editor.tasksCreated'));}}
                await loadTasks();
            });
        }

        /** @type {{taskId:number,generation:number,current:()=>boolean,promise:Promise<boolean|undefined>}|null} */
        let openingDetail = null;
        /** @param {number} taskId */
        function readOpenedDetail(taskId) {
            if(openingDetail?.taskId===taskId&&openingDetail.generation===generation&&openingDetail.current())return openingDetail.promise;
            const record={taskId,generation,current:lifetime.ticket(),promise:renderTaskDetail()};openingDetail=record;
            const settled=()=>{if(openingDetail===record)openingDetail=null;};
            void record.promise.then(settled,settled);return record.promise;
        }

        /** @param {number} taskId */
        async function openTaskDetail(taskId) {
            if(!canAccess() || !lifetime.current())return;
            ensureTasksTab();
            // A docked activation can synchronously open its URL destination
            // through the workspace owner before this explicit open resumes.
            // Reopening that identity is a read, not a new form intention.
            if(_currentTaskId===taskId){
                element('tasks-modal').style.display='flex';
                if(editBase)return true;
                return readOpenedDetail(taskId);
            }
            editBase=null;const edit=document.getElementById('tasks-edit-view');if(edit)edit.style.display='none';
            leaveView();
            element('tasks-modal').style.display = 'flex';
            _currentTaskId = taskId;
            activityOffset='last';activityLimit=10;activityActual=0;activitySearch='';activityUser='';activityFrom='';activityTo='';
            selectDetailTab('discussion',false);
            field('tasks-activity-search').value='';field('tasks-activity-user').value='';field('tasks-activity-limit').value='10';
            field('tasks-activity-from').value='';field('tasks-activity-to').value='';paintActivityDates();
            /** @type {HTMLDetailsElement} */ (element('tasks-activity-dates')).open=false;
            taskURL(taskId);replyMedia.reset();
            commentsSelection = {offset:'last'};
            field('tasks-comment-input').value = replyDrafts.get(taskId)?.text??'';
            clearDetail(ui('tasks.loading'));
            element('tasks-list-view').style.display = 'none';
            element('tasks-new-view').style.display = 'none';
            element('tasks-detail-view').style.display = '';
            paintBusy();return readOpenedDetail(taskId);
        }

        function openEditTask(){
            if(!canAccess() || !lifetime.current()||!detailTask||!isLoggedIn()||detailLoading||detailRefreshing||writes.has('task:'+detailTask.id)||metadataRetries.has(detailTask.id))return;
            editBase=detailTask;editMedia.reset();fillWorkspace('tasks-edit',editBase);
            titleWarning('tasks-edit',false);field('tasks-edit-title').value=editBase.title;field('tasks-edit-body').value=editBase.body||'';
            buildTaskCategoryOptions(field('tasks-edit-category'),editBase.category||'other',false);
            buildAssigneeOptions(field('tasks-edit-assignee'),editBase.assign_everyone?'everyone':editBase.assigned_to?String(editBase.assigned_to):'');
            if(editBase.assigned_to==null && !editBase.assign_everyone && editBase.assignee_username){
                const historical=document.createElement('option');historical.value='historical';historical.textContent=editBase.assignee_username;
                field('tasks-edit-assignee').append(historical);field('tasks-edit-assignee').value='historical';
            }
            field('tasks-edit-status').value=editBase.status;element('tasks-edit-message').textContent='';element('tasks-edit-reload').hidden=true;
            element('tasks-detail-view').style.display='';element('tasks-edit-view').style.display='';field('tasks-edit-title').focus();paintBusy();
        }
        function closeEditTask(){if(!canAccess() || !lifetime.current()||(editBase&&writes.has('task:'+editBase.id)))return;editBase=null;editMedia.reset();element('tasks-edit-view').style.display='none';element('tasks-detail-view').style.display='';void renderTaskDetail();}
        async function reloadEditTask(){const base=editBase,current=lifetime.ticket();if(!base||writes.has('task:'+base.id)||!await ports.confirm(ui('tasks.reloadConfirm'))||!current()||editBase!==base||writes.has('task:'+base.id))return;editBase=null;editMedia.reset();await renderTaskDetail();if(detailTask)openEditTask();}
        async function saveEditTask(){
            if(!canAccess() || !lifetime.current()||!editBase||writes.has('task:'+editBase.id))return;
            const base=editBase,owner=generation,assignee=field('tasks-edit-assignee').value,files=editMedia.files;
            if(!field('tasks-edit-title').value.trim()){titleWarning('tasks-edit',true);return;}
            const assignment=assignee==='historical'?{}:{assigned_to:assignee&&assignee!=='everyone'?Number(assignee):null,assign_everyone:assignee==='everyone'};
            const payload={title:field('tasks-edit-title').value.trim(),body:field('tasks-edit-body').value.trim(),category:field('tasks-edit-category').value,status:field('tasks-edit-status').value,
                ...assignment,...readWorkspace('tasks-edit'),expected_revision:base.revision};
            if(payload.status==='resolved')payload.progress=100;
            element('tasks-edit-message').textContent=ui('config.saving');
            await observe(mutate('task:'+base.id,`/tasks/${base.id}`,'PATCH',payload,files),async result=>{
                if(owner!==generation||editBase?.id!==base.id)return;
                if(!result.success){element('tasks-edit-message').textContent=result.error||ui('tasks.saveFailed');if(result.code==='conflict')element('tasks-edit-reload').hidden=false;return;}
                editMedia.acknowledge(files);
                // Keep newly entered text if the user typed while the previous command settled.
                const latestAssignee=field('tasks-edit-assignee').value;
                const latestAssignment=latestAssignee==='historical'?{}:{assigned_to:latestAssignee&&latestAssignee!=='everyone'?Number(latestAssignee):null,assign_everyone:latestAssignee==='everyone'};
                const current={...payload,title:field('tasks-edit-title').value.trim(),body:field('tasks-edit-body').value.trim(),category:field('tasks-edit-category').value,status:field('tasks-edit-status').value,
                    ...latestAssignment,...readWorkspace('tasks-edit')};
                if(latestAssignee==='historical'){delete current.assigned_to;delete current.assign_everyone;}
                if(current.status==='resolved')current.progress=100;
                const {expected_revision,...confirmedFields}=payload;
                // A receipt confirms only this submitted command. A later server edit
                // remains protected by CAS; newer local form values stay untouched.
                editBase=Object.freeze({...base,...confirmedFields,revision:Number(result.revision)});
                if(JSON.stringify(current)!==JSON.stringify(payload)||editMedia.files.length){element('tasks-edit-message').textContent=ui('tasks.savedNewerDraft');element('tasks-edit-reload').hidden=true;return;}
                closeEditTask();taskSaved(ui('tasks.updated'));await loadTasks();
            });
        }

        function closeTaskDetail() {
            if(!canAccess() || !lifetime.current())return;
            showTasksListView();
            loadTasks();
        }

        // Auto-links "#123" inside a task's description to the matching dialogue entry
        // (looked up by database id, so it works across files — unlike the same-file-only
        // #N convention used in per-entry comments).
        /** @param {string} rawText */
        function linkTaskBodyRefs(rawText) {
            return esc(rawText).replace(/#(\d+)/g, (_, num) =>
                `<span class="dlg-ref-link" role="button" tabindex="0" data-task-entry="${num}" title="${esc(ui('tasks.gotoEntry',{id:num}))}">#${num}</span>`
            );
        }

        /** @param {number} entryId */
        async function gotoTaskBodyRef(entryId) {
            if(!canAccess() || !lifetime.current())return;
            const current=lifetime.ticket(), owner=generation,navigation=navigationEpoch,selectionCurrent=ports.captureNavigation();
            const r = await lookupEntry(entryId);
            if(!current()||owner!==generation||navigation!==navigationEpoch||!activeView()||!selectionCurrent())return;
            if (!r.success || !r.file_key || !r.entry_id) { toast(ui('tasks.entryNotFound',{id:entryId}), 'err'); return; }
            gotoTaskContext(r.file_key,r.entry_id);
        }

        /** @param {Readonly<Task>} task */
        function renderTaskDetailCategory(task) {
            if(!canAccess() || !lifetime.current())return;
            release('category');
            const select=document.createElement('select');select.id='tasks-detail-category';
            select.setAttribute('aria-label',ui('tasks.category'));
            buildTaskCategoryOptions(select,task.category||'other',false);
            listen('category',select,'change',()=>void changeTaskCategory(task.id,select.value));
            element('tasks-detail-cat-pills').replaceChildren(select);
        }

        /** @param {string} message */
        function clearDetail(message) {
            cancelActivitySearch();++activityRequest;release('activity');
            for(const close of activityPanels)close();
            release('detail');release('category');release('replies');release('post-root');release('post-root-media');release('task-attachments');release('task-links');release('checklist');release('poll');media.suspend();postResourceSignature=taskAttachmentSignature='';element('tasks-detail-poll').hidden=true;
            ++commentsRequest;++attachmentsRequest;taskAttachments=null;taskGraphicLinks=[];
            detailTask = null;
            element('tasks-detail-title').textContent = message;
            for (const id of ['body', 'meta', 'context', 'cat-pills', 'status-pills']) {
                element('tasks-detail-' + id).replaceChildren();
            }
            for(const id of ['hero-badges','hero-labels','assignee','due','progress-value','links'])element('tasks-detail-'+id).replaceChildren();
            element('tasks-detail-progress').style.setProperty('--task-progress','0');
            /** @type {HTMLProgressElement} */(element('tasks-detail-progress-bar')).value=0;
            for(const id of ['tasks-detail-set-due','tasks-detail-add-checklist'])element(id).hidden=true;
            element('tasks-detail-attachment-count').hidden=true;element('tasks-attachments-status').textContent='';
            element('tasks-detail-panel-attachments').setAttribute('aria-busy','false');
            control('tasks-attachments-refresh').disabled=true;
            element('tasks-root-attachments-heading').hidden=true;element('tasks-root-attachments').hidden=true;
            const archive=element('tasks-root-attachments-download');archive.hidden=true;archive.removeAttribute('href');
            element('tasks-root-attachments').closest('.v3-task-post-attachments')?.setAttribute('hidden','');
            element('tasks-reply-attachments').replaceChildren();element('tasks-checklist-summary').replaceChildren();
            const contextSection=document.getElementById('tasks-detail-context-section');if(contextSection)contextSection.hidden=true;

            element('tasks-detail-delete-btn').style.display = 'none';
            element('tasks-comments-list').replaceChildren();
            element('tasks-comments-list').setAttribute('aria-busy', 'false');
            commentsNav.replaceChildren();
            commentsNav.hidden=true;
            form('tasks-comment-input').style.display = 'none';
            for(const id of ['tasks-detail-properties','tasks-detail-checklist','tasks-activity-list','tasks-root-attachments','tasks-root-reactions'])element(id).replaceChildren();
            element('tasks-activity-list').setAttribute('aria-busy','false');
            element('tasks-activity-status').textContent='';element('tasks-activity-range').textContent='';element('tasks-activity-page').textContent='';
            for(const id of ['first','prev','next','last','refresh'])control('tasks-activity-'+id).disabled=true;
            const edit=document.getElementById('tasks-detail-edit-btn');if(edit)edit.style.display='none';
        }

        // true: opened, false: unavailable, undefined: superseded by another view/read.
        async function renderTaskDetail() {
            if(!canAccess() || !lifetime.current())return;
            const current=lifetime.ticket(), id = _currentTaskId, owner = generation, request = ++detailRequest;
            if (!id) return false;
            // A newer realtime/read-state refresh may supersede the read awaited
            // by a mutation. Keep metadata actions blocked until the current read
            // settles; an obsolete promise cannot release its CAS barrier.
            detailLoading=true;paintBusy();
            try {
            const r = await api(`/tasks/${id}`);
            if (!current() || owner !== generation || request !== detailRequest) return;
            if (!r.success || !r.task) {
                // A missing row can be the committed deletion whose acknowledgement was lost.
                // Keep its original visible action available for an explicit receipt retry.
                if(r.code==='not_found' && detailTask?.id===id && drafts.has(`task:${id}:DELETE/tasks/${id}`))return false;
                clearDetail(r.error || ui('tasks.unavailable')); return false;
            }
            if(!validPollDetail(r.task)){clearDetail(ui('tasks.invalidPoll'));return false;}
            const task = detailTask = Object.freeze({...r.task,poll:r.task.poll?Object.freeze({...r.task.poll,options:Object.freeze(r.task.poll.options.map(option=>Object.freeze({...option})))}):null});
            await markTaskSeen(id);
            if (!current() || owner !== generation || request !== detailRequest) return;
            element('tasks-detail-title').textContent = task.title;
            release('detail');
            const body = element('tasks-detail-body');
            body.innerHTML = linkTaskBodyRefs(task.body || '');
            void references.enhance(body,{current:()=>current()&&owner===generation&&request===detailRequest});
            body.querySelectorAll('[data-task-entry]').forEach(link => {
                if(!(link instanceof window.HTMLElement))return;
                listen('detail',link,'click',()=>void gotoTaskBodyRef(Number(link.dataset.taskEntry)));
                listen('detail',link,'keydown',event=>{if(event instanceof window.KeyboardEvent && (event.key==='Enter'||event.key===' ')){event.preventDefault();event.stopPropagation();link.click();}});
            });
            element('tasks-detail-meta').innerHTML =
                `${esc(t('editor.tasksCreatedBy'))} ${esc(task.creator_username || '?')} · ${fmtDate(task.created_at)} ${aiBadge(task)}`;
            const chip = element('tasks-detail-context');
            const contextSection=document.getElementById('tasks-detail-context-section');if(contextSection)contextSection.hidden=!task.file_key;
            if (task.file_key) {
                chip.style.display = '';
                chip.textContent = taskContextLabel(task.file_key, task.unit_id);
                listen('detail',chip,'click',()=>gotoTaskContext(task.file_key,task.entry_id));
                listen('detail',chip,'keydown',event=>{if(event instanceof window.KeyboardEvent&&['Enter',' '].includes(event.key)){event.preventDefault();chip.click();}});
            } else {
                chip.style.display = 'none';

            }
            renderTaskDetailCategory(task);
            renderWorkspaceDetail(task);
            renderPostResources(task);
            renderPoll(task);
            const statusSelect=document.createElement('select');statusSelect.id='tasks-detail-status';
            statusSelect.setAttribute('aria-label',ui('tasks.status'));
            for(const status of ['todo','in_progress','resolved']){const option=document.createElement('option');option.value=status;option.textContent=taskStatusLabel(status);statusSelect.append(option);}
            statusSelect.value=task.status;
            listen('detail',statusSelect,'change',()=>void changeTaskStatus(task.id,statusSelect.value));
            element('tasks-detail-status-pills').replaceChildren(statusSelect);
            element('tasks-detail-delete-btn').style.display = task.can_delete ? '' : 'none';
            renderTaskLinks(task);
            await Promise.all([loadTaskComments(task.id),loadTaskActivity(task.id),loadTaskAttachments(task.id)]);
            if (current() && owner === generation && request === detailRequest) return true;
            } finally {
                if(current()&&owner===generation&&request===detailRequest){detailLoading=false;paintBusy();}
            }
        }

        /** @param {Readonly<Task>} task */
        function validPollDetail(task){
            if(task.kind==='task')return task.poll===null;
            if(task.kind!=='poll'||!task.poll||typeof task.poll!=='object'||Array.isArray(task.poll))return false;
            const poll=task.poll,keys=['closed','total_votes','my_option_id','options','can_vote','can_manage'];
            if(Object.keys(poll).length!==keys.length||Object.keys(poll).some(key=>!keys.includes(key))||typeof poll.closed!=='boolean'||typeof poll.can_vote!=='boolean'||typeof poll.can_manage!=='boolean'||!Number.isSafeInteger(poll.total_votes)||poll.total_votes<0||!Array.isArray(poll.options)||poll.options.length<2||poll.options.length>10||(poll.closed&&poll.can_vote)||(!isLoggedIn()&&(poll.can_vote||poll.can_manage)))return false;
            const ids=new Set();let total=0;
            for(const option of poll.options){if(!option||typeof option!=='object'||Array.isArray(option)||Object.keys(option).length!==3||Object.keys(option).some(key=>!['id','text','votes'].includes(key))||!Number.isSafeInteger(option.id)||option.id<=0||ids.has(option.id)||typeof option.text!=='string'||!option.text.trim()||Array.from(option.text).length>200||!Number.isSafeInteger(option.votes)||option.votes<0)return false;ids.add(option.id);total+=option.votes;}
            return Number.isSafeInteger(total)&&total===poll.total_votes&&(poll.my_option_id===null||(Number.isSafeInteger(poll.my_option_id)&&ids.has(poll.my_option_id)));
        }

        /** @param {Readonly<Task>} task */
        function renderPoll(task){
            release('poll');const section=element('tasks-detail-poll'),poll=task.poll;section.hidden=!poll;if(!poll)return;
            element('tasks-poll-state').textContent=ui(poll.closed?'tasks.pollClosed':'tasks.pollOpen');
            const list=element('tasks-poll-options');list.replaceChildren();list.setAttribute('role','radiogroup');list.setAttribute('aria-labelledby','tasks-poll-heading');
            const retry=pollRetry?.taskId===task.id?pollRetry:null,selected=retry?.action==='vote'?retry.payload.option_id:poll.my_option_id;
            for(const option of poll.options){const row=document.createElement('label'),input=document.createElement('input'),copy=document.createElement('span'),heading=document.createElement('span'),text=document.createElement('span'),count=document.createElement('span'),bar=document.createElement('progress');row.className='sn-task-poll-option';input.type='radio';input.name='task-poll-'+task.id;input.value=String(option.id);input.checked=selected===option.id;copy.className='sn-task-poll-option-copy';heading.className='sn-task-poll-option-heading';text.textContent=option.text;const percent=poll.total_votes?Math.round(option.votes/poll.total_votes*100):0;count.textContent=ui('tasks.pollOptionVotes',{count:option.votes,percent});bar.max=Math.max(1,poll.total_votes);bar.value=option.votes;bar.setAttribute('aria-label',ui('tasks.pollResult',{option:option.text,count:option.votes,percent}));heading.append(text,count);copy.append(heading,bar);row.append(input,copy);list.append(row);}
            element('tasks-poll-summary').textContent=ui('tasks.pollTotal',{count:poll.total_votes});
            element('tasks-poll-message').textContent=retry?ui('tasks.pollUnconfirmed'):!isLoggedIn()?ui('tasks.pollSignIn'):'';
            const actions=element('tasks-poll-actions');actions.replaceChildren();
            /** @param {string} caption @param {()=>void} action @param {boolean} [primary] */const button=(caption,action,primary=false)=>{const node=document.createElement('button');node.type='button';node.className='btn-editor'+(primary?' btn-editor-primary':'');node.textContent=ui(caption);listen('poll',node,'click',action);actions.append(node);};
            if(retry)button('tasks.pollRetry',()=>void submitPollCommand(task.id,retry.action,retry.payload));
            if(poll.can_vote){button(poll.my_option_id===null?'tasks.pollVote':'tasks.pollChangeVote',()=>{const input=list.querySelector('input:checked');if(!(input instanceof window.HTMLInputElement)){toast(ui('tasks.pollChooseOption'),'err');return;}void submitPollCommand(task.id,'vote',{option_id:Number(input.value)});},true);if(poll.my_option_id!==null)button('tasks.pollWithdraw',()=>void submitPollCommand(task.id,'vote',{option_id:null}));}
            if(poll.can_manage)button(poll.closed?'tasks.pollReopen':'tasks.pollClose',()=>void submitPollCommand(task.id,'close',{closed:!poll.closed,expected_revision:task.revision}));
            paintBusy();
        }
        /** @param {number} taskId @param {'vote'|'close'} action @param {Readonly<Record<string,unknown>>} payload */
        async function submitPollCommand(taskId,action,payload){
            if(!canAccess()||!lifetime.current()||detailTask?.id!==taskId||!isLoggedIn()||writes.has('task:'+taskId)||detailLoading||detailRefreshing)return;
            const owner=generation;detailRefreshing=true;paintBusy();element('tasks-poll-message').textContent=ui('config.saving');
            const path=`/tasks/${taskId}/poll`+(action==='vote'?'/vote':'');
            try{await observe(mutate('task:'+taskId,path,action==='vote'?'PUT':'PATCH',payload),async result=>{
                if(result.success||result.code==='conflict')pollRetry=null;else pollRetry={taskId,action,payload:Object.freeze({...payload})};
                if(owner!==generation)return;
                if(!result.success)toast(result.error||ui('tasks.error'),'err');
                if(result.success||result.code==='conflict'){await renderTaskDetail();void loadTasks();}else if(detailTask)renderPoll(detailTask);
            });}finally{detailRefreshing=false;paintBusy();}
        }

        /** @param {number} taskId @param {Readonly<Record<string,unknown>>} changes @param {boolean} [retry] */
        async function changeTask(taskId, changes, retry=false) {
            if(!canAccess() || !lifetime.current()||detailTask?.id!==taskId||writes.has('task:'+taskId))return;
            if(metadataRetries.has(taskId) && !retry)return;
            const owner=generation;
            detailRefreshing=true;paintBusy();
            try{await observe(mutate('task:'+taskId,`/tasks/${taskId}`,'PATCH',{...changes,expected_revision:detailTask.revision}),async r=>{
                    if(!r.success)toast(r.error||ui('tasks.error'),'err');
                    if(r.success||r.code==='conflict')metadataRetries.delete(taskId);
                    else metadataRetries.set(taskId,Object.freeze({...changes}));
                    if(r.success)void loadTasks();
                    if(owner===generation && (r.success||r.code==='conflict')){await renderTaskDetail();}
                });}finally{detailRefreshing=false;paintBusy();}
        }
        /** @param {number} taskId @param {string} status */
        async function changeTaskStatus(taskId,status) {return changeTask(taskId,{status});}
        /** @param {number} taskId @param {string} category */
        async function changeTaskCategory(taskId,category) {return changeTask(taskId,{category});}

        /** @param {Readonly<Task>} task */
        function renderWorkspaceDetail(task){
            release('checklist');
            element('tasks-detail-hero-badges').innerHTML=`<span class="task-status-badge ${esc(task.status)}">${esc(taskStatusLabel(task.status))}</span><span class="task-priority-badge ${esc(task.priority||'normal')}">${esc(priorityLabel(task.priority))}</span>${taskCategoryChipHtml(task.category)}`;
            const labels=document.getElementById('tasks-detail-hero-labels');if(labels)labels.innerHTML=(task.labels||[]).map(label=>'<span class="task-label">'+esc(label)+'</span>').join('');
            element('tasks-detail-properties').innerHTML=`<dl class="v3-task-properties"><div><dt>${esc(ui('tasks.priority'))}</dt><dd>${esc(priorityLabel(task.priority))}</dd></div><div><dt>${esc(ui('tasks.labels'))}</dt><dd>${(task.labels||[]).map(label=>'<span class="task-label">'+esc(label)+'</span>').join(' ')||'—'}</dd></div><div><dt>${esc(ui('tasks.project'))}</dt><dd>${esc(ports.projectName)}</dd></div></dl>`;
            element('tasks-detail-assignee').innerHTML=assigneeHtml(task);
            element('tasks-detail-due').textContent=task.due_date||ui('tasks.notSet');
            control('tasks-detail-set-due').textContent=ui(task.due_date?'tasks.changeDue':'tasks.setDue');
            for(const id of ['tasks-detail-set-due','tasks-detail-add-checklist'])element(id).hidden=!isLoggedIn();
            const progress=Math.min(100,Math.max(0,Number(task.progress)||0));
            element('tasks-detail-progress-value').textContent=progress+'%';
            /** @type {HTMLProgressElement} */(element('tasks-detail-progress-bar')).value=progress;
            element('tasks-detail-progress').style.setProperty('--task-progress',String(progress));
            element('tasks-composer-avatar').innerHTML=personMarkHtml(ports.currentUserName());
            const edit=document.getElementById('tasks-detail-edit-btn');if(edit)edit.style.display=isLoggedIn()?'':'none';
            const items=task.checklist||[],done=items.filter(item=>item.done).length;
            const summary=element('tasks-checklist-summary');summary.hidden=!items.length;
            summary.innerHTML=items.length?`<span>${esc(ui('tasks.checklistCompletion',{done,total:items.length}))}</span><progress max="${items.length}" value="${done}" aria-label="${esc(ui('tasks.checklistCompletion',{done,total:items.length}))}"></progress><strong>${Math.round(done/items.length*100)}%</strong>`:'';
            const list=element('tasks-detail-checklist');list.replaceChildren();
            if(!task.checklist?.length){list.textContent=ui('tasks.noChecklistItems');return;}
            for(const item of task.checklist){const label=document.createElement('label'),checkbox=document.createElement('input'),caption=document.createElement('span');label.className='v3-task-check';checkbox.type='checkbox';checkbox.checked=item.done;checkbox.disabled=!isLoggedIn()||writes.has('task:'+task.id)||detailRefreshing||detailLoading;caption.textContent=item.text;
                listen('checklist',checkbox,'change',()=>void changeTask(task.id,{checklist:(task.checklist||[]).map(value=>value.id===item.id?{...value,done:checkbox.checked}:{...value})}));label.append(checkbox,caption);list.append(label);}
        }

        const activityLabels=/** @type {Record<string,string>} */ ({title:'tasks.title',body:'tasks.body',status:'projects.sortStatus',category:'tasks.category',assigned_to:'tasks.assignee',assign_everyone:'tasks.everyoneAssignment',priority:'tasks.priority',due_date:'tasks.due',labels:'tasks.labels',progress:'projects.sortProgress',checklist:'tasks.checklist',attachment:'tasks.attachment',comment_id:'tasks.reply',poll_closed:'tasks.pollClosed'});
        /** @type {Set<() => void>} */const activityPanels=new Set();
        /** @param {string} key */ function activityLabel(key){return activityLabels[key]?ui(activityLabels[key]):key;}
        /** @param {unknown} value */ function activityValue(value){
            if(value===null)return ui('tasks.notSet');
            if(typeof value==='boolean')return ui(value?'tasks.historyYes':'tasks.historyNo');
            if(typeof value==='string')return value||ui('tasks.historyEmptyValue');
            return JSON.stringify(value,null,2)??'';
        }
        function paintActivityDates(){
            element('tasks-activity-date-caption').textContent=activityFrom||activityTo?ui('tasks.historyFilteredDates'):ui('tasks.historyAllDates');
            element('tasks-activity-date-error').textContent='';
        }
        /** @param {string} value @param {boolean} end */ function activityDateBound(value,end){
            const parsed=new Date(value+'T00:00:00');if(end)parsed.setDate(parsed.getDate()+1);
            const result=parsed.toISOString().replace('.000Z','Z');
            if(!/^[0-9]{4}-/.test(result))throw new Error('Date is outside the supported range');
            return result;
        }
        function applyActivityDates(){
            const from=field('tasks-activity-from').value,to=field('tasks-activity-to').value;
            try{
                if(from&&to&&from>to)throw new Error('Reversed dates');
                if(from)activityDateBound(from,false);if(to)activityDateBound(to,true);
            }catch{element('tasks-activity-date-error').textContent=ui('tasks.historyInvalidDates');return;}
            activityFrom=from;activityTo=to;paintActivityDates();
            const dates=/** @type {HTMLDetailsElement} */ (element('tasks-activity-dates'));dates.open=false;dates.querySelector('summary')?.focus();refreshActivity();
        }
        function clearActivityRows(){
            release('activity');element('tasks-activity-list').replaceChildren();element('tasks-activity-list').setAttribute('aria-busy','true');
            element('tasks-activity-status').textContent=ui('tasks.historyLoading');element('tasks-activity-range').textContent='';element('tasks-activity-page').textContent='';
            for(const id of ['first','prev','next','last','refresh'])control('tasks-activity-'+id).disabled=true;
        }
        /** @param {typeof detailTabs[number]} name @param {boolean} [load] */
        function selectDetailTab(name,load=true){
            const previous=element('tasks-detail-panel-'+detailTab),restoreFocus=previous.contains(document.activeElement);
            if(detailTab!==name){++detailInteractionEpoch;media.suspend();}
            if(detailTab==='history'&&name!=='history'){
                cancelActivitySearch();++activityRequest;
                for(const close of activityPanels)close();
            }
            detailTab=name;
            for(const value of detailTabs){const selected=value===name,tab=element('tasks-detail-tab-'+value);tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;element('tasks-detail-panel-'+value).hidden=!selected;}
            if(restoreFocus)element('tasks-detail-tab-'+name).focus({preventScroll:true});
            if(load&&name==='history'&&_currentTaskId)void loadTaskActivity(_currentTaskId);
        }
        function refreshActivity(){cancelActivitySearch();activityOffset='last';if(_currentTaskId)void loadTaskActivity(_currentTaskId);}
        /** @param {Readonly<import('../docs/editor-tasks.d.ts').TaskActivity>} entry */
        function activityRow(entry){
            const row=document.createElement('tr');row.className='v3-task-activity';row.dataset.activityId=String(entry.id);
            const user=document.createElement('td'),name=document.createElement('span'),avatar=document.createElement('span');user.className='v3-task-history-user';
            name.textContent=entry.username||ui('shell.guest');avatar.className='v3-task-history-avatar';avatar.setAttribute('aria-hidden','true');
            avatar.textContent=Array.from(name.textContent.trim()).slice(0,2).join('').toLocaleUpperCase();user.append(avatar,name);
            const action=document.createElement('td'),chip=document.createElement('span'),key=/** @type {Record<string,string>} */ ({created:'tasks.createdTheTask',updated:'tasks.updatedTheTask',replied:'tasks.replied'})[entry.action];
            action.className='v3-task-history-action';chip.className='v3-task-history-chip '+(['created','updated','replied'].includes(entry.action)?entry.action:'');chip.textContent=key?ui(key):entry.action;action.append(chip);
            const content=document.createElement('td');content.className='v3-task-history-summary';
            const changes=Object.entries(entry.changes).filter(([,value])=>Object.hasOwn(value,'before')||Object.hasOwn(value,'after'));
            for(const [fieldName,value] of changes){const item=document.createElement('span'),label=activityLabel(fieldName);
                item.textContent=fieldName==='comment_id'&&Number.isSafeInteger(value.after)?label+' #'+String(value.after):label;
                if(fieldName==='title'&&typeof value.after==='string')item.textContent=label+': '+value.after;
                content.append(item);
            }
            if(!changes.length)content.textContent=ui('tasks.activityReceipt');
            const date=document.createElement('td'),time=document.createElement('time');date.className='v3-task-history-time';time.dateTime=entry.created_at.replace(' ','T')+'Z';time.textContent=fmtDate(entry.created_at);date.append(time);
            const more=document.createElement('td');more.className='v3-task-history-more';
            if(changes.length){
                const popup=document.createElement('details'),summary=document.createElement('summary'),panel=document.createElement('div');popup.className='v3-task-history-details';summary.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>';summary.setAttribute('aria-label',ui('tasks.historyShowChanges'));panel.className='v3-task-history-change-panel';panel.id='task-history-change-'+entry.id;panel.setAttribute('popover','manual');panel.setAttribute('role','region');summary.setAttribute('aria-controls',panel.id);summary.setAttribute('aria-expanded','false');
                const heading=document.createElement('strong');heading.id=panel.id+'-heading';heading.textContent=ui('tasks.historySavedChanges');panel.setAttribute('aria-labelledby',heading.id);panel.append(heading);
                for(const [fieldName,value] of changes){
                    const block=document.createElement('section'),title=document.createElement('h4');title.textContent=activityLabel(fieldName);block.append(title);
                    for(const side of /** @type {Array<'before'|'after'>} */ (['before','after']))if(Object.hasOwn(value,side)){
                        const label=document.createElement('span'),text=document.createElement('pre');label.textContent=ui('tasks.history'+(side==='before'?'Before':'After'));text.textContent=activityValue(value[side]);block.append(label,text);
                    }
                    if(fieldName==='body'){const hint=document.createElement('small');hint.textContent=ui('tasks.historyBodyPreview');block.append(hint);}
                    if(fieldName==='comment_id'){const hint=document.createElement('small');hint.textContent=ui('tasks.historyReplyReference');block.append(hint);}
                    panel.append(block);
                }
                popup.append(summary,panel);more.append(popup);
                /** @type {Array<() => void>} */let openListeners=[];
                const close=()=>{for(const off of openListeners)off();openListeners=[];if(panel.matches(':popover-open'))panel.hidePopover();popup.open=false;summary.setAttribute('aria-expanded','false');};activityPanels.add(close);
                const owned=listeners.get('activity')||[];owned.push(lifetime.own(()=>{close();activityPanels.delete(close);}));listeners.set('activity',owned);
                const positionPanel=()=>{
                    const viewport=window.visualViewport,leftEdge=(viewport?.offsetLeft||0)+8,topEdge=(viewport?.offsetTop||0)+8;
                    const width=viewport?.width||window.innerWidth,height=viewport?.height||window.innerHeight;
                    panel.style.width=Math.max(0,Math.min(400,width-16))+'px';panel.style.maxHeight=Math.max(0,Math.min(480,height*.6,height-16))+'px';panel.style.right=panel.style.bottom='auto';
                    const anchor=summary.getBoundingClientRect(),bounds=panel.getBoundingClientRect(),rightEdge=leftEdge+width-16,bottomEdge=topEdge+height-16;
                    panel.style.left=Math.max(leftEdge,Math.min(anchor.right-bounds.width,rightEdge-bounds.width))+'px';
                    const below=anchor.bottom+6,above=anchor.top-bounds.height-6,preferred=below+bounds.height<=bottomEdge?below:above>=topEdge?above:below;
                    panel.style.top=Math.max(topEdge,Math.min(preferred,bottomEdge-bounds.height))+'px';
                };
                /** @param {EventTarget} target @param {string} type @param {(event:Event)=>void} action @param {boolean} [capture] */
                const listenWhileOpen=(target,type,action,capture=false)=>{openListeners.push(lifetime.listen(target,type,event=>{if(lifetime.current())action(event);},capture));};
                const open=()=>{
                    if(!lifetime.current()||!popup.isConnected)return;
                    for(const dismiss of activityPanels)if(dismiss!==close)dismiss();
                    popup.open=true;
                    if(!panel.matches(':popover-open')){
                        panel.showPopover();
                        listenWhileOpen(document,'pointerdown',event=>{if(event.target instanceof window.Node&&!popup.contains(event.target))close();},true);
                        listenWhileOpen(document,'keydown',event=>{if(event instanceof window.KeyboardEvent&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close();summary.focus({preventScroll:true});}},true);
                        // A scroll that brought the trigger into view may be delivered after opening.
                        const {scrollX,scrollY}=window;
                        listenWhileOpen(document,'scroll',event=>{
                            if(event.target===document&&window.scrollX===scrollX&&window.scrollY===scrollY)return;
                            if(!(event.target instanceof window.Node)||!panel.contains(event.target))close();
                        },true);
                        listenWhileOpen(window,'resize',close);
                        if(window.visualViewport){listenWhileOpen(window.visualViewport,'resize',close);listenWhileOpen(window.visualViewport,'scroll',close);}
                    }
                    positionPanel();summary.setAttribute('aria-expanded','true');
                };
                listen('activity',summary,'click',event=>{event.preventDefault();if(popup.open)close();else open();});
                listen('activity',popup,'toggle',()=>{if(popup.open)open();else close();});
            }
            row.append(user,action,content,date,more);return row;
        }
        /** @param {number} taskId @param {number|'last'} [offset] */
        async function loadTaskActivity(taskId,offset=activityOffset){
            if(!canAccess() || !lifetime.current()||_currentTaskId!==taskId||detailTab!=='history')return;
            cancelActivitySearch();activityOffset=offset;const current=lifetime.ticket(),owner=generation,request=++activityRequest;clearActivityRows();
            const query=new URLSearchParams({limit:String(activityLimit),offset:String(offset)});
            if(activitySearch.trim())query.set('q',activitySearch.trim());if(activityUser)query.set('user_id',activityUser);
            if(activityFrom)query.set('since',activityDateBound(activityFrom,false));if(activityTo)query.set('until',activityDateBound(activityTo,true));
            const result=await api(`/tasks/${taskId}/activity?`+query);
            if(!current()||owner!==generation||request!==activityRequest||_currentTaskId!==taskId)return;
            const list=element('tasks-activity-list');list.setAttribute('aria-busy','false');control('tasks-activity-refresh').disabled=false;
            if(!result.success||!Array.isArray(result.activity)||!Array.isArray(result.authors)||!Number.isSafeInteger(result.total)||!Number.isSafeInteger(result.offset)||result.limit!==activityLimit){
                element('tasks-activity-status').textContent=result.error||ui('tasks.activityFailed');control('tasks-activity-refresh').setAttribute('aria-label',ui('tasks.retry'));return;
            }
            control('tasks-activity-refresh').setAttribute('aria-label',ui('tasks.historyRefresh'));
            const users=/** @type {HTMLSelectElement} */ (field('tasks-activity-user')),all=document.createElement('option');all.value='';all.textContent=ui('tasks.historyAllUsers');users.replaceChildren(all);
            for(const author of result.authors){const option=document.createElement('option');option.value=author.user_id===null?'anonymous':String(author.user_id);option.textContent=author.user_id===null?ui('tasks.historyAnonymous'):(author.username||String(author.user_id));users.append(option);}
            if(activityUser&&!Array.from(users.options).some(option=>option.value===activityUser)){const missing=document.createElement('option');missing.value=activityUser;missing.textContent=ui('tasks.historyUnavailableUser')+' #'+activityUser;users.append(missing);}
            users.value=activityUser;for(const entry of result.activity)list.append(activityRow(entry));
            const filtered=Boolean(activitySearch.trim()||activityUser||activityFrom||activityTo);
            element('tasks-activity-status').textContent=result.activity.length?'':ui(filtered?'tasks.historyNoMatches':'tasks.noActivity');
            const total=/** @type {number} */ (result.total),actual=/** @type {number} */ (result.offset),last=Math.max(0,Math.floor((total-1)/activityLimit)*activityLimit);activityActual=actual;
            element('tasks-activity-range').textContent=window.ScriptNekoWorkspaceI18n.text('tasks.historyRange',{from:total?actual+1:0,to:actual+result.activity.length,total});
            element('tasks-activity-page').textContent=String(Math.floor(actual/activityLimit)+1);
            for(const id of ['first','prev'])control('tasks-activity-'+id).disabled=actual===0;
            for(const id of ['next','last'])control('tasks-activity-'+id).disabled=actual>=last;
        }

        /** @param {Readonly<Task>} task */
        function renderPostResources(task){
            release('post-root');
            renderPostReactions(element('tasks-root-reactions'),task.id,null,task.reactions||[],'post-root');
            const files=task.attachments||[],graphics=task.graphic_links||[],count=files.length+graphics.length,root=element('tasks-root-attachments'),heading=element('tasks-root-attachments-heading');
            heading.hidden=!count;
            const caption=document.createElement('span');caption.textContent=ui('tasks.postAttachmentCount',{count});
            const mark=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS('http://www.w3.org/2000/svg','path');
            mark.setAttribute('viewBox','0 0 24 24');mark.setAttribute('aria-hidden','true');mark.setAttribute('fill','none');mark.setAttribute('stroke','currentColor');mark.setAttribute('stroke-width','1.7');mark.setAttribute('stroke-linecap','round');mark.setAttribute('stroke-linejoin','round');
            path.setAttribute('d','m8 15 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7l10-10a2 2 0 0 1 3 3L6 17');mark.append(path);heading.replaceChildren(mark,caption);
            const archive=/** @type {HTMLAnchorElement} */(element('tasks-root-attachments-download'));
            archive.hidden=!count;archive.href=ports.attachmentArchiveUrl(task.id);archive.download='';
            const section=root.closest('.v3-task-post-attachments');if(section instanceof window.HTMLElement)section.hidden=!count;
            const signature=JSON.stringify([document.documentElement.lang,task.id,files,graphics]);
            if(postResourceSignature!==signature){
                release('post-root-media');postResourceSignature=signature;
                media.attachments(root,task.id,files,'post-root-media',identity=>void deleteTaskAttachment(task.id,identity));
                media.graphics(root,graphics,'post-root-media');
            }
        }
        // The detail DTO contains root files only. This bounded projection includes
        // every reply, independently of the selected comments page.
        /** @param {number} taskId */
        async function loadTaskAttachments(taskId){
            if(!canAccess()||!lifetime.current()||_currentTaskId!==taskId)return;
            const current=lifetime.ticket(),owner=generation,request=++attachmentsRequest;
            const panel=element('tasks-detail-panel-attachments'),status=element('tasks-attachments-status');
            panel.setAttribute('aria-busy','true');control('tasks-attachments-refresh').disabled=true;status.textContent=ui('tasks.loading');
            /** @type {Result} */let result;
            try{result=await api(`/tasks/${taskId}/attachments`);}catch{result={success:false};}
            if(!current()||owner!==generation||request!==attachmentsRequest||_currentTaskId!==taskId)return;
            panel.setAttribute('aria-busy','false');control('tasks-attachments-refresh').disabled=false;
            const files=result.attachments;
            if(!result.success||!Array.isArray(files)||files.length>20||new Set(files.map(file=>file.id)).size!==files.length||files.some(file=>file.task_id!==taskId||!Number.isSafeInteger(file.id)||file.id<=0||typeof file.filename!=='string'||(file.comment_id!==null&&(!Number.isSafeInteger(file.comment_id)||file.comment_id<=0)))){
                status.textContent=result.error||ui('tasks.attachmentsFailed');return;
            }
            taskAttachments=Object.freeze(files.map(file=>Object.freeze({...file})));
            taskGraphicLinks=Object.freeze((result.graphic_links||[]).map(link=>Object.freeze({...link,media:Object.freeze({...link.media})})));
            if(detailTask?.id===taskId&&JSON.stringify(detailTask.graphic_links||[])!==JSON.stringify(taskGraphicLinks)){
                detailTask=Object.freeze({...detailTask,graphic_links:taskGraphicLinks});renderPostResources(detailTask);renderTaskLinks(detailTask);
            }
            renderTaskAttachments(taskId);
        }
        /** @param {number} taskId */
        function renderTaskAttachments(taskId){
            if(!taskAttachments||_currentTaskId!==taskId)return;
            const signature=JSON.stringify([document.documentElement.lang,taskId,taskAttachments,taskGraphicLinks]);
            if(taskAttachmentSignature===signature)return;
            taskAttachmentSignature=signature;
            release('task-attachments');
            const count=taskAttachments.length+taskGraphicLinks.length;
            const badge=element('tasks-detail-attachment-count');badge.hidden=false;badge.textContent=String(count);
            element('tasks-attachments-status').textContent=count?'':ui('tasks.attachmentsEmpty');
            const replies=element('tasks-reply-attachments');replies.replaceChildren();
            const rootFiles=taskAttachments.filter(file=>file.comment_id===null);
            if(rootFiles.length||taskGraphicLinks.length){
                const group=document.createElement('section'),heading=document.createElement('h4'),tiles=document.createElement('div');
                group.className='v3-task-attachment-group';group.dataset.taskPost='root';heading.textContent=ui('tasks.rootPost');
                group.append(heading,tiles);replies.append(group);
                media.attachments(tiles,taskId,rootFiles,'task-attachments',identity=>void deleteTaskAttachment(taskId,identity));
                media.graphics(tiles,taskGraphicLinks,'task-attachments');
            }
            /** @type {Map<number,Array<Readonly<import('../docs/editor-tasks.d.ts').TaskAttachment>>>} */const groups=new Map();
            for(const file of taskAttachments){if(file.comment_id===null)continue;const group=groups.get(file.comment_id)||[];group.push(file);groups.set(file.comment_id,group);}
            for(const [commentId,files] of groups){
                const group=document.createElement('section'),heading=document.createElement('h4'),button=document.createElement('button'),tiles=document.createElement('div');
                group.className='v3-task-attachment-group';button.type='button';button.className='v3-task-inline-action';
                button.textContent=ui('tasks.replyFiles',{id:commentId,author:files[0].username||ui('shell.guest')});
                listen('task-attachments',button,'click',()=>{selectDetailTab('discussion');void loadTaskComments(taskId,{around:commentId},{scroll:true});});
                heading.append(button);group.append(heading,tiles);replies.append(group);
                media.attachments(tiles,taskId,files,'task-attachments',identity=>void deleteTaskAttachment(taskId,identity));
            }
            paintBusy();
        }
        /** @param {Readonly<Task>} task */
        function renderTaskLinks(task){
            release('task-links');const list=element('tasks-detail-links');list.replaceChildren();
            /** @param {string} caption @param {()=>void} action */const link=(caption,action)=>{const button=document.createElement('button');button.type='button';button.className='v3-task-linked-item';button.textContent=caption;listen('task-links',button,'click',action);list.append(button);};
            if(task.file_key){
                const label=taskContextLabel(task.file_key,task.unit_id);
                if(task.entry_id!=null)link(label,()=>gotoTaskContext(task.file_key,task.entry_id));
                else {const labelNode=document.createElement('p');labelNode.textContent=label;list.append(labelNode);}
            }
            const references=new Set(Array.from((task.body||'').matchAll(/#(\d+)/g),match=>Number(match[1])).filter(id=>Number.isSafeInteger(id)&&id>0&&id!==task.entry_id));
            for(const id of references)link(ui('tasks.gotoEntry',{id}),()=>void gotoTaskBodyRef(id));
            const graphics=task.graphic_links;
            for(const graphic of graphics||[]){
                if(!graphic||!/^[a-f0-9]{32}$/.test(graphic.graphic_id)||typeof graphic.name!=='string'||
                    !(graphic.version_id===null||/^[a-f0-9]{32}$/.test(graphic.version_id)))continue;
                link(t('graphics.title')+' · '+graphic.name,()=>{
                    const destination=new URL(window.location.href),hash=new URLSearchParams(destination.hash.slice(1));
                    hash.set('tab','graphics');hash.set('graphic',graphic.graphic_id);hash.delete('task');
                    if(graphic.version_id)hash.set('version',graphic.version_id);else hash.delete('version');
                    destination.hash=hash.toString();window.history.pushState(null,'',destination);
                    document.dispatchEvent(new window.CustomEvent('v3:show-tab',{detail:{tab:'graphics',history:false}}));
                });
            }
            if(!list.childElementCount)list.textContent=ui('tasks.noLinks');
        }
        /** @param {HTMLElement} container @param {number} taskId @param {number|null} commentId @param {ReadonlyArray<Readonly<import('../docs/editor-tasks.d.ts').TaskReaction>>} reactions @param {string} group */
        function renderPostReactions(container,taskId,commentId,reactions,group){
            const path=`/tasks/${taskId}`+(commentId===null?'':`/comments/${commentId}`)+'/reactions';
            media.reactions(container,reactions,group,{canReact:isLoggedIn(),busy:writes.has('task:'+taskId)||detailLoading||detailRefreshing,
                change:reaction=>void changePostReaction(taskId,commentId,reaction),
                users:async(reaction,offset)=>{
                    const current=lifetime.ticket(),owner=generation;
                    const query=new URLSearchParams({reaction,offset:String(offset),limit:'50'}),result=await api(path+'?'+query);
                    if(!current()||owner!==generation||_currentTaskId!==taskId||!result.success||!Array.isArray(result.users)||result.total===undefined||result.offset===undefined||result.limit===undefined)return {success:false,users:[],total:0,offset,limit:50};
                    return {success:true,users:result.users,total:result.total,offset:result.offset,limit:result.limit};
                }});
        }
        /** @param {number} taskId @param {number|null} commentId @param {string|null} reaction */
        async function changePostReaction(taskId,commentId,reaction){
            if(!canAccess()||!lifetime.current()||!isLoggedIn()||_currentTaskId!==taskId||writes.has('task:'+taskId))return;
            const owner=generation,path=`/tasks/${taskId}`+(commentId===null?'':`/comments/${commentId}`)+'/reactions';
            // Disabling the submitted control can blur it before the receipt arrives.
            const focused=document.activeElement instanceof window.HTMLElement&&document.activeElement.hasAttribute('data-reaction-primary');
            await observe(mutate('task:'+taskId,path,'POST',{reaction}),async result=>{
                if(!result.success){toast(result.error||ui('tasks.reactionSaveFailed'),'err');return;}
                if(owner!==generation||_currentTaskId!==taskId)return;
                if(commentId===null)await renderTaskDetail();else await loadTaskComments(taskId);
                if(owner!==generation||_currentTaskId!==taskId||!focused||document.activeElement!==document.body)return;
                const host=commentId===null?element('tasks-root-reactions'):element('tasks-comments-list').querySelector(`[data-reply-id="${commentId}"] .sn-post-reactions`);
                const target=host?.querySelector('[data-reaction-primary]');if(target instanceof window.HTMLElement)target.focus({preventScroll:true});
            });
        }
        /** @param {number} taskId @param {number} identity */
        async function deleteTaskAttachment(taskId,identity){
            // Each file has its own permissions. The root post can still refresh
            // while the combined attachment list is unavailable.
            const onPost=detailTask?.attachments?.some(file=>file.id===identity);
            const allowed=()=>canAccess() && activeView() && isLoggedIn() && _currentTaskId===taskId &&
                detailTask?.id===taskId && !writes.has('task:'+taskId) &&
                (!onPost || detailTask.attachments?.some(file=>file.id===identity && file.can_delete)) &&
                (taskAttachments===null || taskAttachments.some(file=>file.id===identity && file.can_delete));
            if(!allowed())return;
            const owner=generation,navigation=navigationEpoch,current=lifetime.ticket();
            if(!await ports.confirm(ui('tasks.deleteAttachmentConfirm')) || !current() || owner!==generation ||
                navigation!==navigationEpoch || !allowed())return;
            await observe(mutate('task:'+taskId,`/tasks/${taskId}/attachments/${identity}`,'DELETE',{}),async result=>{
                if(!result.success)toast(result.error||ui('tasks.deleteAttachmentFailed'),'err');
                if(owner===generation&&_currentTaskId===taskId&&result.success)await renderTaskDetail();
            });
        }

        /** @param {Readonly<Task>} task */
        function canDeleteTask(task) {
            return canAccess() && activeView() && isLoggedIn() && _currentTaskId === task.id &&
                detailTask?.id === task.id && detailTask.revision === task.revision &&
                detailTask.can_delete && !writes.has('task:'+task.id);
        }

        async function deleteCurrentTask() {
            const task=detailTask;
            if(!task || detailLoading || detailRefreshing || !canDeleteTask(task))return;
            const owner=generation, navigation=navigationEpoch, current=lifetime.ticket();
            // A background read can replace the object during confirmation.
            // The same revision in the same visit still describes the user's choice.
            if(!await ports.confirm(task.title+'\n\n'+t('editor.tasksDeleteConfirm'),{title:ui('tasks.deleteTask'),confirmLabel:ui('tasks.deleteTask'),tone:'danger'}) || !current() || owner!==generation ||
                navigation!==navigationEpoch || !canDeleteTask(task))return;
            await observe(mutate('task:'+task.id,`/tasks/${task.id}`,'DELETE',{expected_revision:task.revision}),async r=>{
                if(r.success){forgetReplyDraft(task.id);toast(t('editor.tasksDeleted'),'ok');if(owner===generation)closeTaskDetail();else void loadTasks();}
                else {toast(r.error||ui('tasks.error'),'err');if(owner===generation&&r.code==='conflict')await renderTaskDetail();}
            });
        }

        /** @param {number} taskId @param {Selection} [selection] @param {{scroll?:boolean|(()=>boolean)}} [options] */
        async function loadTaskComments(taskId, selection = commentsSelection, options = {}) {
            if (!canAccess() || !lifetime.current() || _currentTaskId !== taskId) return;
            const request = ++commentsRequest;
            const reading = {request, promise:readTaskComments(taskId, request, selection, options)};
            commentsRead = reading;
            try { await reading.promise; }
            finally { if (commentsRead === reading) commentsRead = null; }
        }

        /** @param {number} taskId @param {number} request @param {Selection} selection @param {{scroll?:boolean|(()=>boolean)}} options */
        async function readTaskComments(taskId, request, selection, {scroll = false}) {
            commentsSelection = selection;
            const current=lifetime.ticket(), owner = generation;
            const list = element('tasks-comments-list');
            const focused = commentsNav.contains(document.activeElement) ? (document.activeElement instanceof window.HTMLElement ? document.activeElement.dataset.replyPage : null) : null;
            list.setAttribute('aria-busy', 'true');
            const status = commentsNav.querySelector('[role="status"]');
            if (status) status.textContent = t('diagnostics.loading');
            commentsNav.querySelectorAll('button').forEach(button => button.disabled = true);
            const query = new URLSearchParams({limit:String(COMMENTS_PER_PAGE)});
            for(const [key,value] of Object.entries(selection))query.set(key,String(value));
            const r = await api(`/tasks/${taskId}/comments?${query}`);
            if (!current() || owner !== generation || request !== commentsRequest || _currentTaskId !== taskId) return;
            list.setAttribute('aria-busy', 'false');
            const form = field('tasks-comment-input').closest('.comment-form');
            if (form instanceof window.HTMLElement) form.style.display = isLoggedIn() ? '' : 'none';
            const restoreFocus = focused && (document.activeElement === document.body || commentsNav.contains(document.activeElement));
            release('replies');
            commentsNav.replaceChildren();
            commentsNav.hidden=true;
            commentsNav.setAttribute('aria-label', t('tasks.replyPages'));
            /** @param {string} key @param {string} label @param {Selection} next @param {boolean} [disabled] */
            const button = (key, label, next, disabled = false) => {
                const el = document.createElement('button'); el.type = 'button'; el.className = 'tasks-page-btn';
                el.dataset.replyPage = key; el.textContent = label; el.title = t('tasks.' + key); el.setAttribute('aria-label', el.title);
                el.disabled = disabled; listen('replies',el,'click',()=>void loadTaskComments(taskId,next,{scroll:true}));
                commentsNav.append(el); return el;
            };
            if (!r.success || !r.comments || r.total===undefined || r.offset===undefined || !r.limit) {
                list.textContent = r.error || t('tasks.repliesFailed');
                commentsNav.hidden=false;
                const retry = button('retryReplies', t('tasks.retryReplies'), selection);
                if (restoreFocus) retry.focus({preventScroll:true});
                return;
            }
            // Keep a stable older page; only explicit latest navigation follows the tail.
            commentsSelection = selection.offset === 'last' ? {offset:'last'} : {offset:r.offset};
            const last = Math.max(0, Math.floor((r.total - 1) / r.limit) * r.limit);
            if (r.total > r.limit) {
                commentsNav.hidden=false;
                button('first', '«', {offset:0}, r.offset === 0);
                button('previous', '‹', {offset:Math.max(0,r.offset - r.limit)}, r.offset === 0);
                const range=document.createElement('span');range.setAttribute('role','status');
                range.textContent=ui('tasks.linkedRange',{start:r.offset+1,end:r.offset+r.comments.length,total:r.total});commentsNav.append(range);
                button('next', '›', {offset:Math.min(last,r.offset + r.limit)}, r.offset >= last);
                button('last', '»', {offset:'last'}, r.offset >= last && commentsSelection.offset === 'last');
            }
            if (!r.comments.length) list.innerHTML = `<p class="tasks-empty">${esc(t('editor.tasksNoComments'))}</p>`;
            else list.innerHTML = r.comments.map(c => `
                <article class="comment-card v3-task-reply" data-reply-id="${c.id}" tabindex="-1">${personMarkHtml(c.username)}<div class="v3-task-reply-body">
                    <div><span class="comment-author">${esc(c.username || '?')}</span>
                    <span class="comment-time"> · ${fmtDate(c.created_at)}</span></div>
                    <div class="comment-body" tabindex="0">${linkTaskBodyRefs(c.body)}</div><div class="sn-post-attachments" data-reply-attachments="${c.id}"></div><div class="sn-post-reactions" data-reply-reactions="${c.id}"></div>
                </div></article>
            `).join('');
            for(const body of list.querySelectorAll('.comment-body'))if(body instanceof window.HTMLElement)void references.enhance(body,{current:()=>current()&&owner===generation&&request===commentsRequest});
            for(const comment of r.comments){
                const attachments=list.querySelector(`[data-reply-attachments="${comment.id}"]`),reactions=list.querySelector(`[data-reply-reactions="${comment.id}"]`);
                if(attachments instanceof window.HTMLElement)media.attachments(attachments,taskId,comment.attachments||[],'replies',identity=>void deleteTaskAttachment(taskId,identity));
                if(reactions instanceof window.HTMLElement)renderPostReactions(reactions,taskId,comment.id,comment.reactions||[],'replies');
            }
            if (restoreFocus) {
                const target = commentsNav.querySelector(`[data-reply-page="${focused}"]:not(:disabled)`)
                    || commentsNav.querySelector('button:not(:disabled)');
                if(target instanceof window.HTMLElement)target.focus({preventScroll:true});
                else element('tasks-detail-tab-discussion').focus({preventScroll:true});
            }
            if (activeView() && detailTab==='discussion' && (typeof scroll==='function' ? scroll() : scroll)) {
                const target = selection.around ? list.querySelector(`[data-reply-id="${selection.around}"]`) : list.querySelector('[data-reply-id]');
                (target || list).scrollIntoView({block:'start'});
                if (selection.around && target instanceof window.HTMLElement) target.focus({preventScroll:true});
            }
        }

        async function postTaskComment() {
            if(!canAccess() || !lifetime.current()||!detailTask||!_currentTaskId||writes.has('task:'+_currentTaskId))return;
            const owner=generation, taskId=_currentTaskId, inp=field('tasks-comment-input'),text=inp.value.trim();
            const navigation=navigationEpoch,intent=detailInteractionEpoch;
            const files=replyMedia.files;if(!text&&!files.length)return;
            const sent=rememberReplyDraft();
            await observe(mutate('task:'+taskId,`/tasks/${taskId}/comments`,'POST',{text},files),async r=>{
                if(!r.success){toast(r.error||ui('tasks.error'),'err');return;}
                confirmReplyDraft(taskId,sent);
                if(owner===generation){
                    replyMedia.acknowledge(files);
                    if(r.comment_id)await loadTaskComments(taskId,{around:r.comment_id},{scroll:()=>navigation===navigationEpoch&&intent===detailInteractionEpoch&&!inp.value.trim()&&!replyMedia.files.length});
                    await Promise.all([loadTaskActivity(taskId),loadTaskAttachments(taskId)]);
                }
                await loadTasks();
            });
        }

        /** @param {string|null|undefined} file_key @param {number|null|undefined} entry_id */
        function gotoTaskContext(file_key, entry_id) {
            if(!canAccess() || !lifetime.current() || !file_key || entry_id==null)return;
            closeTasks();
            const current=lifetime.ticket(), owner=generation,navigation=navigationEpoch;
            void ports.navigate(file_key,entry_id,()=>current()&&owner===generation&&navigation===navigationEpoch);
        }

        function openTaskFromEntry() {
            if(!canAccess() || !lifetime.current())return;
            const context=ports.selectedContext();if(!context)return;
            ensureTasksTab();
            element('tasks-modal').style.display='flex';openNewTaskForm(context);
        }


        function suspend() {
            if(!lifetime.current())return;
            ++listRequest;++detailRequest;++commentsRequest;++activityRequest;++attachmentsRequest;++linkedRequest;linkedRead=null;cancelSearch();cancelActivitySearch();
            for(const group of [...listeners.keys()])release(group);
            postResourceSignature=taskAttachmentSignature='';
            media.suspend();references.close();newMedia.suspend();replyMedia.suspend();editMedia.suspend();lifetime.suspend();
        }
        function resume() {
            if(lifetime.current())return;
            lifetime.resume();if (!canAccess()) return;mount();paintBusy();renderTasksList();
            invalidateEntryTasks();
            for(const record of observations)void consume(record,lifetime.ticket());
            void loadTasks();if(_currentTaskId)void renderTaskDetail();
        }
        function dispose() {suspend();newMedia.dispose();replyMedia.dispose();editMedia.dispose();media.dispose();references.dispose();lifetime.dispose();observations.clear();replyDrafts.clear();linkedCache.clear();linkedContext=null;linkedPage=null;}
        mount();
        return Object.freeze({
            navigationReady:()=>!editBase&&element('tasks-new-view').style.display==='none'&&!field('tasks-comment-input').value.trim()&&!replyMedia.files.length&&!writes.size&&!metadataRetries.size,
            setTasksSearch,setTasksCategoryFilter,gotoTasksPage,setTasksStatusFilter,
            openTasks,closeTasks,showTasksListView,loadTasks,openNewTaskForm,closeNewTaskForm,submitNewTask,
            openTaskDetail,closeTaskDetail,deleteCurrentTask,postTaskComment,openTaskFromEntry,selectEntry,
            get currentId(){return _currentTaskId;},get generation(){return generation;},
            /** @param {string} event @param {Readonly<{task_id:number}>} data */
            onEvent:async(event,data)=>{
                if(!canAccess() || !lifetime.current())return;
                if(event==='task_deleted')forgetReplyDraft(data.task_id);
                invalidateEntryTasks();
                const current=lifetime.ticket(),owner=generation,observedComments=commentsRequest;
                await loadTasks();
                if(!current()||owner!==generation||_currentTaskId!==data.task_id)return;
                if(event==='task_comment_added'){
                    // A read started after this notice already covers it. An earlier
                    // read must first paint its selected page and apply its scroll.
                    const refreshReplies=async()=>{
                        if(commentsRead?.request===observedComments)await commentsRead.promise;
                        if(current()&&owner===generation&&_currentTaskId===data.task_id&&commentsRequest===observedComments)
                            await loadTaskComments(data.task_id);
                    };
                    await Promise.all([refreshReplies(),loadTaskAttachments(data.task_id),loadTaskActivity(data.task_id)]);
                } else if(event==='task_created' && detailTask?.id===data.task_id){
                    // The opening read already found this task. Its creation
                    // notice must not supersede the pending read-state receipt.
                    await readOpenedDetail(data.task_id);
                } else await renderTaskDetail();
            },suspend,resume,dispose
        });
    }
    Object.assign(root,{ScriptNekoTasks:create});
})(globalThis);
