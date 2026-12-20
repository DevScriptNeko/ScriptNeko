import type {I18nOwner} from './workspace-i18n';
import type {CoverDescriptor} from './project-cover';

export interface ProgressMeter {done:number;total:number;percent:number;}
/** Saved non-empty targets different from source / all imported dialogues.
 * Percent rounds the saved-content ratio; job completion does not affect it.
 * Status describes queue activity/project pause or complete saved content. */
export interface TranslationProgress extends ProgressMeter {status:'pending'|'processing'|'paused'|'completed';}
/** Public dashboard projection; no source/target text or task body is required. */
export interface CardProject {
    id:string;folder:string;name:string;engine:string;cover:CoverDescriptor|null;
    progress:{translation:TranslationProgress;review:ProgressMeter;tasks:ProgressMeter};
}
export interface ProjectCardPorts {
    document:Document;t(key:string,values?:Readonly<Record<string,string|number>>):string;
    language:string;providerName?:string;
}
export interface ProjectCardPresenter {
    /** Clone the theme's template; routes use canonical project IDs. The Neko
     * project bar is one native link; older templates may keep separate links. */
    create(project:CardProject,ports:ProjectCardPorts):HTMLElement;
    /** Relabel card content in place from the current authorized projection. */
    fill(card:HTMLElement,project:CardProject,ports:ProjectCardPorts):HTMLElement;
}
export interface ProjectCardRuntime {ScriptNekoProjectCard:Readonly<ProjectCardPresenter>;I18N:I18nOwner;}
export interface MemberProjectsBootstrap {projects:CardProject[];providers:ReadonlyArray<{id:string;name:string}>;}
declare global {
    const ScriptNekoProjectCard:Readonly<ProjectCardPresenter>;
    interface Window {ScriptNekoProjectCard:Readonly<ProjectCardPresenter>;}
}
