"""Small Windows front door to the shared application and bundled interpreter.
SPDX-License-Identifier: GPL-3.0-only
"""
import ctypes
import datetime
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener
from urllib.parse import urlsplit

LAUNCHER_SOURCE_FILES = (
    'tools/offline_launcher.py', 'tools/offline_splash.py',
    'tools/build_offline_launcher.py', 'tools/game-patcher/requirements.txt',
    'tools/launcher_assets/scriptneko.ico', 'tools/launcher_assets/PROVENANCE.json',
    'appearance/neko/logo.svg', 'tools/build_launcher_assets.cjs',
    'tools/launcher_assets/scriptneko-icon.png',
    'appearance/neko/logo-transparent.svg', 'tools/derive_brand_logo.py',
    'appearance/neko/logo-mascot.svg', 'tools/launcher_assets/scriptneko-mascot.png',
    'pyproject.toml',
)
CLI_OPERATIONS = {'--runtime-info','--verify-package','--print-data-dir','--recovery',
                  '--reset-admin-password','--help','-h','--headless','--no-browser'}
PORT_LINE = re.compile(r'^ScriptNeko: (?:local|team) profile, port ([0-9]{1,5})$')
RESTART_MARKER = 'ScriptNeko launcher: restart-v1'
RESTART_EXIT = 75
SAFE_FAILURES = {
    'port': 'The selected port is occupied or unavailable. Stop the other server or choose another port.',
    'busy': 'This data directory is already in use. Stop its other ScriptNeko process first.',
    'missing': 'Extract the entire ScriptNeko ZIP before starting. Bundled application/runtime files are missing.',
    'start': 'The bundled application could not start. Check the application error log and the launcher log.',
    'restart': 'ScriptNeko requested too many restarts. Check the application settings before starting again.',
}


def cli_operation(argv):
    return bool(set(argv) & CLI_OPERATIONS) or '--profile=team' in argv or any(
        argv[i:i+2] == ['--profile','team'] for i in range(len(argv)))


def package_root():
    return Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]


def asset_path():
    if getattr(sys,'frozen',False):
        return Path(sys._MEIPASS) / 'scriptneko.ico'
    return Path(__file__).resolve().parent / 'launcher_assets/scriptneko.ico'


def console_ancestors(kernel, *, limit=5):
    """Read bounded parent PID/basename pairs; never inspect command lines."""
    from ctypes import wintypes as w
    class PROCESSENTRY(ctypes.Structure):
        _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),
                  ('heap',ctypes.c_size_t),('module',w.DWORD),('threads',w.DWORD),
                  ('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),('exe',w.WCHAR*260)]
    kernel.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD]
    kernel.CreateToolhelp32Snapshot.restype=w.HANDLE
    kernel.Process32FirstW.argtypes=[w.HANDLE,ctypes.POINTER(PROCESSENTRY)]
    kernel.Process32NextW.argtypes=[w.HANDLE,ctypes.POINTER(PROCESSENTRY)]
    kernel.CloseHandle.argtypes=[w.HANDLE]
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if snapshot in (None,0,ctypes.c_void_p(-1).value):return []
    entries={};entry=PROCESSENTRY();entry.size=ctypes.sizeof(entry)
    try:
        more=kernel.Process32FirstW(snapshot,ctypes.byref(entry))
        while more:
            entries[entry.pid]=(entry.parent,entry.exe)
            more=kernel.Process32NextW(snapshot,ctypes.byref(entry))
    finally:kernel.CloseHandle(snapshot)
    current=os.getpid();seen={current};result=[]
    for _ in range(limit):
        parent=entries.get(current,(0,''))[0]
        if not parent or parent in seen or parent not in entries:break
        seen.add(parent);result.append((parent,entries[parent][1]));current=parent
    return result


