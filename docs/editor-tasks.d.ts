import type {EditorLifetime} from './editor-runtime';
export interface TaskContext {document_id?: string; file_key: string; entry_id: number; unit_id?: string|null}
export interface TaskRow {
    ai_origin?: {run_id:string;proposal_id:string;role:'translator'|'proofreader'|'lore'|'coordinator';provider:string|null;model:string|null}|null;
    id: number; title: string; body?: string; status: string; category: string; revision: number;
    kind: 'task'|'poll'; poll?: Readonly<TaskPoll>|null;
    assigned_to?: number|null; assign_everyone?: boolean|0|1; assignee_username?: string|null;
    creator_username?: string|null; created_at?: string; can_delete?: boolean; is_seen?: boolean;
    comment_count?: number; file_key?: string|null; entry_id?: number|null; unit_id?: string|null;
    priority?: string; due_date?: string|null; labels?: ReadonlyArray<string>; progress?: number;
    checklist?: ReadonlyArray<Readonly<{id:string;text:string;done:boolean}>>;
    attachments?: ReadonlyArray<Readonly<TaskAttachment>>; reactions?: ReadonlyArray<Readonly<TaskReaction>>;
    graphic_links?: ReadonlyArray<Readonly<TaskGraphicLink>>;
}
/** An authorized reference to existing immutable graphics bytes, never a task upload. */
export interface TaskGraphicMedia {project_id:string;version_id:string;filename:string;mime:'image/png'|'image/jpeg';size:number;sha256:string;width:number;height:number;locale:string;kind:'source'|'localized';stale:boolean}
export interface TaskGraphicLink {graphic_id:string;name:string;version_id:string|null;comment_id:string|null;archived:boolean;media:Readonly<TaskGraphicMedia>}
export interface TaskPoll {closed:boolean; total_votes:number; my_option_id:number|null; can_vote:boolean; can_manage:boolean; options:ReadonlyArray<Readonly<{id:number;text:string;votes:number}>>}
export interface TaskAttachment {id:number;task_id:number;comment_id:number|null;user_id:number|null;username:string|null;filename:string;size:number;sha256:string;created_at:string;can_delete:boolean;media_type:string|null;is_image:boolean}
export interface TaskReaction {reaction:string;count:number;mine:boolean;users:ReadonlyArray<Readonly<{user_id:number|null;username:string}>>;users_truncated:boolean}
export interface TaskReactionUsers {success:boolean;users:ReadonlyArray<Readonly<{user_id:number|null;username:string}>>;total:number;offset:number;limit:number}
export interface TaskActivity {id:number;task_id:number;user_id:number|null;username:string|null;action:string;revision:number;changes:Readonly<Record<string,Readonly<{before?:unknown;after?:unknown}>>>;created_at:string}
export interface TaskComment {id: number; body: string; username?: string|null; created_at?: string;attachments?:ReadonlyArray<Readonly<TaskAttachment>>;reactions?:ReadonlyArray<Readonly<TaskReaction>>}
export type ReplySelection = {offset: number|'last'; around?: never}|{around: number; offset?: never};
/** Whole-project status counts and rounded manual progress; independent of table filters/page. */
export interface TaskCounts {
    total:number; open_count:number; relevant_unread:number;
    todo_count:number; in_progress_count:number; resolved_count:number; average_progress:number;
}
export interface TaskResult {
    success: boolean; code?: string; error?: string; operation_id?: string; task_id?: number;
    comment_id?: number; revision?: number; task?: Readonly<TaskRow>;
    tasks?: ReadonlyArray<Readonly<TaskRow>>; comments?: ReadonlyArray<Readonly<TaskComment>>;
    total?: number; limit?: number; offset?: number;
    counts?: Readonly<TaskCounts>;
    attachment_id?:number; attachment_ids?:ReadonlyArray<number>; attachments?:ReadonlyArray<Readonly<TaskAttachment>>; reactions?:ReadonlyArray<Readonly<TaskReaction>>; activity?:ReadonlyArray<Readonly<TaskActivity>>;
    graphic_links?:ReadonlyArray<Readonly<TaskGraphicLink>>;
    users?:ReadonlyArray<Readonly<{user_id:number|null;username:string}>>;
    authors?:ReadonlyArray<Readonly<{user_id:number|null;username:string|null}>>;
}
export interface TasksPorts {
    document: Document; window: Window & typeof globalThis; createLifetime(): EditorLifetime;
    readPreference(key:string):string|null; writePreference(key:string,value:string):void;
    projectId:string; projectName: string; currentUserName(): string;
    api(path: string, method?: string, payload?: Readonly<Record<string, unknown>>): Promise<TaskResult>;
    attachmentRequest(path:string,options:Readonly<{method:string;body:FormData}>):Promise<TaskResult>;
    attachmentUrl(taskId:number,attachmentId:number):string;
    attachmentArchiveUrl(taskId:number):string;
    lookupEntry(id: number): Promise<{success: boolean; file_key?: string; entry_id?: number}>;
    selectedContext(): Readonly<TaskContext>|null; captureNavigation(): () => boolean;
    navigate(file: string, entryId: number, current: () => boolean): Promise<boolean>;
    /** Whether this project surface exposes tasks; independent of account identity. */
    canAccess(): boolean;
    operationId(): string; isLoggedIn(): boolean; getUsers(): ReadonlyArray<Readonly<import('./editor-workflow').WorkflowUser>>;
    t(key: string): string; esc(text: string): string; fmtDate(date: string|undefined): string;
    toast(message: string, kind: string): void; confirm(message: string, options?: ScriptNekoDialogOptions): boolean | Promise<boolean>;
}
export interface TasksController {
    /** Automatic navigation must preserve active task forms and outstanding writes. */
    navigationReady():boolean;
    setTasksSearch(value: string): void; setTasksCategoryFilter(value: string): Promise<void>|undefined;
    gotoTasksPage(page: number): Promise<void>|undefined; setTasksStatusFilter(element: Element, status: string): Promise<void>|undefined;
    openTasks(): Promise<void>; closeTasks(): void; showTasksListView(): void; loadTasks(): Promise<void>;
    openNewTaskForm(context?: Readonly<TaskContext>|null): void; closeNewTaskForm(): void; submitNewTask(): Promise<void>;
    openTaskDetail(taskId: number): Promise<boolean|undefined>; closeTaskDetail(): void;
    deleteCurrentTask(): Promise<void>; postTaskComment(): Promise<void>; openTaskFromEntry(): void;
    /** Bounded tasks for the selected dialogue; null hides and invalidates the selection. */
    selectEntry(context: Readonly<TaskContext>|null): Promise<void>;
    readonly currentId: number|null; readonly generation: number;
    onEvent(event: string, data: Readonly<{task_id: number}>): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoTasks: (ports: TasksPorts) => TasksController;}
