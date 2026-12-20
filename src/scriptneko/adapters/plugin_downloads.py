"""Bounded HTTPS downloads to inspected, pinned public peers; no proxy/redirect."""
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from scriptneko.services.projects import ProjectError


def public_url(url):
    if type(url) is not str or not 1 <= len(url) <= 2048 or not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ProjectError('invalid', 'A public HTTPS catalog or package URL is required')
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.fragment or parsed.port not in (None, 443)):
            raise ValueError()
    except ValueError:
        raise ProjectError('invalid', 'A public HTTPS URL on port 443 is required') from None
    return parsed


def public_peer(address):
    ip = ipaddress.ip_address(address)
    mapped = getattr(ip, 'ipv4_mapped', None)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not getattr(ip, 'is_site_local', False) and (mapped is None or mapped.is_global))


def download(url, *, limit, timeout=25):
    parsed = public_url(url)
    connection = raw = watchdog = None
    sockets = []
    deadline = time.monotonic() + timeout
    try:
        peers = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not peers or any(not public_peer(row[4][0]) for row in peers):
            raise ProjectError('invalid', 'Downloads from private or reserved networks are not allowed')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        raw = socket.create_connection((peers[0][4][0], 443), timeout=remaining)
        sockets.append(raw)

        def stop():
            for active in tuple(sockets):
                try:
                    active.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                active.close()

        watchdog = threading.Timer(max(.01, deadline - time.monotonic()), stop)
        watchdog.daemon = True
        watchdog.start()
        connection = http.client.HTTPSConnection(parsed.hostname, 443, timeout=remaining)
        # The hostname remains the TLS certificate/SNI identity, while the socket
        # uses the inspected address and cannot resolve the name a second time.
        connection.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=parsed.hostname)
        sockets.append(connection.sock)
        path = parsed.path or '/'
        if parsed.query:
            path += '?' + parsed.query
        connection.request('GET', path, headers={'Accept-Encoding': 'identity', 'User-Agent': 'ScriptNeko-Plugin-Catalog/1'})
        response = connection.getresponse()
        if response.status != 200 or response.getheader('Content-Encoding', 'identity') != 'identity':
            raise ProjectError('invalid', 'Use a direct HTTPS download URL without redirects or HTTP compression')
        length = response.getheader('Content-Length')
        if length and (not length.isdecimal() or int(length) > limit):
            raise ProjectError('too_large', 'Plugin download exceeds its size limit')
        chunks, size = [], 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            if connection.sock:
                connection.sock.settimeout(remaining)
            chunk = response.read(min(65536, limit + 1 - size))
            if not chunk:
                return b''.join(chunks)
            chunks.append(chunk)
            size += len(chunk)
            if size > limit:
                raise ProjectError('too_large', 'Plugin download exceeds its size limit')
    except ProjectError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise ProjectError('unavailable', 'Could not download the plugin catalog or package') from None
    finally:
        if watchdog:
            watchdog.cancel()
            watchdog.join(timeout=1)
        if connection:
            connection.close()
        if raw:
            raw.close()
