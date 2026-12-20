export interface TunnelState {readonly status:'stopped'|'starting'|'running'|'error';readonly url:string|null;readonly error:string|null}
export interface TunnelClientPorts {request:(url:string,options?:{method?:'POST';json?:{payload:Record<string,never>};timeoutMs?:number})=>Promise<unknown>}
export interface TunnelClient {available:()=>Promise<boolean>;status:()=>Promise<TunnelState>;start:()=>Promise<TunnelState>;use:()=>Promise<string>}
export interface TunnelClientFactory {createClient:(ports:TunnelClientPorts)=>TunnelClient}
declare global {var ScriptNekoMcpTunnelClient:TunnelClientFactory;}
