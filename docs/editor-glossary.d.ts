import type {EditorLifetime} from './editor-runtime';
export interface GlossaryTerm {id: string; term: string; translation?: string; notes?: string}
/** Presentation only. Last-added reverses aggregate order; opaque IDs are not timestamps. */
export type GlossarySort = 'newest' | 'stored' | 'az' | 'za';
export interface GlossarySnapshot {
    success: true; revision: string; terms: ReadonlyArray<Readonly<GlossaryTerm>>;
    conflicts?: ReadonlyArray<Readonly<{term: string; previous: string; selected: string}>>;
}
export type GlossaryResult = GlossarySnapshot | {success: false; code?: string; error?: string; uncertain?: boolean};
/** A retained whole-aggregate command. Retry always uses this original CAS base. */
export interface GlossaryImportIntent {
    readonly base: Readonly<GlossarySnapshot>;
    readonly terms: ReadonlyArray<Readonly<GlossaryTerm>>;
}
export interface GlossaryClient {
    snapshot(): Readonly<GlossarySnapshot>|null;
    retry?(): Promise<GlossaryResult>;
    read(options?: {preservePending: boolean}): Promise<GlossaryResult>;
    save(terms: ReadonlyArray<Readonly<GlossaryTerm>>, base?: Readonly<GlossarySnapshot>): Promise<GlossaryResult>;
}
export interface GlossaryPorts {
    document: Document; window: Window & typeof globalThis; client: GlossaryClient;
    createLifetime(): EditorLifetime; operationId(): string;
    /** Link-only visitors may read terms but cannot manage the glossary. */
    canWrite(): boolean;
    parseCsv?(buffer: ArrayBuffer): Array<{term: string; trans: string}>;
    serializeCsv?(rows: ReadonlyArray<Readonly<{term: string; trans: string}>>): string;
    selectedSource(): string|null; onChanged(): void;
    t(key: string): string; esc(text: string): string; toast(message: string, type: string): void;
    confirm(message: string, options?: {tone: 'danger'; confirmLabel: string}): boolean | Promise<boolean>;
}
export interface GlossaryController {
    openGlossary(): void; closeGlossary(): void; loadGlossary(preservePending?: boolean): Promise<GlossaryResult|undefined>;
    cancelEditGlossaryTerm(): void; submitGlossaryTerm(): Promise<void>;
    /** Navigation updates source markers only; the read-only browser retains its query, page and selected term. */
    renderInlineGlossary(sourceText: string): void; highlightGlossary(text: string): string;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoGlossary: (ports: GlossaryPorts) => GlossaryController;}
declare global {
    const ScriptNekoGlossaryCsv: {
        parse(buffer: ArrayBuffer, parser: typeof Papa): Array<{term: string; trans: string}>;
        serialize(rows: ReadonlyArray<Readonly<{term: string; trans: string}>>): string;
    };
    const Papa: {parse(text: string, options: {delimiter: string; skipEmptyLines: boolean}): {errors: Array<unknown>; data: Array<Array<string>>}};
}
declare global {
    const ScriptNekoGlossaryClient: (request: (path: string, method?: string,
        body?: Readonly<{revision: string; terms: ReadonlyArray<Readonly<GlossaryTerm>>}>) => Promise<unknown>, path: string) => GlossaryClient;
}
