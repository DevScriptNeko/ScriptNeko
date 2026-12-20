import type {ApiClient} from './frontend-sdk';
import type {EditorGameApplicationController} from './editor-game-application';
export interface NativeApplicationResult {status:'completed'|'recovered'|'none';changed?:number;backup?:boolean;cleanupPending?:boolean;operationId?:string;}
export interface NativeApplicationReceipt {
    success:true;operation_id:string;kind:'apply'|'recover';state:'preparing'|'running'|'launching'|'completed'|'failed'|'cancelled'|'recovery_required';
    revision:number;progress:{phase:string;done?:number;total?:number};result:NativeApplicationResult|null;error:null|{code:string;message:string};
    cancellation_requested:boolean;include_images:boolean;launch_game:boolean;launch:null|{operation_id:string;state:'launched'|'failed'|'uncertain';error:null|{code:string;message:string}};
}
export interface NativeGameLocation {
    success:true;available:boolean;directory:{name:string}|null;executable:{filename:string}|null;revision:string|null;application:NativeApplicationReceipt|null;
}
export interface NativeFolderReceipt {
    success:true;operation_id:string;kind:'folder';state:'selecting'|'selected'|'cancelled'|'failed';revision:number;
    binding:{name:string}|null;error:null|{code:string;message:string};
}
export interface NativeApplicationRuntime {
    ScriptNekoBrowserScope?:{editor(document:Document,projectId:string):readonly string[];key(scope:readonly string[],feature:string,version:number):string};
    ScriptNekoNativeGameApplication?:NativeApplicationModule;
}
export type NativeApplicationBrowser=Window & typeof globalThis & NativeApplicationRuntime;
export interface NativeApplicationPorts {
    document:Document;window:NativeApplicationBrowser;api:ApiClient;projectId:string;initial:NativeGameLocation;
    translate(key:string,values?:Record<string,string|number>):string;
    onBrowserRecovery?():void;
}
export interface NativeApplicationModule {mount(ports:NativeApplicationPorts):Readonly<EditorGameApplicationController>|null;}
