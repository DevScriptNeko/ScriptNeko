/** Shared host UI. A confirmation never authorizes a stale command: callers recheck their scope after awaiting. */
interface ScriptNekoDialogOptions {
    title?: string;
    tone?: 'default' | 'warning' | 'danger';
    confirmLabel?: string;
    option?: {label:string; help?:string; checked?:boolean};
}
interface ScriptNekoDialogsAPI {
    confirm(message:string, options?:ScriptNekoDialogOptions):Promise<boolean>;
    confirmWithOptions(message:string, options?:ScriptNekoDialogOptions):Promise<{confirmed:boolean;checked:boolean}>;
    cancelAll():void;
}
declare var ScriptNekoDialogs:ScriptNekoDialogsAPI;
interface Window { ScriptNekoDialogs:ScriptNekoDialogsAPI; }
