"""Source installation launcher; CLI > environment > configuration > defaults."""
import argparse
import sys
from scriptneko.platform_requirements import require_supported_runtime
from .factory import create_app
from .locking import DataDirectoryBusy
from .settings import DataPaths
from .startup_timings import StartupTimings, phase


def main(argv=None):
    require_supported_runtime()
    parser = argparse.ArgumentParser(description='Start ScriptNeko')
    parser.add_argument('--data-dir', help='Data directory (overrides SCRIPTNEKO_DATA_DIR and the OS default)')
    parser.add_argument('--print-data-dir', action='store_true', help='Print the resolved directory and exit without initializing data')
    parser.add_argument('--host')
    parser.add_argument('--port', type=int)
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    parser.add_argument('--no-browser', '--headless', action='store_true', help='Do not open the system browser')
    parser.add_argument('--reset-admin-password', action='store_true', help='Reset an administrator offline; stop ScriptNeko first')
    parser.add_argument('--admin-username', default='admin', help='Administrator username for offline password recovery')
    parser.add_argument('--reactivate-admin', action='store_true', help='Explicitly reactivate the recovered administrator')
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    try:
        paths = DataPaths.select(args.data_dir)
    except ValueError as exc:
        parser.error(str(exc))
    if args.print_data_dir:
        print(paths.root, flush=True)
        return
    if args.reset_admin_password:
        from tools.reset_admin_password import main as reset_password
        recovery = ['--data-dir', str(paths.root), '--username', args.admin_username]
        if args.reactivate_admin:
            recovery.append('--reactivate')
        return reset_password(recovery)
    timings = StartupTimings()
    print(f'ScriptNeko data directory: {paths.root}', flush=True)
    from .server import validate_profile, check_listener, make_server, close_server

    def startup_check(settings):
        try:
            validate_profile(settings.host, args.profile)
            check_listener(settings.host, settings.port)
        except OSError:
            parser.exit(1, f'Cannot listen on port {settings.port}: port occupied or address unavailable.\n')
        except ValueError as exc:
            parser.exit(1, str(exc) + '\n')

    try:
        app = create_app(paths.root, host=args.host, port=args.port, startup_check=startup_check,
                         defer_workers=True, startup_timings=timings)
    except DataDirectoryBusy as exc:
        parser.exit(1, str(exc) + '\n')
    runtime = app.extensions['scriptneko']
    try:
        with phase(timings, 'listener.create'):
            validate_profile(runtime.settings.host, args.profile)
            app.config['SCRIPTNEKO_PROFILE'] = args.profile
            server = make_server(app)
    except (ValueError, ImportError, OSError) as exc:
        timings.failed()
        runtime.close()
        if isinstance(exc, OSError):
            parser.exit(1, f'Cannot listen on port {runtime.settings.port}: port occupied or address unavailable.\n')
        if isinstance(exc, ImportError):
            parser.exit(1, 'Server dependencies missing. Install the server or desktop profile.\n')
        parser.exit(1, str(exc) + '\n')
    from scriptneko.adapters.process_control import SourceRestartScheduler
    restart = SourceRestartScheduler(runtime.close, lambda: close_server(server), app.logger.error)
    runtime.process_control.install_scheduler(restart)
    try:
        runtime.start()
        print(f'ScriptNeko: {args.profile} profile, port {runtime.settings.port}', flush=True)
        from .browser_start import local_origin, open_when_ready
        origin = local_origin(runtime.settings.host, runtime.settings.port)
        token = runtime.installation_setup.arm()
        destination = origin + ('/setup#token=' + token if token else '/')
        if token:
            print('First setup (local browser or SSH loopback tunnel; expires in 30 minutes):', flush=True)
            print(destination, flush=True)
        if args.profile == 'local' and not args.no_browser:
            open_when_ready(runtime, destination)
        # Only the GUI launcher opts in and supplies a private inherited pipe.
        # Ordinary CLI/server/recovery processes never consume stdin here.
        from .launcher_control import install_launcher_control
        install_launcher_control(runtime, server)
        timings.waiting_for_listener()
        listener_ready = runtime.resume_workers_after
        if sys.platform == 'win32' and args.profile == 'local' and not args.no_browser:
            def listener_ready():
                runtime.resume_workers_after()
                import threading
                def prepare_overlay():
                    # Let the workspace and project list load first. Shutdown
                    # cancels the delay and owns any subsequently started child.
                    if not runtime.closing.wait(5):
                        runtime.native_launcher.prewarm()
                threading.Thread(target=prepare_overlay, daemon=True).start()
        server.run(on_ready=listener_ready,
                   on_closing=runtime.cancel_worker_startup,
                   on_stopped=runtime.cancel_worker_startup)
    finally:
        # A successful readiness callback has already closed this collector.
        # Early stop/failure records fixed outcomes while the lease is still held.
        timings.failed()
        # The restart worker owns shutdown until exec succeeds or reports failure.
        # Do not close its sockets again or exit while it is replacing this process.
        restart.wait()
        try:
            runtime.close()
        finally:
            close_server(server)
