/** Public ScriptNeko browser API 2. Reference this file from a plugin's JS/TS.
 * Implementations are trusted same-origin extensions, not sandboxed code. */
interface ScriptNekoHost {
    readonly surface: 'dashboard' | 'translator' | 'editor';
    readonly projectId: string | null;
    /** Lookup a local key in this plugin's locales/{language}.json catalog.
     * Missing translations use the plugin's English catalog. */
    t(key: string, values?: Readonly<Record<string,string|number>>): string;
    /** Panel body; automatically removed on failed setup or disposal. */
    mount(title: string, options?: {slot:'characters.import'|'wizard.context'|'wizard.start'|'wizard.enrichment'}): HTMLDivElement;
    /** SDK 2.2. Available only on dashboard with a declared wizard slot.
     * Drafts belong to the core wizard, not a parallel plugin storage resource. */
    readonly wizard?: ScriptNekoWizard;
    /** Host-owned saved/draft status; importing must wait for a ready, clean owner. */
    projectState(options?: {projectId?:string}): Readonly<{ready:boolean;dirty:boolean;busy:boolean}>;
    /** One immutable pending command, scoped to installation, actor, project and plugin.
     * Session storage survives reload in this tab. JSON commands are limited to
     * 256 KiB encoded as UTF-8. Read values are clones. Call write
     * before EVERY transport attempt; false blocks transport (including stale CAS,
     * corrupt/blocked storage). Never replace a pending intent; clear after a validated
     * receipt or explicit resolution. Multiple calls for the same name share one owner. */
    commandJournal<T extends Record<string,unknown>>(name:string, options:{projectId?:string;validate:(value:unknown)=>boolean}): ScriptNekoCommandJournal<T>;
    /** Notify canonical project owners after an acknowledged import. No DOM mutation. */
    beforeEnrichmentApply(projectId?:string):boolean;
    enrichmentApplyState(projectId:string,busy:boolean):void;
    /** Forward the unchanged server receipt. configuration_revision binds the
     * acknowledged import to its exact canonical configuration, separate from
     * the enrichment resource revision. A later write requires explicit reload. */
    enrichmentApplied(snapshot: {project_id:string;revision:string;configuration_revision:string;[key:string]:unknown}):void;
    /** Listener receives its own copy. Returned unsubscribe is idempotent.
     * SDK 2.20: wizard:project-changed includes {projectId,active,gameProfile}, where
     * gameProfile is null or {profile_id,version,vndb_id?} from the selected
     * canonical native profile. This metadata does not authorize a network fetch. */
    on<T = unknown>(event: string, listener: (detail: T) => void | Promise<void>): () => void;
    /** Register synchronous cleanup for plugin-owned timers/resources. */
    onDispose(cleanup: () => void): () => void;
    /** Aborting on dispose cancels the browser wait, not server side effects.
     * HTTP failures expose ApiError.code/status/requestId/uncertain (frontend-sdk.d.ts).
     * Default action timeout is 120s. No automatic retries. */
    action<T = unknown>(name: string, payload?: Record<string, unknown>, options?: {projectId?:string}): Promise<T>;
}

interface ScriptNekoCommandJournal<T extends Record<string,unknown>> {
    read():T|null;
    write(command:T):boolean;
    clear():boolean;
    problem():string|null;
}

type ScriptNekoJSON = null | boolean | number | string | ScriptNekoJSON[] | {[key:string]:ScriptNekoJSON};

interface ScriptNekoWizard {
    /** A cloned plugin-owned field in the single core wizard draft. */
    read():Record<string,ScriptNekoJSON>|null;
    /** JSON objects/null only, 256 KiB UTF-8. False blocks dependent work. */
    write(value:Record<string,ScriptNekoJSON>|null):Promise<boolean>;
    /** Suggest a name (200 characters) or prompt (100000 characters).
     * The owner preserves fields the user already edited. No private DOM writes. */
    suggest(value:{name?:string;prompt?:string}):Promise<boolean>;
    /** Lock wizard navigation/closing while plugin preparation is in progress.
     * Disposal always releases this plugin's preparation lock. */
    busy(value:boolean):void;
    /** Run after upload establishes a canonical project, before completing the wizard.
     * SDK 2.18: declaring wizard.enrichment defers this callback until the user
     * continues past the enrichment step after Glossary. Earlier steps and
     * restoring their drafts never trigger late enrichment. Later steps and
     * finalization may reconcile the same acknowledged operation idempotently.
     * Return true only after all work is acknowledged. False/error blocks completion.
     * The returned unsubscribe and SDK disposal remove the callback. */
    onReady(callback:(value:{projectId:string})=>Promise<boolean>|boolean):()=>void;
}

interface ScriptNekoSDK {
    readonly apiVersion: 2;
    readonly sdkVersion: "2.27.0";
    readonly surface: ScriptNekoHost['surface'];
    readonly projectId: string | null;
    readonly defaultProvider: string;
    readonly providers: ReadonlyArray<Readonly<{id: string; name: string}>>;
    selectProvider(select: HTMLSelectElement, id: string): void;
    /** Synchronous registration. May return a synchronous cleanup function. */
    register(id: string, setup: (host: ScriptNekoHost) => void | (() => void)): void;
    /** Page-local cleanup only; does not disable the server plugin. */
    dispose(id: string): void;
}

declare const ScriptNeko: ScriptNekoSDK;
interface Window {readonly ScriptNeko: ScriptNekoSDK;}
