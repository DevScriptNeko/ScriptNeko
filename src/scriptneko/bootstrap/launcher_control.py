"""Opt-in private parent/child shutdown channel for the Windows GUI launcher.
SPDX-License-Identifier: GPL-3.0-only
"""
import os
import sys
from threading import Thread

COMMAND = 'SCRIPTNEKO_EXIT_V1'
ENVIRONMENT = 'SCRIPTNEKO_LAUNCHER_CONTROL'


def install_launcher_control(runtime, server, *, stream=None, environ=None,
                             platform=None, spawn=None):
    """EOF means the owning GUI died. No network endpoint or arbitrary commands."""
    env = os.environ if environ is None else environ
    if (os.name if platform is None else platform) != 'nt' or env.get(ENVIRONMENT) != 'stdin-v1':
        return None
    source = sys.stdin if stream is None else stream
    if source is None:
        return None
    def listen():
        try:
            while not runtime.closing.is_set():
                line = source.readline(128)
                if not line or line.rstrip('\r\n') == COMMAND:
                    try:
                        runtime.close()
                    finally:
                        from .server import close_server
                        close_server(server)
                    return
                # Reject an overlong command rather than parsing subsequent fragments.
                if not line.endswith('\n'):
                    return
        except Exception:
            if not runtime.closing.is_set():
                runtime.error_logger.error('launcher_control_channel_failed')
    def start(function):
        thread = Thread(target=function, name='scriptneko-launcher-control', daemon=True)
        thread.start()
        return thread
    return (spawn or start)(listen)
