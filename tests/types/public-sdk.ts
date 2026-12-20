/** Compile-only consumers: exercise the documented HTTP and extension boundaries. */
import type {ApiClient, ApiFailure, Entry} from '../../docs/frontend-sdk';

async function readsAndCommands(api: ApiClient, path: string) {
    const entry: Entry = await api.request<Entry>(path, {signal:new AbortController().signal});
    const result: Entry | ApiFailure = await api.result<Entry>(path, {json:{expected_revision:entry.revision}});
    if ('success' in result && result.success === false) {
        const uncertain: boolean = result.uncertain;
        const requestId: string = result.request_id;
        void [uncertain,requestId];
    }
    const removed: null = await api.request(path, {method:'DELETE',responseType:'empty'});
    const empty: null | ApiFailure = await api.result(path, {method:'PUT',responseType:'empty'});
    void [removed,empty];
    // @ts-expect-error Empty responses cannot masquerade as confirmed edit receipts.
    const receipt: {success:true} = await api.request(path, {responseType:'empty'});
    // @ts-expect-error Only the documented response modes are supported.
    await api.request(path, {responseType:'text'});
    // @ts-expect-error Revisions are numbers, not a source or folder identifier.
    const revision: string = entry.revision;
    void [receipt,revision];
}

ScriptNeko.register('consumer',host=>{
    const projectId: string | null = host.projectId;
    const panel: HTMLDivElement = host.mount('Consumer');
    host.mount('Catalogue', {slot:'wizard.enrichment'});
    host.wizard?.onReady(async ({projectId})=>/^[a-f0-9]{32}$/.test(projectId));
    // @ts-expect-error Lifecycle stage follows the declared slot, not a plugin override.
    host.wizard?.onReady(()=>true, {stage:'project'});
    const remove = host.on<{text:string}>('editor:translation-input',event=>{panel.textContent=event.text;});
    host.onDispose(remove);
    void host.action<{items:Array<{file_key:string}>}>('documents',{}).then(result=>{
        panel.textContent=result.items.map(item=>item.file_key).join('\n');
    });
    // @ts-expect-error Project selection is canonical projectId; there is no folder alias.
    host.project;
    // @ts-expect-error An action payload must be an object, not an array.
    void host.action('documents',[]);
    void projectId;return remove;
});
// @ts-expect-error Extension setup must finish synchronously.
ScriptNeko.register('async-consumer',async()=>{});
// @ts-expect-error Provider metadata is immutable.
ScriptNeko.providers.push({id:'other',name:'Other'});
const installed: ScriptNekoSDK = window.ScriptNeko;
void [readsAndCommands,installed];
