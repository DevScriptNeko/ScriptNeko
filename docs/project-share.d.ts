import type {ApiOptions, ApiClient} from './frontend-sdk.d.ts';
import type {} from './editor-runtime.d.ts';
import type {ProjectLinkClient, ProjectLinkState, CreatedProjectLink, TunnelState} from './project-link-client.d.ts';
export interface SharePolicy {
    success:true; project_id:string; allow_guest_edit:boolean; download_allow_user:boolean;
    download_allow_guest:boolean; has_password:boolean; revision:string;
}
export interface ShareAccessClient {
    read(options?:{signal?:AbortSignal}):Promise<Readonly<SharePolicy>>;
    save(previous:SharePolicy, enabled:boolean, password?:string):Promise<Readonly<SharePolicy>>;
}
export interface ShareMountPorts {
    document:Document; window:Window & typeof globalThis; api:Pick<ApiClient,'request'>;
    projectId:string; folder:string; translate(key:string,values?:Record<string,string>):string;
    links?:ProjectLinkClient; confirm?(message:string):Promise<boolean>; pollDelay?:number;
}
export interface ShareView {open():Promise<void>; close():void; dispose():void;}
export interface ShareModule {
    createAccessClient(ports:{request(path:string,options?:ApiOptions):Promise<unknown>;projectId:string}):ShareAccessClient;
    mount(ports:ShareMountPorts):ShareView|null;
}
declare global {
    var ScriptNekoProjectShare:ShareModule;
    interface Window {ScriptNekoProjectShareView?:ShareView|null;}
}
