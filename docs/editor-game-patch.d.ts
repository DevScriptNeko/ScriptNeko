import type {ApiClient} from './frontend-sdk';
export interface PatchBranding {
    title:string; version:string; author:string; accent:string; welcome:string; instructions:string;
    changelog:string; credits:string; completion:string;
    readme_text?:string;
    colors:Record<'background'|'surface'|'field'|'text'|'muted'|'border'|'accent_text'|'progress',string>;
    banner:null|{mime:'image/png'|'image/jpeg';data:string};
    icon?:null|{mime:'image/png';data:string};
}
export interface PatchExtraFile {path:string;size:number;}
export interface PatchExtraReceipt {
    upload_id:string;state:'uploading'|'sealing'|'sealed'|'cancelled'|'failed';
    files:Array<PatchExtraFile & {received:number;sha256?:string}>;
    total_size:number;received_size:number;receipt_digest?:string;error?:{code:string;message?:string}|null;
}
export interface PatchDraft {operation_id:string;export_id:string;include_images:boolean;stage:'upload'|'export'|'patch';extra_upload_id?:string;extra_files?:PatchExtraFile[];}
export interface PatchExtraClient {
    create(uploadId:string,files:PatchExtraFile[]):Promise<PatchExtraReceipt>;
    status(uploadId:string,files:PatchExtraFile[],signal?:AbortSignal):Promise<PatchExtraReceipt>;
    cancel(uploadId:string):Promise<unknown>;
    upload(uploadId:string,files:Array<PatchExtraFile & {file?:File}>,initial:PatchExtraReceipt,options:{signal:AbortSignal;onProgress(value:PatchExtraReceipt):void}):Promise<PatchExtraReceipt>;
}
export interface PatchReceipt {
    operation_id:string;export_id:string;project_id:string;revision:number;
    state:'preparing'|'cancelling'|'cancelled'|'ready'|'failed';can_cancel:boolean;
    progress:{phase:string;done:number;total:number};error:null|{code:string;message:string};
    package:null|{size:number;sha256:string;changed_files:number;payload_size:number;runtime_version:string;filename:string};
}
export interface PatchClient {
    status(draft:PatchDraft,signal?:AbortSignal):Promise<PatchReceipt>;
    create(draft:PatchDraft,branding:PatchBranding):Promise<PatchReceipt>;
    cancel(draft:PatchDraft):Promise<PatchReceipt>;
    wait(draft:PatchDraft,options:{initial?:PatchReceipt;signal:AbortSignal;onProgress(value:PatchReceipt):void}):Promise<PatchReceipt>;
    download(draft:PatchDraft):string;
}
export interface PatchRuntime {
    ScriptNekoNativeGameExport?:{createClient(options:{api:ApiClient;EventSource?:typeof EventSource}):import('./editor-game-application').NativeGameExportClient & {available(projectId:string,signal?:AbortSignal):Promise<boolean>}};
    ScriptNekoBrowserScope?:{editor(document:Document,projectId:string):readonly string[];key(scope:readonly string[],feature:string,version:number):string};
    ScriptNekoEditorGamePatch?:PatchModule;ScriptNekoGamePatchView?:PatchController|null;
    t(key:string,values?:Record<string,string|number>):string;
}
export type PatchBrowser=Window & typeof globalThis & PatchRuntime;
export interface PatchPorts {document:Document;window:PatchBrowser;api:ApiClient;projectId:string;projectName:string;translate(key:string,values?:Record<string,string|number>):string;}
export interface PatchController {dispose():void;}
export interface PatchModule {
    mount(ports:PatchPorts):PatchController|null;
    createClient(options:{api:ApiClient;projectId:string;EventSource?:typeof EventSource;delay?(milliseconds:number,signal:AbortSignal):Promise<void>}):PatchClient;
    createExtraClient(options:{api:ApiClient;projectId:string}):PatchExtraClient;
    extraFilesValid(files:PatchExtraFile[]):boolean;
    receipt(value:unknown,projectId:string,draft:PatchDraft):PatchReceipt;
}
