"""Entry point used only by the bundled Windows/Linux runtime; never downloads.
SPDX-License-Identifier: GPL-3.0-only
"""
from pathlib import Path
import json
import platform
import sys


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    app=Path(__file__).resolve().parents[1]
    package=app.parents[1]
    target='windows-x86_64' if sys.platform=='win32' else 'linux-x86_64' if sys.platform=='linux' else None
    if target is None or platform.machine().lower() not in {'amd64','x86_64'}:
        raise SystemExit('This package supports Windows/Linux x64 only.')
    expected=(package/'system/runtime'/target).resolve()
    if Path(sys.prefix).resolve()!=expected:
        raise SystemExit('Use ScriptNeko.exe or the top-level Start.sh with the bundled runtime.')
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(app/'src'),str(app),str(app/'tools')]
    if argv[:1] == ['--recovery']:
        from windows_recovery import main as recovery
        return recovery(argv[1:])
    if argv==['--verify-package']:
        from offline_distribution import verify
        print(json.dumps(verify(package),indent=2));return 0
    if argv==['--runtime-info']:
        # Import the selected product extras locally. No client/model is created.
        import flask, flask_socketio, requests, jsonschema, PIL, waitress
        import mcp, google.genai, numpy, cryptography, numba, yaml, lz4
        import tkinter
        from importlib.metadata import version
        if version('siglus-ssu') != '0.5.10':
            raise SystemExit('Unexpected Siglus library version')
        print(json.dumps(dict(platform=sys.platform,target=target,python=platform.python_version(),
            prefix=str(expected),application=str(app),extras=['desktop','server','mcp','gemini','game-assets'],
            siglus_ssu=version('siglus-ssu'),tk=tkinter.Tcl().eval('info patchlevel'),network_requests=0),indent=2));return 0
    from scriptneko.bootstrap.cli import main as start
    start(argv)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
