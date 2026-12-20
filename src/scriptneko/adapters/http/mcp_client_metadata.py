"""Bounded CIMD download: TLS, public pinned peer, no redirects or env proxy."""

import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit


class ClientMetadataUnavailable(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate metadata member')
        result[key] = value
    return result


class ClientMetadataFetcher:
    MAX_BYTES = 64 * 1024
    TIMEOUT = 5.0

    def __call__(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.fragment or len(url) > 2048):
            raise ClientMetadataUnavailable('HTTPS metadata URL required')
        try:
            port = parsed.port or 443
            deadline = time.monotonic() + self.TIMEOUT
            peers = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
            if not peers or any(not ipaddress.ip_address(row[4][0]).is_global for row in peers):
                raise ClientMetadataUnavailable('Public metadata peer required')
            peer = peers[0][4][0]
            if time.monotonic() >= deadline:
                raise ClientMetadataUnavailable('Metadata resolution timed out')
            # Connect directly to the inspected address. TLS still validates the
            # original hostname, closing DNS rebinding between check and connect.
            connection = http.client.HTTPSConnection(parsed.hostname, port, timeout=max(.01, deadline - time.monotonic()))
            raw_socket = socket.create_connection((peer, port), timeout=max(.01, deadline - time.monotonic()))
            peers_to_close = [raw_socket]
            def stop_network():
                # socket read timeouts alone permit a slow byte trickle. A hard
                # watchdog also terminates response headers/SSL/stream reads.
                for active in tuple(peers_to_close):
                    try:
                        active.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    active.close()
            watchdog = threading.Timer(max(.01, deadline - time.monotonic()), stop_network)
            watchdog.daemon = True
            watchdog.start()
            try:
                connection.sock = ssl.create_default_context().wrap_socket(raw_socket, server_hostname=parsed.hostname)
                peers_to_close.append(connection.sock)
                path = parsed.path or '/'
                if parsed.query:
                    path += '?' + parsed.query
                connection.request('GET', path, headers={'Accept': 'application/json', 'Accept-Encoding': 'identity'})
                response = connection.getresponse()
                if (response.status != 200 or response.getheader('Content-Encoding', 'identity') != 'identity'
                        or response.getheader('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json'):
                    raise ClientMetadataUnavailable('Invalid metadata response')
                length = response.getheader('Content-Length')
                if length and (not length.isdecimal() or int(length) > self.MAX_BYTES):
                    raise ClientMetadataUnavailable('Metadata exceeds limit')
                chunks, size = [], 0
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ClientMetadataUnavailable('Metadata request timed out')
                    if connection.sock:
                        connection.sock.settimeout(remaining)
                    chunk = response.read(min(4096, self.MAX_BYTES + 1 - size))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > self.MAX_BYTES:
                        raise ClientMetadataUnavailable('Metadata exceeds limit')
                result = json.loads(b''.join(chunks).decode('utf-8'), object_pairs_hook=unique_object)
                if not isinstance(result, dict):
                    raise ClientMetadataUnavailable('Metadata object required')
                return result
            finally:
                watchdog.cancel()
                watchdog.join(timeout=1)
                connection.close()
                raw_socket.close()
        except (OSError, ValueError, http.client.HTTPException, RecursionError) as error:
            raise ClientMetadataUnavailable('Client metadata unavailable') from error
