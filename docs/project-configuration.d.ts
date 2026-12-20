import type {ApiClient,ApiOptions} from './frontend-sdk';
import './editor-runtime';
import './editor-theme-api';
import './workspace-i18n';
import './translation-language-picker';

export interface Character {id:string;name:string;gender:'M'|'F'|'N';desc:string;aliases:string[];speakers:string[];external_refs:Array<{namespace:string;id:string}>}
export interface ConfigurationValues {
    templates:string[];
    engine:string;
    source_locale:string;
    target_locale:string;
    prompt_mode:'default'|'custom';
    prompt:string;
    story_context:string;
    characters:Character[];
}
export interface Configuration extends ConfigurationValues {
    id:string;folder:string;revision:string;context_version:number;
    glossary:ReadonlyArray<Readonly<{term:string;trans:string}>>;
    glossary_revision:string; default_project_prompt:string;
}
export interface ConfigurationCommand extends ConfigurationValues {revision:string}
export interface ConfigurationDraft {revision:string;values:ConfigurationValues}
export interface ConfigurationRecords {draft?:ConfigurationDraft;pending?:ConfigurationCommand}
export type ReadonlySnapshot<T> = T extends Array<infer Item>?ReadonlyArray<ReadonlySnapshot<Item>>:T extends object?{readonly [Key in keyof T]:ReadonlySnapshot<T[Key]>}:T;
export interface ConfigurationState {
    readonly snapshot:ReadonlySnapshot<Configuration>|null;
    readonly draft:ReadonlySnapshot<ConfigurationDraft>|null;
    readonly pending:ReadonlySnapshot<ConfigurationCommand>|null;
    readonly busy:boolean; readonly storageError:boolean;
}
export interface ConfigurationOwnerPorts {
    api:Pick<ApiClient,'request'>;projectId:string;records?:ConfigurationRecords;
    persist?(records:ConfigurationRecords):boolean;
}
export interface ConfigurationOwner {
    state():Readonly<ConfigurationState>;
    read(options?:ApiOptions):Promise<ReadonlySnapshot<Configuration>>;
    capture(values:ConfigurationValues):void;
    save(values:ConfigurationValues):Promise<ReadonlySnapshot<Configuration>>;
    retry():Promise<ReadonlySnapshot<Configuration>>;
    /** Explicitly replace the draft after a successful fresh read. */
    reload(options?:ApiOptions):Promise<ReadonlySnapshot<Configuration>>;
}
export interface ConfigurationStore {records:ConfigurationRecords;write(records:ConfigurationRecords):boolean}
export interface PreviewCommand {
    request_id:string;revision:string;line:{id:string;text:string;speaker:string|null;gender:'M'|'F'|'N'};
    prompt:string;provider:string;source_locale:string;target_locale:string;prompt_mode:ConfigurationValues['prompt_mode'];
}
export interface ConfigurationPanelPorts {
    document:Document;window:Window & typeof globalThis;api:ApiClient;projectId:string;isAdmin:boolean;
    providers?:ReadonlyArray<Readonly<{id:string;name:string}>>;store?:ConfigurationStore|null;legacyRecords?:unknown;onLegacyRecovered?():void;
    preview(api:ApiClient,projectId:string,command:PreviewCommand):Promise<string>;
    /** The host owns the bundled CSV parser; the panel owns dialect validation. */
    parseCsv:CharacterCsvParser['parse'];
}
export interface CharacterCsvParser {
    parse(source:string,options:{delimiter:string;skipEmptyLines:boolean}):{errors:unknown[];data:string[][]};
}
export interface CharacterCsvModule {
    parse(source:string,parseCsv:CharacterCsvParser['parse']):Character[];
    quote(value:string):string;
    readonly MAX_BYTES:number;readonly MAX_ROWS:number;
}
export interface ConfigurationPanel {open():Promise<void>;suspend():void;dispose():void}
export interface ConfigurationModule {
    createCommandOwner(ports:ConfigurationOwnerPorts):ConfigurationOwner;
    create(ports:ConfigurationPanelPorts):ConfigurationPanel;
    init():ConfigurationPanel|null;
    validRecords(value:unknown):value is ConfigurationRecords;
    recoverLegacyDraft(record:unknown,snapshot:Configuration):ConfigurationValues|null;
}
export interface Control extends HTMLElement {value:string;disabled:boolean;files:FileList|null;maxLength:number;rows:number;type:string;checked:boolean}
export interface Sample {id:string|number;text:string;gender?:string;speaker?:string|null;filename?:string}
export interface Member {id:number;username:string;role:string;is_active:boolean;allow_ai_chat:boolean;ai_chat_revision:number;ai_chat_limits:import('./member-ai-chat').MemberLimits;}
export interface AccountPage {items:Member[];total:number;offset:number;limit:number}
export interface Recipe {name:string;description?:string}
export interface PromptPreset {id:string;name:string;prompt:string}
export interface Problem extends Error {code?:string;uncertain?:boolean;confirmed?:boolean}
export interface Runtime {
    ScriptNekoCharacterGender?:{open(options:{api:ApiClient;projectId:string;revision:string;
        characters:ReadonlyArray<ReadonlySnapshot<Character>>;initialIds:string[];initialProvider?:string;
        getCharacter(id:string):Character|undefined;isCurrent():boolean;
        onApply(id:string,hint:'M'|'F'|'N',check:{configuration_revision:string}):boolean}):Promise<void>};
    I18N:import('./workspace-i18n').I18nOwner;
    ScriptNekoMemberAIChat:import('./member-ai-chat').Module;
    Papa:CharacterCsvParser;
    ScriptNekoCharacterCsv:CharacterCsvModule;
    ScriptNekoBrowserScope:{editor(document:Document,projectId:string):string[];key(scope:string[],feature:string,version:number):string};
    ScriptNekoDraftStore:{create(options:{storage:Storage|null;scope:string[];key:string;validate(value:unknown):boolean}):ConfigurationStore};
    ScriptNekoTranslationPreview:{preview(api:ApiClient,projectId:string,command:PreviewCommand):Promise<string>};
    ScriptNeko?:{providers:ReadonlyArray<Readonly<{id:string;name:string}>>};
}
declare global {
    const ScriptNekoProjectConfiguration:Readonly<ConfigurationModule>;
    const ScriptNekoCharacterCsv:Readonly<CharacterCsvModule>;
}
