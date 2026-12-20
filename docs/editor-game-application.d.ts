import type {ApiClient} from './frontend-sdk';
import type {GameDirectoryStoreModule, RememberedGameDirectory} from './game-directory-store';
import type {
    GameApplicationFactory, GameApplicationOutput, GameApplicationPhase, GameApplicationPlan,
} from './game-application';

/** Optional browser permission methods supplement the DOM directory-handle API. */
export interface GameApplicationDirectory extends RememberedGameDirectory {
    requestPermission(options:{mode:'readwrite'}):Promise<PermissionState>;
}
export interface NativeGameExportReceipt {
    import_id:string;source_import_id:string;kind:'export';project:{id:string};
    /** Frozen choice. Original graphics keep their archive destinations when localized images are excluded. */
    selection:{include_images:boolean;translated_units?:number;localized_frames?:number;original_frames?:number};
    state:'preparing'|'cancelling'|'ready'|'failed'|'cancelled';revision:number;
    error?:null|{code:string;message:string};
    progress?:{phase?:string;done?:number;total?:number};outputs:GameApplicationOutput[];
}
export interface NativeGameExportClient {
    /** The explicit image choice is immutable for this operation ID, including retries and observation. */
    prepare(projectId:string,operationId:string,options:{include_images:boolean;signal?:AbortSignal}):Promise<NativeGameExportReceipt>;
    /** Explicit durable command; aborting wait only detaches the observer. */
    cancel(projectId:string,operationId:string):Promise<NativeGameExportReceipt>;
    wait(projectId:string,operationId:string,options?:{
        signal?:AbortSignal;initial?:NativeGameExportReceipt;onProgress?(receipt:NativeGameExportReceipt):void;
    }):Promise<NativeGameExportReceipt>;
    downloads(receipt:NativeGameExportReceipt):Array<GameApplicationOutput & {url:string}>;
}
export interface NativeGameExportFactory {
    createClient(options:{api:ApiClient;EventSource?:typeof EventSource}):NativeGameExportClient;
}
export interface GameApplicationHashFactory {
    create():{update(bytes:Uint8Array):unknown;hex():string};
}
export interface EditorGameApplicationRuntime {
    ScriptNekoNativeGameApplication?:import('./native-game-application').NativeApplicationModule;
    ScriptNekoGameApplication?:GameApplicationFactory;
    ScriptNekoNativeGameExport?:NativeGameExportFactory;
    ScriptNekoEditorGameApplication?:EditorGameApplicationModule;
    ScriptNekoGameApplicationView?:EditorGameApplicationController|null;
    ScriptNekoGameDirectoryStore?:GameDirectoryStoreModule;
    ScriptNekoBrowserScope?:{
        editor(document:Document,projectId:string):readonly string[];
        key(scope:readonly string[],feature:string,version:number):string;
    };
    sha256?:GameApplicationHashFactory;
    showDirectoryPicker?(options:{id:string;mode:'readwrite';startIn?:FileSystemDirectoryHandle}):Promise<GameApplicationDirectory>;
    t(key:string,values?:Record<string,string|number>):string;
}
export type EditorGameApplicationBrowser=Window & typeof globalThis & EditorGameApplicationRuntime;
export interface EditorGameApplicationPorts {
    document:Document;window:EditorGameApplicationBrowser;api:ApiClient;projectId:string;
    translate(key:string,values?:Record<string,string|number>):string;
}
export interface EditorGameApplicationController {dispose():void;}
export interface EditorGameApplicationModule {
    mount(ports:EditorGameApplicationPorts):Readonly<EditorGameApplicationController>|null;
}
/** Export preparation has no known denominator until its first SSE progress event. */
export interface EditorGameApplicationProgress {
    phase:GameApplicationPhase|'exporting'|'cancelling'|'cancelled';done?:number;total?:number;file?:string;
}
export interface EditorGameApplicationFailure extends Error {code?:string;status?:number;}
export interface EditorGameApplicationBootstrap {IS_ADMIN:boolean;PROJECT_ID:string;}
export type EditorGameApplicationPlan=GameApplicationPlan;

declare global {
    /** Conditional CommonJS unit-test branch; browser execution uses the module runtime above. */
    const exports:{mount?:EditorGameApplicationModule['mount']};
    function require(path:string):unknown;
}
