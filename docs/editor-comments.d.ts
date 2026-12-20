import type {EditorLifetime} from './editor-runtime';
import type {SuggestionRead} from './editor-suggestions';
export interface CommentEntry{readonly id:number;readonly project_id:string;readonly document_id:string;readonly unit_id:string|number;}
export interface CommentSelection{offset?:number|'last';around?:number;}
export interface CommentRecord{id:number;username:string|null;created_at:string;comment_text:string;}
export interface CommentPage{success:true;total:number;latest_id:number;offset:number;limit:number;comments:CommentRecord[];}
export interface HistoryRecord{username:string|null;ip_address?:string;edited_at:string;new_text:string|null;}
export interface CommentView{entry:Readonly<CommentEntry>;lifetime:{isCurrent():boolean};selection:CommentSelection;snapshot:CommentPage|null;readPending:boolean;}
export interface CommentPorts{
    document:Document;
    getUsers():ReadonlyArray<Readonly<{id:number;username:string;is_active?:boolean}>>;
    createLifetime():EditorLifetime;
    selected():Readonly<CommentEntry>|null;
    beginRead(name:'comments-view'|'comments'|'history'):SuggestionRead;
    readComments(id:number,query:string,signal:AbortSignal):Promise<CommentPage|{success:false;error?:string}>;
    readHistory(id:number,signal:AbortSignal):Promise<{success:true;history:HistoryRecord[]}|{success:false;error?:string}>;
    writeComment(id:number,body:Readonly<{text:string;operation_id:string}>):Promise<{success:true;comment_id:number}|{success:false;error?:string}>;
    operationId():string;
    readState:{read(entry:Readonly<CommentEntry>):number|null;mark(entry:Readonly<CommentEntry>,latest:number):Promise<unknown>};
    t(key:string):string;esc(value:string):string;fmtDate(value:string):string;linkDialogueRefs(value:string):string;
    navigateReference(reference:string):void;toast(message:string,kind:'ok'|'err'):void;onChanged?():void;
}
export interface CommentController{loadComments(id:number,selection?:CommentSelection,options?:{scroll?:boolean}):Promise<boolean>;markCommentsSeen():Promise<void>;postComment():Promise<void>;loadHistory(id:number):Promise<void>;suspend():void;resume():void;dispose():void;}
declare global{const ScriptNekoComments:(ports:CommentPorts)=>CommentController;}
