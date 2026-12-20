import type {ApiOptions} from './frontend-sdk.d.ts';
export interface ProjectLinkState {
    success: true; project_id: string; enabled: boolean; expires_at: string|null; revision: string;
}
export interface CreatedProjectLink extends ProjectLinkState {token: string; entry_path: string;}
export interface TunnelState {status: 'stopped'|'starting'|'running'|'error'; url: string|null; error: string|null;}
export interface LinkClientPorts {
    request(path: string, options?: ApiOptions): Promise<unknown>;
    origin: string; t(key: string): string;
}
export interface ProjectLinkClient {
    read(projectId: string, options?: {signal?:AbortSignal}): Promise<Readonly<ProjectLinkState>>;
    create(projectId: string, revision: string, days:7|30|90, options?: {signal?:AbortSignal}): Promise<Readonly<CreatedProjectLink>>;
    revoke(projectId: string, revision: string, options?: {signal?:AbortSignal}): Promise<Readonly<ProjectLinkState>>;
    /** The secret is placed in the fragment; only HTTPS or loopback HTTP is accepted. */
    url(created: CreatedProjectLink, origin?: string): string;
    startTunnel(options?: {signal?:AbortSignal}): Promise<Readonly<TunnelState>>;
    statusTunnel(options?: {signal?:AbortSignal}): Promise<Readonly<TunnelState>>;
}
declare global {const ScriptNekoProjectLinks: Readonly<{createClient(ports:LinkClientPorts):ProjectLinkClient}>;}