def attach_cli_console(kernel, *, ancestors=None, executable=None):
    """Skip same-executable onefile wrappers, then try the original invoker."""
    if kernel.AttachConsole(0xffffffff):return 'parent'
    name=Path(executable or sys.executable).name.casefold()
    candidates=console_ancestors(kernel) if ancestors is None else ancestors
    for pid,basename in candidates:
        if kernel.AttachConsole(pid):return 'ancestor'
        # A different GUI invoker has no console. Do not continue into unrelated
        # Explorer/session ancestry just to discover an arbitrary terminal.
        if basename.casefold()!=name:break
    kernel.AllocConsole()
    return 'allocated'


def prepare_cli_streams():
    """Preserve inherited pipes; attach/allocate a terminal only for explicit CLI."""
    if sys.platform != 'win32':
        return
    from ctypes import wintypes as w
    import msvcrt
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetStdHandle.argtypes=[w.DWORD];kernel.GetStdHandle.restype=w.HANDLE
    kernel.GetFileType.argtypes=[w.HANDLE];kernel.GetFileType.restype=w.DWORD
    kernel.GetCurrentProcess.restype=w.HANDLE
    kernel.DuplicateHandle.argtypes=[w.HANDLE,w.HANDLE,w.HANDLE,ctypes.POINTER(w.HANDLE),w.DWORD,w.BOOL,w.DWORD]
    kernel.DuplicateHandle.restype=w.BOOL
    kernel.AttachConsole.argtypes=[w.DWORD];kernel.AllocConsole.argtypes=[]
    handles={name:kernel.GetStdHandle(code & 0xffffffff) for name,code in
             [('stdin',-10),('stdout',-11),('stderr',-12)]}
    def valid(handle):
        return handle not in (None,0,ctypes.c_void_p(-1).value) and kernel.GetFileType(handle)!=0
    redirected=any(valid(handles[n]) and kernel.GetFileType(handles[n]) in (1,3)
                   for n in ('stdout','stderr'))
    if not redirected:
        attach_cli_console(kernel)
        handles={name:kernel.GetStdHandle(code & 0xffffffff) for name,code in
                 [('stdin',-10),('stdout',-11),('stderr',-12)]}
    process=kernel.GetCurrentProcess()
    for name in ('stdin','stdout','stderr'):
        if getattr(sys,name) is not None or not valid(handles[name]):
            continue
        duplicate=w.HANDLE()
        if not kernel.DuplicateHandle(process,handles[name],process,ctypes.byref(duplicate),0,False,2):
            raise OSError('Cannot duplicate explicit CLI stream')
        mode='r' if name=='stdin' else 'w'
        fd=msvcrt.open_osfhandle(duplicate.value,(os.O_RDONLY if mode=='r' else os.O_WRONLY)|os.O_BINARY)
        stream=os.fdopen(fd,mode,encoding='utf-8',errors='replace',buffering=1)
        setattr(sys,name,stream)
        if kernel.GetFileType(handles[name])==2:
            # getpass.win_getpass checks object identity before choosing its
            # non-echoing console path; PyInstaller initially supplies None.
            setattr(sys,'__'+name+'__',stream)


def launcher_log(event, code=None):
    """Persist only our finite event names/numeric codes, never child output/argv."""
    allowed={'checking_package','starting_runtime','initializing_application','starting_listener',
             'ready','missing_package','startup_failed','server_stopped','splash_unavailable','stopping','restarting'}
    if event not in allowed:
        raise ValueError('Unknown launcher event')
    base=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'ScriptNekoV3'
    try:
        base.mkdir(parents=True,exist_ok=True)
        log=base/'launcher.log'
        # Bounded local log; never copy arbitrary prior application output into it.
        if log.exists() and log.stat().st_size>128*1024:
            log.write_text('',encoding='utf8')
        with log.open('a',encoding='utf8') as output:
            output.write(datetime.datetime.now(datetime.timezone.utc).isoformat()+' '+event+
                         (' exit='+str(int(code)) if code is not None else '')+'\n')
        return log
    except OSError:
        return None


def failure_kind(line):
    if re.match(r'^Cannot listen on port [0-9]+:',line):return 'port'
    if line.startswith('Data directory is in use.'):return 'busy'
    return None


