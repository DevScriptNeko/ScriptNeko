import type {EditorLifetime} from './editor-runtime';
import type {Participant} from './editor-realtime';
export interface SearchEntry {
    id: number; file_key: string; unit_id: string;
    source_text: string; target_text: string;
    [field: string]: unknown;
}
export interface MatchEntry {id: number; file_key: string}
export interface SearchPage {
    success: boolean; error?: string; code?: string;
    results?: SearchEntry[]; total?: number; snapshot?: string;
}
export interface MatchPage {success: boolean; error?: string; matches?: MatchEntry[]}
/** A committed immutable snapshot. Editing controls only updates the draft until Apply. */
export interface AppliedFilters {
    readonly unapproved: boolean; readonly with_comments: boolean; readonly with_attachments: boolean;
    readonly charLimitOn: boolean; readonly char_limit: number; readonly beingEdited: boolean;
    readonly edited_by: string; readonly mine: boolean;
}
export interface SearchPorts {
    document: Document; userId: number | null;
    createLifetime(): EditorLifetime;
    request(path: string): Promise<SearchPage>;
    collectMatches(params: Record<string, string>, current: () => boolean): Promise<MatchPage>;
    collectQueue(query: string, scope: string, current: () => boolean): Promise<SearchPage>;
    participants(): ReadonlyArray<Readonly<Participant>>;
    participantId(): string | null;
    userNames(): ReadonlyArray<string>;
    entries(): ReadonlyArray<Readonly<{id: number}>>;
    filterFiles(): void;
    mineOnly(): boolean; toggleMine(): void;
    closeHistory(): void;
    restoreView(): void;
    navigateResult(result: Readonly<SearchEntry>): Promise<void>;
    activateQueue(rows: ReadonlyArray<Readonly<SearchEntry>>, query: string): void;
    t(key: string, values?: Readonly<Record<string,string|number>>): string;
    toast(message: string, type: string): void;
}
export interface SearchController {
    start(): void;
    input(query: string, immediate?: boolean): Promise<void> | undefined;
    run(query: string): Promise<void>;
    close(keepView?: boolean, keepInput?: boolean): void;
    loadMore(): Promise<void>;
    hasMore(): boolean;
    queue(): Promise<void>;
    toggleFilters(): void; clearFilters(): Promise<void>; applyFilters(): Promise<void>;
    /** Refresh matching data without committing the current form draft. */
    refreshFilters(): Promise<void>;
    /** Invalidates exact count badges after a durable data change; reads only while the panel is open. */
    invalidateFilterCounts(): void;
    populateUsers(): void;
    matches(entry: Readonly<{id: number}>): boolean;
    hasFilters(): boolean;
    fileKeys(): ReadonlySet<string> | null;
    updateInfo(): void; onPresenceChanged(): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorSearch: Readonly<{create(ports: SearchPorts): SearchController}>;}
