/* Launcher capability stays in this closure, never query strings or storage. */
(function(){
 'use strict';
 const form=document.getElementById('installation-setup-form'),status=document.getElementById('setup-status');
 const token=new URLSearchParams(location.hash.slice(1)).get('token')||'';
 if(location.hash)history.replaceState(null,'',location.pathname);
 const csrf=document.querySelector('meta[name="csrf-token"]').content;
 const language=document.getElementById('setup-language'),palette=document.getElementById('setup-palette'),mode=document.getElementById('setup-mode');
 let options=null,stage=0,submitted=false;
 const t=key=>window.I18N?.t(key)||key;
 const confirmation=document.getElementById('setup-confirm');
 function showMismatch(){
  document.getElementById('setup-next').before(status);
  message(t('setup.passwordMismatch'),true);
  status.setAttribute('data-i18n','setup.passwordMismatch');
  confirmation.setAttribute('aria-invalid','true');
  confirmation.setAttribute('aria-describedby',status.id);
  confirmation.focus();
 }
 document.getElementById('setup-account').addEventListener('input',()=>{
  if(confirmation.hasAttribute('aria-invalid')){
   confirmation.removeAttribute('aria-invalid');
   confirmation.removeAttribute('aria-describedby');
   message('');
   form.after(status);
  }
 });
 function message(text,error=false){status.removeAttribute('data-i18n');status.textContent=text;status.toggleAttribute('data-error',error);}
 async function call(method,data){
  const response=await fetch('/api/v1/setup',{method,credentials:'same-origin',redirect:'error',headers:{'X-ScriptNeko-Setup':token,'X-CSRF-Token':csrf,...(data?{'Content-Type':'application/json'}:{})},...(data?{body:JSON.stringify(data)}:{})});
  const result=await response.json();if(!response.ok||result.success!==true)throw Object.assign(new Error(result.error||t('setup.error')),{code:result.code});return result;
 }
 function show(next){stage=next;language.closest('.sn-setup-language').hidden=stage!==0;document.getElementById('setup-account').hidden=stage!==0;document.getElementById('setup-preferences').hidden=stage!==1;document.querySelectorAll('.sn-setup-steps li').forEach((node,index)=>{if(index===stage)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');});document.getElementById(stage===0?'setup-username':'setup-palette').focus();}
 function preview(){const selected=options.color_presets.find(row=>row.id===palette.value);if(!selected)return;const colors=selected.palettes?.[mode.value]||selected.colors;const target=document.querySelector('.sn-setup-preview');for(const key of ['primary','bg','surface'])if(/^#[0-9a-f]{6}$/i.test(colors?.[key]||''))target.style.setProperty('--preview-'+key,colors[key]);}
 document.getElementById('setup-next').addEventListener('click',()=>{for(const node of document.querySelectorAll('#setup-account input'))if(!node.reportValidity())return;const password=document.getElementById('setup-password'),confirm=document.getElementById('setup-confirm');if(password.value!==confirm.value){showMismatch();return;}form.after(status);message('');show(1);});
 document.getElementById('setup-back').addEventListener('click',()=>show(0));palette.addEventListener('change',preview);
 language.addEventListener('change',()=>{window.I18N.setLang(language.value).catch(()=>message(t('setup.error'),true));});
 mode.addEventListener('change',()=>{document.documentElement.setAttribute('data-theme',mode.value);preview();});
 form.addEventListener('submit',async event=>{event.preventDefault();if(submitted||stage!==1)return;if(!form.reportValidity())return;submitted=true;form.querySelectorAll('button').forEach(node=>node.disabled=true);message(t('setup.saving'));
  try{const data=Object.fromEntries(new FormData(form));const result=await call('POST',data);document.getElementById('setup-password').value='';document.getElementById('setup-confirm').value='';try{localStorage.setItem('gtr_lang',language.value);localStorage.setItem('gtr_theme',mode.value);}catch{/* Accepted server setup still succeeds. */}message(t(result.preferences_warning?'setup.preferencesWarning':'setup.complete'));location.assign(result.redirect);}
  catch(error){submitted=false;form.querySelectorAll('button').forEach(node=>node.disabled=false);message(error.code==='password_mismatch'?t('setup.passwordMismatch'):error.message||t('setup.error'),true);}
 });
 (async()=>{try{await window.I18N.ready;options=await call('GET');for(const row of options.languages)language.add(new Option(row.native_name,row.language));language.value=window.I18N.getLang();for(const row of options.color_presets)palette.add(new Option(row.name,row.id));mode.value=document.documentElement.getAttribute('data-theme')==='light'?'light':'dark';form.hidden=false;preview();message('');show(0);}catch(error){
  if(error.code==='setup_link_required'||!token){
   const picker=language.closest('.sn-setup-language');
   form.before(picker);
   for(const row of window.I18N.languages)language.add(new Option(row.native_name,row.language));
   language.value=window.I18N.getLang();
   message(t('setup.linkRequired'),true);
   status.setAttribute('data-i18n','setup.linkRequired');
   document.querySelector('.sn-setup-steps').hidden=true;
  }else message(error.message||t('setup.error'),true);
 }})();
})();
