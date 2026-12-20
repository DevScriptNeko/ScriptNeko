import type {EditorLifetime} from './editor-runtime';
import type {EditorEntry} from './editor-editing';
export interface OverlaySelection {
    readonly entry: Readonly<EditorEntry>|null;
    readonly index: number;
    readonly total: number;
}
export interface OverlayWindowControl {
    start(): Promise<void>;
    style(opacity: number, frameless: boolean): void;
    move(x: number, y: number): void;
    dispose(action?: 'release'|'close'): void;
}
export interface OverlayPorts {
    document: Document;
    window: Window & typeof globalThis;
    localAllowed: boolean;
    canEdit: boolean;
    projectId: string;
    locale: string;
    stylesheet: string;
    createLifetime(): EditorLifetime;
    selection(): Readonly<OverlaySelection>;
    findEntry(id: number): Readonly<EditorEntry>|null;
    draftContent(id: number): string|null;
    prepare(id: number, text: string): boolean;
    save(id: number, text: string, entry: Readonly<EditorEntry>|null, source: Document): Promise<boolean>;
    previous(): void;
    next(): void;
    readPreference(key: string): string|null;
    writePreference(key: string, value: string): void;
    spellcheckEnabled(): boolean;
    spellcheckLanguage(): string;
    toggleSpellcheck(enabled: boolean): void;
    supported(): boolean;
    requestPiP(options: Readonly<{width:number;height:number;preferInitialWindowPlacement:boolean}>): Promise<Window>;
    showBrowserLauncher(): void;
    createWindowControl(setTitle: (title:string)=>void, onError: (message:string)=>void,
        schedule: (callback:()=>void,delay:number)=>(()=>void), cancel: (token:()=>void)=>void): OverlayWindowControl;
    t(key: string): string;
    translateDocument(scope: ParentNode): void;
    esc(text: string): string;
    toast(message: string, kind: 'ok'|'err'): void;
}
export interface OverlayController {
    open(): Promise<void>;
    openStandalone(): void;
    enterStandalone(): void;
    autostart(): void;
    target(): HTMLTextAreaElement|null;
    render(): void;
    spellcheck(enabled: boolean, language: string): void;
    suspend(): void;
    resume(): void;
    dispose(): void;
}
declare global {
    const ScriptNekoEditorOverlay: Readonly<{create(ports: OverlayPorts): OverlayController}>;
}
