"""Fallback discovery from shipped data contracts, independent of game IDs.

Only a local catalogue can nominate codecs. Suffixes select work, never a
winner. Every admitted member must also pass its native parser and writer.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import struct
from types import SimpleNamespace

from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.contracts import (
    GameAssetError, GamePackage, MAX_ARCHIVE_BYTES, MAX_ARCHIVE_MEMBERS,
    MAX_GAME_SOURCES, configuration, member_name,
)
from scriptneko.game_assets.packages import source_files
from scriptneko.game_assets.workspace import _binding, profile_capabilities
from scriptneko.game_library.paths import assert_unchanged, file_identity, open_readonly
from scriptneko.sdk import PluginError
from . import scan as core
from .model import Binding, Container
from .package_trial import PackageTrial
from .probes import inspect_member

_MAX_ATTEMPTS = 8192
_MAX_FILES_PER_GROUP = 480
_MAX_GROUP_BYTES = 1536 * core._CHUNK
_PREFIX = 'Native · '
_ENGINE_NAMES = {
    'vn_agar': 'AGAR', 'vn_alicesoft_system4': 'AliceSoft System 4', 'vn_bgi': 'BGI',
    'vn_dwpack': 'DWPACK', 'vn_entis_plain': 'Entis',
    'vn_filename_texture': 'STSC', 'vn_gamemaker': 'GameMaker',
    'vn_gamemaker_red_strings': 'GameMaker (linked strings)', 'vn_godot_container': 'Godot',
    'vn_innocent_grey': 'Innocent Grey (IGA)', 'vn_liar_plain': 'XFL',
    'vn_mgscript': 'MGScript', 'vn_mgscript_guard': 'MGScript (plain)',
    'vn_mt_gmd': 'GMD', 'vn_nexas': 'NeXAS',
    'vn_nscript_nsp': 'NScript (NSP)', 'vn_softpal': 'Softpal', 'vn_unity_container': 'Unity',
}
_INTERFACE = {'vn_cosmic_wheel:display'}
_NON_DATA = (b'MZ', b'\x7fELF', b'#!', b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf')
_COMMON = {'.bin', '.dat', '.txt', '.ini', '.json', '.xml', '.csv', '.png', '.bmp', '.jpg', '.zip'}
_PACK_PREFIXES = {
    'vn_filename_texture:pck': b'Filename' + b' ' * 12,
    'vn_godot_container:pck': b'GDPC',
}
_NSP = re.compile(r'RGD/script/compiled/(?:_names|session[0-9]+_[0-9]+|title|tutorial)\.nsp')
_NSP_NAMES = 'RGD/script/compiled/_names.nsp'
_NSP_SET = 'vn_nscript_nsp:script-set'
_RED_STRINGS = 'vn_gamemaker_red_strings'
_SCENE = re.compile(r'(?:Club|Intro|Ltd|Supercontinent|Zen)/(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_.-]+\.ute')
_TABLE_SLOTS = {'ja': ('jp', 'japanese'), 'en': ('en', 'english')}
_STSC_SLOT = re.compile(r'(?:.*/)?data/([a-z]{3})/script/script\.pck')
_GMD_SLOT = re.compile(r'(?:.*/)?[^/]+_([a-z]{3})\.gmd')
_SLOTS = {'eng': ('en',), 'jpn': ('ja',), 'kor': ('ko',), 'chn': ('zh', 'zh-CN', 'zh-Hans')}
_GMD_LAYOUT = re.compile(r'(.*/)?nativedx11x64/(?:bb|go)/(?:msg|script/output)/[^/]+_[a-z]{3}\.gmd')
_SECONDARY = {'.xp3': b'XP3', '.rpa': b'RPA-', '.hfa': b'HUNEX', '.ami': b'AMI'}
MAX_SECONDARY_FILES = 128

# These are file roles required by the bundled codecs, never harvested paths
# from a game's profile. The native readers still verify the complete group.
_SCENARIO = ('data/sn.bin', *(f'data/l/{n}.m' for n in range(4)))
_ENGLISH_PAC = ('pac/steam/script_en.pac', 'pac/steam/table_en.pac')
_LOOPERS = ('files/SCRIPT.PAK', 'files/PARAM.PAK')
_EXACT_INPUTS = {
    'vn_cri_iwaihime:scenario-package': _SCENARIO,
    'vn_cri_iwaihime:scenario-with-history': _SCENARIO,
    'vn_falcom_trails:sky-first-english-story': _ENGLISH_PAC,
    'vn_falcom_trails:sky-first-english-story-world-ui': _ENGLISH_PAC,
    'vn_falcom_trails:sky-first-japanese-story-world-ui': ('pac/steam/script.pac', 'pac/steam/table.pac'),
    'vn_luca:little-busters-clear-english-story': ('files/SCRIPT.PAK',),
    'vn_luca:loopers-english-editor-story': _LOOPERS,
    'vn_luca:loopers-english-titles-story': _LOOPERS,
    'vn_luca:loopers-story': _LOOPERS,
}
_DATABASE = ('database_assets_all.bundle', 'systemmodule_assets_all.bundle')
_UNITY_SIBLINGS = {
    'vn_unity_container:death-mark-ii-linked-text': _DATABASE,
    'vn_unity_container:death-mark-ii-linked-textures': _DATABASE,
    'vn_unity_container:death-mark-ii-localized-database': _DATABASE,
    'vn_unity_container:iffound-en-stream-package': ('resources.assets', 'resources.assets.resS'),
    'vn_unity_container:unbound-literals-images-initial-ui': ('resources.assets', 'resources.assets.resS'),
    'vn_unity_container:will-story-native-roles': ('localization.bundle.eng-latn-us', 'data.bundle',
                                                  'leveldata-retail.bundle'),
    'vn_unity_container:oxenfree-contextual-text': ('resources.assets',),
}
# Physical inputs must agree, and all previously editable units must still
# have the same native key, source and speaker. No ordering by codec id.
_EXTENSIONS = {
    'vn_cri_iwaihime:scenario-with-history': {'vn_cri_iwaihime:scenario-package'},
    'vn_falcom_trails:sky-first-english-story-world-ui': {'vn_falcom_trails:sky-first-english-story'},
    'vn_luca:loopers-english-editor-story': {'vn_luca:loopers-english-titles-story', 'vn_luca:loopers-story'},
    'vn_luca:loopers-english-titles-story': {'vn_luca:loopers-story'},
    'vn_unity_container:death-mark-ii-localized-database': {
        'vn_unity_container:death-mark-ii-linked-textures', 'vn_unity_container:death-mark-ii-linked-text'},
    'vn_unity_container:death-mark-ii-linked-textures': {'vn_unity_container:death-mark-ii-linked-text'},
    'vn_unity_container:love-money-contextual-four-locale': {
        'vn_unity_container:love-money-contextual-three-locale', 'vn_unity_container:love-money-contextual-story-ui'},
    'vn_unity_container:love-money-contextual-three-locale': {'vn_unity_container:love-money-contextual-story-ui'},
}
_OVERLAPPING = set(_EXTENSIONS).union(*_EXTENSIONS.values())
_ENGLISH = {
    'vn_everlasting_flowers:native', 'vn_tavern_talk:native',
    'vn_unity_container:will-story-native-roles', 'vn_unity_container:death-mark-ii-linked-text',
    'vn_unity_container:death-mark-ii-linked-textures',
}
_UNITY_CATALOGS = {
    'vn_everlasting_flowers:native': (80, ('catalog.json', 'settings.json'), None),
    'vn_manosaba:native': (450, ('catalog.bin', 'catalog.hash', 'settings.json'), 'general-data_assets_all.bundle'),
    'vn_tavern_talk:native': (80, ('catalog.bin', 'catalog.hash', 'settings.json'), 'articy-localization_assets_all.bundle'),
}
_METADATA_ERRORS = (KeyError, IndexError, TypeError, ValueError, OverflowError, RecursionError, struct.error)


_FIXED_ANCHORS = defaultdict(set)
for _roles in _EXACT_INPUTS.values():
    _FIXED_ANCHORS[_roles[0].casefold()].add(tuple(k.casefold() for k in _roles))


def package_anchor(key, tail, paths):
    """Use complete relative roles for routing, leaving admission to the reader."""
    if tail == _NSP_NAMES.casefold():
        return True
    if tail in ('lang_jp.ini', 'lang_en.ini'):
        return key[:-len(tail)] + 'lang_extra_' + tail[5:] in paths
    if tail in _FIXED_ANCHORS:
        return any(all(key[:-len(tail)] + name in paths for name in roles)
                   for roles in _FIXED_ANCHORS[tail])
    if tail.endswith('_data/streamingassets/aa/settings.json') and tail.count('/') == 3:
        folder = key[:-len('settings.json')]
        return any(all(folder + name in paths for name in descriptors)
                   for _, descriptors, _ in _UNITY_CATALOGS.values())
    return False


@lru_cache(maxsize=1)
def _load():
    try:
        raw = Path(__file__).with_name('catalog.json').read_bytes()
        if len(raw) > 1024**2:
            raise ValueError
        data = json.loads(raw)
        if data['schema_version'] != 1:
            raise ValueError
        return tuple(data['archives'] + data['packages']), frozenset(data['hints'])
    except (OSError, KeyError, ValueError, TypeError):
        raise GameAssetError('codec_unavailable', 'Bundled detector index unavailable') from None


def _ext(path):
    return PurePosixPath(path).suffix.casefold()


def _pid(identity):
    return identity.partition(':')[0]


def _slot(row, path):
    family = _pid(row['codec_id'])
    if family == 'vn_filename_texture':
        return _STSC_SLOT.fullmatch(path.casefold())
    if family == 'vn_mt_gmd':
        return _GMD_SLOT.fullmatch(path.casefold())
    return None


def _selected(row, path, source):
    match = _slot(row, path)
    if not match:
        return True
    options = _SLOTS.get(match[1], ())
    return bool(source and (source in options or (match[1] != 'chn' and source.partition('-')[0] in options)))


def _parent(item):
    name = item.name.casefold()
    if item.archive.codec_id == 'vn_mt_gmd:loose' and (match := _GMD_LAYOUT.fullmatch(name)):
        return (match[1] or '') + 'nativedx11x64'
    return name.rpartition('/')[0]


def _provider_ids(row):
    return {_pid(c['codec_id']) for c in (row, *row['members'])}


def _has_text(row):
    return any(m['kind'] == 'dialogue' for m in row['members'])


def _config(row, path):
    config = dict(row['config'])
    if row.get('dynamic_member_name'):
        config['member_name'] = PurePosixPath(path).name
    return config


def _red_tables(source):
    slot = _TABLE_SLOTS.get(source)
    if slot:
        return (f'lang_{slot[0]}.ini', f'lang_extra_{slot[0]}.ini')
    return ()


def _unity_group(codec, names):
    """Keep addressable data sets within one root, including catalog dependencies."""
    limit, descriptors, mandatory = _UNITY_CATALOGS[codec]
    if not 4 <= len(names) <= limit:
        return False
    root = names[0].partition('/')[0] + '/'
    aa = root + 'StreamingAssets/aa/'
    metadata = {aa + name for name in descriptors}
    if not root.endswith('_Data/') or not metadata.issubset(names):
        return False
    if mandatory and aa + 'StandaloneWindows64/' + mandatory not in names:
        return False
    for path in names:
        if not path.startswith(root):
            return False
        if path in metadata or path.endswith('.assets'):
            continue
        if path.endswith('.resS') and path[:-5] in names and path.endswith('.assets.resS'):
            continue
        if path.endswith('.bundle') and (path.startswith(aa + 'StandaloneWindows64/')
                or (codec == 'vn_tavern_talk:native' and path.startswith(root + 'DLC/PirateCostume/'))):
            continue
        return False
    return True


def _shape(row, names, source=None):
    """Apply identical physical-role checks during discovery and replay."""
    if not names or len(names) > _MAX_FILES_PER_GROUP or len(names) != len(set(names)):
        return False
    codec = row['codec_id']
    if (codec in _ENGLISH and source != 'en') or (codec == 'vn_manosaba:native' and source != 'ja'):
        return False
    if codec == _NSP_SET:
        return (2 <= len(names) <= 32 and _NSP_NAMES in names
                and all(_NSP.fullmatch(k) for k in names))
    if _pid(codec) == _RED_STRINGS:
        pair = _red_tables(source)
        if not pair or not set(pair).issubset(names):
            return False
        scenes = set(names) - set(pair)
        suffix = 'scene-pair' if scenes else 'pair'
        return (codec == f'{_RED_STRINGS}:{_TABLE_SLOTS[source][1]}-{suffix}'
                and len(scenes) <= 256 and all(_SCENE.fullmatch(k) for k in scenes))
    if codec in _UNITY_CATALOGS:
        return _unity_group(codec, names)
    if sorted(_ext(k) for k in names) != row['file_extensions']:
        return False
    if codec in _EXACT_INPUTS:
        return set(names) == set(_EXACT_INPUTS[codec])
    if codec in _UNITY_SIBLINGS:
        return (len({k.rpartition('/')[0] for k in names}) == 1
                and {k.rpartition('/')[2] for k in names} == set(_UNITY_SIBLINGS[codec]))
    return True


def _groups(row, by_ext, source):
    """Admit whole unambiguous groups. Never try combinations or guess order."""
    extensions = row['extensions']
    codec = row['codec_id']
    if not row.get('file_extensions'):
        for ext in extensions:
            for path in by_ext.get(ext, ()):
                yield (path,)
        return
    if codec == _NSP_SET:
        files = tuple(k for k in by_ext.get('.nsp', ()) if _NSP.fullmatch(k))
        if _shape(row, files, source):
            yield files
        return
    if _pid(codec) == _RED_STRINGS:
        pair = _red_tables(source)
        if not pair or not set(pair).issubset(by_ext.get('.ini', ())):
            return
        # Never take a subset of a scene list. An extra reference can turn a
        # previously unique speaker into an ambiguous reference.
        files = pair + tuple(by_ext.get('.ute', ()))
        if _shape(row, files, source):
            yield files
        return
    if codec in _EXACT_INPUTS:
        files = _EXACT_INPUTS[codec]
        if all(k in by_ext.get(_ext(k), ()) for k in files) and _shape(row, files, source):
            yield files
        return
    if codec in _UNITY_SIBLINGS:
        roles = _UNITY_SIBLINGS[codec]
        available = {k for ext in set(row['file_extensions']) for k in by_ext.get(ext, ())}
        for path in by_ext.get(_ext(roles[0]), ()):
            prefix, slash, base = path.rpartition('/')
            if base != roles[0]:
                continue
            files = tuple(prefix + slash + role for role in roles)
            if available.issuperset(files) and _shape(row, files, source):
                yield files
        return
    if codec in _UNITY_CATALOGS:
        buckets = defaultdict(list)
        metadata = {'StreamingAssets/aa/' + f for f in _UNITY_CATALOGS[codec][1]}
        for ext in set(row['file_extensions']):
            for path in by_ext.get(ext, ()):
                root, _, suffix = path.partition('/')
                if not root.endswith('_Data'):
                    continue
                if ext in ('.bin', '.json', '.hash') and suffix not in metadata:
                    continue
                buckets[root].append(path)
        for files in buckets.values():
            if _shape(row, files, source) and any(_ext(k) in extensions for k in files):
                yield tuple(sorted(files, key=lambda p: (_ext(p) not in extensions, p)))
        return
    if row['single_file']:
        for ext in extensions:
            for path in by_ext.get(ext, ()):
                if _shape(row, (path,), source):
                    yield (path,)
        return
    required = Counter(row['file_extensions'])
    if any(len(by_ext.get(k, ())) < n for k, n in required.items()):
        return
    candidates = tuple(path for ext in required for path in by_ext[ext])
    if _shape(row, candidates, source):
        yield tuple(sorted(candidates, key=lambda p: (_ext(p) not in extensions, p)))
        return
    folders = defaultdict(list)
    for path in candidates:
        folders[path.rpartition('/')[0]].append(path)
    for files in folders.values():
        if _shape(row, files, source):
            yield tuple(sorted(files, key=lambda p: (_ext(p) not in extensions, p)))


def _plausible(row, path, head):
    if not head or head.startswith(_NON_DATA):
        return False
    # Unrelated native formats share .pck. Discard impossible candidates
    # before charging full archive reads against the scan budget.
    prefix = _PACK_PREFIXES.get(row['codec_id'])
    if prefix and not head.startswith(prefix):
        return False
    if row['codec_id'] == 'vn_unity_container:serialized':
        # Five mutually exclusive parser configurations can point at one
        # large .assets file. Charge only the version declared in metadata.
        version = int.from_bytes(head[8:12], 'big')
        offset = 48 if version == 22 else 20
        return (version in (17, 21, 22) and head[16:20] == bytes(4)
                and head.startswith(row['config']['unity_version'].encode('ascii') + b'\0', offset))
    if not row.get('dynamic_member_name'):
        return True
    # Some single-file writers accept arbitrary UTF-8. Require syntax
    # specific to the candidate before they can see user documents.
    family = _pid(row['codec_id'])
    ext = _ext(path)
    if ext == '.txt':
        if family in ('vn_mgscript_guard', 'vn_mgscript'):
            return bool(re.search(rb'\bOutputLine(?:All)?\s*\(', head))
        return family == 'vn_gamemaker' and (b'[XS:' in head or b'[C:C]' in head)
    if ext == '.xml':
        return b'<NekoNovel_Localizations>' in head
    if ext == '.csv':
        return b'Translation ID;""Speaker""' in head
    if ext == '.ini':
        return b'name = ' in head or b'reading_' in head
    if ext == '.bin':
        return head.startswith(b'STSC')
    if ext == '.gmd':
        return head.startswith(b'GMD\0')
    if ext == '.json':
        return False
    return True


def _matches(m, ext, source):
    return ((ext in m['extensions'] or (not ext and m.get('extensionless')))
            and (not m.get('source_locale') or m['source_locale'] == source))


class _Bindings:
    """Resolve competing interpretations before trying the archive rebuild."""

    def __init__(self, row, source, assets, formats, check):
        self.by_ext = defaultdict(list)
        if any('cp932' in m['config'].get('variant', '') for m in row['members'] if m['kind'] == 'dialogue'):
            self.TRIAL_ENCODING = 'cp932'
        for m in row['members']:
            for ext in m['extensions'] or ['']:
                if _matches(m, ext, source):
                    self.by_ext[ext].append(Binding(m['kind'], m['codec_id'], m['config']))
        self.assets, self.formats, self.check = assets, formats, check

    def dialogue(self, path, member):
        return any(b.kind == 'dialogue' for b in self.by_ext.get(_ext(member), ()))

    def member_candidate(self, path, member):
        return _ext(member) in self.by_ext

    def binding(self, path, member, raw, names):
        choices = self.by_ext[_ext(member)]
        if len(choices) == 1:
            return choices[0]
        accepted = None
        for binding in choices:
            self.check()
            try:
                inspect_member(binding, raw, self.assets, self.formats)
            except core._FAILURES:
                continue
            if accepted and accepted != binding:
                raise GameAssetError('ambiguous', 'Multiple member interpretations')
            accepted = binding
        return accepted


def _engine(pid, source):
    name = _ENGINE_NAMES.get(pid, pid.removeprefix('vn_').replace('_', ' ').title())
    return SimpleNamespace(ENGINE=_PREFIX + name,
                           SOURCE_LOCALES=(source,) if source else None)


def _allowed(row, item, source):
    if row['codec_id'] != item.archive.codec_id or _ext(item.name) not in row['extensions']:
        return False
    if configuration(item.archive.config) != _config(row, item.name):
        return False
    if not _selected(row, item.name, source):
        return False
    if isinstance(item, GamePackage) != ('file_extensions' in row):
        return False
    if isinstance(item, GamePackage) and (not source or not _shape(row, [f.name for f in item.files], source)):
        return False
    for rule in item.rules:
        if not rule.codec:
            return False
        config = configuration(rule.codec.config)
        if not any(m['kind'] == rule.kind and m['codec_id'] == rule.codec.codec_id
                   and m['config'] == config and _matches(m, _ext(rule.pattern), source)
                   for m in row['members']):
            return False
    return True


def validate(profile):
    rows, _ = _load()
    source = (profile.source_locales or (None,))[0]
    pid = _pid(profile.sources[0].archive.codec_id)
    engine = _engine(pid, source)
    core._require(profile.engine == engine.ENGINE, 'lineage')
    providers = {pid}
    for item in profile.sources:
        core._require(_pid(item.archive.codec_id) == pid
                      and all(file.sha256 for file in source_files(item))
                      and any(_allowed(row, item, source) for row in rows), 'lineage')
        providers.update(_pid(rule.codec.codec_id) for rule in item.rules)
    core._require(profile == core._plan(engine, profile.sources, profile.name), 'lineage')
    return tuple(sorted(providers))


@dataclass
class _Hit:
    source: object
    result: core.Result
    keys: set
    coverage: set | None = None


def _coverage(item, package, streams, index, formats, check, trial):
    """Bounded, in-memory evidence for projections of one physical package."""
    if item.archive.codec_id not in _OVERLAPPING or trial.lines + trial.images > 150000:
        return None
    rules = {m.key: _binding(m, item.rules) for m in index.members}
    fingerprints = set()

    def consume(member, raw):
        check()
        rule = rules[member.key]
        if rule.kind == 'image':
            identity = (member.key, rule.codec.codec_id, sha256(raw).hexdigest())
            fingerprints.add(sha256(json.dumps(identity).encode()).digest())
            return
        cfg = configuration(rule.codec.config)
        document = formats.parse(rule.codec.codec_id, raw, cfg)
        for i, unit in enumerate(document.units):
            if not i % 256:
                check()
            core._require(len(fingerprints) < 150000, 'limit')
            identity = (member.key, i, unit.key, unit.source, unit.speaker, unit.gender)
            fingerprints.add(sha256(json.dumps(identity, ensure_ascii=False).encode()).digest())

    package.read(streams, index, [k for k, rule in rules.items() if rule and rule.codec], consume)
    if len(fingerprints) == trial.lines + trial.images:
        return fingerprints
    return None


def _extends(new, old):
    """Only known additive projections of exactly the same bytes may win."""
    return (old.source.archive.codec_id in _EXTENSIONS.get(new.source.archive.codec_id, ())
            and new.coverage is not None and old.coverage is not None
            and new.coverage.issuperset(old.coverage)
            and new.source.files == old.source.files
            and new.result.lines >= old.result.lines and new.result.images >= old.result.images)


class _DuplicateNames(GameAssetError):
    def __init__(self, names):
        self.names = names
        super().__init__('ambiguous', 'Colliding native names')


def _try_group(root, row, names, assets, formats, source, target, check, advance, temp_dir, budget, art):
    spec = Container(row['codec_id'], _config(row, names[0]))
    bindings = _Bindings(row, source, assets, formats, check)
    text = core._trial_text(target)
    trial = core.Result()
    if 'file_extensions' in row:
        context = NativePackageContext(source, target)
        core._require(assets.get_package_codec(spec.codec_id).can_write)
        assets.validate_package_context(spec.codec_id, spec.config, context=context)
    else:
        core._require(assets.get_archive_codec(spec.codec_id).can_write)
        assets.validate_archive_config(spec.codec_id, spec.config)
    with ExitStack() as stack:
        streams, identities = {}, {}
        size = 0
        for path in names:
            check()
            member_name(path)
            handle = stack.enter_context(open_readonly(root, path))
            identities[path] = dict(file_identity(handle))
            size += identities[path]['size']
            core._require(size <= _MAX_GROUP_BYTES, 'limit')
            if not _plausible(row, path, handle.read(65536)):
                return None
            handle.seek(0)
            streams[path] = handle
        # Count attempted inputs even when a reader subsequently rejects them.
        budget['bytes'] += size
        core._require(budget['bytes'] <= MAX_ARCHIVE_BYTES, 'limit')
        package = None
        if 'file_extensions' in row:
            package = PackageTrial(names[0], spec, assets, context, identities, check, temp_dir)
            stream = streams
            try:
                index = package.inspect(streams)
            except core._FAILURES:
                raise
            except _METADATA_ERRORS:
                # Addressables readers can propagate raw JSON, field lookup
                # or binary layout errors for malformed catalog metadata.
                check()
                if spec.codec_id not in _UNITY_CATALOGS:
                    raise
                raise GameAssetError('layout', 'Invalid Addressables metadata') from None
        else:
            stream = streams[names[0]]
            index = assets.inspect(spec.codec_id, stream, spec.config)
        budget['members'] += len(index.members)
        budget['expanded'] += sum(m.size for m in index.members)
        core._require(budget['members'] <= MAX_ARCHIVE_MEMBERS
                      and max(budget['bytes'], budget['expanded']) <= MAX_ARCHIVE_BYTES, 'limit')
        keys = [core._portable(m.name) for m in index.members if bindings.member_candidate(names[0], m.name)]
        if len(keys) != len(set(keys)):
            raise _DuplicateNames({key for key, count in Counter(keys).items() if count > 1})
        if not keys:
            return None
        if row.get('dynamic_member_name'):
            keys = [core._portable(names[0])]
        if not art and not any(bindings.dialogue(names[0], m.name) for m in index.members):
            return None
        item = core._qualify(bindings, names[0], stream, index, spec, set(), {}, assets, formats,
                             check, text, trial, temp_dir, identities[names[0]], require_dialogue=not art,
                             advance=advance, package=package)
        if trial.issues['ambiguous']:
            raise GameAssetError('ambiguous', 'Conflicting native formats')
        if not item:
            if trial.issues['encoding']:
                raise GameAssetError('encoding', 'Unsupported encoding')
            return None
        core._require(not art or not trial.lines, 'ambiguous')
        proof = _coverage(item, package, streams, index, formats, check, trial) if package else None
        return _Hit(item, trial, set(keys), proof)


def _jobs(rows, by_ext, source, check, family=None, exclude=()):
    seen_nsp = set()
    for row in rows:
        check()
        if family and _pid(row['codec_id']) != family:
            continue
        if not family and not _has_text(row):
            continue
        if not any(ext in by_ext for ext in row['extensions']):
            continue
        if not family and not any(m['kind'] == 'dialogue' and
                                  (not m.get('source_locale') or source == m['source_locale'])
                                  for m in row['members']):
            continue
        for group in _groups(row, by_ext, source):
            if row['codec_id'] == _NSP_SET:
                # Multiple examples of the same locale may have different
                # numbers of scenes. They produce one identical trial.
                signature = json.dumps([row['config'], row['members']], sort_keys=True)
                if signature in seen_nsp:
                    continue
                seen_nsp.add(signature)
            if not any(path in exclude for path in group):
                yield row, group


def _limited(jobs):
    result = []
    for job in jobs:
        core._require(len(result) < _MAX_ATTEMPTS, 'limit')
        result.append(job)
    return result


def dependency_path(path):
    try:
        member_name(path)
    except (GameAssetError, UnicodeError):
        return False
    return _ext(path) in _SECONDARY


def _other_archive(root, by_ext, check, dependencies):
    # Never inspect a RIO, ICI or compiled script as an unrelated game.
    if any(ext in by_ext for ext in ('.rio', '.ici', '.rpyc')):
        return True
    # A textual placeholder or an empty file can have an archive suffix.
    # Fail closed on binary data, truncated markers or too many guesses.
    attempts = 0
    for ext, marker in _SECONDARY.items():
        for path in by_ext.get(ext, ()):
            check()
            attempts += 1
            if attempts > MAX_SECONDARY_FILES or not dependency_path(path):
                return True
            with open_readonly(root, path) as stream:
                identity = dict(file_identity(stream))
                head = stream.read(1025)
            if head and (len(head) > 1024 or head.startswith((marker, *_NON_DATA))
                         or marker.startswith(head) or not re.fullmatch(rb'[\t\r\n -~]+', head)):
                return True
            dependencies[path] = identity
    return False


def _language_hint(root, row, name, result):
    slot = _slot(row, name)
    if not slot or slot[1] not in _SLOTS:
        return
    language = _SLOTS[slot[1]][0]
    if language in result.languages:
        return
    # A slot is a suggestion, not proof of translatability. Confirm at
    # least a supported native header before suggesting a language.
    with open_readonly(root, name) as stream:
        size = file_identity(stream)['size']
        head = stream.read(40)
        if row['codec_id'] == 'vn_filename_texture:pck':
            if len(head) < 24 or not head.startswith(_PACK_PREFIXES[row['codec_id']]):
                return
            end = int.from_bytes(head[20:24], 'little')
            offset = (end + 7) & ~7
            if end <= 24 or offset > min(size - 28, 32 * core._CHUNK):
                return
            stream.seek(offset)
            directory = stream.read(28)
            if len(directory) != 28 or not directory.startswith(b'Pack' + b' ' * 16):
                return
            length, count = struct.unpack_from('<II', directory, 20)
            if not (1 <= count <= 100000 and length == 28 + 8 * count
                    and 24 + 4 * count < end and offset + length <= size):
                return
        elif row['codec_id'] == 'vn_mt_gmd:loose':
            if len(head) != 40 or not head.startswith(b'GMD\0\x02\x03\x01\0'):
                return
            labels, sections, labels_size, text_size, name_size = struct.unpack_from('<5i', head, 20)
            total = 41 + name_size + labels * 32 + (2048 if labels else 0) + labels_size + text_size
            if not (1 <= sections <= 100000 and 0 <= labels <= sections and min(labels_size, name_size) >= 0
                    and sections <= text_size and total == size <= 16 * core._CHUNK):
                return
        else:
            return
    result.languages.add(language)


def _linked_languages(root, paths, result, check):
    """Suggest a linked table only if both physical roles carry native rows."""
    for locale in _TABLE_SLOTS:
        names = _red_tables(locale)
        if not all(paths.get(k) == k for k in names):
            continue
        for name in names:
            check()
            with open_readonly(root, name) as stream:
                head = stream.read(4096).removeprefix(b'\xef\xbb\xbf')
            if not re.search(rb'(?:^|[\r\n])%[a-zA-Z0-9_.-]+%\t', head):
                break
        else:
            result.languages.add(locale)


def discover(root, paths, providers, name, source, target, check, progress, temp_dir, result):
    rows, hints = _load()
    by_ext = defaultdict(list)
    for path in sorted(paths.values(), key=str.casefold):
        check()
        by_ext[_ext(path)].append(path)
    # A name alone never authorizes a provider or a loose image import.
    if _other_archive(root, by_ext, check, result.dependencies):
        result.issues['unrecognized'] = 1
        return result
    _linked_languages(root, paths, result, check)
    jobs = _limited(_jobs(rows, by_ext, source, check))
    budget, registries = Counter(), {}
    accepted, physical, logical, failed = [], set(), set(), set()
    conflicts = set()

    def record_conflicts(keys):
        conflicts.update(keys)
        result.conflicts = len(conflicts)
    family = None

    def phase(jobs, art):
        nonlocal family
        # A collision in optional artwork disqualifies both owners. Preserve
        # the independently verified story without guessing patch priority.
        art_keys, art_conflicts = set(), set()
        start = len(accepted)
        total = max(1, len(jobs))
        for i, (row, group) in enumerate(jobs):
            check()
            base, scale = (75, 25) if art else (0, 75)

            def advance(percent):
                progress(base * 100 + (100 * i + percent) * scale // total, 10000)

            advance(0)
            if not art:
                _language_hint(root, row, group[0], result)
            if not _selected(row, group[0], source):
                result.issues['language_variant' if source else 'source_language'] += 1
                continue
            if 'file_extensions' in row and not source:
                result.issues['source_language'] = 1
                continue
            # Keep the loader stateless and bounded to the requested family.
            ids = tuple(sorted(_provider_ids(row)))
            if ids not in registries:
                try:
                    registries[ids] = providers(ids)
                except (PluginError, GameAssetError) as error:
                    check()
                    if isinstance(error, GameAssetError) and error.code not in ('plugin_unavailable', 'codec_unavailable'):
                        raise
                    registries[ids] = None
                    result.issues['codec_unavailable'] += 1
            if registries[ids] is None:
                continue
            try:
                hit = _try_group(root, row, group, *registries[ids], source, target, check,
                                 advance, temp_dir, budget, art)
            except core._FAILURES as error:
                check()
                code = getattr(error, 'diagnostic', error).code
                if code == 'source_changed':
                    raise
                if code == 'ambiguous':
                    if isinstance(error, _DuplicateNames):
                        record_conflicts(error.names)
                    result.issues['ambiguous'] += 1
                    if art:
                        art_conflicts.update(group)
                        continue
                    return False
                if code in ('encoding', 'limit'):
                    result.issues[code] += 1
                if budget['members'] > MAX_ARCHIVE_MEMBERS or max(budget['bytes'], budget['expanded']) > MAX_ARCHIVE_BYTES:
                    return False
                hit = None
            if not hit:
                if not set(row['extensions']).issubset(_COMMON):
                    failed.add(group[0])
                continue
            pid = _pid(row['codec_id'])
            if art:
                # All original text inputs were excluded from this pass.
                keys = hit.keys | set(group)
                record_conflicts(art_keys & hit.keys)
                record_conflicts(logical & hit.keys)
                art_conflicts.update(art_keys & keys)
                art_keys.update(keys)
                if logical & hit.keys:
                    art_conflicts.update(group)
                accepted.append(hit)
                continue
            if family and family != pid:
                result.candidates_engines = tuple(sorted({_engine(p, source).ENGINE for p in (pid, family)}))
                result.issues['ambiguous'] += 1
                return False
            if not physical.isdisjoint(group):
                other = next((h for h in accepted if h.source.name == hit.source.name), None)
                if other and _extends(other, hit):
                    continue
                if other and _extends(hit, other) and logical.isdisjoint(hit.keys - other.keys):
                    logical.difference_update(other.keys)
                    accepted.remove(other)
                else:
                    result.issues['ambiguous'] += 1
                    return False
            if not logical.isdisjoint(hit.keys):
                record_conflicts(logical & hit.keys)
                result.issues['ambiguous'] += 1
                return False
            physical.update(group)
            core._require(len(physical) <= MAX_GAME_SOURCES, 'limit')
            logical.update(hit.keys)
            family = pid
            accepted.append(hit)
        if art:
            kept = []
            for hit in accepted[start:]:
                files = {f.name for f in source_files(hit.source)}
                if art_conflicts.intersection(hit.keys | files):
                    result.issues['ambiguous'] += 1
                    continue
                kept.append(hit)
                physical.update(files)
                core._require(len(physical) <= MAX_GAME_SOURCES, 'limit')
            accepted[start:] = kept
        return True

    if not phase(jobs, False):
        return result
    if not accepted:
        if result.issues['language_variant'] or result.languages and source not in result.languages:
            result.issues['source_language'] = 1
        if not result.issues:
            if failed:
                result.issues['unsupported'] = len(failed)
            elif (set(by_ext) - _COMMON) & hints:
                result.issues['profile_hint'] = 1
            else:
                result.issues['unrecognized'] = 1
        return result
    # Artwork may be in sibling archives. Only the proven text family can
    # nominate those. Never collect arbitrary loose icons from subdirectories.
    parents = {_parent(item.source) for item in accepted}
    if len(parents) != 1:
        result.issues['ambiguous'] = 1
        return result
    try:
        art_jobs = _limited((row, group) for row, group in _jobs(
            rows, by_ext, source, check, family, frozenset(physical))
            if any(m['kind'] == 'image' for m in row['members'])
            and group[0].casefold().rpartition('/')[0] in parents)
    except GameAssetError as error:
        if error.code != 'limit':
            raise
        # A partial artwork scan could overlook a competing archive.
        # Omit the entire optional pass and keep independent verified text.
        result.issues['limit'] += 1
        art_jobs = []
    if not phase(art_jobs, True):
        return result
    if failed - physical:
        result.issues['unsupported'] += len(failed - physical)
    if core._dialogue_codecs([hit.source for hit in accepted]) <= _INTERFACE:
        result.issues['ui_only'] = 1
    profile = core._plan(_engine(family, source), [hit.source for hit in accepted], name)
    ids = validate(profile)
    assets, formats = registries.get(ids) or providers(ids)
    capabilities = profile_capabilities(profile, assets, formats)
    core._require(capabilities['read'] and capabilities['write'], 'codec_unavailable')
    for hit in accepted:
        for item in hit.result.witnesses:
            check()
            assert_unchanged(root, item['relative_path'], item['identity'])
        result.witnesses.extend(hit.result.witnesses)
        result.evidence.extend(hit.result.evidence)
        result.lines += hit.result.lines
        result.speaker_lines += hit.result.speaker_lines
        result.images += hit.result.images
        result.issues.update(hit.result.issues)
    for path, identity in result.dependencies.items():
        check()
        assert_unchanged(root, path, identity)
    result.engine, result.profile = profile.engine, profile
    progress(10000, 10000)
    return result
