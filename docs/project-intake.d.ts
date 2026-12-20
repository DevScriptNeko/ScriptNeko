/** Loose source collection consumed by the canonical project import endpoint.
 * Directory selection strips only the selected root and retains subdirectories.
 * Native game inputs are handled separately by GameAssetsWizard.
 */
export interface ProjectInputSelection {
    kind:'zip'|'files';
    import_kinds:Array<'dialogue'|'image'>;
    files:Array<{path:string;file:File}>;
    ignored:number;
    bytes:number;
}
export interface ProjectIntakeModule {
    readonly MAX_BYTES:number;
    readonly MAX_FILES:number;
    counts(files:File[]):{dialogue:number;image:number};
    /** Rejects unsafe paths, collisions and oversized collections before upload.
     * Unsupported files in a directory are ignored; loose files are explicit.
     */
    select(files:Iterable<File>|ArrayLike<File>,options?:{directory?:boolean;import_kinds?:Array<'dialogue'|'image'>}):ProjectInputSelection;
    /** Content identity for retry; the server independently hashes every byte. */
    fingerprint(selection:ProjectInputSelection,hashFile:(file:File)=>Promise<string>,crypto?:Pick<Crypto,'subtle'>):Promise<string>;
}
