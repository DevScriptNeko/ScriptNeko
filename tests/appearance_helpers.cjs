// New intentions in UI fixtures use a fresh revision and ID, never an API alias.
async function selectTheme(page, template) {
 return page.evaluate(async template=>{
  const state=await scriptNekoApi.request('/api/v1/settings/appearance');
  return scriptNekoApi.request('/api/v1/settings/appearance',{method:'POST',json:{revision:state.revision,operation_id:crypto.randomUUID(),values:{template}}});
 },template);
}
module.exports={selectTheme};
