/** Browser-only application of verified native export files to a user-granted game directory. */
export interface GameApplicationDigest {size:number;sha256:string;}
export interface GameApplicationSource extends GameApplicationDigest {name:string;path:string;}
export interface GameApplicationPlan {
    schema_version:1;project_id:string;source_import_id:string;fingerprint:string;
    files:ReadonlyArray<GameApplicationSource>;
}
export interface GameApplicationOutput extends GameApplicationDigest {name:string;}
export type GameApplicationPhase='checking'|'staging'|'backup'|'applying'|'committing'|'rolling_back'|'completed'|'recovery_required';
export interface GameApplicationProgress {phase:GameApplicationPhase;done:number;total:number;file?:string;}
export interface GameApplicationResult {status:'completed';operationId:string;changed:number;backup:boolean;cleanupPending?:boolean;}
export interface GameApplicationInspection {pending:boolean;operationId?:string;phase?:'prepared'|'applying'|'rolling_back'|'recovery_required'|'completed';}
export interface GameApplicationClient {
    /** Every source is verified before staging. Pending recovery blocks all new writes.
     * Abort before committing restores all changed files, then rejects with code `aborted`.
     * Rollback and the commit decision are not cancellable. Abort after the synchronous
     * committing progress event does not turn a verified successful apply into cancellation.
     */
    apply(directory:FileSystemDirectoryHandle,options:{
        plan:GameApplicationPlan;outputs:ReadonlyArray<GameApplicationOutput>;operationId:string;backup?:boolean;
        onProgress?(progress:GameApplicationProgress):void;signal?:AbortSignal;
    }):Promise<GameApplicationResult>;
    inspect(directory:FileSystemDirectoryHandle,options:{plan:GameApplicationPlan}):Promise<GameApplicationInspection>;
    /** Explicitly restores known pre-transaction bytes; external modifications are never replaced. */
    recover(directory:FileSystemDirectoryHandle,options:{plan:GameApplicationPlan;onProgress?(progress:GameApplicationProgress):void}):Promise<{
        status:'none'|'recovered'|'completed';operationId?:string;
    }>;
}
export interface GameApplicationFactory {
    create(options:{
        createHash():{update(bytes:Uint8Array):unknown;hex():string};
        fetchOutput(output:GameApplicationOutput,options:{signal?:AbortSignal}):Promise<ReadableStream<Uint8Array>>;
        /** Defaults to navigator.locks. Absence fails closed to prevent simultaneous application. */
        locks?:Pick<LockManager,'request'>;
    }):GameApplicationClient;
}
export function create(options:Parameters<GameApplicationFactory['create']>[0]):GameApplicationClient;