def option(argv,name):
    for i,value in enumerate(argv):
        if value.startswith(name+'='):return value[len(name)+1:]
        if value==name and i+1<len(argv):return argv[i+1]
    return None


def listener_origin(argv, data_dir, port):
    host=option(argv,'--host') or os.environ.get('SCRIPTNEKO_HOST')
    if host is None and data_dir:
        try:
            path=Path(data_dir)/'config.json'
            if path.stat().st_size<4*1024*1024:
                host=json.loads(path.read_text(encoding='utf8')).get('SERVER_HOST')
        except (OSError,ValueError,TypeError):
            pass
    host=host or '127.0.0.1'
    if host in ('localhost','127.0.0.1','0.0.0.0','*'):host='127.0.0.1'
    elif host=='::':host='::1'
    return 'http://'+('['+host+']' if ':' in host else host)+':'+str(port)


def health_ready(origin):
    try:
        with build_opener(ProxyHandler({})).open(origin+'/healthz',timeout=.5) as response:
            return response.status==200 and json.loads(response.read(1024))=={'status':'ready'}
    except (OSError,ValueError):
        return False


def valid_setup_url(line, origin):
    try:
        host=urlsplit(origin).hostname
        local=host=='localhost' or ipaddress.ip_address(host).is_loopback
    except (ValueError,TypeError):return False
    return bool(local and re.fullmatch(re.escape(origin)+r'/setup#token=[A-Za-z0-9_-]{32,128}',line))


def setup_pending(origin):
    """No capability in the request: configured installations redirect to login."""
    try:
        with build_opener(ProxyHandler({})).open(origin+'/setup',timeout=.5) as response:
            return urlsplit(response.geturl()).path=='/setup'
    except (OSError,ValueError):
        return None


