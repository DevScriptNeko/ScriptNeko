import type {EditorLifetime} from './editor-runtime';
export interface PersonalNoteStore {
    load(): string; stage(text: string): void; save(force?: boolean): Promise<void>;
    refresh(published?: string|null): string; discard(): string; text(): string; problem(): string|null; dirty(): boolean;
}
export interface HistoricalNotes {items: Array<{label: string; text: string}>; failures: string[]}
export interface PersonalNotesPorts {
    document: Document; window: Window & typeof globalThis;
    account: boolean; isAdmin: boolean; key: string;
    createLifetime(): EditorLifetime;
    createStore(storage: Storage|null, journal: Storage|null): PersonalNoteStore;
    historical(storages: ReadonlyArray<Storage|null>): HistoricalNotes;
    openRecovery(sources: HistoricalNotes, translate: (key: string) => string, apply: (text: string) => boolean): void;
    confirm(message: string): boolean | Promise<boolean>;
    t(key: string): string; navigate(reference: string): boolean;
}
export interface PersonalNotesController {
    toggle(): void; maximize(): void; restore(): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoPersonalNotes: (ports: PersonalNotesPorts) => PersonalNotesController;}
