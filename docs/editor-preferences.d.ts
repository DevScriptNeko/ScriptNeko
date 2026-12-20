import type {EditorLifetime} from './editor-runtime';
/** Only public account spelling preferences reach the editor. Guest sessions
 * have no account controller and keep their toggle in memory. */
export interface SpellingPreferences {
    state(): {values: {enabled: boolean; language: string}}|null;
    load(): Promise<unknown>;
    setEnabled(enabled: boolean): Promise<unknown>;
    subscribe(listener: () => void): () => void;
}
export interface PreferencePorts {
    document: Document;
    createLifetime(): EditorLifetime;
    readPreference(key: string): string|null;
    writePreference(key: string,value: string): void;
    readGlobal(key: string): string|null;
    writeGlobal(key: string,value: string): void;
    t(key: string): string;
    spelling: SpellingPreferences|null;
    targetLocale: string;
    spellcheckOverlay(enabled: boolean, language: string): void;
    refreshTags(): void;
    refreshCounters():void;
    markCommentsSeen(): Promise<void>;
}
export interface PreferenceController {
    /** Restore account/project preferences, including the resource choice and
     * collapsed panels. The files drawer ignores desktop collapse on mobile. */
    start(): void;
    spellcheckEnabled(): boolean;
    spellcheckLanguage(): string;
    toggleSpellcheck(enabled: boolean): void;
    changeFontSize(delta: number): void;
    setCharacterLimit(value:string):void;
    toggleFocusMode(): void;
    toggleUserMenu(): void;
    closeUserMenu(): void;
    /** Select an available dialogue resource tab and remember it for this
     * account/project. Entry publication, focus and resume preserve that choice. */
    switchTab(name: string): void;
    tagHighlightEnabled(): boolean;
    setTagHighlight(enabled: boolean): void;
    renderTagPills(html: string): string;
    toast(message:string,kind?:string):void;
    suspend(): void;
    /** Restore lifecycle bindings and retained panel presentation without
     * resetting resource selection, glossary search or editor drafts. */
    resume(): void;
    dispose(): void;
}
declare global{const ScriptNekoEditorPreferences: Readonly<{create(ports:PreferencePorts):PreferenceController}>;}
