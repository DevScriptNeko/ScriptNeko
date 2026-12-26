import type {ApiClient} from './frontend-sdk';
import type {GameLibrarySelection} from './game-library';

/** Host wizard contract. Engine codecs and full game profiles use the plugin SDK. */
export type GameAssetPlatform='pc'|'windows'|'linux'|'macos'|'android'|'ios'|'console'|'other'|'unknown';
export type GameAssetDistribution='steam'|'gog'|'epic'|'microsoft_store'|'itch_io'|'retail'|'standalone'|'other'|'unknown';
/** A required relative path is only a local filter. It cannot authorize activation. */
export interface GameAssetDiscoveryEntry {profile_id:string;version:string;anchor:string;}
export interface GameAssetProfile {
    profile_id:string;version:string;name:string;engine:string;edition:string;
    /** Inactive trusted candidate. Only a complete fingerprint match may enable it. */
    auto_enable?:boolean;
    import_kinds?:GameAssetImportKinds;
    /** Optional canonical VNDB game ID from the immutable profile; fetching metadata is explicit. */
    vndb_id?:string;
    /** Optional exact canonical source locales admitted when importing dialogue. */
    source_locales?:string[];
    /** Catalog-only descriptions; missing values display as unknown and never affect detection. */
    platform?:GameAssetPlatform;distribution?:GameAssetDistribution;
    description?:string;sources:Array<{name:string;rules?:Array<{kind:string}>;sha256?:string|null;package?:{codec_id:string;version:string};files?:Array<{name:string;sha256?:string|null}>}>;
    availability:{read:boolean;write:boolean;reason?:string|null};
}
export type GameAssetState='receiving'|'preparing'|'cancelling'|'cancelled'|'ready'|'failed';
export type GameAssetImportKind='dialogue'|'image';
/** Nonempty, unique and canonical: dialogue precedes image when both are selected. */
export type GameAssetImportKinds=ReadonlyArray<GameAssetImportKind>;
export interface GameAssetLanguagePair {source_locale:string;target_locale:string;}
export interface GameAssetProject {id:string;name:string;folder:string;}
export interface GameAssetInspection {
    native_context:Readonly<GameAssetLanguagePair>;
    import_kinds:GameAssetImportKinds;
    profile_id:string;profile_version:string;dialogue:number;image:number;
    sources:Array<{name:string;size:number}>;
}
export interface GameAssetProgress {
    phase?:string;done?:number;total?:number;source_name?:string;member_name?:string;
}
export interface GameAssetUpload {
    part_size:8388608;total_bytes:number;received_bytes:number;sealed:boolean;
    sources:Array<{name:string;size:number;received_bytes:number;parts:Array<{position:number;size:number;sha256:string}>}>;
}
export interface GameAssetPartReceipt {
    success:true;import_id:string;kind:'import';state:'receiving'|'preparing'|'ready';revision:number;
    part:{source_name:string;position:number;size:number;sha256:string};
}
export interface GameAssetStatus {
    state:GameAssetState;progress?:GameAssetProgress;
    can_cancel?:boolean;
    project?:GameAssetProject|null;
    inspection?:GameAssetInspection|null;error?:string|{code?:string;message?:string}|null;
    requires_upload?:boolean;reconnecting?:boolean;uncertain?:boolean;
    upload?:GameAssetUpload;uploading?:boolean;
    source_transport?:'browser'|'library';
}
export interface GameAssetReceipt extends GameAssetStatus, GameAssetLanguagePair {
    can_cancel:boolean;
    import_kinds:GameAssetImportKinds;
    import_id:string;kind?:'import';revision?:number;
    project:GameAssetProject|null;files:string[];templates:string[];
}
export interface GameAssetDraft {
    schema_version:3;enabled:boolean;profile_id:string;profile_version:string;
    import_kinds:GameAssetImportKinds;
    operation_id:string|null;import_id:string|null;name:string;folder:string;
    source_locale:string;target_locale:string;
    files:Array<{name:string;size:number;last_modified:number}>;
    state:'selection'|'submitted'|GameAssetState;
    inspection:{dialogue:number;image:number}|null;requires_upload:boolean;
}
export interface GameAssetReadOptions {onProgress?(receipt:GameAssetReceipt):void;signal?:AbortSignal;languages?:GameAssetLanguagePair;import_kinds?:GameAssetImportKinds;source_transport?:'browser'|'library';}
export interface GameAssetPlan extends GameAssetLanguagePair {
    videos?:boolean;
    import_kinds:GameAssetImportKinds;
    operation_id:string;name:string;folder:string;profile:GameAssetProfile;files:File[];
}
export interface GameAssetClient {
    profiles():Promise<GameAssetProfile[]>;
    importFiles(plan:GameAssetPlan,options?:GameAssetReadOptions):Promise<GameAssetReceipt>;
    /** Copies server-owned sources through the same native operation and events.
     * No local path or source bytes are accepted from the browser. */
    importLibrary(plan:GameAssetLibraryPlan,options?:GameAssetReadOptions):Promise<GameAssetReceipt>;
    resume(importId:string,options?:GameAssetReadOptions):Promise<GameAssetReceipt>;
    /** Monotonic cancellation of this owned operation; observes worker shutdown through the same stream. */
    cancel(importId:string,options?:GameAssetReadOptions):Promise<GameAssetReceipt>;
}
export interface GameAssetLibraryPlan extends GameAssetLanguagePair {
    videos?:boolean;
    selection_id:string;operation_id:string;name:string;folder:string;import_kinds:GameAssetImportKinds;
}
export interface GameAssetClientPorts {
    api:ApiClient;EventSource?:typeof EventSource;crypto?:Pick<Crypto,'subtle'>;
    /** Testable hash port. Browsers use WebCrypto SHA-256 on one bounded part. */
    hashPart?(data:ArrayBuffer):Promise<string>;
    delay?(milliseconds:number):Promise<void>;
}
export interface GameAssetHashOptions {signal?:AbortSignal;onProgress?(done:number,total:number):void;}
export interface GameAssetHashPorts {Worker?:typeof Worker;workerUrl?:string;}
export interface GameAssetFileHasher {
    /** SHA-256 runs locally in a worker, using 1 MiB chunks and weak File caches. */
    hashFile(file:File,options?:GameAssetHashOptions):Promise<string>;
    cancel():void;dispose():void;
}
export interface GameAssetCandidate {
    profile_id:string;version:string;root:string;confirmed:boolean;missing:string[];fingerprint_count:number;
    mismatch?:string;
    blocked?:string;
}
export interface GameAssetDetection {
    matched:boolean;status:'confirmed'|'ambiguous'|'unverified'|'no_match';candidates:GameAssetCandidate[];
    /** Keep game folders out of the generic text importer, even on version mismatch. */
    game_folder?:boolean;
    folder_issue?:string;
    profile_id?:string;root?:string;selected_files:number;ignored_files:number;
}
export interface GameAssetInputOptions {directory?:boolean;signal?:AbortSignal;}
export interface GameAssetDetectionProgress {
    name:string;done:number;total:number;
    checkedBytes:number;plannedBytes:number;filesDone:number;filesTotal:number;
}
export interface GameAssetDetectionOptions extends GameAssetInputOptions {
    resolve?(matches:GameAssetCandidate[]):Promise<Set<GameAssetCandidate>>;
    hashFile(file:File,options?:GameAssetHashOptions):Promise<string>;
    onProgress?(value:GameAssetDetectionProgress):void;
}
export interface WizardBridge {
    read(owner:string):unknown;
    write(owner:string,data:unknown):Promise<boolean>;
    onReady(owner:string,callback:(values:GameAssetLanguagePair & {projectId:string;import_kinds:GameAssetImportKinds})=>Promise<boolean>,options?:{stage?:'project'|'enrichment'}):()=>void;
}
export interface GameAssetsMountPorts extends GameAssetClientPorts, GameAssetHashPorts {
    document:Document;bridge:WizardBridge;
    translate(key:string,values?:Record<string,string|number>):string;
    hashFile?(file:File,options?:GameAssetHashOptions):Promise<string>;
}
export interface GameAssetsWizard {
    isEnabled():boolean;hasPending():boolean;isGraphicsOnly():boolean;isBusy():boolean;
    /** Fresh canonical metadata only; reading it never fetches external data. */
    sourceCounts():{dialogue:number;image:number}|null;
    selectedProfileName():string;
    needsVNRescan(targetLocale:string):boolean;
    selectedProfile():Pick<GameAssetProfile,'profile_id'|'version'|'vndb_id'|'source_locales'>|null;
    reset(value?:GameAssetDraft|null,options?:{import_kinds?:GameAssetImportKinds}):void;readDraft():GameAssetDraft;
    importFiles(values:{name:string;folder:string;source_locale:string;target_locale:string;import_kinds:GameAssetImportKinds;videos?:boolean}):Promise<GameAssetReceipt>;
    /** Changes only the publication scope; native archives remain complete.
     * Existing operations accept only their identical frozen selection. */
    setImportKinds(import_kinds:GameAssetImportKinds,options?:{detected?:boolean}):Promise<boolean>;
    /** Detaches this view only; accepted server operations continue. */
    detach():void;resume(options?:GameAssetReadOptions):Promise<GameAssetReceipt>;
    cancelImport():Promise<GameAssetReceipt>;
    /** sourceLocked freezes native selection while an ordinary import intent is unresolved. */
    sync(values:{busy:boolean;projectExists:boolean;finalizing:boolean;sourceLocked?:boolean}):void;
    projectDraft(project:GameAssetProject):Promise<GameAssetDraft|null>;
    load():Promise<GameAssetProfile[]>;
    /** Only unique, fully fingerprint-confirmed recipes are selected automatically. */
    selectInputFiles(files:File[],options?:GameAssetInputOptions):Promise<GameAssetDetection>;
    /** Before a durable operation, the grant remains in memory like File handles.
     * Reopening a pre-upload draft requires selecting the installation again.
     * An experimental VN description stays scoped to the opaque selection. */
    selectLibrarySelection(selection:GameLibrarySelection):Promise<void>;
    cancelDetection():void;
    /** Last automatic scan facts; manual recipe selection is read from readDraft(). */
    getDetection():GameAssetDetection|null;
    hashFile(file:File,options?:GameAssetHashOptions):Promise<string>;
}
export interface GameAssetsModule {
    /** Uses exact profile paths relative to the selected directory; unrelated files are ignored. */
    selectDirectoryFiles(files:File[],profile:GameAssetProfile,options?:{root?:string}):File[];
    detectProfiles(files:File[],profiles:GameAssetProfile[],options:GameAssetDetectionOptions):Promise<GameAssetDetection>;
    createFileHasher(ports:GameAssetHashPorts):GameAssetFileHasher;
    createClient(ports:GameAssetClientPorts):GameAssetClient;
    mount(ports:GameAssetsMountPorts):Readonly<GameAssetsWizard>|null;
    validProfile(value:unknown):value is GameAssetProfile;
    validDraft(value:unknown):value is GameAssetDraft;
    emptyDraft():GameAssetDraft;
}
export interface GameAssetsRuntime {
    document:Document;scriptNekoApi:ApiClient;ScriptNekoWizardBridge:WizardBridge;
    ScriptNekoGameAssets:Readonly<GameAssetsWizard>|null;
    t(key:string,values?:Record<string,string|number>):string;
    EventSource:typeof EventSource;crypto:Crypto;Worker:typeof Worker;
}
export interface GameAssetElements {
    'np-game-assets':HTMLDetailsElement;'np-game-enabled':HTMLInputElement;
    'np-game-search':HTMLInputElement;'np-game-profile':HTMLSelectElement;
    'np-game-files':HTMLInputElement;'np-game-choose':HTMLButtonElement;
    'np-game-directory':HTMLInputElement;'np-game-choose-directory':HTMLButtonElement;
    'np-game-fields':HTMLElement;'np-standard-import':HTMLElement;
    'np-game-profile-help':HTMLElement;'np-game-file-list':HTMLElement;
    'np-game-status':HTMLElement;'np-game-status-text':HTMLElement;
    'np-game-progress':HTMLProgressElement;'np-game-retry':HTMLButtonElement;
    'np-game-new-attempt':HTMLButtonElement;
}
declare global {
    interface Window {ScriptNekoGameAssets:Readonly<GameAssetsWizard>|null;ScriptNekoWizardBridge:WizardBridge;}
}