def graphical_start(command, argv, *, splash_factory=None, popen=subprocess.Popen,
                    probe=health_ready, log=launcher_log):
    if splash_factory is None:
        from offline_splash import Splash
        splash_factory=Splash
    polish=False
    if sys.platform=='win32':
        polish=ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x15
    splash=splash_factory(asset_path(),polish=polish)
    state={'code':2,'ready':False,'origin':None,'failure':'start','data_dir':None,'process':None,'setup_url':None,'restart':False}
    stopping=threading.Event()
    pipe_lock=threading.RLock()
    def stop():
        with pipe_lock:
            # Child admission and Stop have one ordering point. A queued
            # replacement may never start after Stop has acquired this lock.
            stopping.set()
            process=state['process']
            idle=process is None or process.poll() is not None
            if process is not None and process.poll() is None:
                try:process.stdin.write('SCRIPTNEKO_EXIT_V1\n');process.stdin.flush()
                except (OSError,ValueError):pass
        log('stopping')
        splash.update('Bezpieczne zamykanie' if polish else 'Stopping safely',
                      'Oczekiwanie na zakończenie inicjalizacji.' if polish else 'Waiting for the application to finish its current initialization.')
        if idle:splash.close()
    def open_workspace():
        if state['ready'] and not stopping.is_set():
            import webbrowser
            def open_current():
                origin=state['origin'];destination=origin+'/'
                if state['setup_url']:
                    pending=setup_pending(origin)
                    if pending is False:state['setup_url']=None
                    else:destination=state['setup_url']
                webbrowser.open(destination)
            threading.Thread(target=open_current,name='scriptneko-open-workspace',daemon=True).start()
    if hasattr(splash,'set_callbacks'):splash.set_callbacks(open_workspace,stop)
    def run_child():
        try:
            splash.update('Inicjalizowanie aplikacji' if polish else 'Initializing application',
                          'Ładowanie lokalnego środowiska i danych.' if polish else 'Loading the bundled runtime and your workspace.')
            environment=dict(os.environ);environment['SCRIPTNEKO_LAUNCHER_CONTROL']='stdin-v1'
            with pipe_lock:
                if stopping.is_set():return
                process=popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              text=True,encoding='utf8',errors='replace',bufsize=1,
                              env=environment,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                state['process']=process
            log('starting_runtime')
            if stopping.is_set():stop()
        except OSError:
            state['code']=2;log('startup_failed',2);return
        def drain():
            for raw in process.stdout:
                line=raw.strip()
                # Setup URL/token and all other stdout are intentionally discarded.
                if line.startswith('ScriptNeko data directory: '):
                    state['data_dir']=line[len('ScriptNeko data directory: '):]
                    log('initializing_application')
                match=PORT_LINE.fullmatch(line)
                if match and 1<=int(match[1])<=65535:
                    state['origin']=listener_origin(argv,state['data_dir'],int(match[1]))
                    log('starting_listener')
                    if not stopping.is_set():
                        splash.update('Uruchamianie lokalnego serwera' if polish else 'Starting local server',
                                      'Sprawdzanie gotowości aplikacji…' if polish else 'Waiting for the application health check…')
                if state['origin'] and valid_setup_url(line,state['origin']):
                    state['setup_url']=line  # Volatile only: never sent to the log.
                if line==RESTART_MARKER:state['restart']=True
                kind=failure_kind(line)
                if kind:state['failure']=kind
            process.stdout.close()
        reader=threading.Thread(target=drain,name='scriptneko-launcher-output',daemon=True);reader.start()
        while process.poll() is None:
            if not stopping.is_set() and not state['ready'] and state['origin'] and probe(state['origin']):
                # The origin is learned only after this child's successful startup milestone.
                if process.poll() is None:
                    state['ready']=True;log('ready');splash.finish()
            time.sleep(.08 if not state['ready'] else .5)
        state['code']=process.wait();reader.join(timeout=2);process.stdin.close()
        if reader.is_alive():state['restart']=False

    def startup():
        log('checking_package');restarts=[]
        while True:
            if stopping.is_set():break
            run_child()
            if stopping.is_set() or state['code']!=RESTART_EXIT or not state['restart']:
                break
            now=time.monotonic();restarts=[stamp for stamp in restarts if now-stamp<60]
            if len(restarts)>=3:
                state['failure']='restart';state['ready']=False;break
            restarts.append(now);log('restarting')
            state.update(ready=False,origin=None,data_dir=None,setup_url=None,restart=False,process=None)
            if hasattr(splash,'restarting'):splash.restarting()
        if stopping.is_set():state['code']=0;splash.close()
        elif not state['ready']:
            log('startup_failed',state['code'])
            splash.fail('Nie udało się uruchomić' if polish else 'Could not start ScriptNeko',SAFE_FAILURES[state['failure']])
        else:log('server_stopped',state['code']);splash.close()
    worker=threading.Thread(target=startup,name='scriptneko-launcher-startup')
    worker.start()
    try:
        splash.run()
    except Exception:
        # A broken desktop/session must not prevent the server from starting.
        log('splash_unavailable')
    worker.join()
    return state['code']


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    root=package_root()
    python=root/'system/runtime/windows-x86_64/python.exe'
    entry=root/'system/app/tools/offline_boot.py'
    explicit=cli_operation(argv)
    if explicit:prepare_cli_streams()
    if not python.is_file() or not entry.is_file():
        if explicit and sys.stderr is not None:print(SAFE_FAILURES['missing'],file=sys.stderr)
        elif sys.platform=='win32':
            ctypes.windll.user32.MessageBoxW(None,SAFE_FAILURES['missing'],'ScriptNeko',0x10)
        launcher_log('missing_package',2)
        return 2
    command=[str(python),'-I','-B',str(entry),*argv]
    try:
        if explicit:
            environment=dict(os.environ);environment.pop('SCRIPTNEKO_LAUNCHER_CONTROL',None)
            return subprocess.call(command,stdin=sys.stdin,stdout=sys.stdout,stderr=sys.stderr,
                env=environment,
                creationflags=0 if '--reset-admin-password' in argv else getattr(subprocess,'CREATE_NO_WINDOW',0))
        return graphical_start(command,argv)
    except KeyboardInterrupt:
        return 130
    except OSError:
        launcher_log('startup_failed',2)
        if sys.stderr is not None:print(SAFE_FAILURES['start'],file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
