import type {ApiClient} from './frontend-sdk';

export interface LocalGameBinding {filename:string;}
export type GameLaunchKind='selection'|'launch';
export type GameLaunchState='selecting'|'selected'|'cancelled'|'launching'|'launched'|'failed'|'uncertain';
export interface GameLaunchReceipt {
    success:true;operation_id:string;kind:GameLaunchKind;state:GameLaunchState;
    revision:number;binding:LocalGameBinding|null;error:null|{code:string;message:string};
}
export interface GameLaunchOverview {success:true;available:boolean;directory:{name:string}|null;executable:LocalGameBinding|null;revision:string|null;application?:unknown;}
/** Missing revision is accepted only for read-only reconciliation of an earlier
 * saved launch receipt. Every new launch persists its original revision. */
export interface GameLaunchPending {operation_id:string;kind:GameLaunchKind;location_revision?:string;}
export interface EditorGameLaunchRuntime {
    ScriptNekoBrowserScope:{editor(document:Document,projectId:string):readonly string[];key(scope:readonly string[],feature:string,version:number):string};
    t(key:string,values?:Record<string,string|number>):string;
    ScriptNekoEditorGameLaunch?:EditorGameLaunchModule;
    ScriptNekoGameLaunchView?:EditorGameLaunchController|null;
}
export type EditorGameLaunchBrowser=Window & typeof globalThis & EditorGameLaunchRuntime;
export interface EditorGameLaunchPorts {
    document:Document;window:EditorGameLaunchBrowser;api:ApiClient;projectId:string;
    translate(key:string,values?:Record<string,string|number>):string;
}
export interface EditorGameLaunchController {dispose():void;}
export interface EditorGameLaunchModule {
    mount(ports:EditorGameLaunchPorts):Readonly<EditorGameLaunchController>|null;
}
