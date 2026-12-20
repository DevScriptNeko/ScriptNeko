import type {EditorLifetime} from './editor-runtime';

/** Readonly project identities; matching never mutates the editor's rows. */
export interface HookEntry {
    readonly id: number;
    readonly document_id: string;
    readonly file_key: string;
    readonly unit_order: number;
    readonly source_text: string|null;
    readonly target_text: string|null;
}
export interface HookPorts {
    document: Document;
    createLifetime(): EditorLifetime;
    openSocket(url: string): WebSocket;
    /** Server-validated generated launcher intent for this page; never a saved preference. */
    launchIntent?(): Promise<boolean>;
    readIndex(current: () => boolean): Promise<Readonly<{success: boolean; error?: string; entries?: readonly unknown[]}>>;
    readPreference(key: string): string|null;
    writePreference(key: string, value: string): void;
    /** Invalidated by every selection, including A to B to A. */
    captureNavigation(): () => boolean;
    /** Composition alone owns navigation and flushes the existing Editing owner. */
    navigate(entry: Readonly<HookEntry>, current: () => boolean): Promise<'missing'|'current'|'jumped'>;
    t(key: string, values?:Readonly<Record<string,string|number>>): string;
    toast(message: string, kind: 'ok'|'err'): void;
    onError(): void;
}
export interface HookController {
    start(): void;
    settings(): void;
    saveSettings(): void;
    enable(enabled: boolean): void;
    matchField(field: 'source'|'target', enabled: boolean): void;
    resetMatches(): void;
    /** Reconnect can retain one current text until a fresh authorized index;
     * suspension, disable and disposal always discard it. */
    clearIndex(options?: Readonly<{preserveText?: boolean}>): void;
    refreshIndex(): void;
    suspend(): void;
    resume(): void;
    dispose(): void;
}
declare global {
    const ScriptNekoEditorHook: Readonly<{create(ports: HookPorts): HookController}>;
}
