/* Project-scoped guest links. Secrets live only in the returned acknowledgement. */
(function(root, factory) {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else Object.assign(root,{ScriptNekoProjectLinks:api});
})(typeof globalThis === 'object' ? globalThis : this, function() {
    'use strict';
    /** @param {unknown} value */ const identity = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is Record<string,any>} */ const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
    /** @param {unknown} value */ const token = value => typeof value === 'string' && /^[A-Za-z0-9_-]{43}$/.test(value);
    /** @param {unknown} value @param {string[]} keys @returns {value is Record<string,any>} */
    const exact = (value, keys) => object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value,key));

    /** @param {import('../docs/project-link-client.d.ts').LinkClientPorts} ports
     * @returns {import('../docs/project-link-client.d.ts').ProjectLinkClient} */
    function createClient({request, origin, t}) {
        const invalid = () => {throw Object.assign(new Error(t('v3.sharing.invalidResponse')), {code:'invalid_acknowledgement',uncertain:true});};
        /** @param {string} projectId */ function base(projectId) {
            if (!identity(projectId)) return invalid();
            return '/api/v1/projects/'+projectId+'/guest-link';
        }
        /** @param {unknown} data @param {string} projectId @param {boolean} [created] */
        function validate(data, projectId, created = false) {
            if (!exact(data,['success','project_id','enabled','expires_at','revision',...(created?['token','entry_path']:[])])
                || data.success !== true || data.project_id !== projectId || typeof data.enabled !== 'boolean'
                || typeof data.revision !== 'string' || !/^[a-f0-9]{64}$/.test(data.revision)
                || !(data.expires_at === null || (typeof data.expires_at === 'string' && Number.isFinite(Date.parse(data.expires_at))))
                || (data.enabled && data.expires_at === null)
                || (created && (!data.enabled || !token(data.token) || Date.parse(data.expires_at) <= Date.now()))) return invalid();
            if (created) entryPath(/** @type {import('../docs/project-link-client.d.ts').CreatedProjectLink} */ (data));
            return Object.freeze({...data});
        }
        /** @param {import('../docs/project-link-client.d.ts').CreatedProjectLink} data */ function entryPath(data) {
            if (!identity(data.project_id) || !token(data.token) || typeof data.entry_path !== 'string'
                || !/^\/editor\/[^/?#]+\/access\?project_id=[a-f0-9]{32}$/.test(data.entry_path)) return invalid();
            let parsed;
            try {parsed = new URL(data.entry_path,'https://scriptneko.invalid');} catch {return invalid();}
            if (parsed.origin !== 'https://scriptneko.invalid' || parsed.searchParams.get('project_id') !== data.project_id) return invalid();
            return parsed.pathname+parsed.search;
        }
        /** @param {string} value */ function safeOrigin(value) {
            let parsed;
            try {parsed = new URL(value);} catch {return invalid();}
            if (parsed.username || parsed.password || parsed.pathname !== '/' || parsed.search || parsed.hash) return invalid();
            const loopback = parsed.hostname === 'localhost' || parsed.hostname === '[::1]' || /^127\.(?:\d{1,3}\.){2}\d{1,3}$/.test(parsed.hostname);
            if (parsed.protocol !== 'https:' && !(parsed.protocol === 'http:' && loopback)) {
                throw Object.assign(new Error(t('v3.sharing.insecureOrigin')), {code:'insecure_origin'});
            }
            return parsed.origin;
        }
        /** @param {import('../docs/project-link-client.d.ts').CreatedProjectLink} created @param {string} [targetOrigin] */ function url(created, targetOrigin = origin) {
            return safeOrigin(targetOrigin)+entryPath(created)+'#token='+created.token;
        }
        /** @param {string} projectId @param {{signal?:AbortSignal}} [options] */ async function read(projectId, options = {}) {
            return /** @type {import('../docs/project-link-client.d.ts').ProjectLinkState} */ (validate(await request(base(projectId),options),projectId));
        }
        /** @param {string} value */ function revision(value) {
            if (typeof value !== 'string' || !/^[a-f0-9]{64}$/.test(value)) return invalid();
            return value;
        }
        /** @param {string} projectId @param {string} stamp @param {7|30|90} days @param {{signal?:AbortSignal}} [options] */ async function create(projectId, stamp, days, options = {}) {
            if (![7,30,90].includes(days)) return invalid();
            try {
                return /** @type {import('../docs/project-link-client.d.ts').CreatedProjectLink} */ (validate(await request(base(projectId), {...options,method:'POST',json:{revision:revision(stamp),expires_in_days:days}}),projectId,true));
            } catch (error) {
                if (error instanceof Error && 'code' in error && error.code === 'secure_transport_required') error.message = t('v3.sharing.insecureOrigin');
                throw error;
            }
        }
        /** @param {string} projectId @param {string} stamp @param {{signal?:AbortSignal}} [options] */ async function revoke(projectId, stamp, options = {}) {
            return /** @type {import('../docs/project-link-client.d.ts').ProjectLinkState} */ (validate(await request(base(projectId), {...options,method:'DELETE',json:{revision:revision(stamp)}}),projectId));
        }
        /** @param {'start'|'status'} action @param {{signal?:AbortSignal}} [options] */ async function tunnel(action, options = {}) {
            const response = await request('/api/v1/plugins/cloudflare_quick_tunnel/actions/'+action,{...options,method:'POST',json:{payload:{}}});
            if (!object(response)) return invalid();
            const state = response.result;
            if (response.success !== true || !object(state) || !['stopped','starting','running','error'].includes(state.status)
                || !(state.url === null || typeof state.url === 'string') || !(state.error === null || typeof state.error === 'string')) return invalid();
            if (state.status === 'running') {
                let parsed;
                try {parsed = new URL(state.url);} catch {return invalid();}
                if (parsed.protocol !== 'https:' || !/^[a-z0-9-]+\.trycloudflare\.com$/.test(parsed.hostname)
                    || parsed.port || parsed.username || parsed.password || parsed.pathname !== '/' || parsed.search || parsed.hash) return invalid();
                return /** @type {import('../docs/project-link-client.d.ts').TunnelState} */ (Object.freeze({...state,url:parsed.origin}));
            }
            if (state.url !== null) return invalid();
            return /** @type {import('../docs/project-link-client.d.ts').TunnelState} */ (Object.freeze({...state}));
        }
        /** @param {{signal?:AbortSignal}} [options] */ const startTunnel = options=>tunnel('start',options);
        /** @param {{signal?:AbortSignal}} [options] */ const statusTunnel = options=>tunnel('status',options);
        return Object.freeze({read,create,revoke,url,startTunnel,statusTunnel});
    }
    return Object.freeze({createClient});
});
