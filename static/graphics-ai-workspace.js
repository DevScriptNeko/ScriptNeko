/* Graphics automation settings and consent. The shared AI team owns run history. */
/** @param {Window & typeof globalThis & import('../docs/graphics-ai-workspace').GraphicsAIRuntime} root */
(function(root){
 'use strict';
 /** @param {unknown} value @returns {value is Record<string,unknown>} */
 const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
 /** @param {unknown} value @returns {value is string} */
 const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
 /** @param {unknown} value @returns {value is string} */
 const revision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
 /** @param {unknown} value @param {number} min @param {number} max @returns {value is number} */
 const integer=(value,min,max)=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=min&&value<=max;
 /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAIRoleSettings} */
 const role=value=>object(value)&&typeof value.provider==='string'&&value.provider.length<=64&&typeof value.model==='string'&&typeof value.instruction==='string'&&value.model.length<=200&&value.instruction.length<=8000;
 /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAISettings} */
 const settings=value=>object(value)&&Object.keys(value).length===12&&typeof value.enabled==='boolean'&&['detect_only','localize'].includes(String(value.mode))&&role(value.detector)&&role(value.editor)&&role(value.quality)&&typeof value.tag_name==='string'&&value.tag_name.length<=80&&typeof value.min_confidence==='number'&&Number.isFinite(value.min_confidence)&&value.min_confidence>=0.5&&value.min_confidence<=1&&integer(value.max_assets,1,100)&&integer(value.max_calls,1,300)&&integer(value.token_budget,1,100000000)&&integer(value.max_image_jobs,0,100)&&value.preserve_dimensions===true;
 /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAIProvider} */
 const provider=value=>object(value)&&typeof value.id==='string'&&typeof value.name==='string'&&typeof value.model_default==='string'&&(value.model_editable===undefined||typeof value.model_editable==='boolean');
 /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAIConfiguration} */
 const configuration=value=>object(value)&&value.success===true&&id(value.project_id)&&revision(value.revision)&&settings(value.settings)&&typeof value.source_locale==='string'&&typeof value.target_locale==='string'&&typeof value.can_configure==='boolean'&&typeof value.can_start==='boolean'&&Array.isArray(value.providers)&&value.providers.every(provider)&&Array.isArray(value.image_editors)&&value.image_editors.every(provider);
 /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAIScope} */
 const scopeRecord=value=>{if(!object(value))return false;const filters=value.filters;return value.kind==='all'&&Object.keys(value).length===1||value.kind==='selected'&&Object.keys(value).length===2&&Array.isArray(value.graphic_ids)&&value.graphic_ids.length>0&&value.graphic_ids.length<=100&&value.graphic_ids.every(id)&&new Set(value.graphic_ids).size===value.graphic_ids.length||value.kind==='filtered'&&Object.keys(value).length===2&&object(filters)&&Object.keys(filters).every(key=>['q','status','tag_id','assigned_to','sort','archived'].includes(key)&&typeof filters[key]==='string'&&filters[key].length<=500);};
 /** @param {{api:import('../docs/graphics-ai-workspace').GraphicsAIAPI,storage:import('../docs/graphics-ai-workspace').GraphicsAIStorage,key:string,scope:string}} ports */
 function createCommandClient({api,storage,key,scope}){
  if(!/^\/api\/v1\/projects\/[a-f0-9]{32}\/ai-team\/graphics$/.test(scope))throw new Error('Canonical graphics AI project required');
  let working=false;
  /** @param {unknown} value @returns {value is import('../docs/graphics-ai-workspace').GraphicsAICommand} */
  const allowed=value=>object(value)&&Object.keys(value).length===3&&object(value.payload)&&id(value.payload.operation_id)&&(value.path===scope+'/config'&&value.method==='PATCH'&&Object.keys(value.payload).length===3&&revision(value.payload.revision)&&settings(value.payload.settings)||value.path===scope+'/runs'&&value.method==='POST'&&Object.keys(value.payload).length===4&&revision(value.payload.config_revision)&&scopeRecord(value.payload.scope)&&value.payload.confirm_cost===true);
  function pending(){const raw=storage.getItem(key);if(raw===null)return null;if(raw.length>131072)throw new Error('Invalid saved graphics AI command');let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid saved graphics AI command');}if(!allowed(value))throw new Error('Invalid saved graphics AI command');return value;}
  /** @param {import('../docs/graphics-ai-workspace').GraphicsAICommand} [desired] */
  async function run(desired){
   if(working)throw new Error('Graphics AI command already running');const saved=pending();if(saved&&desired)throw new Error('Resolve the saved graphics AI command first');
   const value=saved||desired;if(!allowed(value))throw new Error('Invalid graphics AI command');const encoded=JSON.stringify(value);if(encoded.length>131072)throw new Error('Graphics AI command too large');
   storage.setItem(key,encoded);const frozen=JSON.parse(encoded);working=true;
   try{const reply=await api.request(frozen.path,{method:frozen.method,json:frozen.payload});
    const valid=object(reply)&&reply.success===true&&reply.operation_id===frozen.payload.operation_id&&(frozen.method==='PATCH'?configuration(reply)&&reply.project_id===scope.split('/')[4]:object(reply.run)&&id(reply.run.id)&&reply.run.kind==='graphics');
    if(!valid)throw Object.assign(new Error('Invalid graphics AI receipt'),{uncertain:true});storage.removeItem(key);return /** @type {import('../docs/graphics-ai-workspace').GraphicsAIConfiguration|import('../docs/graphics-ai-workspace').GraphicsAIReceipt} */(/** @type {unknown} */(reply));
   }catch(error){if(object(error)&&error.uncertain===false)storage.removeItem(key);throw error;}finally{working=false;}
  }
  return Object.freeze({pending,busy:()=>working,run});
 }
 /** @param {import('../docs/graphics-ai-workspace').GraphicsAIPorts} ports @returns {import('../docs/graphics-ai-workspace').GraphicsAIPresenter} */
 function create({document,window:view,projectId,api,storage,storageKey,t,readScope}){
  if(!id(projectId))throw new Error('Canonical graphics AI project required');const base='/api/v1/projects/'+projectId+'/ai-team/graphics';
  const commands=createCommandClient({api,storage,key:storageKey,scope:base});
  /** @param {string} name */
  const element=name=>{const node=document.getElementById('graphics-ai-'+name);if(!node)throw new Error('Missing graphics AI element '+name);return node;};
  /** @param {string} name */
  const input=name=>/** @type {HTMLInputElement} */(element(name));
  /** @param {string} name */
  const select=name=>/** @type {HTMLSelectElement} */(element(name));
  /** @type {import('../docs/graphics-ai-workspace').GraphicsAIConfiguration|null} */let config=null;
  let active=false,disposed=false,dirty=false,generation=0,blocked=false,formVersion=0,statusKey='';
  /** @type {AbortController|null} */let reader=null;
  /** @type {Array<()=>void>} */const unlisten=[];
  /** @param {EventTarget} target @param {string} name @param {(event:Event)=>void} fn */
  function listen(target,name,fn){target.addEventListener(name,fn);unlisten.push(()=>target.removeEventListener(name,fn));}
  /** @param {string} key */const message=key=>{statusKey=key;element('status').textContent=t(key);};
  /** @param {unknown} error */const fail=error=>message(object(error)&&typeof error.code==='string'&&['conflict','forbidden','disabled','budget','scope','invalid'].includes(error.code)?'graphicsAI.error.'+error.code:'graphicsAI.failed');
  function pending(){try{return commands.pending();}catch{blocked=true;message('graphicsAI.invalidJournal');return null;}}
  function controls(){const locked=commands.busy()||!!pending()||blocked;/** @type {HTMLFieldSetElement} */(element('fields')).disabled=locked||!config?.can_configure;
   input('config-save').disabled=locked||!config?.can_configure||!dirty;input('reload').disabled=commands.busy();element('pending').hidden=!pending()&&!blocked;input('retry').disabled=commands.busy()||blocked;
   input('start').disabled=locked||dirty||!config?.can_start||!config.settings.enabled||!input('cost').checked;input('scope').disabled=locked||!config?.can_start;input('cost').disabled=locked||!config?.can_start;
   element('readonly').hidden=!!config?.can_configure&&!!config?.can_start;
   const localize=select('mode').value==='localize';input('images').min=localize?'1':'0';
   element('vision-hint').hidden=!config||config.providers.length>0;element('editor-hint').hidden=!config||!localize||config.image_editors.length>0;
   for(const name of /** @type {const} */(['detector','editor','quality'])){const required=input('enabled').checked&&(name==='detector'||localize);select(name+'-provider').required=required;input(name+'-model').required=required;if(name!=='detector'&&(required&&(!select(name+'-provider').value||!input(name+'-model').value)||name==='editor'&&config&&localize&&!config.image_editors.length))/** @type {HTMLDetailsElement} */(element(name+'-role')).open=true;}
  }
  /** @param {HTMLInputElement} field @param {string[]} [ids] */
  function suggestModels(field,ids){
      if(field.list){field.list.remove();field.removeAttribute('list');}
      if(!Array.isArray(ids)||!ids.length)return;
      const list=document.createElement('datalist');
      list.id=field.id+'-suggestions';
      for(const id of new Set(ids)){
          if(typeof id!=='string'||!id.trim()||id.length>200)continue;
          const option=document.createElement('option');option.value=id;list.append(option);
      }
      if(list.childElementCount){field.after(list);field.setAttribute('list',list.id);}
  }
  /** @param {import('../docs/graphics-ai-workspace').GraphicsAIRole} name @param {boolean} reset */
  function providerModel(name,reset){const current=(name==='editor'?config?.image_editors:config?.providers)?.find(item=>item.id===select(name+'-provider').value),model=input(name+'-model');if(reset)model.value=current?.model_default||'';model.readOnly=current?.model_editable===false;
    if(name!=='editor')suggestModels(model,model.readOnly?undefined:current?.model_suggestions);
  }
  function render(){if(!config)return;const value=config.settings;input('enabled').checked=value.enabled;select('mode').value=value.mode;
   for(const name of /** @type {const} */(['detector','editor','quality'])){const choices=name==='editor'?config.image_editors:config.providers;const field=select(name+'-provider');field.replaceChildren();const blank=document.createElement('option');blank.value='';blank.textContent=t('graphicsAI.chooseProvider');field.append(blank);
    for(const entry of choices){const option=document.createElement('option');option.value=entry.id;option.textContent=entry.name;field.append(option);}
    if(value[name].provider&&!choices.some(item=>item.id===value[name].provider)){const missing=document.createElement('option');missing.value=value[name].provider;missing.textContent=t('graphicsAI.unavailableProvider')+' · '+value[name].provider;field.append(missing);}
    field.value=value[name].provider;input(name+'-model').value=value[name].model;/** @type {HTMLTextAreaElement} */(element(name+'-instruction')).value=value[name].instruction;providerModel(name,false);
   }
   for(const [name,key] of /** @type {const} */([['tag','tag_name'],['confidence','min_confidence'],['assets','max_assets'],['calls','max_calls'],['tokens','token_budget'],['images','max_image_jobs']]))input(name).value=String(value[key]);
   element('localization-fields').hidden=value.mode!=='localize';dirty=false;input('cost').checked=false;controls();
   for(const name of /** @type {const} */(['editor','quality']))/** @type {HTMLDetailsElement} */(element(name+'-role')).open=!value[name].provider||!value[name].model||!(name==='editor'?config.image_editors:config.providers).length;
  }
  /** @returns {import('../docs/graphics-ai-workspace').GraphicsAISettings} */
  function formSettings(){
   /** @param {import('../docs/graphics-ai-workspace').GraphicsAIRole} name */
   const readRole=name=>({provider:select(name+'-provider').value,model:input(name+'-model').value.trim(),instruction:/** @type {HTMLTextAreaElement} */(element(name+'-instruction')).value});
   const result={enabled:input('enabled').checked,mode:/** @type {import('../docs/graphics-ai-workspace').GraphicsAIMode} */(select('mode').value),detector:readRole('detector'),editor:readRole('editor'),quality:readRole('quality'),tag_name:input('tag').value,min_confidence:Number(input('confidence').value),max_assets:Number(input('assets').value),max_calls:Number(input('calls').value),token_budget:Number(input('tokens').value),max_image_jobs:Number(input('images').value),preserve_dimensions:/** @type {const} */(true)};
   if(!settings(result))throw Object.assign(new Error('Invalid graphics AI settings'),{code:'invalid'});return result;
  }
  async function load(){if(!active||disposed||commands.busy())return;reader?.abort();reader=new view.AbortController();const ticket=++generation,draftTicket=formVersion,signal=reader.signal;
   try{const result=await api.request(base+'/config',{signal});if(!active||disposed||ticket!==generation||signal.aborted)return;if(!configuration(result)||result.project_id!==projectId)throw new Error('Invalid graphics AI configuration');if(formVersion!==draftTicket){message('graphicsAI.draftChanged');return;}config=result;render();message('graphicsAI.ready');}
   catch(error){if(active&&!disposed&&ticket===generation&&!signal.aborted){fail(error);controls();}}
  }
  /** @param {import('../docs/graphics-ai-workspace').GraphicsAICommand} [command] */
  async function execute(command){if(!active||disposed||commands.busy()||blocked)return;const ticket=generation;
   try{const promise=commands.run(command);controls();const result=await promise;
    if(configuration(result)){config=result;dirty=false;if(active&&!disposed&&ticket===generation){render();message('graphicsAI.saved');}}
    else if(result.run){view.dispatchEvent(new view.CustomEvent('graphics-ai:run-started',{detail:{project_id:projectId,run_id:result.run.id}}));if(active&&!disposed&&ticket===generation){input('cost').checked=false;message('graphicsAI.started');}}
   }catch(error){if(active&&!disposed&&ticket===generation){if(object(error)&&error.code==='conflict')input('cost').checked=false;fail(error);}}finally{if(!disposed)controls();}
  }
  listen(element('config-form'),'submit',event=>{event.preventDefault();if(!config||!config.can_configure||commands.busy()||pending()||blocked)return;try{void execute({path:base+'/config',method:'PATCH',payload:{operation_id:api.operationId(),revision:config.revision,settings:formSettings()}});}catch(error){fail(error);}});
  listen(element('fields'),'input',()=>{formVersion++;dirty=true;input('cost').checked=false;controls();});listen(element('fields'),'change',()=>{formVersion++;dirty=true;input('cost').checked=false;element('localization-fields').hidden=select('mode').value!=='localize';controls();});
  for(const name of /** @type {const} */(['detector','editor','quality']))listen(select(name+'-provider'),'change',()=>providerModel(name,true));
  listen(element('cost'),'change',controls);listen(element('reload'),'click',()=>void load());listen(element('retry'),'click',()=>void execute());
  listen(element('scope'),'change',()=>{input('cost').checked=false;controls();});
  listen(document,'i18n:changed',()=>{if(statusKey)message(statusKey);for(const name of /** @type {const} */(['detector','editor','quality'])){const choices=name==='editor'?config?.image_editors:config?.providers;for(const option of select(name+'-provider').options){if(!option.value)option.textContent=t('graphicsAI.chooseProvider');else if(!choices?.some(item=>item.id===option.value))option.textContent=t('graphicsAI.unavailableProvider')+' · '+option.value;}}});
  listen(element('start'),'click',()=>{if(!config||!config.can_start||!config.settings.enabled||dirty||!input('cost').checked||commands.busy()||pending()||blocked)return;
   try{const snapshot=readScope(),kind=select('scope').value;const scope=kind==='all'?{kind:'all'}:kind==='filtered'?{kind:'filtered',filters:JSON.parse(JSON.stringify(snapshot.filters))}:{kind:'selected',graphic_ids:[...snapshot.graphic_ids].sort()};
    if(!scopeRecord(scope))throw Object.assign(new Error('Invalid graphics AI scope'),{code:'scope'});void execute({path:base+'/runs',method:'POST',payload:{operation_id:api.operationId(),config_revision:config.revision,scope,confirm_cost:true}});
   }catch(error){fail(error);}
  });
  function suspend(){active=false;generation++;reader?.abort();reader=null;}
  async function open(){if(disposed)return;active=true;controls();if(!dirty)await load();}
  controls();return Object.freeze({open,refresh:load,suspend,dispose:()=>{suspend();disposed=true;for(const remove of unlisten)remove();}});
 }
 /** @type {import('../docs/graphics-ai-workspace').GraphicsAIPresenter|null} */let instance=null;
 function init(){if(instance)return instance;const document=root.document;if(!document?.getElementById('graphics-ai-panel')||!root.scriptNekoApi)return null;const boot=document.getElementById('scriptneko-editor-bootstrap');if(!boot)return null;const config=JSON.parse(boot.textContent||'{}');if(config.isLoggedIn!==true||config.guestLinkOnly===true)return null;
  const scope=root.ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);const owner=create({document,window:root,projectId:config.PROJECT_ID,api:root.scriptNekoApi,storage:root.sessionStorage,storageKey:root.ScriptNekoBrowserScope.key(scope,'graphics-ai',1),t:(key,values)=>root.I18N.t(key,values),readScope:()=>{const gallery=root.ScriptNekoProjectGraphics.init();if(!gallery)throw new Error('Graphics gallery unavailable');return gallery.scopeSnapshot();}});
  const navNode=document.querySelector('.sn-graphics-sections'),galleryNode=document.getElementById('graphics-gallery-panel'),teamNode=document.getElementById('graphics-ai-panel');if(!navNode||!galleryNode||!teamNode)throw new Error('Graphics sections unavailable');
  const nav=navNode,gallery=galleryNode,team=teamNode;
  let visible=false;
  const selected=()=>document.documentElement.dataset.v3Tab==='graphics'&&new URLSearchParams(root.location.hash.slice(1)).get('graphics_view')==='ai';
  function render(){const active=selected(),isTeam=new URLSearchParams(root.location.hash.slice(1)).get('graphics_view')==='ai';gallery.hidden=isTeam;team.hidden=!isTeam;
   for(const button of nav.querySelectorAll('[data-graphics-section]'))if(button instanceof root.HTMLButtonElement){const yes=(button.dataset.graphicsSection==='ai')===isTeam;button.setAttribute('aria-selected',String(yes));button.tabIndex=yes?0:-1;button.classList.toggle('active',yes);}
   if(active===visible)return;visible=active;root.dispatchEvent(new root.CustomEvent('graphics-ai:visibility',{detail:{project_id:config.PROJECT_ID,active}}));if(active)void owner.open();else owner.suspend();
  }
  /** @param {string} section */function selectSection(section){const hash=new URLSearchParams(root.location.hash.slice(1));if(section==='ai')hash.set('graphics_view','ai');else hash.delete('graphics_view');root.history.replaceState(root.history.state,'','#'+hash.toString());render();}
  /** @param {Event} event */const click=event=>{const button=event.target instanceof root.Element?event.target.closest('[data-graphics-section]'):null;if(button instanceof root.HTMLButtonElement)selectSection(button.dataset.graphicsSection||'gallery');};
  /** @param {Event} event */const key=event=>{if(!(event instanceof root.KeyboardEvent)||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const ai=new URLSearchParams(root.location.hash.slice(1)).get('graphics_view')==='ai';selectSection(event.key==='Home'?'gallery':event.key==='End'?'ai':ai?'gallery':'ai');const button=nav.querySelector('[aria-selected="true"]');if(button instanceof root.HTMLButtonElement)button.focus();};
  const hide=()=>{owner.suspend();visible=false;root.dispatchEvent(new root.CustomEvent('graphics-ai:visibility',{detail:{project_id:config.PROJECT_ID,active:false}}));};
  nav.addEventListener('click',click);nav.addEventListener('keydown',key);document.addEventListener('v3:tab-changed',render);root.addEventListener('hashchange',render);root.addEventListener('pagehide',hide);root.addEventListener('pageshow',render);
  instance=Object.freeze({...owner,dispose:()=>{hide();nav.removeEventListener('click',click);nav.removeEventListener('keydown',key);document.removeEventListener('v3:tab-changed',render);root.removeEventListener('hashchange',render);root.removeEventListener('pagehide',hide);root.removeEventListener('pageshow',render);owner.dispose();instance=null;}});render();return instance;
 }
 const exports=Object.freeze({settings,configuration,createCommandClient,create,init});if(typeof module!=='undefined'&&module.exports)module.exports=exports;else{root.ScriptNekoGraphicsAI=exports;root.document.addEventListener('editor:ready',init,{once:true});if(root.document.documentElement.dataset.editorReady==='true')init();}
})(/** @type {Window & typeof globalThis & import('../docs/graphics-ai-workspace').GraphicsAIRuntime} */(globalThis));
