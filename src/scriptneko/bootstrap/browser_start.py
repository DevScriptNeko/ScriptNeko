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
    """Best-effort UI startup independent of the runtime's shutdown barrier."""
    closing, logger = runtime.closing, runtime.error_logger
    origin = local_origin(runtime.settings.host, runtime.settings.port)

    def run():
        deadline = time.monotonic() + timeout
        def active():
            return not closing.is_set() and time.monotonic() < deadline

        while active():
            if probe(origin):
                if not active():
                    return
                try:
                    launch = opener
                    if launch is None:
                        import webbrowser
                        # Discover browsers first. PATH lookups can stall on
                        # mounted drives. Keep open()'s fallback controllers.
                        webbrowser.get()
                        launch = webbrowser.open
                    if active():
                        launch(destination, new=2)
                except Exception:
                    if not closing.is_set():
                        logger.error('default_browser_open_failed')
                return
            closing.wait(0.1)

    # This thread owns no project, listener or worker resources. A platform
    # browser lookup must never hold runtime.close() or a restart hostage.
    thread = threading.Thread(target=run, name='scriptneko-browser-start', daemon=True)
    thread.start()
    return thread
