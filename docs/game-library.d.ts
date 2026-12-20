import type {ApiClient} from './frontend-sdk';

export type GameLibraryStore='steam'|'gog'|'epic';
export interface GameLibraryInstallation {
    installation_id:string;store:GameLibraryStore;store_id:string;name:string;directory_name:string;
    /** Filename-only hint, never a verified edition or an import grant. Missing means unchecked. */
    recipe_hint?:'candidate'|'bundled'|'none'|'unchecked';
    /** Optional local cache preview. Fetch only using the owner-bound installation ID. */
    cover_available?:boolean;
}
export interface GameLibraryCapabilities {success:true;available:boolean;stores:GameLibraryStore[];}
export interface GameLibraryScan {
    success:true;items:GameLibraryInstallation[];
    diagnostics:Array<{store:GameLibraryStore;code:string;message?:string}>;
}
export type GameLibraryStatus='confirmed'|'ambiguous'|'unverified'|'no_match';
export interface GameLibrarySource {name:string;size:number;last_modified:number;}
export interface GameLibraryCandidate {
    profile_id:string;version:string;name:string;edition:string;confirmed:boolean;
    selection_id?:string;files:GameLibrarySource[];
    /** A verified selection can enable its bundled recipe as one change. */
    auto_enable?:true;
}
export interface GameLibraryDetection {
    success:true;detection_id:string;installation_id:string;name:string;
    state:'detecting'|'ready'|'failed'|'cancelled';revision:number;
    progress:{phase:'matching'|'hashing';done:number;total:number};
    status?:GameLibraryStatus;matched?:boolean;candidates?:GameLibraryCandidate[];
    error?:{code:string;message?:string};
}
/** Opaque, local host selection. It contains neither an absolute path nor browser File handles. */
export interface GameLibrarySelection {
    selection_id:string;installation_id:string;name:string;profile_id:string;profile_version:string;
    files:GameLibrarySource[];status:Exclude<GameLibraryStatus,'no_match'>;
}
export interface GameLibraryReadOptions {
    signal?:AbortSignal;onProgress?(value:GameLibraryDetection):void;
}
export interface GameLibraryClientPorts {
    api:ApiClient;EventSource?:typeof EventSource;
    /** Test port. Production uses an abortable 2/4/8/15-second fallback, never parallel to SSE. */
    delay?(milliseconds:number,signal?:AbortSignal):Promise<void>;
}
export interface GameLibraryClient {
    capabilities(options?:Pick<GameLibraryReadOptions,'signal'>):Promise<GameLibraryCapabilities>;
    scan(options?:Pick<GameLibraryReadOptions,'signal'>):Promise<GameLibraryScan>;
    /** The begin acknowledgement remains observed after UI cancellation so its job can be deleted. */
    begin(installation:GameLibraryInstallation):Promise<GameLibraryDetection>;
    watch(initial:GameLibraryDetection,options?:GameLibraryReadOptions):Promise<GameLibraryDetection>;
    activate(candidate:GameLibraryCandidate):Promise<void>;
    cancel(detection:GameLibraryDetection):Promise<GameLibraryDetection>;
}
export interface GameLibraryMountPorts extends GameLibraryClientPorts {
    document:Document;translate(key:string,values?:Record<string,string|number>):string;
    onSelect(selection:GameLibrarySelection):void|Promise<void>;
    onVerified?():void|Promise<void>;
    onBusy?(value:boolean):void;
}
export interface GameLibraryPicker {
    available():Promise<boolean>;open():Promise<void>;close():void;isOpen():boolean;dispose():void;
    /** Inline wizard host: cancel unfinished discovery before another source is chosen. */
    cancelPending():void;clearSelection():void;sync(disabled:boolean):void;
}
export interface GameLibraryModule {
    createClient(ports:GameLibraryClientPorts):GameLibraryClient;
    mount(ports:GameLibraryMountPorts):GameLibraryPicker;
}
