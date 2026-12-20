"""Official MCP Streamable HTTP on the host's WSGI port, with owned lifespan.

Optional SDK imports occur only when a configured integration starts. OAuth and
tools are injected host services; this adapter never opens a database or signs
credentials. A generation owns one loop, executor and SDK lifespan task.
"""
import asyncio
from base64 import b64encode
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import ContextVar
from copy import deepcopy
import json
import threading
import time
from urllib.parse import urlsplit


_request_work = ContextVar('scriptneko_mcp_request_work', default=None)
# The limit applies to the composed host registry, not an individual module.
# Keep startup/schema validation bounded while supporting all current modules.
MAX_TOOL_SPECIFICATIONS = 128


class _RequestWork:
    """Keep admission capacity until a disconnected request's workers finish."""
    def __init__(self, slots):
        self.slots, self.pending, self.closed = slots, 0, False
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            if self.closed:
                raise RuntimeError('MCP request already completed')
            self.pending += 1

    def finish(self):
        with self.lock:
            self.pending -= 1
            if self.closed and self.pending == 0:
                self.slots.release()

    def close(self):
        with self.lock:
            if not self.closed:
                self.closed = True
                if self.pending == 0:
                    self.slots.release()


class _BoundedRequests:
    """ASGI admission precedes SDK auth and covers outstanding DB work."""
    def __init__(self, app, slots):
        self.app, self.slots = app, slots

    async def __call__(self, scope, receive, send):
        if not self.slots.acquire(blocking=False):
            body = b'{"error":"mcp_busy"}'
            await send({'type':'http.response.start', 'status':429, 'headers':[
                (b'content-type',b'application/json'), (b'cache-control',b'no-store'),
                (b'retry-after',b'1'), (b'content-length',str(len(body)).encode())]})
            await send({'type':'http.response.body','body':body})
            return
        work = _RequestWork(self.slots)
        marker = _request_work.set(work)
        try:
            await self.app(scope, receive, send)
        finally:
            _request_work.reset(marker)
            work.close()


class ConfigurationError(ValueError):
    pass


def _configuration(getter):
    values = getter()
    if not isinstance(values, dict) or type(values.get('enabled')) is not bool:
        raise ConfigurationError('Invalid MCP configuration')
    if not values['enabled']:
        return None
    origin, epoch = values.get('public_url'), values.get('epoch')
    if not isinstance(origin, str) or not origin.isascii():
        raise ConfigurationError('Canonical HTTPS origin required')
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        raise ConfigurationError('Canonical HTTPS origin required') from None
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
            or parsed.password or parsed.path or parsed.query or parsed.fragment
            or origin != 'https://' + parsed.netloc.lower()
            or (port is not None and not 1 <= port <= 65535)):
        raise ConfigurationError('Canonical HTTPS origin required')
    if not ((type(epoch) is int and epoch >= 0) or (isinstance(epoch, str) and 1 <= len(epoch) <= 128)):
        raise ConfigurationError('MCP configuration epoch required')
    return origin, epoch


def _response(start_response, status, code):
    body = json.dumps({'error': code}, separators=(',', ':')).encode()
    start_response(status, [('Content-Type', 'application/json'),
                            ('Content-Length', str(len(body))), ('Cache-Control', 'no-store')])
    return [body]


class _Lease:
    def __init__(self, iterable, release):
        self.iterable, self.release = iterable, release
        self.iterator = iter(iterable)
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self.iterator)
        except BaseException:
            self.close()
            raise

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                if close := getattr(self.iterable, 'close', None):
                    close()
            finally:
                self.release()


