"""Strict offline manifest reader. No extraction, network or executable hooks."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re

from scriptneko.game_application.native import _plan, _parts, _tree, MAX_FILES, MAX_EXTRA_FILES, GameApplicationError
from scriptneko.game_library.paths import open_readonly, pinned_directory, GameLibraryPathError
from . import SUPPORTED_RUNTIME_VERSIONS
from .delta import ALGORITHM, LEGACY_ALGORITHM, ALGORITHMS, MAX_BYTES, CHUNK
from .errors import PatchError
from .short_stock_delta import ALGORITHM as SHORT_ALGORITHM, MAX_WIRE

MAX_JSON = 32 * 1024**2
MAX_JSON_DEPTH = 64
EXTRA_RUNTIME_VERSIONS = ('1.3.0', '1.4.0', '1.5.0', '1.6.0', '1.7.0')
LARGE_FILE_RUNTIME_VERSIONS = ('1.4.0', '1.5.0', '1.6.0', '1.7.0')
MAX_BANNER = 2 * 1024**2
MAX_ICON = 512 * 1024
TEXT_LIMITS = {'title': 160, 'version': 40, 'author': 120, 'welcome': 4000,
               'instructions': 4000, 'changelog': 4000, 'credits': 4000, 'completion': 2000}


def require(condition, code='invalid_package'):
    if not condition:
        raise PatchError(code)


def evidence(value, maximum=MAX_BYTES):
    require(type(value) is dict and set(value) == {'size', 'sha256'}
            and type(value['size']) is int and 0 <= value['size'] <= maximum
            and type(value['sha256']) is str and re.fullmatch('[a-f0-9]{64}', value['sha256']))
    return value


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result)
            result[key] = value
        return result
    try:
        # Match the standard decoder's byte encoding handling before scanning.
        # Its recursion limit differs by interpreter/platform, so enforce our
        # own container budget before allocating nested lists or dictionaries.
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode(json.detect_encoding(raw), 'surrogatepass')
        if isinstance(raw, str):
            depth, quoted, escaped = 0, False, False
            for character in raw:
                if quoted:
                    if escaped:
                        escaped = False
                    elif character == '\\':
                        escaped = True
                    elif character == '"':
                        quoted = False
                elif character == '"':
                    quoted = True
                elif character in '[{':
                    depth += 1
                    require(depth <= MAX_JSON_DEPTH)
                elif character in ']}':
                    depth -= 1
        return json.loads(raw, object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(PatchError('invalid_package')))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PatchError('invalid_package') from error


def validate_manifest(value):
    required = {'schema_version', 'runtime_version', 'release_id', 'branding', 'locale', 'profile', 'plan', 'files'}
    require(type(value) is dict and required <= set(value) <= required | {'extras'} and value['schema_version'] == 1
            and type(value['schema_version']) is int and value['runtime_version'] in SUPPORTED_RUNTIME_VERSIONS
            and type(value['release_id']) is str and re.fullmatch('[a-f0-9]{32}', value['release_id']))
    plan = value['plan']
    file_limit = MAX_FILES if value['runtime_version'] in LARGE_FILE_RUNTIME_VERSIONS else 4096
    require(type(plan) is dict and set(plan) == {'schema_version', 'project_id', 'source_import_id', 'fingerprint', 'files'})
    try:
        parsed = _plan(plan)
    except (GameApplicationError, ValueError, TypeError) as error:
        raise PatchError('invalid_package') from error
    canonical = json.dumps({key: item for key, item in plan.items() if key != 'fingerprint'},
                           sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    require(sha256(canonical).hexdigest() == plan['fingerprint'] and parsed == plan)
    require(type(value['locale']) is str and re.fullmatch('[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', value['locale']))
    profile = value['profile']
    require(type(profile) is dict and set(profile) == {'profile_id', 'profile_version', 'engine', 'title', 'codecs'})
    for key in ('profile_id', 'profile_version', 'engine', 'title'):
        require(type(profile[key]) is str and 0 < len(profile[key]) <= 200
                and all(ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF for c in profile[key]))
    require(type(profile['codecs']) is list and len(profile['codecs']) <= file_limit)
    for codec in profile['codecs']:
        require(type(codec) is dict and set(codec) == {'id', 'version'}
                and all(type(s) is str and 0 < len(s) <= 200 and all(ord(c) >= 32 for c in s) for s in codec.values()))
    branding = value['branding']
    require(type(branding) is dict and set(TEXT_LIMITS) | {'accent', 'banner'} <= set(branding)
            <= set(TEXT_LIMITS) | {'accent', 'banner', 'colors', 'readme_text', 'icon'})
    for key, limit in TEXT_LIMITS.items():
        require(type(branding[key]) is str and len(branding[key]) <= limit
                and all((ord(c) >= 32 or c in '\n\t') and not 0xD800 <= ord(c) <= 0xDFFF for c in branding[key]))
    if 'readme_text' in branding:
        require(type(branding['readme_text']) is str and len(branding['readme_text']) <= 20000
                and all((ord(c) >= 32 or c in '\n\t') and not 0xD800 <= ord(c) <= 0xDFFF for c in branding['readme_text']))
    require(bool(branding['title']) and bool(branding['version']) and type(branding['accent']) is str
            and re.fullmatch('#[a-f0-9]{6}', branding['accent']))
    colors = branding.get('colors', {})
    require(type(colors) is dict and set(colors) <= {'background', 'surface', 'field', 'text', 'muted',
            'border', 'accent_text', 'progress'} and all(type(color) is str
            and re.fullmatch('#[a-f0-9]{6}', color) for color in colors.values()))
    if branding['banner'] is not None:
        banner = branding['banner']
        require(type(banner) is dict and set(banner) == {'path', 'size', 'sha256'} and banner['path'] == 'assets/banner.png')
        evidence({k: banner[k] for k in ('size', 'sha256')}, MAX_BANNER)
    if branding.get('icon') is not None:
        icon = branding['icon']
        require(value['runtime_version'] in ('1.6.0', '1.7.0') and type(icon) is dict
                and set(icon) == {'path', 'size', 'sha256'} and icon['path'] == 'assets/icon.png')
        evidence({k: icon[k] for k in ('size', 'sha256')}, MAX_ICON)
    files = value['files']
    require(type(files) is list and len(files) == len(plan['files']))
    payload_total = 0
    for index, (item, source) in enumerate(zip(files, plan['files'], strict=True)):
        require(type(item) is dict and set(item) == {'name', 'path', 'original', 'output', 'payload'}
                and item['name'] == source['name'] and item['path'] == source['path'])
        evidence(item['original']); evidence(item['output'])
        require(item['original'] == {k: source[k] for k in ('size', 'sha256')})
        payload = item['payload']
        require((payload is None) == (item['original'] == item['output']))
        if payload is not None:
            require(type(payload) is dict and set(payload) == {'path', 'algorithm', 'size', 'sha256'}
                    and payload['path'] == f'payload/{index:04d}.snd' and payload['algorithm'] in (*ALGORITHMS, SHORT_ALGORITHM)
                    and (value['runtime_version'] != '1.0.0' or payload['algorithm'] == LEGACY_ALGORITHM))
            short = payload['algorithm'] == SHORT_ALGORITHM
            if short:
                require(value['runtime_version'] == '1.7.0' and
                        0 < item['original']['size'] == item['output']['size'] < 64 * 1024)
            evidence({k: payload[k] for k in ('size', 'sha256')}, MAX_WIRE if short else MAX_BYTES + CHUNK)
            payload_total += payload['size']
    extras = value.get('extras', [])
    require(type(extras) is list and len(extras) <= MAX_EXTRA_FILES
            and len(files) + len(extras) <= file_limit
            and ('extras' not in value or value['runtime_version'] in EXTRA_RUNTIME_VERSIONS))
    for index, item in enumerate(extras):
        require(type(item) is dict and set(item) == {'path', 'output', 'payload'})
        try:
            _parts(item['path'])
        except (GameApplicationError, TypeError, ValueError) as error:
            raise PatchError('invalid_package') from error
        evidence(item['output'])
        payload = item['payload']
        require(type(payload) is dict and set(payload) == {'path', 'size', 'sha256'}
                and payload['path'] == f'extras/{index:04d}.bin')
        evidence({key: payload[key] for key in ('size', 'sha256')})
        require(item['output'] == {key: payload[key] for key in ('size', 'sha256')})
        payload_total += payload['size']
    try:
        _tree([item['path'] for item in files] + [item['path'] for item in extras])
    except (GameApplicationError, ValueError, TypeError) as error:
        raise PatchError('invalid_package') from error
    require(sum(item['output']['size'] for item in files + extras) <= MAX_BYTES
            and payload_total <= MAX_BYTES + MAX_JSON)
    return value


def checked_stream(root, relative, expected, *, checkpoint=None):
    """Caller owns this context and the pinned read lease until consumption ends."""
    root = Path(root)
    if root.is_dir():
        return open_readonly(root, relative, prevent_changes=True, writable_parents=True)
    from .embedded import open_member
    return open_member(root, relative, expected, checkpoint=checkpoint)


@contextmanager
def package_lease(source):
    """Pin a directory package or the complete embedded EXE during an operation."""
    source = Path(source).absolute()
    if source.is_dir():
        with pinned_directory(source):
            yield source
    else:
        with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True):
            yield source


def hash_stream(stream, maximum=MAX_BYTES, checkpoint=None):
    digest, size = sha256(), 0
    while chunk := stream.read(CHUNK):
        if checkpoint:
            checkpoint()
        size += len(chunk)
        require(size <= maximum, 'output_changed')
        digest.update(chunk)
    return {'size': size, 'sha256': digest.hexdigest()}


def verify_file(root, relative, expected, checkpoint=None):
    with checked_stream(root, relative, expected) as stream:
        require(hash_stream(stream, expected['size'], checkpoint) == expected, 'payload_changed')


def load_release(package_dir):
    try:
        root = Path(package_dir)
        with package_lease(root):
            with checked_stream(root, 'patch.json', {}) as stream:
                raw = stream.read(MAX_JSON + 1)
            require(len(raw) <= MAX_JSON)
            value = validate_manifest(strict_json(raw))
            banner = value['branding']['banner']
            icon = value['branding'].get('icon')
            if not root.is_dir():
                from .embedded import inspect_executable
                expected = {'patch.json': {'size': len(raw), 'sha256': sha256(raw).hexdigest()}}
                if banner is not None:
                    expected[banner['path']] = {k: banner[k] for k in ('size', 'sha256')}
                if icon is not None:
                    expected[icon['path']] = {k: icon[k] for k in ('size', 'sha256')}
                for item in value['files']:
                    payload = item['payload']
                    if payload is not None:
                        expected[payload['path']] = {k: payload[k] for k in ('size', 'sha256')}
                for item in value.get('extras', []):
                    payload = item['payload']
                    expected[payload['path']] = {k: payload[k] for k in ('size', 'sha256')}
                require(inspect_executable(root) == expected)
            if icon is not None:
                verify_file(root, icon['path'], {k: icon[k] for k in ('size', 'sha256')})
                with checked_stream(root, icon['path'], icon) as stream:
                    raw_icon = stream.read(MAX_ICON + 1)
                from .pe_icon import _png
                _png(raw_icon, 256)
            if banner is not None:
                verify_file(root, banner['path'], {k: banner[k] for k in ('size', 'sha256')})
                with checked_stream(root, banner['path'], banner) as stream:
                    header = stream.read(24)
                require(header[:16] == b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'
                        and header[16:24] == (1160).to_bytes(4, 'big') + (290).to_bytes(4, 'big'))
            return value
    except (OSError, GameLibraryPathError, ValueError, TypeError) as error:
        if isinstance(error, PatchError):
            raise
        raise PatchError('invalid_package') from error
