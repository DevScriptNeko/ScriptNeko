"""Declarative package inspection and publication, without executing plugin code."""
import copy
import hashlib
from io import BytesIO
import json
import ntpath
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import struct
import tempfile
import threading
import time
import unicodedata
import zlib
from zipfile import BadZipFile, ZipFile, ZIP_STORED, ZIP_DEFLATED

from plugin_manifest import declared_file, read_manifest, validate_manifest
from scriptneko.game_assets.profile_ids import canonical_profile_id, legacy_profile_id
from scriptneko.services.projects import ProjectError
from .plugin_downloads import download, public_url

MAX_ZIP = 64 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
MAX_FILES = 4096
TTL = 15 * 60
ID = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
TOKEN = re.compile(r'[0-9a-f]{32}\Z')


def _already_registered(records, pid):
    return canonical_profile_id(pid) in records or legacy_profile_id(pid) in records


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON property')
        result[key] = value
    return result


def safe_member(name):
    if (type(name) is not str or not name or len(name) > 240 or '\\' in name
            or name.startswith('/') or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ValueError('Unsafe ZIP member')
    parts = name.rstrip('/').split('/')
    for part in parts:
        if (not part or part in ('.', '..') or part[-1:] in (' ', '.')
                or any(c in part for c in ':<>"|?*') or ntpath.isreserved(part)):
            raise ValueError('Unsafe ZIP member')
    return PurePosixPath(*parts)


def bounded_zip_index(payload):
    """Count central entries before ZipFile allocates its complete metadata list."""
    end = payload.rfind(b'PK\x05\x06', max(0, len(payload) - 65557))
    if end < 0 or end + 22 > len(payload):
        raise ValueError('Missing ZIP index')
    # stdlib lets a ZIP64 locator override the small EOCD index even when the
    # latter has no ZIP64 sentinel values. Do not let it bypass our scan.
    if end >= 20 and payload[end - 20:end - 16] == b'PK\x06\x07':
        raise ValueError('ZIP64 plugin packages are not supported')
    _, disk, directory_disk, local_count, count, size, offset, comment_size = struct.unpack_from('<4s4H2LH', payload, end)
    if (disk or directory_disk or not 1 <= count <= MAX_FILES or local_count != count
            or end + 22 + comment_size != len(payload) or offset + size != end):
        raise ValueError('Unsupported ZIP index')
    cursor, seen = offset, 0
    while cursor < end:
        if cursor + 46 > end or payload[cursor:cursor + 4] != b'PK\x01\x02':
            raise ValueError('Invalid ZIP index')
        name_size, extra_size, note_size = struct.unpack_from('<3H', payload, cursor + 28)
        cursor += 46 + name_size + extra_size + note_size
        seen += 1
        if not 1 <= name_size <= 1024 or seen > MAX_FILES or cursor > end:
            raise ValueError('ZIP index exceeds limits')
    if seen != count or cursor != end:
        raise ValueError('Inconsistent ZIP index')


def inspect_archive(payload, target):
    """Extract into a new private directory only after validating the whole index."""
    if not payload or len(payload) > MAX_ZIP:
        raise ProjectError('too_large', 'A plugin ZIP may contain at most 64 MiB')
    try:
        bounded_zip_index(payload)
        with ZipFile(BytesIO(payload)) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_FILES:
                raise ValueError('ZIP member count exceeds limit')
            names, files, total = {}, [], 0
            for info in infos:
                if info.orig_filename != info.filename:
                    raise ValueError('ZIP member contains a NUL byte')
                member = safe_member(info.filename)
                key = unicodedata.normalize('NFC', str(member)).casefold()
                mode = (info.external_attr >> 16) & 0xFFFF
                if (key in names or info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or stat.S_IFMT(mode) not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)):
                    raise ValueError('Duplicate, encrypted or non-regular ZIP member')
                if info.file_size > MAX_ZIP or info.file_size > max(1024 * 1024, info.compress_size * 1000):
                    raise ValueError('ZIP expansion limit exceeded')
                total += info.file_size
                if total > MAX_EXPANDED:
                    raise ValueError('ZIP expansion limit exceeded')
                names[key] = info.is_dir()
                if not info.is_dir():
                    files.append((info, member))
            for key in names:
                for parent in PurePosixPath(key).parents:
                    if str(parent) in names and not names[str(parent)]:
                        raise ValueError('ZIP member is inside a file')
            manifests = [member for _, member in files if member.name == 'plugin.json']
            if len(manifests) != 1 or len(manifests[0].parts) not in (1, 2):
                raise ValueError('ZIP must contain one plugin.json at its root or in one plugin directory')
            prefix = manifests[0].parent
            if any(not member.is_relative_to(prefix) for _, member in files):
                raise ValueError('ZIP contains files outside the plugin directory')
            for info, member in files:
                relative = member.relative_to(prefix)
                path = target.joinpath(*relative.parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, path.open('xb') as output:
                    written = 0
                    while chunk := source.read(65536):
                        written += len(chunk)
                        if written > info.file_size or written > MAX_ZIP:
                            raise ValueError('ZIP expansion differs from its index')
                        output.write(chunk)
                    if written != info.file_size:
                        raise ValueError('Incomplete ZIP member')
            manifest_path = target / 'plugin.json'
            if manifest_path.stat().st_size > 1024 * 1024:
                raise ValueError('Manifest exceeds limit')
            manifest = read_manifest(manifest_path)
            validate_manifest(manifest)
            safe_member(manifest['id'])  # The destination is also a Windows directory name.
            # Validate every declared file now, without importing entrypoints.
            if 'game_profiles_file' in manifest:
                from scriptneko.game_assets.profile_bundle import read_profile_bundle
                read_profile_bundle(target, manifest)
            else:
                declared_file(target, manifest.get('entrypoint', 'plugin.py'))
            for assets in manifest.get('ui', {}).values():
                for kind in ('js', 'css'):
                    for name in assets.get(kind, []):
                        safe_member(name)
                        declared_file(target, name)
            if 'game_profile_catalog' in manifest:
                declared_file(target, manifest['game_profile_catalog'])
            return manifest
    except (BadZipFile, ValueError, OSError, UnicodeError, RuntimeError, NotImplementedError, RecursionError, EOFError, zlib.error, struct.error):
        raise ProjectError('invalid', 'Invalid plugin ZIP: check its manifest, paths, file types and size limits') from None


def catalog_document(payload):
    try:
        document = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=unique_object,
                              parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if (type(document) is not dict or set(document) != {'schema_version', 'plugins'}
                or type(document['schema_version']) is not int or document['schema_version'] != 1
                or type(document['plugins']) is not list or len(document['plugins']) > 500):
            raise ValueError()
        ids = set()
        for row in document['plugins']:
            if (type(row) is not dict or set(row) - {'id', 'name', 'version', 'description', 'url', 'sha256', 'size'}
                    or not {'id', 'name', 'version', 'url', 'sha256', 'size'} <= set(row)
                    or type(row['id']) is not str or not ID.fullmatch(row['id']) or row['id'] in ids
                    or type(row['name']) is not str or not 1 <= len(row['name']) <= 160
                    or type(row['version']) is not str or not re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?', row['version'])
                    or type(row.get('description', '')) is not str or len(row.get('description', '')) > 2000
                    or type(row['sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', row['sha256'])
                    or type(row['size']) is not int or not 1 <= row['size'] <= MAX_ZIP):
                raise ValueError()
            public_url(row['url'])
            ids.add(row['id'])
        return document['plugins']
    except (ValueError, UnicodeError, RecursionError, TypeError):
        raise ProjectError('invalid', 'Invalid catalog JSON; expected ScriptNeko plugin catalog version 1') from None


class PluginPackagesAdapter:
    def __init__(self, manager, config, *, formats=None, game_assets=None, fetch=download):
        self.manager, self.config = manager, config
        self.root = manager.install_root
        self.formats, self.game_assets, self.fetch = formats, game_assets, fetch
        self.lock = threading.RLock()
        self.catalogs, self.previews, self.receipts = {}, {}, {}

    def close(self):
        with self.lock:
            for value in self.previews.values():
                value['directory'].cleanup()
            self.previews.clear()
            self.catalogs.clear()
            self.receipts.clear()

    def _expire(self):
        now = time.monotonic()
        for values in (self.catalogs, self.previews, self.receipts):
            for key, value in list(values.items()):
                if value['expires'] <= now:
                    values.pop(key)
                    if 'directory' in value:
                        value['directory'].cleanup()

    def repository(self, actor, url):
        public_url(url)
        rows = catalog_document(self.fetch(url, limit=1024 * 1024))
        with self.lock:
            self._expire()
            if len(self.catalogs) >= 8:
                self.catalogs.pop(next(iter(self.catalogs)))
            token = secrets.token_hex(16)
            self.catalogs[token] = dict(actor=actor, rows=rows, expires=time.monotonic() + TTL)
            return dict(success=True, catalog_id=token, source_url=url,
                        plugins=[row | {'installed': row['id'] in self.manager.records} for row in rows])

    def upload(self, actor, stream):
        payload = stream.read(MAX_ZIP + 1)
        return self._preview(actor, payload)

    def package(self, actor, catalog_id, plugin_id):
        with self.lock:
            self._expire()
            item = self.catalogs.get(catalog_id) if type(catalog_id) is str else None
            if item is None or item['actor'] != actor:
                raise ProjectError('not_found', 'Catalog expired; load its URL again')
            row = next((row for row in item['rows'] if row['id'] == plugin_id), None)
            if row is None:
                raise ProjectError('not_found', 'Plugin is not in this catalog')
            row = copy.deepcopy(row)
        payload = self.fetch(row['url'], limit=MAX_ZIP)
        if len(payload) != row['size'] or hashlib.sha256(payload).hexdigest() != row['sha256']:
            raise ProjectError('invalid', 'Package size or SHA-256 differs from the catalog')
        return self._preview(actor, payload, expected=row)

    def _preview(self, actor, payload, expected=None):
        # Serialize bounded staging so parallel uploads cannot exhaust disk.
        with self.lock:
            self._expire()
            if len(self.previews) >= 3:
                raise ProjectError('conflict', 'Finish or discard a package preview before adding another')
            self.root.mkdir(parents=True, exist_ok=True)
            staging = self.root / '.install-staging'
            staging.mkdir(exist_ok=True)
            if staging.is_symlink() or staging.is_junction() or not staging.resolve().is_relative_to(self.root):
                raise ProjectError('unavailable', 'Plugin staging directory is unavailable')
            directory = tempfile.TemporaryDirectory(prefix='package-', dir=staging)
            target = Path(directory.name) / 'payload'
            target.mkdir()
            try:
                manifest = inspect_archive(payload, target)
                pid = manifest['id']
                if expected and (pid != expected['id'] or manifest['version'] != expected['version']):
                    raise ProjectError('invalid', 'Package identity or version differs from the catalog')
                if _already_registered(self.manager.records, pid) or (self.root / pid).exists():
                    raise ProjectError('conflict', 'This plugin is already installed; existing plugins are never overwritten')
                token = secrets.token_hex(16)
                self.previews[token] = dict(actor=actor, directory=directory, path=target,
                    manifest=manifest, sha256=hashlib.sha256(payload).hexdigest(), expires=time.monotonic() + TTL)
                return dict(success=True, preview_id=token, sha256=hashlib.sha256(payload).hexdigest(),
                    plugin={key: copy.deepcopy(manifest[key]) for key in
                        ('id', 'name', 'version', 'description', 'capabilities', 'services', 'dependencies', 'min_sdk') if key in manifest})
            except BaseException:
                directory.cleanup()
                raise

    def discard(self, actor, token):
        with self.lock:
            self._expire()
            item = self.previews.get(token)
            if item and item['actor'] == actor:
                self.previews.pop(token)['directory'].cleanup()
            return dict(success=True)

    def install(self, actor, preview_id):
        if type(preview_id) is not str or not TOKEN.fullmatch(preview_id):
            raise ProjectError('invalid', 'Invalid package preview identity')
        with self.lock, self.manager.lock, self.config.lock:
            self._expire()
            receipt = self.receipts.get(preview_id)
            if receipt and receipt['actor'] == actor:
                return receipt['result'] | {'replayed': True}
            item = self.previews.get(preview_id)
            if item is None or item['actor'] != actor:
                raise ProjectError('not_found', 'Package preview expired; select the package again')
            manifest, pid = item['manifest'], item['manifest']['id']
            target = self.root / pid
            if _already_registered(self.manager.records, pid) or target.exists() or target.is_symlink() or target.is_junction():
                raise ProjectError('conflict', 'This plugin is already installed; existing plugins are never overwritten')
            # Always persist explicit false before publishing a discoverable
            # directory, even if its manifest requests enabled_by_default=true.
            plugins = copy.deepcopy(self.config.get_all().get('PLUGINS', {}))
            entry = plugins.setdefault(pid, {})
            if type(entry) is not dict:
                raise ProjectError('unavailable', 'Existing plugin configuration is unreadable')
            entry['enabled'] = False
            entry.setdefault('settings', {})
            if not self.config.update({'PLUGINS': plugins}):
                raise ProjectError('unavailable', 'Could not save the disabled plugin state')
            try:
                item['path'].rename(target)
                self.manager.add_package_record(target, manifest)
                if self.formats is not None:
                    self.manager.register_formats(self.formats, plugin_id=pid)
                if self.game_assets is not None:
                    self.manager.register_game_assets(self.game_assets, plugin_id=pid)
            except OSError:
                raise ProjectError('unavailable', 'Could not publish the plugin package') from None
            result = dict(success=True, plugin_id=pid, enabled=False, replayed=False)
            self.receipts[preview_id] = dict(actor=actor, result=result, expires=time.monotonic() + TTL)
            self.previews.pop(preview_id)['directory'].cleanup()
            return result
