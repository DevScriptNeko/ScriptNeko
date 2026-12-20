import type {EditorLifetime} from './editor-runtime.d.ts';
import type {ProjectLinkClient} from './project-link-client.d.ts';
export interface SharingPorts {
    document:Document; window:Window & typeof globalThis; projectId:string; client:ProjectLinkClient;
    createLifetime():EditorLifetime; t(key:string):string; format(key:string,values:Record<string,string>):string;
    confirm(message:string):Promise<boolean>; policyChanged():void;
}
export interface SharingController {
    start():void; open():void; close():void; refresh():Promise<void>; tunnelChanged(state:{status:string,url?:string|null}):void;
    suspend():void; resume():void; dispose():void;
}
declare global {const ScriptNekoProjectLinkSettings:Readonly<{create(ports:SharingPorts):SharingController}>;}
