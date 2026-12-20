"""Local Device API 2 client. This module is also embedded in Luna launchers.

Only direct numeric loopback, project-scoped bearer credentials, no redirects,
no environment proxy, no logging of source, target, token or HTTP exceptions.
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from uuid import UUID

LOCAL_DEVICE_API = 2


class LocalDeviceClient:
    def __init__(self, base_url, project_id, token, timeout=3):
        parsed = urllib.parse.urlsplit(base_url)
        if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', '::1')
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ('', '/') or not parsed.port):
            raise ValueError('Direct numeric loopback URL and explicit port required')
        if not isinstance(project_id, str) or UUID(project_id).hex != project_id:
            raise ValueError('Canonical project ID required')
        if not isinstance(token, str) or not token or '\r' in token or '\n' in token:
            raise ValueError('Device credential required')
        self.base_url, self.project_id, self.token = base_url.rstrip('/'), project_id, token
        self.timeout = max(0.1, min(10, float(timeout)))
        self.connected = False

    def _request(self, path, payload=None):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        request = urllib.request.Request(self.base_url + path, headers={'Authorization': 'Bearer ' + self.token,
                                                       'Accept': 'application/json',
                                                       'Content-Type': 'application/json',
                                                       'X-ScriptNeko-Device-API': str(LOCAL_DEVICE_API)},
                                         data=json.dumps(payload).encode('utf-8') if payload is not None else None,
                                         method='POST' if payload is not None else 'GET')
        try:
            with opener.open(request, timeout=self.timeout) as response:
                raw = response.read(1024 * 1024 + 1)
                if response.status != 200 or len(raw) > 1024 * 1024:
                    raise ValueError('Invalid device response')
                data = json.loads(raw)
                if not isinstance(data, dict) or data.get('success') is not True:
                    raise ValueError('Invalid device response')
                return data
        except urllib.error.HTTPError as error:
            error.close()
            raise

    def translate(self, content):
        if not isinstance(content, str) or len(content) > 10000:
            raise ValueError('Hook text must contain at most 10000 characters')
        try:
            if not self.connected:
                identity = self._request('/api/v1/local-device/projects/' + self.project_id + '/hook/handshake')
                if (type(identity.get('api_version')) is not int or identity['api_version'] != LOCAL_DEVICE_API
                        or type(identity.get('actor_id')) is not int or not 1 <= identity['actor_id'] < 2**63):
                    raise ValueError('Invalid hook identity')
                for key in ('server_id', 'project_id'):
                    value = identity.get(key)
                    if not isinstance(value, str) or value not in (UUID(value).hex, str(UUID(value))):
                        raise ValueError('Invalid hook identity')
                if identity['project_id'] != self.project_id:
                    raise ValueError('Unexpected project identity')
                self.connected = True
            data = self._request('/api/v1/local-device/projects/' + self.project_id + '/hook/translate', {'text': content})
            result, kind = data.get('result'), data.get('match')
            if not isinstance(result, str) or kind not in ('none', 'exact', 'fuzzy'):
                raise ValueError('Invalid hook result')
            if kind == 'none':
                return content
            score = data.get('similarity')
            if type(score) not in (int, float) or not 0 <= score <= 1:
                raise ValueError('Invalid hook similarity')
            return result
        except (OSError, ValueError):
            # Rediscover on the next call after failure; never retry text writes
            # or guess another project. No network work happens in __init__.
            self.connected = False
        return content


def luna_source(base_url, project_id, token):
    """Embed the tested dependency-free client, so Luna needs no host package."""
    import inspect
    LocalDeviceClient(base_url, project_id, token)
    source = '''import json, urllib.error, urllib.parse, urllib.request, codecs
from uuid import UUID
# Some embedded Luna Python builds omit IDNA. This client accepts numeric
# loopback only, so ASCII suffices; leave a working codec untouched.
try:
    codecs.lookup('idna')
except LookupError:
    codecs.register(lambda name: codecs.lookup('ascii') if name == 'idna' else None)
'''
    source += f'LOCAL_DEVICE_API = {LOCAL_DEVICE_API}\n'
    source += inspect.getsource(LocalDeviceClient)
    source += '\n_CLIENT = LocalDeviceClient(' + ', '.join(repr(v) for v in (base_url, project_id, token)) + ')\n'
    source += '''
class TS:
    def __init__(self, typename=None):
        pass
    def init(self):
        pass
    def langmap(self):
        return {}
    def translate(self, content):
        return _CLIENT.translate(content)
'''
    return source
