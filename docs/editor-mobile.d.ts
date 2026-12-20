import type {EditorLifetime} from './editor-runtime';
export interface MobilePorts{
    document:Document;window:Window&typeof globalThis;createLifetime():EditorLifetime;
    /** Uses the host catalog; composition waits for I18N.ready before mounting. */
    t(key:string):string;
    actions:Readonly<{closeStickyMaximize():void;toggleStickyNotes():void;toggleNotifDropdown():void;
        closeUserMenu():void;closePresenceMenu():void;closeAssignDropdown():void;closeLockModal():void;closeChat():void}>;
    searchMore():Promise<void>;searchHasMore():boolean;historyMore():Promise<void>;historyHasMore():boolean;
}
export interface MobileController{
    /** Release mobile drawers/options and their nested menus through their owners before explicit navigation. */
    closeTransient():void;
    suspend():void;resume():void;dispose():void;
}
declare global{const ScriptNekoEditorMobile:Readonly<{create(ports:MobilePorts):MobileController}>;}
