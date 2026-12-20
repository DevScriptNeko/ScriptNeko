"""Open the system browser only after this launcher's local listener is ready."""
import json
import threading
import time
from urllib.request import ProxyHandler, build_opener
from urllib.error import URLError, HTTPError


def local_origin(host, port):
    if host in ('localhost', '127.0.0.1', '0.0.0.0', '*'):
        host = '127.0.0.1'
    elif host == '::':
        host = '::1'
    return 'http://' + ('[' + host + ']' if ':' in host else host) + ':' + str(port)


def ready(origin):
    # Environment HTTP proxies must never receive a loopback health probe.
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(origin + '/healthz', timeout=0.5) as response:
            return response.status == 200 and json.loads(response.read(1024)) == {'status': 'ready'}
    except (OSError, ValueError, URLError, HTTPError):
        return False


def open_when_ready(runtime, destination, *, probe=ready, opener=None, timeout=30):
    """Owned daemon thread; no UI action after shutdown or readiness timeout."""
    if opener is None:
        import webbrowser
        opener = webbrowser.open
    origin = local_origin(runtime.settings.host, runtime.settings.port)
    def run():
        deadline = time.monotonic() + timeout
        while not runtime.closing.is_set() and time.monotonic() < deadline:
            if probe(origin):
                if not runtime.closing.is_set():
                    try:
                        opener(destination, new=2)
                    except Exception:
                        runtime.error_logger.error('default_browser_open_failed')
                return
            runtime.closing.wait(0.1)
    thread = threading.Thread(target=run, name='scriptneko-browser-start', daemon=True)
    runtime.threads.append(thread)
    thread.start()
    return thread
