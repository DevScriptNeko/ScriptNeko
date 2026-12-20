import type {TaskAttachment, TaskGraphicLink, TaskReaction, TaskReactionUsers} from './editor-tasks';
export interface PostComposer {
    readonly files: ReadonlyArray<File>;
    mount(): void;
    reset(): void;
    acknowledge(files: ReadonlyArray<File>): void;
    setBusy(busy: boolean): void;
    suspend(): void;
    dispose(): void;
}
export interface TaskPostMediaPorts {
    document: Document; window: Window & typeof globalThis;
    listen(group:string,node:EventTarget,type:string,action:(event:Event)=>void):void;
    attachmentUrl(taskId:number,attachmentId:number):string;
    mentionUsers():ReadonlyArray<Readonly<{id:number;username:string}>>;
}
export interface TaskPostMedia {
    composer(container:HTMLElement,textarea:HTMLTextAreaElement,group:string):PostComposer;
    emojiEditor(container:HTMLElement,textarea:HTMLTextAreaElement,group:string):()=>void;
    attachments(container:HTMLElement,taskId:number,files:ReadonlyArray<Readonly<TaskAttachment>>,group:string,remove:(id:number)=>void):void;
    /** Append protected graphics references to an attachment tile container. No upload/delete semantics. */
    graphics(container:HTMLElement,links:ReadonlyArray<Readonly<TaskGraphicLink>>,group:string):void;
    reactions(container:HTMLElement,reactions:ReadonlyArray<Readonly<TaskReaction>>,group:string,options:Readonly<{
        canReact:boolean; busy:boolean;
        change:(reaction:string|null)=>void;
        users:(reaction:string,offset:number)=>Promise<TaskReactionUsers>;
    }>):void;
    release(group:string):void;
    suspend():void;
    dispose():void;
}
declare global {const ScriptNekoTaskPostMedia:(ports:TaskPostMediaPorts)=>TaskPostMedia;interface Window {ScriptNekoTaskPostMedia:typeof ScriptNekoTaskPostMedia}}
