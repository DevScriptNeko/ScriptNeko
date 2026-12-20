# SPDX-License-Identifier: GPL-3.0-only
"""Counts for a selected installation and read-only, hash-pinned video links.

No path is accepted from a browser. The packaged film catalogue is a JS
assignment consumed as data only, and the installation inventory must already
contain a matching entry. Extra media never enter the native rebuild plan.
"""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError, file_identity, open_readonly
from scriptneko.resources import application_root
from scriptneko.services.video_subtitles import valid_name

from .movie_preview import DEMUX, MEMBER_DEMUX, encoder
from .movie_members import STORAGE, movie_member

TYPES = {'.mp4': 'video/mp4', '.webm': 'video/webm', '.ogv': 'video/ogg', '.mkv': 'video/x-matroska'}
PREVIEW_TYPES = {'.usm': 'video/x-usm', '.ivf': 'video/x-ivf', '.bk2': 'video/x-bink', '.mpg': 'video/mpeg', '.wmv': 'video/x-ms-wmv', '.ogv': 'video/ogg'}
_MAX_VIDEOS = 1024
_DIGEST = re.compile('[0-9a-f]{64}')


def signature(stream, ext):
    header = stream.read(512)
    stream.seek(0)
    if ext == '.usm':
        return header[:8] == b'CRID\0\0\x07\xf8' and header[32:36] == b'@UTF'
    if ext == '.ivf':
        return len(header) >= 32 and header[:12] == b'DKIF\0\0\x20\0VP80'
    if ext == '.bk2':
        return header[:4] in (b'KB2i', b'KB2j')
    if ext == '.wmv':
        return header.startswith(bytes.fromhex('3026b2758e66cf11a6d900aa0062ce6c'))
    if ext == '.mpg':
        return header.startswith(b'\x00\x00\x01\xba')
    if ext == '.mp4':
        return header[4:8] == b'ftyp'
    if ext in ('.webm', '.mkv'):
        marker = b'webm' if ext == '.webm' else b'matroska'
        return header.startswith(b'\x1aE\xdf\xa3') and marker in header
    return ext == '.ogv' and header.startswith(b'OggS') and b'\x80theora' in header


def standalone_pins(profile):
    return {s['name']: s['sha256'] for s in profile['sources']
            if 'package' not in s and s['rules']
            and all(r['kind'] == 'passthrough' for r in s['rules'])
            and s.get('sha256') and valid_name(s['name'])
            and PurePosixPath(s['name']).suffix.lower() in TYPES}


def _bounds(offset, size, total):
    return (type(offset) is int and type(total) is int and
            0 <= offset < offset + size <= total <= 2**53 - 1)


def _movie_extent(row, total):
    storage = row.get('storage')
    if 'storage' in row or 'container_hash' in row:
        if (storage not in STORAGE or type(row.get('container_hash')) is not str
                or not _DIGEST.fullmatch(row['container_hash'])
                or type(total) is not int or not 1 <= total <= 2**31):
            return False
        # The offset is relative to the expanded resource, not the bundle.
        # The actual resource bounds are checked in movie_member.
        if storage != 'iga-video':
            total = 2**31
    return _bounds(row.get('offset', 0), row['size'], total)


@lru_cache(maxsize=1)
def movie_catalog():
    try:
        path = application_root() / 'static' / 'movie-profile-data.js'
        payload = path.read_text(encoding='utf-8-sig').split('window.ScriptNekoMovieProfiles =', 1)[1]
        rows = json.loads(payload.strip().removesuffix(';'))
    except (OSError, ValueError, IndexError):
        return {}
    result = {}
    if type(rows) is not list:
        return result
    for row in rows:
        if (type(row) is not dict or not valid_name(row.get('name'))
                or type(row.get('app')) is not str or not row['app'].isdigit()
                or type(row.get('size')) is not int or not 1 <= row['size'] <= 2**53 - 1
                or type(row.get('fingerprint')) is not str or not _DIGEST.fullmatch(row['fingerprint'])
                or not row.get('type')
                or (TYPES | PREVIEW_TYPES).get(PurePosixPath(row['name']).suffix.lower()) != row['type']):
            continue
        if {'container', 'container_size', 'offset', 'storage', 'container_hash'} & row.keys():
            if (not valid_name(row.get('container')) or
                    'offset' not in row or not _movie_extent(row, row.get('container_size'))):
                continue
        result.setdefault(row['app'], []).append(row)
    return result


def catalog_candidates(installation, index):
    if installation.store != 'steam':
        return ()
    result = []
    available = bink_ready = None
    for row in movie_catalog().get(installation.store_id, ()):
        embedded = 'container' in row
        preview = PurePosixPath(row['name']).suffix.lower() in (MEMBER_DEMUX if embedded else DEMUX)
        if row['name'].lower().endswith('.bk2'):
            if bink_ready is None:
                from .bink_movie_preview import available as bink_available
                bink_ready = bink_available()
            if not bink_ready:
                continue
        elif preview:
            if available is None:
                available = bool(encoder())
            if not available:
                continue
        relative = index.get(row.get('container', row['name']).casefold())
        if relative and len(result) < _MAX_VIDEOS:
            candidate = (relative, row['size'], row['fingerprint'])
            result.append((*candidate, row) if embedded else candidate)
    return tuple(result)