class _Generation:
    def __init__(self, owner, configuration):
        self.owner, self.configuration = owner, configuration
        self.origin, self.epoch = configuration
        self.resource = self.origin + '/mcp'
        self.loop = asyncio.new_event_loop()
        self.executor = ThreadPoolExecutor(max_workers=owner.concurrency, thread_name_prefix='scriptneko-mcp-work')
        self.thread = threading.Thread(target=self._run_loop, name='scriptneko-mcp-loop', daemon=True)
        self.ready = threading.Event()
        self.stopping = threading.Event()
        self.condition = threading.Condition()
        self.close_lock = threading.Lock()
        self.workers = set()
        self.worker_request_slots = threading.BoundedSemaphore(owner.concurrency * 2)
        self.leases = 0
        self.retired = False
        self.closed = False
        self.failure = False
        self.start_failed = False
        self.cancelled_start = False
        self.lifetime = None
        self.cleanup = None
        self.wsgi = None
        self.stop_event = None

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    async def _blocking(self, function, *args, **kwargs):
        def call():
            try:
                with self.owner.app_context():
                    return True, function(*args, **kwargs)
            except Exception as exc:
                # The future completes normally even after request cancellation,
                # avoiding unhandled exception logs containing internal details.
                return False, exc
        work = _request_work.get()
        if work is not None:
            work.start()
        try:
            future = self.executor.submit(call)
        except BaseException:
            if work is not None:
                work.finish()
            raise
        with self.condition:
            self.workers.add(future)
        def finished(done):
            with self.condition:
                self.workers.discard(done)
                self.condition.notify_all()
            if work is not None:
                work.finish()
        future.add_done_callback(finished)
        success, result = await asyncio.shield(asyncio.wrap_future(future))
        if not success:
            raise result
        return result

    def current(self):
        return not self.retired and not self.stopping.is_set() and self.owner.current(self.configuration)

    async def _lifecycle(self):
        try:
            from a2wsgi import ASGIMiddleware
            from jsonschema import Draft202012Validator
            from mcp.server.auth.middleware.auth_context import get_access_token
            from mcp.server.auth.provider import AccessToken
            from mcp.server.auth.settings import AuthSettings
            from mcp.server.lowlevel.server import Server
            from mcp.server.transport_security import TransportSecuritySettings
            from mcp.types import CallToolResult, ListToolsResult, TextContent, ImageContent, Tool, ToolAnnotations
            from scriptneko.domain.mcp_image import McpImageResult

            generation = self
            specs = deepcopy(self.owner.tools.tools)
            if not isinstance(specs, (tuple, list)) or not 1 <= len(specs) <= MAX_TOOL_SPECIFICATIONS:
                raise ValueError('Bounded MCP tool specifications required')
            tools, validators, policies, security = [], {}, {}, {}
            for spec in specs:
                name, schema = spec['name'], spec['inputSchema']
                if name in validators or schema.get('type') != 'object' or schema.get('additionalProperties') is not False:
                    raise ValueError('Unique tools with strict object schemas required')
                Draft202012Validator.check_schema(schema)
                if output_schema := spec.get('outputSchema'):
                    Draft202012Validator.check_schema(output_schema)
                validators[name] = Draft202012Validator(schema)
                scopes, annotations = spec['required_scopes'], spec['annotations']
                if (scopes not in (('scriptneko:read',), ('scriptneko:read', 'scriptneko:write'))
                        or set(annotations) != {'readOnlyHint', 'destructiveHint', 'idempotentHint', 'openWorldHint'}
                        or any(type(value) is not bool for value in annotations.values())
                        or annotations['readOnlyHint'] != (scopes == ('scriptneko:read',))):
                    raise ValueError('Explicit tool authority and annotations required')
                policies[name] = (scopes, annotations)
                security[name] = [{'type': 'oauth2', 'scopes': list(scopes)}]
                tools.append(Tool(name=name, description=spec['description'], input_schema=schema,
                                  output_schema=spec.get('outputSchema'),
                                  annotations=ToolAnnotations(read_only_hint=annotations['readOnlyHint'],
                                      destructive_hint=annotations['destructiveHint'],
                                      idempotent_hint=annotations['idempotentHint'],
                                      open_world_hint=annotations['openWorldHint']),
                                  _meta={'securitySchemes': security[name]}))

            class Verifier:
                async def verify_token(self, raw):
                    if not generation.current() or len(raw) > 8192:
                        return None
                    try:
                        principal = await generation._blocking(generation.owner.oauth.verify_token, raw)
                        if (principal is None or not generation.current()
                                or principal.resource != generation.resource
                                or principal.expires_at <= time.time()
                                or type(principal.user_id) is not int or principal.user_id <= 0):
                            return None
                        return AccessToken(token=raw, client_id=principal.client_id,
                                           scopes=list(principal.scopes), expires_at=int(principal.expires_at),
                                           resource=principal.resource, subject=str(principal.user_id),
                                           claims={'iss': generation.origin, 'principal': principal})
                    except Exception:
                        return None

            def error(code, *, challenge=False, scopes=('scriptneko:read',), operation_id=None):
                challenge_error = 'insufficient_scope' if code == 'insufficient_scope' else 'invalid_token'
                metadata = {'mcp/www_authenticate': [
                    'Bearer resource_metadata="' + generation.origin + '/.well-known/oauth-protected-resource/mcp", '
                    'error="' + challenge_error + '", error_description="Reconnect ScriptNeko to continue", '
                    'scope="' + ' '.join(scopes) + '"'
                ]} if challenge else None
                body = {'success':False, 'code':code}
                if code == 'unavailable' and operation_id is not None:
                    body.update(outcome='unknown', operation_id=operation_id)
                return CallToolResult(content=[TextContent(type='text', text=json.dumps(body))],
                                      is_error=True, _meta=metadata)

            def error_code(exc):
                code = getattr(exc, 'code', 'unavailable')
                if not isinstance(code, str) or code not in {'invalid', 'forbidden', 'not_found', 'conflict',
                        'too_large', 'unavailable', 'unauthorized', 'insufficient_scope',
                        'operation_conflict', 'locked', 'precondition', 'timeout'}:
                    return 'unavailable'
                return code

            async def list_tools(ctx, params):
                return ListToolsResult(tools=tools)

            async def call_tool(ctx, params):
                token = get_access_token()
                principal = (token.claims or {}).get('principal') if token else None
                if principal is None or not generation.current():
                    return error('unauthorized', challenge=True)
                validator = validators.get(params.name)
                if validator is None:
                    return error('unknown_tool')
                scopes, annotations = policies[params.name]
                if not set(scopes) <= set(principal.scopes):
                    return error('insufficient_scope', challenge=True, scopes=scopes)
                arguments = params.arguments or {}
                if next(validator.iter_errors(arguments), None) is not None:
                    return error('invalid')
                try:
                    if annotations['readOnlyHint']:
                        result = await asyncio.wait_for(
                            generation._blocking(generation.owner.tools.invoke, params.name, arguments, principal),
                            timeout=generation.owner.read_timeout)
                        # Recheck private data after a potentially long read.
                        current = await generation._blocking(generation.owner.oauth.verify_token, token.token)
                        if (current is None or current != principal or current.expires_at <= time.time()
                                or not generation.current()):
                            return error('unauthorized', challenge=True)
                    else:
                        # Cancellation cannot stop a running DB worker. Own it
                        # through completion; command authority and deadline are
                        # checked under the writer before any commit.
                        deadline = time.monotonic() + generation.owner.write_timeout
                        async def run_command():
                            try:
                                return True, await generation._blocking(generation.owner.tools.invoke,
                                    params.name, arguments, principal, deadline=deadline)
                            except Exception as exc:
                                return False, error_code(exc)
                        command = asyncio.create_task(run_command())
                        success, result = await asyncio.shield(command)
                        if not success:
                            return error(result, challenge=result in {'unauthorized','insufficient_scope'}, scopes=scopes,
                                         operation_id=arguments.get('operation_id'))
                        # A tiny durable receipt follows a commit. A later revoke
                        # must not falsely report that this commit was rolled back.
                    if isinstance(result,McpImageResult):
                        metadata=json.dumps(result.metadata,ensure_ascii=False,allow_nan=False,separators=(',',':'))
                        data=b64encode(result.image.data).decode('ascii')
                        if len(metadata.encode('utf8'))+len(data)>generation.owner.max_result_bytes:
                            return error('too_large')
                        return CallToolResult(content=[TextContent(type='text',text=metadata),
                            ImageContent(type='image',data=data,mime_type=result.image.mime)],structured_content=result.metadata)
                    if not isinstance(result, dict):
                        return error('unavailable')
                    serialized = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                    if len(serialized.encode('utf-8')) > generation.owner.max_result_bytes:
                        return error('too_large')
                    return CallToolResult(content=[TextContent(type='text', text=serialized)], structured_content=result)
                except Exception as exc:
                    # Only stable domain codes reach the client; exception text
                    # can contain a token, path, source text or database detail.
                    code = error_code(exc)
                    return error(code, challenge=code in {'unauthorized', 'insufficient_scope'}, scopes=scopes,
                                 operation_id=arguments.get('operation_id') if not annotations['readOnlyHint'] else None)

            sdk = Server('ScriptNeko', version='7', on_list_tools=list_tools, on_call_tool=call_tool)

            async def chatgpt_tool_security(ctx, call_next):
                # The official SDK sieves standard results against the selected
                # protocol version. ChatGPT's top-level securitySchemes is an
                # extension, so attach it through the public middleware hook
                # after that sieve, alongside its backwards-compatible _meta.
                result = await call_next(ctx)
                if ctx.method == 'tools/list' and isinstance(result, dict):
                    for tool in result.get('tools', []):
                        tool['securitySchemes'] = deepcopy(security[tool['name']])
                return result

            sdk.middleware.append(chatgpt_tool_security)
            sdk_app = sdk.streamable_http_app(
                streamable_http_path='/mcp', json_response=True, stateless_http=True,
                max_request_body_size=65536, token_verifier=Verifier(),
                auth=AuthSettings(issuer_url=self.origin, resource_server_url=self.resource,
                                  required_scopes=['scriptneko:read'], validate_token_resource=True),
                transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                                             allowed_hosts=[urlsplit(self.origin).netloc],
                                                             allowed_origins=[self.origin]))
            self.stop_event = asyncio.Event()
            async with sdk_app.router.lifespan_context(sdk_app):
                self.wsgi = ASGIMiddleware(_BoundedRequests(sdk_app, self.worker_request_slots),
                                          loop=self.loop, wait_time=1.0)
                self.ready.set()
                await self.stop_event.wait()
        except BaseException:
            self.failure = True
            self.ready.set()
            raise

    def start(self, timeout=30):
        # The first generation also imports the optional SDK and validates
        # the complete registry. Request and mutation deadlines are separate.
        self.thread.start()
        self.lifetime = asyncio.run_coroutine_threadsafe(self._lifecycle(), self.loop)
        if not self.ready.wait(timeout) or self.failure:
            self.start_failed = True
            self.close(timeout=min(timeout, 1))
            raise RuntimeError('Remote MCP dependencies or startup unavailable') from None

    async def _finish_loop(self):
        # a2wsgi can cancel its responder after a client closes an iterable.
        # Give those cancellations an owned loop turn before closing the loop.
        current = asyncio.current_task()
        tasks = [task for task in asyncio.all_tasks() if task is not current]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.loop.shutdown_asyncgens()

    def close(self, timeout=30):
        deadline = time.monotonic() + max(0, timeout)
        remaining = lambda: max(0, deadline - time.monotonic())
        with self.close_lock:
            if self.closed:
                return
            self.stopping.set()
            with self.condition:
                if not self.condition.wait_for(lambda: self.leases == 0 and not self.workers, remaining()):
                    raise TimeoutError('MCP requests still active; retry close')
            if self.stop_event:
                self.loop.call_soon_threadsafe(self.stop_event.set)
            elif self.lifetime and not self.lifetime.done():
                self.cancelled_start = self.lifetime.cancel()
            if self.lifetime:
                try:
                    self.lifetime.result(timeout=remaining())
                except CancelledError:
                    # The concurrent future acknowledges cancellation before
                    # the loop necessarily runs the coroutine's cleanup.
                    if not self.cancelled_start and not (self.start_failed and self.failure):
                        raise
                except TimeoutError:
                    if not self.lifetime.done():
                        raise TimeoutError('MCP lifespan still active; retry close') from None
                    # A completed SDK startup can itself have raised TimeoutError.
                    # Finish cleanup before start() reports the startup failure.
                    if not (self.start_failed and self.failure):
                        raise
                except BaseException:
                    if not self.failure:
                        raise
            if self.thread.is_alive():
                if self.cleanup is None:
                    self.cleanup = asyncio.run_coroutine_threadsafe(self._finish_loop(), self.loop)
                try:
                    self.cleanup.result(timeout=remaining())
                except TimeoutError:
                    raise TimeoutError('MCP responder cleanup still active; retry close') from None
            self.executor.shutdown(wait=True, cancel_futures=True)
            if self.thread.is_alive():
                self.loop.call_soon_threadsafe(self.loop.stop)
                self.thread.join(remaining())
                if self.thread.is_alive():
                    raise TimeoutError('MCP loop still active; retry close')
            self.loop.close()
            self.closed = True


