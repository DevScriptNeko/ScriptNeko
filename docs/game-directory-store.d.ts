/** Only the browser retains this capability; no absolute filesystem path is stored or sent. */
export interface RememberedGameDirectory extends FileSystemDirectoryHandle {
    queryPermission(options:{mode:'readwrite'}):Promise<PermissionState>;
}
export interface GameDirectorySelection {
    handle:RememberedGameDirectory;
    /** A restored handle does not grant access by itself. Regrant needs an explicit user gesture. */
    permission:PermissionState;
}
export interface GameDirectoryStore {
    get():Promise<GameDirectorySelection|null>;
    set(handle:RememberedGameDirectory):Promise<GameDirectorySelection>;
    clear():Promise<void>;
}
export interface GameDirectoryStoreModule {
    create(options:{indexedDB:IDBFactory;key:string}):Readonly<GameDirectoryStore>;
}
export interface GameDirectoryStoreFailure extends Error {
    code:'directory_store_unavailable'|'directory_store_invalid'|'directory_store_failed';
}
export interface GameDirectoryStoreBrowser {
    ScriptNekoGameDirectoryStore?:GameDirectoryStoreModule;
}
