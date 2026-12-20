import type {ApiOptions} from './frontend-sdk';
import type {Character} from './project-configuration';
import './workspace-i18n';

/** Canonical source labels are exact, including empty narration and whitespace. */
export interface MappingSpeaker {name:string|null;count:number;samples?:string[]}
export interface MappingCharacter extends Character {portraitUrl?:string}
export interface MappingOptions {
    characters:MappingCharacter[];speakers:MappingSpeaker[];
    /** Full view lock during reads or suspension, including search and pagination. */
    disabled?:boolean;
    /** Source inspection remains navigable; all character/speaker mutations are blocked. */
    readOnly?:boolean;
    t?(key:string,values?:Readonly<Record<string,string|number>>):string;
    onChange?(characters:Character[]):void;
}
export interface MappingView {
    update(options:Partial<MappingOptions>):void;
    getValue():Character[];
    destroy():void;
}
export interface SpeakerDiscovery {
    success:true;project_id:string;configuration_revision:string;source_revision:string;recipe_names:string[];
    speakers:Array<{id:string;speaker:string;count:number;file_count:number;samples:Array<{file_key:string;source:string}>}>;
    files:Array<{file_key:string;status:'parsed'|'error';recipe_name:string|null;count:number;code?:string;recipes?:string[]}>;
    summary:{files_total:number;files_parsed:number;files_failed:number;dialogues_total:number;unknown_speaker_dialogues:number};
}
export interface CharacterWorkspacePorts {
    document:Document;window:Window & typeof globalThis;isAdmin:boolean;projectId:string;
    /** Read-only transport owned by the enclosing view lifetime. Discovery POST does not mutate. */
    read(path:string,options?:ApiOptions):Promise<unknown>;
    revision():string|null;
    recipes():string[];
    characters():Character[];
    /** True for newly introduced nonempty speaker bindings compared with the canonical snapshot. */
    requiresReview():boolean;
    /** Canonical character ID to same-origin portrait URL. */
    avatars():Record<string,string>;
    applyCharacters(characters:Character[]):void;
    active():boolean;
    /** Parent command/storage state, excluding role and this controller's own discovery read. */
    blocked():boolean;
    onBusy():void;
    errorText(error:unknown):string;
}
export interface CharacterWorkspace {
    readonly busy:boolean;
    resume():void;suspend():void;render():void;
    /** Indexed labels for members; members never invoke administrator discovery. */
    setSpeakers(names:string[]):void;
    /** Before a new normal save, never an exact pending-command retry. */
    beforeSave():Promise<boolean>;
    reset():void;dispose():void;
}
export interface CharacterWorkspaceRuntime {
    ScriptNekoProjectCharacterWorkspace:Readonly<{create(ports:CharacterWorkspacePorts):CharacterWorkspace}>;
    ScriptNekoCharacterMapping:Readonly<{mount(host:HTMLElement,options:MappingOptions):MappingView}>;
}
declare global {
    interface Window extends CharacterWorkspaceRuntime {}
    const ScriptNekoProjectCharacterWorkspace:CharacterWorkspaceRuntime['ScriptNekoProjectCharacterWorkspace'];
    const ScriptNekoCharacterMapping:CharacterWorkspaceRuntime['ScriptNekoCharacterMapping'];
}
