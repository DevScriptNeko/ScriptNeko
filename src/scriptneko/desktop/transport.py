"""Authenticated Local Device API transport; no UI imports or proxy/redirects."""
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from uuid import UUID

from scriptneko.sdk.local_device import LOCAL_DEVICE_API, LocalDeviceClient


class NativeTransport:
    def __init__(self, base_url, project_id, token):
        # Share the public device boundary, including numeric loopback validation.
        client = LocalDeviceClient(base_url, project_id, token, timeout=2)
        self.base_url, self.identity = client.base_url, None
        self.project_id = client.project_id
        self.handshake_url = client.base_url + '/api/v1/local-device/projects/' + project_id + '/native/handshake'
        self.headers = {'Authorization': 'Bearer ' + token,
                        'X-ScriptNeko-Device-API': str(LOCAL_DEVICE_API)}
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        # The public device boundary accepts only direct numeric HTTP loopback.
        # build_opener() also constructs an unused HTTPS context and loads the
        # Windows trust store on every launch. Keep only our HTTP handlers;
        # redirects remain disabled and environment proxies are never read.
        self.opener = urllib.request.OpenerDirector()
        for handler in (urllib.request.HTTPHandler(), urllib.request.HTTPDefaultErrorHandler(),
                        urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler(), NoRedirect()):
            self.opener.add_handler(handler)
        self.stopped = threading.Event()
        self.stream = None
        self.thread = None
        # HTTPResponse is not safe to close concurrently with readline: close
        # can clear its internal fp while the chunk decoder still uses it.
        self.stream_lock = threading.Lock()

    def project_url(self, resource):
        if not self.identity:
            raise ValueError('Native handshake required before project requests')
        return (self.base_url + '/api/v1/local-device/projects/'
                + urllib.parse.quote(self.identity['project_id'], safe='') + '/native/' + resource)

    def request(self, path):
        if not re.fullmatch(r'/state(?:\?index=-?[0-9]{1,20})?', path):
            raise ValueError('Unsupported native read')
        result = self._request(self.project_url(path.removeprefix('/')), timeout=10)
        if result.get('success'):
            self._state(result)
        return result

    def _state(self, result):
        spelling = result.get('spelling')
        if (not isinstance(spelling, dict) or set(spelling) != {'enabled', 'language', 'revision', 'dictionaries_generation'}
                or type(spelling['enabled']) is not bool or not isinstance(spelling['language'], str)
                or len(spelling['language']) > 63
                or (spelling['language'] and not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', spelling['language']))
                or not isinstance(spelling['revision'], str) or not re.fullmatch('[0-9a-f]{64}', spelling['revision'])
                or type(spelling['dictionaries_generation']) is not int or spelling['dictionaries_generation'] < 0):
            raise ValueError('Invalid native spelling preferences')
        if any(type(result.get(key)) is not int for key in ('index', 'live_index', 'total')):
            raise ValueError('Invalid native navigation')
        index, live, total = result['index'], result['live_index'], result['total']
        if 'entry' not in result or total < 0:
            raise ValueError('Invalid native state')
        entry = result['entry']
        if entry is None:
            if (index, live, total) != (-1, -1, 0):
                raise ValueError('Invalid empty native state')
            return
        if not 0 <= index < total or not -1 <= live < total:
            raise ValueError('Invalid native navigation')
        self._entry_identity(entry)
        if type(entry.get('revision')) is not int or entry['revision'] < 0:
            raise ValueError('Invalid native entry revision')
        if any(not isinstance(entry.get(key), str) for key in ('source_text', 'target_text', 'speaker', 'file_key', 'target_locale')):
            raise ValueError('Invalid native entry text')

    def _entry_identity(self, entry):
        if not isinstance(entry, dict) or not self.identity or entry.get('project_id') != self.identity['project_id']:
            raise ValueError('Reconnect from editor: native project identity is missing or different')
        try:
            UUID(entry['document_id'])
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            raise ValueError('Reconnect from editor: native document identity required') from error
        if type(entry.get('id')) is not int or not 1 <= entry['id'] < 2**63:
            raise ValueError('Invalid native entry identity')

    def save(self, command):
        self._entry_identity(command)
        project, document, entry = command['project_id'], command['document_id'], command['id']
        body = {'target_text':command['content'], 'expected_revision':command['expected_revision'],
                'operation_id':command['operation_id']}
        url = (self.base_url + '/api/v1/local-device/projects/' + urllib.parse.quote(project, safe='')
               + '/documents/' + urllib.parse.quote(document, safe='') + '/entries/' + str(entry))
        result = self._request(url, body, method='PATCH')
        if result.get('success'):
            entries = result.get('entries')
            if not isinstance(entries, list) or len(entries) != 1 or result.get('operation_id') != command['operation_id']:
                raise ValueError('Invalid save receipt')
            saved = entries[0]
            self._entry_identity(saved)
            if (saved['id'] != entry or saved['document_id'] != document
                    or type(saved.get('revision')) is not int or saved['revision'] < command['expected_revision']
                    or saved.get('target_text') != command['content']):
                raise ValueError('Invalid save receipt')
        elif result.get('code') in {'conflict', 'locked'} and not result.get('uncertain'):
            current = result.get('current')
            self._entry_identity(current)
            if (current['id'] != entry or current['document_id'] != document
                    or type(current.get('revision')) is not int or current['revision'] < 0
                    or not isinstance(current.get('target_text'), (str, type(None)))):
                raise ValueError('Invalid conflict response')
        return result

    def _request(self, url, payload=None, *, method='GET', timeout=2):
        headers = self.headers | {'Accept': 'application/json'}
        data = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError('Device response too large')
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError('Invalid device response')
            # An unsuccessful HTTP response can never acknowledge a write.
            if response.status >= 500:
                return {'success': False, 'uncertain': True, 'code':'transport_unavailable', 'error': 'Server unavailable'}
            if response.status >= 400:
                result['success'] = False
            elif response.status != 200:
                return {'success':False, 'uncertain':True, 'code':'transport_invalid_response', 'error':'Unexpected server response'}
            elif type(result.get('success')) is not bool:
                raise ValueError('Invalid success flag')
            return result

    def handshake(self):
        self.identity = None
        result = self._request(self.handshake_url)
        if not result.get('success') or type(result.get('api_version')) is not int or result.get('api_version') != LOCAL_DEVICE_API:
            raise ValueError('Reconnect from the editor: incompatible or unauthorized native client')
        try:
            for key in ('server_id', 'project_id'):
                value = result[key]
                if not isinstance(value, str) or value not in (UUID(value).hex, str(UUID(value))):
                    raise ValueError('Noncanonical device identity')
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            raise ValueError('Invalid device identity') from error
        if (result['project_id'] != self.project_id or not isinstance(result.get('project_name'), str)
                or not result['project_name'] or type(result.get('actor_id')) is not int
                or not 1 <= result['actor_id'] < 2**63):
            raise ValueError('Invalid device identity')
        self.identity = dict(result)
        return result

    def listen(self, opened, changed, closed):
        """Callbacks run on the worker; callers must dispatch to their UI queue."""
        if self.stopped.is_set() or self.thread and self.thread.is_alive():
            return
        def worker():
            response = None
            try:
                request = urllib.request.Request(self.project_url('events'), headers=self.headers |
                    {'Accept': 'text/event-stream', 'Cache-Control': 'no-cache'})
                response = self.opener.open(request, timeout=20)
                self.stream = response
                if self.stopped.is_set():
                    return
                if response.status != 200 or response.headers.get_content_type() != 'text/event-stream':
                    raise ValueError('Invalid native event stream')
                opened()
                while not self.stopped.is_set():
                    with self.stream_lock:
                        if self.stopped.is_set():
                            break
                        line = response.readline(65537)
                    if not line or len(line) > 65536:
                        break
                    if line.startswith(b'data:'):
                        if not re.fullmatch(rb'data: [0-9]{1,20}\r?\n', line):
                            raise ValueError('Invalid native event')
                        changed()
            except urllib.error.HTTPError as error:
                response = error  # HTTPError owns a response stream, too.
            except (OSError, ValueError):
                pass
            finally:
                if response is not None:
                    try:
                        with self.stream_lock:
                            response.close()
                    except OSError:
                        pass
                if self.stream is response:
                    self.stream = None
                if not self.stopped.is_set():
                    closed()
        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.start()

    def close(self):
        self.stopped.set()
        response, self.stream = self.stream, None
        if response is not None:
            # Serialize with the reader on a worker, never wait on the UI.
            def close_stream():
                try:
                    with self.stream_lock:
                        response.close()
                except (OSError, ValueError):
                    pass
            threading.Thread(target=close_stream, daemon=True).start()
