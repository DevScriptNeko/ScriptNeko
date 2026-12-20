/** Metadata-only traversal. Generic/native intake applies its own byte and codec
 * limits after recognition; this reader never reads file contents or executes code.
 */
export interface ProjectInputDropResult {
    files:File[];
    directory:boolean;
}
export interface ProjectInputDropOptions {
    signal?:AbortSignal;
    /** Lower the native selection ceiling; cannot raise it above 250000. */
    maxFiles?:number;
}
export interface ProjectInputDropModule {
    readonly MAX_FILES:number;
    readonly MAX_DEPTH:number;
    /** Snapshot DataTransfer items synchronously during the drop event, before
     * awaiting this promise. A single directory preserves Root/sub/file paths
     * in immutable webkitRelativePath properties on File wrappers.
     *
     * Supports all readEntries batches and a plain FileList fallback. Does not
     * fetch URLs, inspect EXE contents, silently ignore read failures or merge
     * different root directories. A ZIP inside a directory remains a normal
     * directory member; a loose ZIP cannot be mixed with other loose files.
     *
     * Errors carry a translatable code. Cancellation additionally has name
     * AbortError; partial results are never returned.
     */
    read(transfer:Pick<DataTransfer,'items'|'files'>,options?:ProjectInputDropOptions):Promise<ProjectInputDropResult>;
}
