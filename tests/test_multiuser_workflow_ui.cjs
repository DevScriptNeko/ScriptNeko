const {continueWizardCollections,applyWizardPeople,enterWizardFiles,selectWizardArchive,reloadAndResumeDraft}=require('./wizard_context_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
/* A real GUI work session: every mutation below is submitted through a form.
 * HTTP and SQLite are used only to inspect the resulting canonical data. */
const {test,expect,installTransport}=require('./editor_ui_transport.cjs');
const {installPublic}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {chooseEditorExport}=require('./editor_ui_exports.cjs');
const {openGlobalSettings,closeGlobalSettings,globalSection}=require('./settings_ui_public.cjs');
const {spawnSync}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136';
const python=process.env.SCRIPTNEKO_TEST_PYTHON||path.join(__dirname,'..',process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
function py(code,args=[],input){
  const result=spawnSync(python,['-X','utf8','-c',code,...args],{input,encoding:'utf8'});
  if(result.error)throw result.error;
  if(result.status!==0)throw Error(result.stderr||('Python exited with status '+result.status));return result.stdout;
}
async function login(page,username,password,returnPath){
  // Exercise the real safe-next login flow instead of loading the account's
  // project list only to immediately discard it with another full navigation.
  await page.goto(origin+'/login'+(returnPath?'?next='+encodeURIComponent(returnPath):''));
  await page.locator('[name=username]').fill(username);await page.locator('[name=password]').fill(password);
  await page.locator('button[type=submit]').click();
  await expect(page).not.toHaveURL(/\/login/);
  if(returnPath)await expect(page).toHaveURL(origin+returnPath);
}
async function settings(page){
  await openGlobalSettings(page);
  await globalSection(page,'users');
}
async function importArchive(page,name,zip){
  const idle=page.locator('#new-project-wizard[aria-busy="false"]');
  await enterWizardFiles(page);
  // The installed-library scan can still own the Files controls.
  await idle.waitFor({state:'visible'});
  await selectWizardArchive(page,origin,zip,name);
  const [response]=await Promise.all([
    page.waitForResponse(r=>r.request().method()==='POST'&&r.url()===origin+'/api/v1/projects/imports'),
    page.locator('#np-btn-next').click()
  ]);
  expect(response.status()).toBe(201);
  // Project and configuration reads finish after the import acknowledgement.
  await idle.waitFor({state:'visible'});
  await continueWizardCollections(page);
  await expect(page.locator('#np-step-2')).toBeVisible();
  await expect(page.locator('#np-btn-next')).toBeEnabled();
}
async function save(page,text){
  const ack=page.waitForResponse(r=>/\/entries\/\d+$/.test(r.url())&&r.request().method()==='PATCH');
  await page.locator('#tgt-ta').fill(text);expect((await (await ack).json()).success).toBe(true);
  await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
}
async function selectSavedDialogue(page,destination){
  const readIndex=async()=>parseInt(await page.locator('#dlg-counter').textContent(),10)-1;
  let current=await readIndex();
  while(current!==destination){
    const direction=current<destination?1:-1;
    await page.locator(direction===1?'#btn-next':'#btn-prev').click();
    await expect.poll(readIndex).toBe(current+direction);
    current+=direction;
  }
}
async function findProject(page,name){
  // The full regression can create more than one catalogue page before this session.
  for(let offset=0;;){
    const response=await page.request.get(`${origin}/api/v1/projects?limit=100&offset=${offset}`);
    expect(response.ok()).toBe(true);const catalog=await response.json();
    const project=catalog.items.find(item=>item.name===name);if(project)return project;
    offset+=catalog.items.length;
    if(!catalog.items.length || offset>=catalog.total)throw Error('GUI-created project is absent from the complete catalogue: '+name);
  }
}
test('manual creation keeps private access and retries selected collaborator roles after reload',async({page,browser},info)=>{
  test.setTimeout(120000);
  const suffix=Date.now().toString(36),username='wizard-member-'+suffix,password='synthetic-wizard-password-123';
  const privateFolder='WizardPrivate-'+suffix,teamFolder='WizardSelected-'+suffix;
  const contexts=[],errors=[],writes=[];
  const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
  const local=route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort();
  await page.setViewportSize({width:390,height:900});
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
  await page.route('**/*',local);page.on('pageerror',error=>errors.push(error.message));
  await handleDialogs(page,dialog=>dialog.accept());
  let accountId,failGrant=false;
  await page.route('**/api/v1/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(!['GET','HEAD'].includes(request.method()))writes.push({path,method:request.method(),body:request.headers()['content-type']?.includes('application/json')?request.postDataJSON():null});
    if(failGrant&&request.method()==='PUT'&&path.endsWith('/members/'+accountId+'/roles')){
      failGrant=false;
      return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic collaborator save failure'})});
    }
    return route.fallback();
  });
  async function prepareManual(label){
    await page.locator('#v3-projects-panel .btn-new-project').click();
    await expect(page.locator('#np-mode-manual')).toBeChecked();
    const name='Manual '+label;
    await page.locator('#np-name').fill(name);
    await importArchive(page,'manual.zip',zip);
    await page.locator('#np-template input[value="fixture"]').check();
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
    await expect(page.locator('#np-engine')).toBeHidden();await expect(page.locator('#np-access-private')).toBeChecked();
    return findProject(page,name);
  }
  async function read(page,path){const response=await page.request.get(origin+path);expect(response.ok()).toBe(true);return response.json();}
  try{
    await login(page,'fixture-admin','fixture-only-password');
    await expect(page.locator('#v3-projects-panel .btn-new-project')).toBeVisible();
    // Login can expose the projects markup before the mobile menu has its
    // click handler. The workspace marks the active tab after binding it.
    await page.locator('body[data-v3-tab="projects"]').waitFor({state:'attached'});
    await openGlobalSettings(page);await globalSection(page,'users');
    const form=page.locator('#settings-users form.sn-settings-user-create');
    await form.locator('[name=username]').fill(username);await form.locator('[name=password]').fill(password);
    const created=page.waitForResponse(r=>r.url().endsWith('/api/v1/users')&&r.request().method()==='POST');
    await form.locator('button[type=submit]').click();accountId=(await(await created).json()).id;
    expect(accountId).toBeGreaterThan(2);await expect(form.locator('button[type=submit]')).toBeEnabled();
    await closeGlobalSettings(page);
    const privateProject=await prepareManual(privateFolder);
    await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    const privateBase='/api/v1/projects/'+privateProject.id;
    expect(await read(page,privateBase+'/configuration')).toMatchObject({engine:'',prompt:'',prompt_mode:'default'});
    expect((await read(page,privateBase+'/members')).items.filter(member=>member.role!=='admin')).toEqual([]);
    expect(writes.filter(write=>write.path.startsWith(privateBase+'/members/'))).toEqual([]);
    await expect(page.locator('#np-result-name')).toHaveText('Manual '+privateFolder);
    await page.locator('#np-result-close').click();await expect(page.locator('#np-result-dialog')).toBeHidden();

    const teamProject=await prepareManual(teamFolder),teamBase='/api/v1/projects/'+teamProject.id;
    await page.locator('#np-access-team').check();
    const member=page.locator('#np-members .sn-wizard-member[data-user-id="'+accountId+'"]');
    await expect(member).toBeVisible();await member.locator('[data-member-select]').check();
    await member.locator('[data-member-role][value="editor"]').check();
    await member.locator('[data-member-role][value="proofreader"]').check();
    await member.locator('[data-member-role][value="translator"]').uncheck();
    await expect(page.locator('#np-members [data-member-select="2"]')).not.toBeChecked();
    expect(writes.filter(write=>write.path.startsWith(teamBase+'/members/'))).toEqual([]);
    await page.screenshot({path:info.outputPath('selected-collaborator-mobile.png'),animations:'disabled'});
    await applyWizardPeople(page);failGrant=true;await page.locator('#np-btn-finish').click();await expect(page.locator('#np-btn-finish')).toBeEnabled();
    const pending=await page.evaluate(()=>createWizardDraftStore().read());
    expect(pending.finalization).toMatchObject({stage:'access',members:[{id:accountId,roles:['proofreader','editor']}],configuration:{engine:'',prompt:''}});
    expect(writes.filter(write=>write.path===teamBase+'/configuration')).toHaveLength(1);
    expect(writes.filter(write=>write.path===teamBase+'/finalize')).toHaveLength(0);
    // Home polls every five seconds. Reloading during the response can make
    // WebKit report a failed fetch even though the server accepted the GET.
    // Verify the draft in a complete dashboard snapshot before leaving it.
    const snapshot=await page.waitForResponse(response=>response.url()===origin+'/api/v1/dashboard'&&
      response.request().method()==='GET',{timeout:15000});
    expect(snapshot.status()).toBe(200);
    expect(await snapshot.finished()).toBeNull();
    expect((await snapshot.json()).projects[teamProject.id]).toMatchObject({status:'draft'});
    await reloadAndResumeDraft(page,page.locator('#v3-projects-panel .btn-new-project'));
    await expect(page.locator('#np-step-4')).toBeVisible();
    await expect(page.locator('#np-access-team')).toBeChecked();await expect(page.locator('#np-access-team')).toBeDisabled();
    await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    expect(writes.filter(write=>write.path===teamBase+'/configuration')).toHaveLength(1);
    expect(writes.filter(write=>write.path===teamBase+'/finalize')).toHaveLength(1);
    expect(writes.filter(write=>write.path==='/api/v1/projects/imports')).toHaveLength(2);
    const grants=writes.filter(write=>write.path===teamBase+'/members/'+accountId+'/roles');
    expect(grants).toHaveLength(2);expect(grants[1].body).toEqual(grants[0].body);
    expect(grants[1].body.roles.slice().sort()).toEqual(['editor','proofreader']);
    const selected=(await read(page,teamBase+'/members')).items.filter(member=>member.role!=='admin');
    expect(selected.map(member=>member.id)).toEqual([accountId]);
    expect((await read(page,teamBase+'/members/'+accountId+'/roles')).roles.slice().sort()).toEqual(['editor','proofreader']);
    expect(await read(page,teamBase+'/configuration')).toMatchObject({engine:'',prompt:'',prompt_mode:'default'});
    for(const [name,secret,allowed] of [[username,password,true],['fixture-member','fixture-only-member-password',false]]){
      const context=await browser.newContext();contexts.push(context);const account=await context.newPage();await account.route('**/*',local);
      await login(account,name,secret);
      expect((await account.request.get(origin+privateBase+'/configuration')).status()).toBe(404);
      expect((await account.request.get(origin+teamBase+'/configuration')).status()).toBe(allowed?200:404);
    }
    expect(writes.filter(write=>/\/(jobs|queue|translation-previews|processing)(\/|$)/.test(write.path))).toEqual([]);
    expect(errors).toEqual([]);
  }finally{for(const context of contexts)await context.close();}
});
test('five real accounts work from GUI project creation and import through conflicts, collaboration and verified export',async({page,browser,browserName},info)=>{
  test.setTimeout(300000);
  const suffix=browserName+'-'+Date.now().toString(36),projectName='Five-account GUI work '+suffix;
  const password='synthetic-workflow-password-123',contexts=[],editors=[],accounts=[],tasks=[],trace=[];
  let otherDevice;
  const started=performance.now(),timeline=[];
  const mark=step=>{trace.push(step);timeline.push({step,elapsed_ms:Math.round(performance.now()-started)});};
  const errors=[];page.on('pageerror',error=>errors.push({account:'admin',message:error.message}));
  const originals=Object.fromEntries(['chapter-a.json','chapter-b.json'].map((file,chapter)=>[file,{
    metadata:{chapter,retain:['Zażółć','🐱','<literal>']},
    entries:Array.from({length:20},(_,i)=>({id:`c${chapter}-${i}`,text:`Chapter ${chapter} dialogue ${i}`,speaker:'Alice'}))
  }]));
  async function openChapter(editor,name){
    await expect(editor.locator('html')).toHaveAttribute('data-editor-ready','true',{timeout:15000});
    const row=editor.locator('#file-list').getByRole('button',{name,exact:true,includeHidden:true});
    await expect(row).toBeAttached();
    // Startup opens the first or last-used chapter before editor:ready. Do not
    // click it again and wait for a second selection event during catalogue sync.
    if(await editor.locator('body').getAttribute('data-v3-tab')!=='editor'||await row.getAttribute('aria-pressed')!=='true'){
      await test.step('Select '+name+' from the file list',()=>chooseFile(editor,name),{timeout:15000});
    }
    // aria-pressed changes before the entries arrive. Verify the loaded chapter
    // and its rendered dialogue, including on mobile with the drawer closed.
    await expect(row).toHaveAttribute('aria-pressed','true');
    await expect(editor.locator('#dialogue-view')).toBeVisible();
    await expect(editor.locator('#meta-key')).toHaveText(new RegExp('^c'+originals[name].metadata.chapter+'-[0-9]+$'));
    await expect(editor.locator('#dlg-counter')).toHaveText(/^\d+ \/ 20$/);
  }
  const zip=Buffer.from(py('import sys,json,io,zipfile,base64\nb=io.BytesIO()\nwith zipfile.ZipFile(b,"w") as z:\n for n,v in json.load(sys.stdin).items():z.writestr(n,json.dumps(v,ensure_ascii=False))\nprint(base64.b64encode(b.getvalue()).decode())',[],JSON.stringify(originals)).trim(),'base64');
  const local=route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort();
  await page.route('**/*',local);await handleDialogs(page, d=>d.accept());
  try{
    await login(page,'fixture-admin','fixture-only-password');
    await page.locator('#v3-projects-panel .btn-new-project').click();
    await page.locator('#np-mode-ai').check();
    await page.locator('#np-name').fill(projectName);
    await importArchive(page,'chapters.zip',zip);
    await page.locator('#np-template input[value="fixture"]').check();await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect(page.locator('#np-step-6')).toBeVisible();
    await page.locator('#np-prompt').fill('Translate this synthetic project to Polish. Preserve its identifiers.');
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect(page.locator('#np-step-3')).toBeVisible();
    await page.locator('#np-engine').selectOption('workbench');
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
    // Empty optional character collections do not create a mapping step.
    // Source speakers alone are not implicit canonical character records.
    await expect(page.locator('#np-step-5')).toBeHidden();
    await expect(page.locator('#np-access-private')).toBeChecked();
    await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    const project=await findProject(page,projectName),folder=project.folder;
    expect(project.id).toMatch(/^[a-f0-9]{32}$/);mark('GUI project creation, real ZIP upload and recipe configuration');
    await expect(page.locator('#np-result-name')).toHaveText(projectName);
    await page.locator('#np-result-close').click();await expect(page.locator('#np-result-dialog')).toBeHidden();
    await settings(page);
    for(let i=0;i<5;i++){
      const username=`gui-${suffix}-${i}`,form=page.locator('#settings-users form.sn-settings-user-create');
      await form.locator('[name=username]').fill(username);await form.locator('[name=password]').fill(password);
      const created=page.waitForResponse(r=>r.url().endsWith('/api/v1/users')&&r.request().method()==='POST');
      await form.locator('button[type=submit]').click();const account=await(await created).json();
      expect(account.id).toBeGreaterThan(0);accounts.push({id:account.id,username});
      // The POST receipt precedes the paginated reload; the public form stays
      // disabled until that reload finishes. Observe completion before asserting its row.
      await page.waitForFunction(()=>document.querySelector('#settings-users form.sn-settings-user-create button[type=submit]')?.disabled===false);
      const row=page.locator(`[data-account-id="${account.id}"]`);await expect(row).toBeVisible();
      await row.locator('select').selectOption(project.id);
      const role=i<2?'translator':i===2?'proofreader':'editor';
      await row.locator(`[data-role=${role}]`).check();await expect(row.locator(`[data-role=${role}]`)).toBeEnabled();
    }
    mark('Five accounts and project roles created through the administrator form');
    await page.keyboard.press('Escape');
    await page.goto(origin+'/editor/'+folder+'/');
    await openChapter(page,'chapter-a.json');
    expect((await page.evaluate(()=>scriptNekoTestHTTP.entries())).length).toBe(20);
    // Both composers reload around the saved comment. A realtime list refresh
    // can arrive earlier, so match the ID from the form's own receipt.
    async function submitComment(editor,comments,button){
      const commentAck=editor.waitForResponse(r=>r.request().method()==='POST'&&r.url()===comments).then(async response=>{
        expect(response.status()).toBe(200);
        const saved=await response.json();expect(saved.success).toBe(true);return saved.comment_id;
      });
      const [,loaded]=await Promise.all([
        commentAck,
        editor.waitForResponse(async response=>response.request().method()==='GET'&&
          response.url().startsWith(comments+'?')&&new URL(response.url()).searchParams.get('around')===String(await commentAck)),
        button.click()
      ]);
      expect(loaded.status()).toBe(200);
      await loaded.finished();
    }
    // Jump directly to distant entries using the public editor navigation.
    // Sending 19 synchronous Next clicks can overflow one polling payload and
    // disconnect the client just before the concurrent edits.
    async function jumpToEntry(editor,index){
      const entry=await editor.evaluate(async index=>(await scriptNekoTestHTTP.entries())[index],index);
      expect(await editor.evaluate(row=>ScriptNekoEditor.actions.navigateToEntry(row.file_key,row.id),entry)).toBe(true);
      await expect(editor.locator('#meta-key')).toHaveText(entry.unit_id);
      await expect(editor.locator('#dlg-counter')).toHaveText((index+1)+' / 20');
    }
    for(let i=0;i<5;i++){
      // Six simultaneous long-poll clients can exhaust one WebKit network
      // process. Keep all clients live and divide them across two devices.
      if(browserName==='webkit'&&i===2) otherDevice=await browser.browserType().launch({headless:true});
      const client=otherDevice||browser;
      const context=await client.newContext({viewport:{width:i%2?390:1280,height:900}});contexts.push(context);
      // A manually launched browser does not inherit the fixture observers.
      if(otherDevice){await installPublic(context);await installTransport(context);}
      const editor=await context.newPage();editors.push(editor);await editor.route('**/*',local);
      editor.on('pageerror',error=>errors.push({account:i,message:error.message}));
      await login(editor,accounts[i].username,password,'/editor/'+folder+'/');
      await openChapter(editor,'chapter-a.json');
      expect((await(await editor.request.get(origin+'/api/v1/session')).json()).user.id).toBe(accounts[i].id);
      for(let j=0;j<4;j++){
        if(j===0&&i>0)await jumpToEntry(editor,i*4);
        else await selectSavedDialogue(editor,i*4+j);
        await save(editor,`Użytkownik ${i}: tłumaczenie ${j} 🐱`);
      }
      await editor.evaluate(()=>ScriptNekoEditor.actions.switchV2Tab('comments'));
      const comment=`Komentarz ${i}: sprawdź tę linię <literal>`;
      await editor.locator('#comment-input').fill(comment);
      const entry=await editor.evaluate(()=>scriptNekoTestHTTP.current());
      const comments=origin+'/api/v1/projects/'+project.id+'/entries/'+entry.id+'/comments';
      await submitComment(editor,comments,editor.locator('[onclick="ScriptNekoEditor.actions.postComment()"]'));
      await expect(editor.locator('#comments-list')).toContainText(comment);
      await editor.evaluate(()=>ScriptNekoEditor.actions.openTasks());await editor.locator('#tasks-new-btn').click();
      await editor.locator('#tasks-new-title').fill('Review from '+accounts[i].username);
      await editor.locator('#tasks-new-body').fill('Verify the translation and preserved metadata.');
      await editor.locator('#tasks-new-assignee').selectOption(String(accounts[(i+1)%5].id));
      const taskUrl=origin+'/api/v1/projects/'+project.id+'/tasks';
      const taskAck=editor.waitForResponse(r=>r.url()===taskUrl&&r.request().method()==='POST').then(async response=>{
        expect(response.status()).toBe(200);
        const task=await response.json();expect(task.success).toBe(true);return task;
      });
      // The detail title is published only after this account marks the new task as read.
      const [task,seen]=await Promise.all([
        taskAck,
        editor.waitForResponse(async response=>{
          if(response.url()!==taskUrl+'/read-state'||response.request().method()!=='PUT')return false;
          const ids=response.request().postDataJSON().task_ids;
          return ids.length===1&&ids[0]===(await taskAck).task_id;
        }),
        editor.locator('[onclick="ScriptNekoEditor.actions.submitNewTask()"] ').click()
      ]);
      expect(seen.status()).toBe(200);expect((await seen.json()).success).toBe(true);
      tasks.push(task.task_id);
      await expect(editor.locator('#tasks-detail-title')).toHaveText('Review from '+accounts[i].username);
      await editor.evaluate(()=>ScriptNekoEditor.actions.closeTasks());
    }
    mark('Five credential logins, 20 persisted translations, 5 entry comments and 5 assigned tasks');
    for(let i=0;i<5;i++){
      const editor=editors[(i+1)%5];await editor.bringToFront();
      await editor.evaluate(()=>ScriptNekoEditor.actions.openTasks());
      // V3 resumes this account's task detail when returning to the Tasks tab.
      await editor.locator('#tasks-detail-view [onclick="ScriptNekoEditor.actions.closeTaskDetail()"]').click();
      const title='Review from '+accounts[i].username;
      const taskUrl=origin+'/api/v1/projects/'+project.id+'/tasks/'+tasks[i],comments=taskUrl+'/comments';
      // The detail shell opens before the read receipt and first replies page.
      const [detail,replies]=await Promise.all([
        editor.waitForResponse(r=>r.request().method()==='GET'&&r.url()===taskUrl),
        editor.waitForResponse(r=>r.request().method()==='GET'&&r.url().startsWith(comments+'?')&&
          new URL(r.url()).searchParams.get('offset')==='last'),
        editor.locator('.task-card').filter({hasText:title}).locator('.sn-task-title-button').click()
      ]);
      expect(detail.status()).toBe(200);expect((await detail.json()).task.id).toBe(tasks[i]);
      expect(replies.status()).toBe(200);await replies.finished();
      await expect(editor.locator('#tasks-detail-view')).toBeVisible();
      await expect(editor.locator('#tasks-detail-title')).toHaveText(title);
      await expect(editor.locator('#tasks-comments-list')).toHaveAttribute('aria-busy','false');
      await editor.locator('#tasks-comment-input').fill('Checked by '+accounts[(i+1)%5].username);
      await submitComment(editor,comments,editor.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]'));
      await expect(editor.locator('#tasks-comments-list')).toContainText('Checked by');
      await editor.locator('#tasks-detail-status').selectOption('resolved');
      await expect(editor.locator('#tasks-detail-status')).toHaveValue('resolved');
      await editor.evaluate(()=>ScriptNekoEditor.actions.closeTasks());
    }
    const competitors=editors.slice(0,3),results=[];let waiting=0,release;
    const barrier=new Promise(resolve=>release=resolve);
    for(const [index,editor] of competitors.entries()){
      await openChapter(editor,'chapter-b.json');await jumpToEntry(editor,19);
      await editor.route('**/documents/*/entries/*',async route=>{
        if(route.request().method()!=='PATCH')return route.fallback();
        const body=route.request().postDataJSON();if(++waiting===3)release();await barrier;
        const response=await route.fetch();results.push({index,status:response.status(),body});await route.fulfill({response});
      },{times:1});
    }
    await Promise.all(competitors.map((editor,i)=>editor.locator('#tgt-ta').fill('Concurrent human draft '+i)));
    await expect.poll(()=>results.length,{timeout:15000}).toBe(3);
    expect(results.map(r=>r.status).sort()).toEqual([200,409,409]);
    const losers=results.filter(r=>r.status===409).map(r=>r.index),retained=losers[0],discarded=losers[1];
    // route.fetch() completes before the clients consume their 409 responses.
    for(const index of losers)await expect(competitors[index].locator('#edit-conflict-dialog')).toBeVisible();
    const retry=competitors[retained].waitForResponse(r=>/\/entries\/\d+$/.test(r.url())&&
      r.request().method()==='PATCH'&&r.request().postDataJSON().changes.target_text==='Concurrent human draft '+retained);
    await competitors[retained].locator('#edit-conflict-dialog').getByRole('button',{name:'Keep my text and retry the save',exact:true}).click();
    const saved=await retry;
    expect(saved.status()).toBe(200);
    await expect(competitors[retained].locator('#tgt-ta')).not.toHaveClass(/dirty/);
    // The other client receives the new revision asynchronously. A clean local
    // input does not establish that the remote conflict is ready for review.
    const entryId=saved.url().split('/').pop();
    await expect.poll(()=>competitors[discarded].evaluate(id=>scriptNekoTestStorage.editor().records[id]?.remote?.target_text,entryId),{timeout:15000})
      .toBe('Concurrent human draft '+retained);
    const dialog=competitors[discarded].locator('#edit-conflict-dialog');
    const load=dialog.getByRole('button',{name:'Load server version',exact:true});
    await load.click();
    if(await dialog.count()){
      await expect(dialog.locator('pre').nth(1)).toHaveText('Concurrent human draft '+retained);
      await load.click();
    }
    await expect(dialog).toHaveCount(0);
    await expect(competitors[discarded].locator('#tgt-ta')).toHaveValue('Concurrent human draft '+retained);
    mark('Three concurrent GUI drafts: CAS 200/409/409, explicit retain and explicit discard, two history writes');
    await openChapter(page,'chapter-b.json');await jumpToEntry(page,19);
    await page.locator('#lock-btn').click();await page.locator('#lock-note-input').fill('Checked through the GUI');
    const lockedAck=page.waitForResponse(r=>/\/entries\/\d+$/.test(r.url())&&r.request().method()==='PATCH'&&r.request().postDataJSON().changes.is_locked===true);
    await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
    expect((await lockedAck).status()).toBe(200);
    await expect(page.locator('#tgt-ta')).not.toBeEditable();
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(competitors[0].locator('#tgt-ta')).not.toBeEditable();
    const unlockedAck=page.waitForResponse(r=>/\/entries\/\d+$/.test(r.url())&&r.request().method()==='PATCH'&&r.request().postDataJSON().changes.is_locked===false);
    await page.locator('#lock-btn').click();expect((await unlockedAck).status()).toBe(200);
    await expect(page.locator('#tgt-ta')).toBeEditable();await expect(competitors[0].locator('#tgt-ta')).toBeEditable();
    for(const [i,status] of [[0,'translated'],[2,'edited'],[4,'approved']]){
      await openChapter(editors[i],'chapter-a.json');
      let statusAck=editors[i].waitForResponse(r=>r.url().endsWith('/workflow')&&r.request().method()==='PATCH');
      await editors[i].locator('#pipeline-select').selectOption('file:'+status);
      let response=await statusAck;
      if(response.status()===409){
        // A colleague advanced the file after this account's last catalogue.
        // Follow the product's explicit reload choice before making a new intent.
        await editors[i].locator('#workflow-status-error button').click();
        await expect(editors[i].locator('#workflow-status-error')).toHaveCount(0);
        statusAck=editors[i].waitForResponse(r=>r.url().endsWith('/workflow')&&r.request().method()==='PATCH');
        await editors[i].locator('#pipeline-select').selectOption('file:'+status);response=await statusAck;
        mark('Explicit workflow conflict reload before '+status);
      }
      expect(response.status()).toBe(200);
      await expect.poll(async()=>{
        const file=await editors[i].evaluate(()=>scriptNekoTestHTTP.file());
        return file.pipeline_status;
      }).toBe(status);
    }
    mark('Live lock/unlock in another account; translator, proofreader and editor advance the file workflow');
    for(let i=0;i<5;i++){
      const editor=editors[i];
      const tools=editor.locator('#mobile-tools-toggle');
      if(await tools.isVisible()&&await tools.getAttribute('aria-expanded')!=='true')await tools.click();
      await editor.locator('#user-avatar-btn').click();
      await expect(editor.locator('#user-dropdown')).toBeVisible();
      await editor.locator('[data-session-command=logout] button').click();await expect(editor).toHaveURL(/\/login/);
      await login(editor,accounts[i].username,password,'/editor/'+folder+'/');
      expect((await(await editor.request.get(origin+'/api/v1/session')).json()).user.id).toBe(accounts[i].id);
      await openChapter(editor,'chapter-a.json');
      await selectSavedDialogue(editor,i*4);
      await expect(editor.locator('#tgt-ta')).toHaveValue(`Użytkownik ${i}: tłumaczenie 0 🐱`);
    }
    mark('Five native logouts and password logins; saved translations restored independently');
    const receiptResponse=await page.request.get(origin+'/__fixture_workflow_receipt?project_id='+project.id);
    expect(receiptResponse.status()).toBe(200);
    const receipt=await receiptResponse.json();
    fs.writeFileSync(info.outputPath('five-account-sqlite.json'),JSON.stringify(receipt,null,2));
    expect(receipt).toMatchObject({fixture:true,history:24,comments:5,tasks:5,task_replies:5,memory:21,quick_check:['ok'],foreign_key_violations:0});
    expect(receipt.entries).toHaveLength(40);
    expect([...new Set(receipt.entries.filter(r=>r.file_key==='chapter-a.json').map(r=>r.last_edited_by))].sort((a,b)=>a-b))
      .toEqual(accounts.map(account=>account.id).sort((a,b)=>a-b));
    await page.goto(origin+'/editor/'+folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const exportTools=page.locator('#mobile-tools-toggle');
    if(await exportTools.isVisible()&&await exportTools.getAttribute('aria-expanded')!=='true')await exportTools.click();
    const download=page.waitForEvent('download');
    await chooseEditorExport(page);
    const archive=await download;await archive.saveAs(info.outputPath('five-account-edited.zip'));
    const verified=JSON.parse(py('import sys,json,zipfile,hashlib\np=json.load(sys.stdin)\ntranslated=untouched=0\nwith zipfile.ZipFile(sys.argv[1]) as z:\n assert set(z.namelist())==set(p["originals"])\n for n,original in p["originals"].items():\n  actual=json.loads(z.read(n));assert actual["metadata"]==original["metadata"]\n  assert len(actual["entries"])==20\n  rows={r["unit_id"]:r for r in p["entries"] if r["file_key"]==n}\n  for item,initial in zip(actual["entries"],original["entries"],strict=True):\n   assert item["id"]==initial["id"]\n   target=rows[item["id"]]["target_text"]\n   assert item["text"]==(initial["text"] if target is None else target)\n   translated+=target is not None;untouched+=target is None\nassert (translated,untouched)==(21,19)\nprint(json.dumps({"entries":40,"translated":translated,"untranslated_source":untouched,"metadata_preserved":True,"order_preserved":True,"sha256":hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()}))',[info.outputPath('five-account-edited.zip')],JSON.stringify({originals,entries:receipt.entries})));
    mark('GUI ZIP download: 21 canonical translations, 19 untouched source texts, original order, metadata and SQLite integrity');
    fs.writeFileSync(info.outputPath('five-account-workflow.json'),JSON.stringify({browser:browserName,project_id:project.id,
      account_ids:accounts.map(a=>a.id),steps:trace,timeline,sqlite:receipt,export:verified},null,2));
  }finally{
    fs.writeFileSync(info.outputPath('five-account-progress.json'),JSON.stringify({browser:browserName,steps:trace,timeline,errors},null,2));
    try{await Promise.all(contexts.map(context=>context.close()));}finally{await otherDevice?.close();}
  }
});