class McpServer:
    """WSGI callable with lazy configuration generations and explicit shutdown.

    config_getter -> {enabled: bool, public_url: canonical HTTPS origin, epoch}.
    oauth.verify_token(raw) -> frozen Principal or None.
    tools.tools -> catalog with schemas/scopes/annotations; tools.invoke accepts
    a deadline for mutations. All host calls use app_context().
    """
    def __init__(self, config_getter, oauth, tools, *, app_context=nullcontext,
                 concurrency=4, max_result_bytes=512 * 1024, read_timeout=30, write_timeout=30):
        if type(concurrency) is not int or not 1 <= concurrency <= 8:
            raise ValueError('MCP concurrency must be 1–8')
        self.config_getter, self.oauth, self.tools = config_getter, oauth, tools
        self.app_context, self.concurrency = app_context, concurrency
        self.max_result_bytes = max_result_bytes
        if not isinstance(read_timeout, (int, float)) or not 0 < read_timeout <= 60:
            raise ValueError('MCP read timeout must be positive and at most 60 seconds')
        self.read_timeout = read_timeout
        if not isinstance(write_timeout, (int, float)) or not 0 < write_timeout <= 60:
            raise ValueError('MCP write deadline must be positive and at most 60 seconds')
        self.write_timeout = write_timeout
        self.lock = threading.RLock()
        self.request_slots = threading.BoundedSemaphore(concurrency * 2)
        self.generation = None
        self.retired = []
        self.closing = False
        self.closed = False

    def current(self, configuration):
        try:
            return not self.closing and _configuration(self.config_getter) == configuration
        except Exception:
            return False

    def _select(self):
        configuration = _configuration(self.config_getter)
        if self.closing or configuration is None:
            if self.generation:
                self.generation.retired = True
                self.retired.append(self.generation)
                self.generation = None
            return None
        if self.generation and self.generation.configuration == configuration:
            return self.generation
        if self.generation:
            self.generation.retired = True
            self.retired.append(self.generation)
            self.generation = None
        # A previous startup may still be unwinding a blocking SDK import.
        # Do not allocate a new loop until the previous attempt is closed.
        pending = next((item for item in self.retired if item.start_failed), None)
        if pending is not None:
            pending.close(timeout=1)
            self.retired.remove(pending)
        generation = _Generation(self, configuration)
        try:
            generation.start()
        except Exception:
            # A slow import can outlast the startup cleanup deadline. Keep
            # ownership for _reap() or close() without serving this generation.
            if not generation.closed:
                generation.start_failed = True
                generation.retired = True
                self.retired.append(generation)
            raise
        self.generation = generation
        return generation

    def _reap(self):
        with self.lock:
            ready = [item for item in self.retired if item.leases == 0 and not item.workers]
        for item in ready:
            try:
                item.close(timeout=1)
            except TimeoutError:
                # Cleanup is retried by the next request or explicit close;
                # it must never turn a completed response into another one.
                continue
            with self.lock:
                if item in self.retired:
                    self.retired.remove(item)

    def start(self):
        with self.lock:
            self._select()
        self._reap()

    def invalidate(self):
        with self.lock:
            if self.generation:
                self.generation.retired = True
                self.retired.append(self.generation)
                self.generation = None
        self._reap()

    def reconfigure(self):
        self.invalidate()
        self.start()

    def __call__(self, environ, start_response):
        if environ.get('PATH_INFO') != '/mcp':
            return _response(start_response, '404 Not Found', 'not_found')
        if not self.request_slots.acquire(blocking=False):
            return _response(start_response, '429 Too Many Requests', 'busy')
        generation = None
        try:
            with self.lock:
                generation = self._select()
                if generation:
                    with generation.condition:
                        generation.leases += 1
            if generation is None:
                self.request_slots.release()
                return _response(start_response, '503 Service Unavailable', 'mcp_disabled')
            if environ.get('wsgi.url_scheme') != 'https':
                self._release(generation)
                return _response(start_response, '403 Forbidden', 'secure_transport_required')
            iterable = generation.wsgi(environ, start_response)
            return _Lease(iterable, lambda: self._release(generation))
        except Exception:
            if generation:
                self._release(generation)
            else:
                self.request_slots.release()
            return _response(start_response, '503 Service Unavailable', 'mcp_unavailable')

    def _release(self, generation):
        with generation.condition:
            generation.leases -= 1
            generation.condition.notify_all()
        self.request_slots.release()
        self._reap()

    def close(self, timeout=30):
        deadline = time.monotonic() + max(0, timeout)
        with self.lock:
            if self.closed:
                return
            self.closing = True
            generations = self.retired + ([self.generation] if self.generation else [])
        for generation in generations:
            generation.close(max(0, deadline - time.monotonic()))
        with self.lock:
            self.generation = None
            self.retired.clear()
            self.closed = True
