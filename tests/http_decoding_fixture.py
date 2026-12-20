"""Own loopback server/client in a bounded child process for decoder regressions."""
import gzip
import json
import socket
import sys
import threading
import zlib
import requests


def probe(case):
    payload = ('Zażółć 🐈\n' * 20).encode('utf-8')
    encoding = None
    if case == 'gzip':
        body, encoding = gzip.compress(payload), 'gzip'
    elif case in ('deflate', 'trailing-deflate'):
        payload = b'x' * (512 * 1024) if case == 'trailing-deflate' else payload
        body, encoding = zlib.compress(payload), 'deflate'
        if case == 'trailing-deflate':
            body += b'trailing'
    else:
        body = payload
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(3)
        port = listener.getsockname()[1]

        def serve():
            with listener.accept()[0] as connection:
                connection.settimeout(3)
                connection.recv(8192)
                header = b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n'
                if encoding:
                    header += b'Content-Encoding: ' + encoding.encode() + b'\r\n'
                data = b'p' * (1024 * 1024) + b'\r\n' if case == 'invalid-chunk' else (
                    format(len(body), 'x').encode() + b'\r\n' + body + b'\r\n0\r\n\r\n')
                try:
                    connection.sendall(header + b'\r\n' + data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The fixed decoder rejects the line before reading all bytes.

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        result = {'case': case}
        try:
            with requests.Session() as session:
                session.trust_env = False
                with session.get(f'http://127.0.0.1:{port}/', timeout=2, stream=True) as response:
                    decoded = b''.join(response.iter_content(chunk_size=8192))
            result.update(returned=True, correct=decoded == payload, bytes=len(decoded))
        except requests.RequestException as error:
            pending, seen, lengths = [error], set(), []
            while pending:
                item = pending.pop()
                if id(item) in seen:
                    continue
                seen.add(id(item))
                if isinstance(item, BaseException):
                    pending.extend(item.args)
                    pending.extend(x for x in (item.__cause__, item.__context__) if x is not None)
                    if isinstance(getattr(item, 'length', None), bytes):
                        lengths.append(len(item.length))
                elif isinstance(item, (tuple, list)):
                    pending.extend(item)
            result.update(returned=False, error=type(error).__name__, invalid_line_bytes=lengths)
        thread.join(timeout=3)
        if thread.is_alive():
            raise RuntimeError('Own server did not finish')
    with socket.socket() as check:
        result['port_released'] = check.connect_ex(('127.0.0.1', port)) != 0
    print(json.dumps(result))


if __name__ == '__main__':
    probe(sys.argv[1])
