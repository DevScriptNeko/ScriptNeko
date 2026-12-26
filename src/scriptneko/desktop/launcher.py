"""Authenticate project sessions or open an isolated local Luna recorder."""
import argparse
import json
import os
import re
import sys
import time
from scriptneko.platform_requirements import require_supported_runtime

require_supported_runtime()

_IMPORTED_AT = time.monotonic()

from .preferences import Preferences, identity_key
from .transport import NativeTransport
from scriptneko.localization import LOCALE_PATTERN, Localizations
from .startup import StartupTimings


def main(argv=None):
    require_supported_runtime()
    parser = argparse.ArgumentParser(description='ScriptNeko native translation overlay')
    parser.add_argument('--base', default='http://127.0.0.1:20134')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--project-id')
    mode.add_argument('--luna', action='store_true', help='Record local LunaTranslator text without a project')
    parser.add_argument('--language', default='en', help='Installed UI locale catalog code; English is the per-message fallback')
    parser.add_argument('--import-preferences', help='Recover old settings and drafts; recovered text requires comparison before save')
    parser.add_argument('--startup-report', help='Write startup stage timings to this JSON file; excludes credentials and dialogue content')
    parser.add_argument('--start-hidden', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    startup = StartupTimings(started=os.environ.pop('SCRIPTNEKO_NATIVE_LAUNCHED_AT', _IMPORTED_AT),
                             report=args.startup_report)
    startup.mark('launcher_imported')
    if not re.fullmatch(LOCALE_PATTERN, args.language):
        parser.error('UI language is not installed; add its locale catalog before launching the native overlay')
    # Native UI uses one language; retain English as the per-message fallback.
    localizations = Localizations(only_language=args.language)
    if args.language not in {item['language'] for item in localizations.snapshot()['languages']}:
        parser.error('UI language is not installed; add its locale catalog before launching the native overlay')
    startup.mark('localizations_loaded')
    if os.name != 'nt':
        parser.error('Native overlay requires Windows; use the browser overlay on this system')
    token = os.environ.pop('SCRIPTNEKO_DEVICE_TOKEN', '')
    warm_pipe = os.environ.pop('SCRIPTNEKO_NATIVE_WARM_PIPE', '') == '1'
    warm_stream = getattr(sys.stdin, 'buffer', None) if warm_pipe else None
    if args.start_hidden and warm_stream is None:
        parser.error('Hidden startup requires an owned local process')
    if args.luna:
        if token or args.start_hidden or args.import_preferences:
            parser.error('Luna recording cannot use project credentials, hidden mode or legacy preferences.')
        transport = None
        identity = dict(server_id='local', project_id='luna', actor_id=0, project_name='Luna')
    else:
        try:
            transport = NativeTransport(args.base, args.project_id, token)
            identity = transport.handshake()
            startup.mark('authenticated')
        except (OSError, ValueError, KeyError):
            parser.error('Cannot connect. Reconnect from the editor; verify server version and preferences.')
    from . import windows
    windows._enable_dpi_awareness()
    title = f"GTR Native Overlay [{identity['server_id']}:{identity['project_id']}:{identity['actor_id']}]"
    existing = windows._window_with_title(title)
    if existing:
        if args.import_preferences:
            parser.error('Close this native overlay before importing preferences.')
        windows._surface_existing_window(existing)
        return
    if not windows._acquire_single_instance(identity_key(identity)):
        if args.import_preferences:
            parser.error('Close this native overlay before importing preferences.')
        return
    preferences = Preferences(identity)
    try:
        if args.import_preferences:
            preferences.import_legacy(args.import_preferences)
        preferences.ensure_ready()
    except (OSError, ValueError, KeyError):
        parser.error('Preferences import is incomplete or unavailable. Repeat --import-preferences with the unchanged source; existing files were not overwritten.')
    from .renderer import NativeOverlay
    startup.mark('renderer_imported')
    overlay = NativeOverlay('' if args.luna else args.base, args.project_id or 'luna',
                            transport=transport, language=args.language, luna=args.luna,
                            identity=identity, localizations=localizations, startup=startup,
                            warm_reopen=warm_stream is not None and not args.luna, start_hidden=args.start_hidden)
    if warm_stream is not None:
        from .warm_control import watch
        watch(warm_stream, overlay.controller.dispatch, overlay.reopen, overlay.close)
    overlay.run()


def prewarm():
    """Load GUI dependencies without opening a window or accessing a project."""
    if os.name != 'nt' or os.environ.get('SCRIPTNEKO_NATIVE_WARM_PIPE') != '1':
        return
    # Imported before any project is chosen; the authenticated launch arrives
    # only over the owning server's inherited private pipe.
    from . import renderer  # noqa: F401
    stream = getattr(sys.stdin, 'buffer', None)
    if stream is None:
        return
    try:
        fd = stream.fileno()
        payload = bytearray()
        while len(payload) <= 16384:
            byte = os.read(fd, 1)
            if not byte:
                return
            if byte == b'\n':
                break
            payload.extend(byte)
        else:
            return
        values = json.loads(payload)
        if (not isinstance(values, dict) or set(values) != {'base', 'project_id', 'language', 'token', 'hidden'}
                or type(values['hidden']) is not bool
                or not all(isinstance(values[key], str) and 0 < len(values[key]) <= 8192
                           for key in ('base', 'project_id', 'language', 'token'))):
            return
        os.environ['SCRIPTNEKO_DEVICE_TOKEN'] = values.pop('token')
        main(['--base', values['base'], '--project-id', values['project_id'], '--language', values['language']]
             + (['--start-hidden'] if values['hidden'] else []))
    except (OSError, ValueError, TypeError):
        return
