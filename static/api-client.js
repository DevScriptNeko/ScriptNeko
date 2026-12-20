/* Browser HTTP boundary. No retries: operation IDs belong to the caller. */
(function (root) {
    'use strict';
    class ApiError extends Error {
        constructor(message, {code = 'http_error', status = 0, requestId = '', current, uncertain = false, data} = {}) {
            super(message); this.name = 'ApiError';
            Object.assign(this, {code, status, requestId, current, uncertain, data});
        }
        toResult() {
            return {...(this.data && typeof this.data === 'object' ? this.data : {}),
                success: false, error: this.message, code: this.code, current: this.current,
                request_id: this.requestId, uncertain: this.uncertain};
        }
    }
    const operationId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
    function createClient({fetch: transport, baseUrl, csrf = () => '', timeout = 30000, id = operationId}) {
        const origin = new URL(baseUrl).origin;
        // Explicit Response transport for binary downloads and multipart uploads.
        function raw(input, init = {}) {
            const request = input instanceof Request ? input : null;
            const url = new URL(request ? request.url : input, baseUrl);
            const headers = new Headers(init.headers || request?.headers);
            if (url.origin === origin) {
                headers.set('X-Request-ID', id());
                const method = (init.method || request?.method || 'GET').toUpperCase();
                const token = csrf();
                if (token && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) headers.set('X-CSRF-Token', token);
            }
            return transport(request || url.href, {...init, headers});
        }
        async function request(path, {json, responseType = 'json', timeoutMs = timeout, signal, ...init} = {}) {
            const url = new URL(path, baseUrl);
            if (url.origin !== origin) throw new ApiError('API requests must use the current server', {code: 'invalid_origin'});
            if (!['json', 'empty'].includes(responseType)) throw new ApiError('Unsupported response type', {code: 'invalid_response_type'});
            const requestId = id();
            const controller = new AbortController();
            let timedOut = false;
            const abort = () => controller.abort(signal.reason);
            if (signal?.aborted) abort(); else signal?.addEventListener('abort', abort, {once: true});
            const timer = timeoutMs > 0 ? setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs) : null;
            let response;
            try {
                const headers = new Headers(init.headers);
                headers.set('Accept', 'application/json'); headers.set('X-Request-ID', requestId);
                const token = csrf();
                const method = (init.method || (json === undefined ? 'GET' : 'POST')).toUpperCase();
                if (token && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) headers.set('X-CSRF-Token', token);
                if (json !== undefined) { headers.set('Content-Type', 'application/json'); init.body = JSON.stringify(json); }
                controller.signal.throwIfAborted();
                response = await transport(url.href, {...init, method, headers, signal: controller.signal, redirect: 'error'});
                controller.signal.throwIfAborted();
                const returnedId = response.headers.get('X-Request-ID') || requestId;
                if (responseType === 'empty' && response.status === 204) return null;
                if (responseType === 'empty' && response.ok) {
                    throw new ApiError('Server did not confirm an empty response', {code: 'invalid_response', status: response.status, requestId: returnedId, uncertain: true});
                }
                if (!(response.headers.get('Content-Type') || '').includes('application/json')) {
                    throw new ApiError('Server returned an invalid response', {code: 'invalid_response', status: response.status, requestId: returnedId, uncertain: true});
                }
                let data;
                try { data = await response.json(); }
                catch (error) {
                    if (controller.signal.aborted) throw error;
                    throw new ApiError('Server returned invalid JSON', {code: 'invalid_response', status: response.status, requestId: returnedId, uncertain: true});
                }
                if (!response.ok || data?.success === false) {
                    throw new ApiError(typeof data?.error === 'string' ? data.error : `Request failed (${response.status})`, {
                        code: data?.code || (response.status === 409 ? 'conflict' : 'http_error'), status: response.status,
                        requestId: returnedId, current: data?.current, uncertain: response.status >= 500, data});
                }
                return data;
            } catch (error) {
                if (error instanceof ApiError) throw error;
                const code = timedOut ? 'timeout' : controller.signal.aborted ? 'aborted' : 'network_error';
                throw new ApiError(code === 'timeout' ? 'Request timed out' : code === 'aborted' ? 'Request cancelled' : 'Could not reach the server',
                    {code, status: response?.status || 0, requestId, uncertain: true});
            } finally {
                clearTimeout(timer); signal?.removeEventListener('abort', abort);
            }
        }
        async function result(path, options) {
            try { return await request(path, options); }
            catch (error) { if (error instanceof ApiError) return error.toResult(); throw error; }
        }
        return Object.freeze({request, result, raw, operationId: id});
    }
    if (typeof module !== 'undefined') module.exports = {createClient, ApiError};
    else root.ScriptNekoApi = Object.freeze({createClient, ApiError});
})(globalThis);
