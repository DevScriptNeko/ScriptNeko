"""Private parent pipe for an editor-launched native overlay."""
import os
import threading


def watch(stream, dispatch, show, close):
    """Never call Tk on this thread; only accept bounded fixed commands."""
    try:
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        fd = None

    def read_command():
        if fd is None:
            return stream.readline(16)
        # A daemon blocked in BufferedReader.readline holds its internal lock,
        # which can crash Python while it closes stdin during shutdown. Read
        # directly from the pipe instead, without holding a buffered I/O lock.
        command = bytearray()
        overflow = False
        while True:
            part = os.read(fd, 1)
            if not part:
                return b''
            if not overflow:
                command += part
                overflow = len(command) > 16
            if part == b'\n':
                return b'' if overflow else bytes(command)

    def worker():
        try:
            while True:
                command = read_command()
                if command == b'SHOW\n':
                    dispatch(show)
                elif command == b'CLOSE\n' or not command:
                    dispatch(close)
                    return
        except (OSError, ValueError):
            dispatch(close)
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread
