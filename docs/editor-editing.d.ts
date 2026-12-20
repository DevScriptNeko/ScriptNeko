import type {Entry} from './frontend-sdk';
import type {EditorLifetime} from './editor-runtime';
export interface EditorEntry extends Entry {
    file_key?: string; speaker?: string|null; lock_note?: string|null;
    speaker_display_label?: string|null;
    editor_name?: string|null; last_edited_ip?: string|null; last_modified?: string;
    speaker_contexts?: ReadonlyArray<Readonly<{speaker:string; event_sheet:string; action:string; consumer:string}>>|null;
}
export interface EditorDraft {
    content: string; revision: number; project_id: string; document_id: string;
    remote?: Readonly<EditorEntry>;
    request?: Readonly<{id: number; project_id: string; document_id: string; content: string; expected_revision: number; operation_id: string}>;
}
export interface EditingResult {
    success: boolean; code?: string; error?: string; uncertain?: boolean; operation_id?: string;
    entries?: ReadonlyArray<Readonly<EditorEntry>>; current?: Readonly<EditorEntry>;
}
export type MetadataKind = 'lock'|'status';
export type MetadataChanges = Readonly<{is_locked: boolean; lock_note: string}>|Readonly<{entry_status: Entry['entry_status']}>;
export interface EditingDrafts {
    get(id: number): Readonly<EditorDraft>|undefined;
    edit(entry: Readonly<EditorEntry>, text: string): Readonly<EditorDraft>|null;
    remote(entry: Readonly<EditorEntry>): void;
    /** Only a correlated own metadata receipt with an unchanged text base may advance a draft. */
    confirmMetadata(before: Readonly<EditorEntry>, result: Readonly<EditingResult>): EditingResult|null;
    resolve(id: number, useLocal: boolean): Readonly<EditorEntry>|undefined;
    durable(): boolean;
    readonly pending: ReadonlyMap<number, Promise<EditingResult>>;
}
export interface EntryViewContext {
    index: number; total: number; queue: boolean; draft: string|null; durable: boolean;
}
export interface EntryViewPorts {
    document: Document; createLifetime(): EditorLifetime; isAdmin: boolean; canEdit: boolean;
    t(key: string, values?:Readonly<Record<string,string|number>>): string; esc(text: string): string; fmtDate(date: string|undefined): string;
    renderSource(source: string): string; inlineGlossary(source: string): void;
    renderAvatar(speaker: string): void; updatePipeline(): void; tagHighlight(): boolean;
    previous(): void; next(): void; galleryStep(direction: number): void; closeGallery(): void;
}
export interface EntryView {
    render(entry: Readonly<EditorEntry>, context: Readonly<EntryViewContext>): void;
    navigation(context: Readonly<Pick<EntryViewContext,'index'|'total'>>): void;
    remote(entry: Readonly<EditorEntry>, preserveText?: boolean): void;
    source(entry: Readonly<EditorEntry>): void;
    input(content?: string): void; saved(id: number, content: string): void; failed(id: number): void;
    counters(): void; backdrop(): void; warnTags(source: string, target: string): boolean;
    suspend(): void; resume(): void; dispose(): void;
}
export interface EditingPorts {
    document: Document; createLifetime(): EditorLifetime; drafts: EditingDrafts; view: EntryView; canEdit: boolean;
    selected(): Readonly<EditorEntry>|null; findEntry(id: number): Readonly<EditorEntry>|null;
    input(entry: Readonly<EditorEntry>, text: string, flush: () => void): void; cancelAutosave(): void;
    save(entry: Readonly<EditorEntry>, content: string): Promise<EditingResult>;
    metadata: {
        update(entry: Readonly<EditorEntry>, changes: MetadataChanges, kind: MetadataKind): Promise<EditingResult>;
        retry(entry: Readonly<EditorEntry>, kind: MetadataKind): Promise<EditingResult>;
    };
    accept(entry: Readonly<EditorEntry>): void; refreshView(): void; changed(): void;
    overlayTarget(): HTMLTextAreaElement|null; refreshOverlay(): void;
    t(key: string, values?: Record<string,string|number>): string; toast(message: string, kind: string): void;
}
export interface EditingController {
    bind(entry: Readonly<EditorEntry>, restored?: boolean): void;
    capture(): void; prepare(id: number, content: string): boolean; input(): void; flush(): void;
    save(id: number, content: string, entry?: Readonly<EditorEntry>|null, source?: Document): Promise<boolean>;
    conflict(id: number, current: Readonly<EditorEntry>, source?: Document): void;
    remote(entry: Readonly<EditorEntry>): void; accept(entries: ReadonlyArray<Readonly<EditorEntry>>): void;
    refresh(entries: ReadonlyArray<Readonly<EditorEntry>>): void;
    writeMetadata(entry: Readonly<EditorEntry>, changes: MetadataChanges, kind: MetadataKind, retry?: boolean): Promise<EditingResult>;
    toggleLock(): void; closeLockModal(): void; confirmLock(): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {
    const ScriptNekoEditorEditing: Readonly<{create(ports: EditingPorts): EditingController}>;
    const ScriptNekoEditorEntryView: Readonly<{create(ports: EntryViewPorts): EntryView}>;
}
