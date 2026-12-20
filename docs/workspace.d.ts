import './editor-theme-api';
import type {WorkspaceI18n,I18nOwner} from './workspace-i18n';

export type WorkspaceTab = 'projects' | 'editor' | 'translator' | 'tasks' | 'characters' | 'glossary' | 'statistics' | 'graphics' | 'movies' | 'settings';
export interface WorkspaceSelection {
    history?: boolean; focus?: boolean;
    /** Explicit navigation starts at the tab's default view (Tasks list).
     * Programmatic activations resume the existing form or URL destination. */
    resetView?: boolean;
}
export interface WorkspacePresenter {
    /** Only changes presentation; editing and mutation ownership remain in their modules. */
    select(tab: string | undefined, options?: WorkspaceSelection): void;
    current(): WorkspaceTab | '';
    /** Compact desktop presentation. Mobile drawer visibility is independent. */
    collapse(enabled:boolean):void;
    collapsed():boolean;
}
export interface WorkspacePorts {
    /** The global composition binds its existing owner once. Repeated initialization returns the same presenter; a different owner is rejected. */
    globalSettings?: {openSettings(): void; closeSettings(): void};
}
export interface WorkspaceModule {init(ports?: WorkspacePorts): Readonly<WorkspacePresenter> | null}
export interface WorkspaceRuntime {
    /** Local visit timestamps, scoped to this installation/account. Only authorized cards are displayed. */
    ScriptNekoProjectHistory:Readonly<{read():Record<string,number>}>;
    I18N:I18nOwner;
    ScriptNekoWorkspaceI18n:Readonly<WorkspaceI18n>;
    ScriptNekoBrowserScope:{
        account(document:Document):ReadonlyArray<string>;
        editor(document:Document,projectId:string):ReadonlyArray<string>;
        workspace(document:Document):ReadonlyArray<string>;
        key(scope:ReadonlyArray<string>,feature:string,version:number):string;
    };
    /** Restored synchronously in the head, before any workspace layout is painted. */
    ScriptNekoWorkspaceSidebar:Readonly<{read():void;write(enabled:boolean):void;collapsed():boolean}>;
}
declare global {
    const ScriptNekoWorkspace: Readonly<WorkspaceModule>;
    interface DocumentEventMap {
        'editor:focus-changed':CustomEvent<{enabled:boolean}>;
        'module-access:stale':CustomEvent<{project_id:string}>;
        /** Published only after a validated actor/project effective feature receipt. */
        'project:graphics-enabled-changed':CustomEvent<{project_id:string;revision:string;enabled:boolean}>;
    }
}
