import type {EditorLifetime} from './editor-runtime';
export interface DeviceResult {
    success?: boolean;
    token?: string;
    hook_client?: string;
    error?: string;
    installed?: boolean;
    supported?: boolean;
    state?: LunaInstallation['state'];
    folder_name?: string|null;
    executable_path?: string|null;
    cancelled?: boolean;
    installed_now?: boolean;
}
export interface LunaInstallation {
    installed: boolean;
    supported: boolean;
    state:'not_installed'|'installed'|'expired'|'revoked'|'missing'|'changed'|'unavailable';
    folder_name: string|null;
}
export interface DevicePorts {
    document: Document;
    window: Window & typeof globalThis;
    folder: string;
    projectId: string;
    serverPython: string;
    serverAppDir: string;
    serverDataDir: string;
    localAllowed: boolean;
    createLifetime(): EditorLifetime;
    request(path: string, method: 'GET'|'POST'|'DELETE', body?: Readonly<{scope?: 'hook'|'native'|'luna-launch';language?:string;token?:string}>, options?:Readonly<{timeoutMs?:number}>): Promise<DeviceResult>;
    readPreference(key: string): string|null;
    writePreference(key: string, value: string): void;
    prepareHookSettings(): void;
    spellcheckEnabled(): boolean;
    language(): string;
    openPiP(): Promise<void>;
    openStandalone(): void;
    t(key: string): string;
    toast(message: string|undefined, kind: 'ok'|'err'): void;
}
export interface DeviceController {
    launchNativeOverlay(): Promise<void>;
    openHookSettings(): void;
    closeHookSettings(): void;
    chooseLunaFolder(): Promise<void>;
    openOverlaySettings(): void;
    closeOverlaySettings(): void;
    setLauncherOverlayMode(mode: 'pip'|'standalone'|'native', checked: boolean): void;
    openSelectedOverlay(): Promise<void>;
    downloadSelfbuildSnippet(): Promise<void>;
    revokeLocalCredentials(): Promise<void>;
    downloadGameLauncher(): Promise<void>;
    /** Remove this page's fragment capability and validate its reusable launcher purpose. */
    consumeLunaLaunchIntent(): Promise<boolean>;
    suspend(): void;
    resume(): void;
    dispose(): void;
}
declare global {const ScriptNekoEditorDevices: Readonly<{create(ports: DevicePorts): DeviceController}>;}