def _probe(root, relative, size, digest, entry=None, *, detected=None, check, containers=None):
    ext = PurePosixPath(entry['name'] if entry else relative).suffix.lower()
    try:
        with open_readonly(root, relative, prevent_changes=True) as f:
            before = dict(file_identity(f))
            if before['size'] != (entry['container_size'] if entry else size):
                return None
            if entry and 'storage' in entry:
                pin = entry['container_hash']
                if containers is None or containers.get(relative) != (before, pin):
                    archive = sha256()
                    for block in iter(lambda: f.read(1024**2), b''):
                        check()
                        archive.update(block)
                    if archive.hexdigest() != pin:
                        return None
                    if containers is not None:
                        containers[relative] = before, pin
            try:
                video = movie_member(f, entry) if entry else f
                if not signature(video, ext):
                    return None
            except (ImportError, ValueError, GameAssetError):
                return None
            if detected is not None:
                # The native detector already verified this file in full.
                return before if before == detected else None
            hashed = sha256()
            remaining = size
            while remaining:
                check()
                try:
                    block = video.read(min(1024**2, remaining))
                except (ValueError, GameAssetError):
                    return None
                if not block:
                    return None
                remaining -= len(block)
                hashed.update(block)
            try:
                if hashed.hexdigest() == digest and not video.read(1) and before == dict(file_identity(f)):
                    return before
            except (ValueError, GameAssetError):
                return None
    except (OSError, GameLibraryPathError, ImportError):
        pass
    return None


def inspect_content(selection, check):
    profile, source = selection['profile'], selection['source']
    counts = {'dialogue': 0, 'image': 0, 'video': 0}
    for container in profile['sources']:
        kinds = {rule['kind'] for rule in container['rules']}
        for kind in ('dialogue', 'image'):
            if kind in kinds:
                counts[kind] += len(container['files']) if 'package' in container else 1
    # Count distinct physical source files. A package may support both roles.
    pins = standalone_pins(profile)
    seen, extra = set(), []
    for item in source['files']:
        if pins.get(item['name']) != item['sha256']:
            continue
        check()
        if _probe(source['root'], item['relative_path'], item['size'], item['sha256'],
                  detected=item['identity'], check=check):
            seen.add(item['relative_path'].casefold())
    containers = {}
    for position, (path, size, digest, *members) in enumerate(selection.get('video_candidates', ())):
        selection['videos_checked'] = position
        name = members[0]['name'] if members else path
        if name.casefold() in seen:
            continue
        identity = _probe(source['root'], path, size, digest, *members, check=check, containers=containers)
        if identity:
            seen.add(name.casefold())
            item = {'relative_path': path, 'size': size, 'sha256': digest, 'identity': identity}
            if members:
                item.update(member=name, offset=members[0]['offset'])
                if 'storage' in members[0]:
                    item.update(storage=members[0]['storage'], container_hash=members[0]['container_hash'])
            extra.append(item)
    counts['video'] = len(seen)
    return counts, extra


def validate_video_files(source, intent):
    """The optional movie list is private local evidence, never upload input."""
    if 'video_files' not in source:
        return
    files = source['video_files']
    if (intent.get('videos') is not True or source['store'] != 'steam'
            or type(files) is not list or not 1 <= len(files) <= _MAX_VIDEOS):
        raise GameAssetError('lineage', 'Invalid local video selection')
    names = set()
    for item in files:
        keys = {'relative_path', 'size', 'sha256', 'identity'}
        if type(item) is not dict or set(item) not in (
                keys, keys | {'member', 'offset'}, keys | {'member', 'offset', 'storage', 'container_hash'}):
            raise GameAssetError('lineage', 'Invalid local video fields')
        name = item.get('member', item['relative_path'])
        if (not valid_name(item['relative_path']) or not valid_name(name) or name.casefold() in names
                or PurePosixPath(name).suffix.lower() not in (TYPES | PREVIEW_TYPES)
                or type(item['size']) is not int or not 1 <= item['size'] <= 2**53 - 1
                or type(item['sha256']) is not str or not _DIGEST.fullmatch(item['sha256'])
                or type(item['identity']) is not dict
                or ('storage' in item and item['storage'] not in STORAGE)
                or not _movie_extent(item, item['identity'].get('size'))
                or ('member' not in item and item['identity']['size'] != item['size'])
                or type(item['identity'].get('mtime_ns')) is not int):
            raise GameAssetError('lineage', 'Invalid local video evidence')
        names.add(name.casefold())


def trusted_videos(source):
    """Permit only paths and fingerprints still declared by the bundled catalog."""
    pins = {(row.get('container', row['name']).casefold(), row['name'] if 'container' in row else None,
             row.get('offset'), row.get('storage'), row.get('container_hash'),
             row.get('container_size', row['size']), row['size'], row['fingerprint'])
            for row in movie_catalog().get(source['store_id'], ())}
    for item in source['video_files']:
        if (item['relative_path'].casefold(), item.get('member'), item.get('offset'),
                item.get('storage'), item.get('container_hash'),
                item['identity']['size'], item['size'], item['sha256']) in pins:
            yield item

