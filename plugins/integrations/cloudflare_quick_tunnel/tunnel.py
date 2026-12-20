"""
Cloudflare Quick Tunnel manager.

Exposes the local Flask server through a temporary public
https://*.trycloudflare.com URL, using Cloudflare's official `cloudflared`
binary. No account or signup is required for quick tunnels — the binary is
downloaded automatically on first use.
"""
import hashlib
import json
from pathlib import Path
import os
import re
import platform
import subprocess
import tempfile
import threading

import requests

BINARY_LOCK = json.loads(Path(__file__).with_name('binaries.json').read_text(encoding='utf-8'))
CLOUDFLARED_ASSETS = {
    ('windows', 'amd64'): 'cloudflared-windows-amd64.exe',
    ('windows', '386'): 'cloudflared-windows-386.exe',
    ('linux', 'amd64'): 'cloudflared-linux-amd64',
    ('linux', 'arm64'): 'cloudflared-linux-arm64',
}


def _verified(path, digest):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == digest


URL_RE = re.compile(r'https://[a-zA-Z0-9-]+\.trycloudflare\.com')


def _platform_key():
    sysname = platform.system().lower()  # 'windows', 'linux', 'darwin'
    machine = platform.machine().lower()
    if machine in ('amd64', 'x86_64'):
        arch = 'amd64'
    elif machine in ('i386', 'i686', 'x86'):
        arch = '386'
    elif machine in ('arm64', 'aarch64'):
        arch = 'arm64'
    else:
        arch = machine
    return sysname, arch


def _binary_path():
    sysname, _ = _platform_key()
    name = 'cloudflared.exe' if sysname == 'windows' else 'cloudflared'
    return name


class TunnelManager:
    """Owns at most one cloudflared subprocess for the lifetime of the app."""

    def __init__(self, bin_dir=None):
        self.bin_dir = os.fspath(bin_dir) if bin_dir is not None else None
        self._lock = threading.RLock()
        self._operations = threading.RLock()
        self._proc = None
        self._config_path = None
        self.status = 'stopped'  # stopped | starting | running | error
        self.url = None
        self.error = None

    def get_status(self):
        with self._lock:
            return {'status': self.status, 'url': self.url, 'error': self.error}

    def _ensure_binary(self):
        if self.bin_dir is None:
            raise RuntimeError('Host plugin data directory required')
        sysname, arch = _platform_key()
        asset = BINARY_LOCK['assets'].get(CLOUDFLARED_ASSETS.get((sysname, arch)))
        if not asset:
            raise RuntimeError(f'No verified cloudflared build for {sysname}/{arch}')
        path = os.path.join(self.bin_dir, os.path.basename(_binary_path()))
        if os.path.isfile(path):
            if not _verified(path, asset['sha256']):
                raise RuntimeError('cloudflared integrity/version mismatch; remove the cached plugin binary before retrying')
            return path
        os.makedirs(self.bin_dir, exist_ok=True)
        tmp_path = path + '.download'
        try:
            with requests.get(asset['url'], stream=True, timeout=60) as resp:
                resp.raise_for_status()
                size = 0
                with open(tmp_path, 'wb') as f:
                    for chunk in resp.iter_content(chunk_size=1024 * 256):
                        size += len(chunk)
                        if size > 128 * 1024 * 1024:
                            raise RuntimeError('cloudflared download exceeds 128 MiB')
                        f.write(chunk)
                    f.flush()
                    os.fsync(f.fileno())
            if not _verified(tmp_path, asset['sha256']):
                raise RuntimeError('cloudflared integrity verification failed')
            if sysname != 'windows':
                os.chmod(tmp_path, 0o755)
            os.replace(tmp_path, path)
        finally:
            if os.path.isfile(tmp_path):
                os.remove(tmp_path)
        return path

    def _create_config(self):
        """Keep this quick tunnel independent of the user's named tunnels.

        cloudflared otherwise discovers ~/.cloudflared/config.yml, whose
        ingress rules take precedence over --url. The file contains no secrets
        and belongs to this process generation, never to the user's config.
        """
        if self.bin_dir is None:
            raise RuntimeError('Host plugin data directory required')
        directory = Path(self.bin_dir).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(
            mode='wb', prefix='quick-tunnel-', suffix='.yml', dir=directory, delete=False,
        )
        path = stream.name
        try:
            with stream:
                stream.write(b'{}\n')
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            self._remove_config(path)
            raise
        return path

    @staticmethod
    def _remove_config(path):
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                # Cleanup must not hide the process outcome. This is an owned,
                # empty scratch file, not a credential or a user configuration.
                pass

    @staticmethod
    def _environment():
        # A configured named tunnel can also arrive through the environment,
        # including host rewrites, alternate origins, ingress or tunnel names.
        # Preserve OS/TLS/proxy settings; remove only cloudflared tunnel knobs.
        return {key: value for key, value in os.environ.items()
                if not key.upper().startswith('TUNNEL_')}

    def _read_output(self, proc):
        try:
            for line in proc.stderr:
                if not line:
                    continue
                m = URL_RE.search(line)
                if m:
                    with self._lock:
                        if self._proc is proc:
                            self.url = m.group(0)
                            self.status = 'running'
                            self.error = None
        except Exception:
            pass
        finally:
            code = proc.wait()
            config_path = None
            with self._lock:
                if self._proc is proc:
                    # Process ended on its own (crash / killed externally),
                    # not via our own stop() — surface that as an error.
                    self._proc = None
                    config_path, self._config_path = self._config_path, None
                    self.status = 'error'
                    self.url = None
                    self.error = self.error or f'cloudflared exited (code {code})'
            self._remove_config(config_path)

    def start(self, local_port):
        with self._operations:
            return self._start(local_port)

    def _start(self, local_port):
        with self._lock:
            if self._proc is not None and self.status in ('starting', 'running'):
                return self.get_status()
            self.status = 'starting'
            self.error = None
            self.url = None

        try:
            binary = self._ensure_binary()
            config_path = self._create_config()
        except Exception as e:
            with self._lock:
                self.status = 'error'
                self.error = str(e)
            return self.get_status()

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        try:
            proc = subprocess.Popen(
                [binary, 'tunnel', '--config', config_path, '--no-autoupdate',
                 '--url', f'http://127.0.0.1:{local_port}'],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                text=True, encoding='utf-8', errors='replace', bufsize=1, creationflags=creationflags,
                env=self._environment(),
            )
        except Exception as e:
            self._remove_config(config_path)
            with self._lock:
                self.status = 'error'
                self.error = str(e)
            return self.get_status()

        with self._lock:
            self._proc = proc
            self._config_path = config_path
        try:
            threading.Thread(target=self._read_output, args=(proc,), daemon=True).start()
        except Exception as e:
            self._stop()
            with self._lock:
                self.status, self.error = 'error', str(e)
        return self.get_status()

    def stop(self):
        with self._operations:
            return self._stop()

    def _stop(self):
        with self._lock:
            proc = self._proc
            self._proc = None
            config_path, self._config_path = self._config_path, None
            self.status = 'stopped'
            self.url = None
            self.error = None
        if proc:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            except Exception:
                pass
        self._remove_config(config_path)
        return self.get_status()
