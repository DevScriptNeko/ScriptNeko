import type {EditorLifetime} from './editor-runtime';
export type PolicyField = 'allow_chat'|'allow_user_uploads'|'stats_public'|'allow_graphics'|'allow_guest_edit'|'download_allow_user'|'download_allow_guest';
export interface SettingsResult {
    success: boolean; code?: string; error?: string; uncertain?: boolean;
    revision?: string; info_text?: string; project_id?:string; graphics_available?:boolean;
    allow_chat?: boolean; allow_user_uploads?: boolean; stats_public?: boolean; allow_graphics?:boolean;
    allow_guest_edit?: boolean; download_allow_user?: boolean; download_allow_guest?: boolean; has_password?: boolean;
}
export interface FeatureSnapshot extends SettingsResult {
    success:true; project_id:string; revision:string;
    allow_chat:boolean; allow_user_uploads:boolean; stats_public:boolean; allow_graphics:boolean;
    /** Response-only current account/project authority, not a desired flag. */
    graphics_available:boolean;
}
export interface TunnelState {status: string; url?: string; error?: string}
export interface SettingsPorts {
    document: Document; window: Window & typeof globalThis; folder: string; projectId: string; isAdmin: boolean;
    createLifetime(): EditorLifetime;
    /** A module ceiling; administration and note storage stay in their existing owners. */
    canUseNotes?(): boolean;
    request(path: string, method?: string, body?: Readonly<Record<string, unknown>>): Promise<SettingsResult>;
    tunnel(action: 'status'|'start'|'stop'): Promise<{state: TunnelState|null; unavailable?: boolean}>;
    prepareBatch(): void; closeBatch(): void; invalidateGroups(): void; loadGroups(): Promise<void>;
    readPreference(key: string): string|null; writePreference(key: string, value: string): void;
    t(key: string): string; format(key:string, values:Record<string,string>):string;
    confirm(message:string):Promise<boolean>; toast(message: string, kind: string): void;
}
export interface ProjectSettingsController {
    start(): void; open(): void; close(): void; switchTab(target: HTMLElement, tab: string): void;
    saveFeatures(): Promise<void>; saveAccess(): Promise<void>;
    setPassword(): Promise<void>; clearPassword(): Promise<void>;
    saveInfo(): Promise<void>; loadSidebar(): Promise<void>; toggleSidebar(): void;
    toggleTunnel(): Promise<void>; copyTunnelLink(): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorProjectSettings: Readonly<{create(ports: SettingsPorts): ProjectSettingsController}>;}
