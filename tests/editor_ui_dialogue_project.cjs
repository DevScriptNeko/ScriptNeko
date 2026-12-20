'use strict';
const {expect}=require('./editor_ui_public.cjs');
const projects=new WeakMap();

async function request(page,path,method='GET',json=null,responseType) {
    return page.evaluate(({path,method,json,responseType})=>scriptNekoApi.result('/api/v1'+path,{method,
        ...(json===null?{}:{json}),...(responseType?{responseType}:{})}),{path,method,json,responseType});
}

async function removeDialogueProject({page}){
    const id=projects.get(page);
    if(id)expect(await request(page,'/projects/'+id,'DELETE',{delete_folder:true},'empty')).toBeNull();
}

async function createDialogueProject(page,origin){
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    // The shared Fixture accumulates sources from other suites. A single sync
    // receipt is only deterministic for a bounded, independently owned project.
    const imported=await page.evaluate(async()=>{
        const form=new FormData(),folder='V3Startup-'+scriptNekoApi.operationId();
        form.set('name',folder);form.set('folder',folder);form.set('upload_id',scriptNekoApi.operationId());
        const entries=[{id:'54.660',text:'Hot outside'},{id:'54.661',text:'Hello'}];
        form.set('paths',JSON.stringify(['dialogue.json']));
        form.set('files',new Blob([JSON.stringify({entries})],{type:'application/json'}),'dialogue.json');
        return scriptNekoApi.request('/api/v1/projects/imports',{method:'POST',body:form});
    });
    const {id,folder}=imported.project;
    expect(id).toMatch(/^[a-f0-9]{32}$/);
    projects.set(page,id);
    expect(imported.files).toEqual(['dialogue.json']);
    const base='/projects/'+id;
    expect((await request(page,base+'/finalize','POST',{templates:['fixture']})).id).toBe(id);
    const sync=await request(page,base+'/document-sync','POST',{sources:[{source_key:'dialogue.json'}]});
    expect(sync.results).toEqual([expect.objectContaining({status:'synchronized',count:2})]);
    // Match the original translated fixture. Freshly imported targets are null
    // and cannot be restored by the text-only edit command after a held save.
    const path=base+'/documents/'+sync.results[0].document_id+'/entries';
    const {dialogues}=await request(page,path);
    expect(dialogues.map(row=>row.unit_id)).toEqual(['54.660','54.661']);
    for(const [index,row] of dialogues.entries()){
        const saved=await request(page,path+'/'+row.id,'PATCH',{changes:{target_text:['Gorąco','Cześć'][index]},
            expected_revision:row.revision,operation_id:await page.evaluate(()=>scriptNekoApi.operationId())});
        expect(saved.success).toBe(true);
    }
    return {id,documentId:sync.results[0].document_id,editor:origin+'/editor/'+encodeURIComponent(folder)+'/'};
}

module.exports={createDialogueProject,removeDialogueProject,request};
