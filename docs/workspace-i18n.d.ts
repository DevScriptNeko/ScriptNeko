export interface UiLanguage {readonly language:string;readonly name:string;readonly native_name:string;readonly direction:'ltr'|'rtl'}
export interface I18nOwner {
    t(key:string,values?:Readonly<Record<string,string|number>>):string;
    getLang():string;
    /** Lazy-load a locale and commit atomically; the latest selection wins. */
    setLang(language:string):Promise<string>;
    readonly ready:Promise<string>;
    apply(language?:string,scope?:ParentNode):void;
    /** Re-discover declarative files without reloading or changing user drafts. */
    refresh():Promise<ReadonlyArray<UiLanguage>>;
    readonly langs:ReadonlyArray<string>;
    readonly languages:ReadonlyArray<UiLanguage>;
}
export interface WorkspaceI18n {
    text(key:string,values?:Readonly<Record<string,string|number>>):string;
    /** Mark known UI text, not user supplied content. Reapplied by the shared I18N owner. */
    label(node:Element,key:string,attribute?:'text'|'placeholder'|'title'|'aria-label'|'label'|'data-label',values?:Readonly<Record<string,string|number>>):void;
}
export interface WorkspaceI18nRuntime {I18N:I18nOwner;ScriptNekoWorkspaceI18n:Readonly<WorkspaceI18n>}
declare global {
    interface Window {ScriptNekoWorkspaceI18n:Readonly<WorkspaceI18n>}
    const ScriptNekoWorkspaceI18n:Readonly<WorkspaceI18n>;
}
