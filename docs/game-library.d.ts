import type {ApiClient} from './frontend-sdk';
import type {GameAssetProfile} from './game-assets';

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
    /** Static file evidence only. Never a verified game or an automatic import. */
    vn?:{
        engine:string;lines:number;images:number;speaker_lines:number;skipped:number;issues:string[];
        issue_counts?:Record<string,number>;
        xp3_notes?:('sizes'|'names'|'integrity'|'zero_header'|'notice'|'patch_unknown')[];
        /** Unique index types only. File denotes standard records without additional tags. */
        xp3_indexes?:('Hxv4'|'hnfn'|'sen:'|'yuzu'|'eliF'|'File')[];
        /** Opt-in CP932 fallback on export. Runtime and font support remain unverified. */
        kag_unicode?:'available'|'selected';
        /** The five picker labels are shared by all three Kunado language slots. */
        kunado_shared_picker?:'available'|'selected';
        wee3_music_metadata?:'available'|'selected';
        /** Candidate language tracks only. A new scan must verify the selected track. */
        languages?:string[];
        /** Loose files with Unicode maps. Actual in-game use is unknown. */
        fonts?:{found:number;checked:number;covered:number};
        nested?:boolean;conflicts?:number;candidates_engines?:string[];
    };
    error?:{code:string;message?:string};
}
/** Opaque, local host selection. It contains neither an absolute path nor browser File handles. */
export interface GameLibrarySelection {
    selection_id:string;installation_id:string;name:string;profile_id:string;profile_version:string;
    files:GameLibrarySource[];status:Exclude<GameLibraryStatus,'no_match'>;
    /** In-memory, server-generated description for this unverified selection alone. */
    vn_profile?:GameAssetProfile;
    /** Target used for the VN encoding trial, held only with the transient selection. */
    vn_target_locale?:string;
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
    /** Omit installation for a native folder picker. Explicit opt-ins are exclusive. Ren'Py base keeps the current language pair. The Amaterasu map requires a Polish or Turkish target. */
    beginVN(installation?:GameLibraryInstallation,targetLocale?:string,amaterasuLatin?:boolean,sourceLocale?:string,
        renpyBase?:boolean,kagUnicode?:boolean,kunadoSharedPicker?:boolean,wee3MusicMetadata?:boolean):Promise<GameLibraryDetection>;
    watch(initial:GameLibraryDetection,options?:GameLibraryReadOptions):Promise<GameLibraryDetection>;
    activate(candidate:GameLibraryCandidate):Promise<void>;
    activateVN(candidate:GameLibraryCandidate):Promise<GameAssetProfile>;
    cancel(detection:GameLibraryDetection):Promise<GameLibraryDetection>;
}
export interface GameLibraryMountPorts extends GameLibraryClientPorts {
    document:Document;translate(key:string,values?:Record<string,string|number>):string;
    onSelect(selection:GameLibrarySelection):void|Promise<void>;
    onVerified?():void|Promise<void>;
    /** Clear any prior, uncommitted wizard input before starting an opt-in VN scan. */
    onVNStart?():void;
    /** Commit an explicitly requested source language before rescanning. */
    onVNLanguage?(source:string):void;
    onBusy?(value:boolean):void;
}
export interface GameLibraryPicker {
    available():Promise<boolean>;open():Promise<void>;close():void;isOpen():boolean;dispose():void;
    scanVNFolder():Promise<void>;
    /** Inline wizard host: cancel unfinished discovery before another source is chosen. */
    cancelPending():void;clearSelection():void;sync(disabled:boolean):void;
}
export interface GameLibraryModule {
    createClient(ports:GameLibraryClientPorts):GameLibraryClient;
    mount(ports:GameLibraryMountPorts):GameLibraryPicker;
}
