# SPDX-License-Identifier: GPL-3.0-only
"""Verify the source material for the optional stock-copy installers."""

import hashlib
from io import BytesIO
import json
from zipfile import ZipFile

from source_snapshot import (CHRONO_PATCHER_DIRECTORY, CHRONO_PATCHER_BINDING, CHRONO_PATCHER_RESOURCES,
                             LMRR_PATCHER_DIRECTORY, LMRR_PATCHER_BINDING, LMRR_PATCHER_RESOURCES,
                             OXENFREE_REFLECTION_PATCHER_DIRECTORY, OXENFREE_REFLECTION_PATCHER_BINDING,
                             OXENFREE_REFLECTION_PATCHER_RESOURCES, OXENFREE_MAP_PATCHER_DIRECTORY, OXENFREE_MAP_PATCHER_BINDING,
                             OXENFREE_MAP_PATCHER_RESOURCES, BUSTAFELLOWS_PATCHER_BINDING, BUSTAFELLOWS_PATCHER_DIRECTORY, BUSTAFELLOWS_PATCHER_RESOURCES,
                             CLOCKWORK_PATCHER_BINDING, CLOCKWORK_PATCHER_DIRECTORY, CLOCKWORK_PATCHER_RESOURCES,
                             DISTANT_PATCHER_DIRECTORY, DISTANT_PATCHER_RESOURCES, SHORT_RESIZE_PATCHER_BINDING,
                             SHORT_RESIZE_PATCHER_DIRECTORY, SHORT_RESIZE_PATCHER_RESOURCES,
                             MIDBLOCK_PATCHER_BINDING, MIDBLOCK_PATCHER_DIRECTORY, MIDBLOCK_PATCHER_RESOURCES,
                             MIDBLOCK_SHRINK_PATCHER_BINDING, MIDBLOCK_SHRINK_PATCHER_DIRECTORY,
                             MIDBLOCK_SHRINK_PATCHER_RESOURCES, ELIZA_SHRINK_DIRECTORY,
                             ELIZA_SHRINK_BINDING, ELIZA_SHRINK_RESOURCES)


BINDING = 'src/scriptneko/game_patches/distant_runtime_binding.json'
ADDED = 'src/scriptneko/game_patches/distant_exact_delta.py'
CLOCKWORK_SOURCE = 'src/scriptneko/game_patches/clockwork_exact_delta.py'
BUSTAFELLOWS_SOURCE = 'src/scriptneko/game_patches/bustafellows_exact_delta.py'
PRIVATE_VARIANTS = frozenset('src/scriptneko/game_patches/' + name for name in
                             ('__init__.py', 'reader.py', 'install.py', 'source_delivery.py'))
MAX_SOURCE = 8 * 1024**2
MAX_EXECUTABLE = 100 * 1024**2
MAX_NOTICE = 2 * 1024**2


COMPANION_PINS = 'src/scriptneko/game_patches/companion_source.py'
COMPANION_PINS_SHA256 = 'b14bb35a5241e617ef645cd8a258cf98dd4de6c6bde7ac3ebf1dd7eae30d5ecf'


def _reviewed_dependencies(hashes, read, fingerprint):
    """Read pinned dependency pairs as data without importing a candidate release."""
    if COMPANION_PINS not in hashes:
        return {}
    from release_materials import _constants
    raw = read(COMPANION_PINS, 16384)
    require(hashlib.sha256(raw).hexdigest() == COMPANION_PINS_SHA256,
            'Unreviewed companion source declaration')
    declarations = _constants(raw)
    revision = declarations['COMPANION_ASSETS'].get(fingerprint)
    # The sealed Eliza variant uses this same pair of historical files.
    if fingerprint == '89675ac147dc0eb5058b561c645a6363b89978ed752833f3d0c5c6d4a2f9b61e':
        revision = 'three_gifs'
    if revision is None:
        return {}
    pins = declarations['SOURCE_PINS']
    return {name: (pair[revision if name == 'docs/licenses/assets.json' else 'frozen'], pair['host'])
            for name, pair in pins.items()}


def _matches_dependency(reviewed, name, frozen, host):
    if name not in reviewed:
        return frozen == host
    pair = tuple((len(raw), hashlib.sha256(raw).hexdigest()) for raw in (frozen, host))
    return pair == reviewed[name]


def evidence(data):
    return {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(hashes, read):
    return verify(hashes, read, DISTANT_PATCHER_DIRECTORY, DISTANT_PATCHER_RESOURCES, BINDING,
                  '1.8.0', ADDED, 'distant-or-highway-exact-stock-video-only')


def check_clockwork(hashes, read):
    return verify(hashes, read, CLOCKWORK_PATCHER_DIRECTORY, CLOCKWORK_PATCHER_RESOURCES, CLOCKWORK_PATCHER_BINDING,
                  '1.9.0', CLOCKWORK_SOURCE, 'clockwork-exact-stock-wmv3-only')


def check_bustafellows(hashes, read):
    return verify(hashes, read, BUSTAFELLOWS_PATCHER_DIRECTORY, BUSTAFELLOWS_PATCHER_RESOURCES,
                  BUSTAFELLOWS_PATCHER_BINDING, '1.10.0', BUSTAFELLOWS_SOURCE,
                  'bustafellows-exact-stock-mp4-only', archive_member=BUSTAFELLOWS_SOURCE)


SHORT_RESIZE_SOURCE = 'src/scriptneko/game_patches/short_resize_stock_delta.py'


def check_short_resize(hashes, read):
    return verify(hashes, read, SHORT_RESIZE_PATCHER_DIRECTORY, SHORT_RESIZE_PATCHER_RESOURCES,
                  SHORT_RESIZE_PATCHER_BINDING, '1.11.0', SHORT_RESIZE_SOURCE,
                  'nosleep-authorized-short-resize-and-stock-deltas', archive_member=SHORT_RESIZE_SOURCE)


MIDBLOCK_SOURCE = 'src/scriptneko/game_patches/midblock_window.py'


def check_midblock_growth(hashes, read):
    return verify(hashes, read, MIDBLOCK_PATCHER_DIRECTORY, MIDBLOCK_PATCHER_RESOURCES,
                  MIDBLOCK_PATCHER_BINDING, '1.12.0', MIDBLOCK_SOURCE,
                  'norco-explicit-english-story-resources-stock-only', archive_member=MIDBLOCK_SOURCE,
                  extra_members=(SHORT_RESIZE_SOURCE,))


MIDBLOCK_SHRINK_SOURCE = 'src/scriptneko/game_patches/midblock_shrink.py'


def check_midblock_shrink(hashes, read):
    return verify(hashes, read, MIDBLOCK_SHRINK_PATCHER_DIRECTORY, MIDBLOCK_SHRINK_PATCHER_RESOURCES,
                  MIDBLOCK_SHRINK_PATCHER_BINDING, '1.13.0', MIDBLOCK_SHRINK_SOURCE,
                  'nightshade-exact-name-box-stock-shrink-only', archive_member=MIDBLOCK_SHRINK_SOURCE,
                  extra_members=(MIDBLOCK_SOURCE, SHORT_RESIZE_SOURCE))


def check_oxenfree_reflections(hashes, read):
    from release_materials import frozen_resources

    present = {name for name in hashes if name.startswith(OXENFREE_REFLECTION_PATCHER_DIRECTORY)}
    if not present:
        require(OXENFREE_REFLECTION_PATCHER_BINDING not in hashes,'OXENFREE companion binding has no runtime')
        return None
    require(present==OXENFREE_REFLECTION_PATCHER_RESOURCES and OXENFREE_REFLECTION_PATCHER_BINDING in hashes,
            'Incomplete OXENFREE companion material')
    binding = json.loads(read(OXENFREE_REFLECTION_PATCHER_BINDING,16384))
    require(set(binding)=={'receipt_sha256','qualified_source_sha256','source_fingerprint','selector'} and
            binding['selector']=='steam-388880-windows-synchronized-bc6h-english',
            'Unexpected OXENFREE companion selector')
    def resource(name,maximum):
        return read(OXENFREE_REFLECTION_PATCHER_DIRECTORY+name,maximum)
    raw = resource('runtime.json',16384)
    require(hashlib.sha256(raw).hexdigest()==binding['receipt_sha256'],'OXENFREE runtime receipt changed')
    receipt = json.loads(raw)
    require(receipt['schema_version']==1 and receipt['runtime_version']=='1.23.0' and
            receipt['platform']=='windows-x86_64' and receipt['executable']=='ScriptNekoPatcher.exe' and
            receipt['source_bundle']=='ScriptNekoPatcher-source.zip' and
            receipt['source_bundle_sha256']==binding['qualified_source_sha256'] and
            receipt['source_fingerprint']==binding['source_fingerprint'],'Unexpected OXENFREE runtime identity')
    source = resource(receipt['source_bundle'],MAX_SOURCE)
    executable = resource(receipt['executable'],MAX_EXECUTABLE)
    notices = resource('THIRD_PARTY_LICENSES.txt',MAX_NOTICE)
    for data,prefix in ((source,'source_bundle_'),(notices,'license_'),(executable,'')):
        require(evidence(data)=={field:receipt[prefix+field] for field in ('size','sha256')},'OXENFREE companion byte drift')
    member = 'scriptneko-source/'+receipt['source_bundle']
    embedded = frozen_resources(executable,{member:MAX_SOURCE,'scriptneko-source/source.json':4096})
    require(embedded[member]==source and json.loads(embedded['scriptneko-source/source.json'])==
            dict(format=1,runtime_version=receipt['runtime_version'],**evidence(source)),
            'OXENFREE executable source differs from its paired archive')
    with ZipFile(BytesIO(source)) as archive:
        rows = archive.infolist()
        distinct = {row.filename for row in rows}
        require(len(distinct)==len(rows) and sum(row.file_size for row in rows)<=16*1024**2 and
                all(0<row.file_size<=MAX_SOURCE and not row.is_dir() and not row.flag_bits&1 for row in rows),
                'Invalid OXENFREE corresponding-source ZIP')
        manifest = json.loads(archive.read('SOURCE_MANIFEST.json'))
        require(manifest['format']==1 and manifest['runtime_version']==receipt['runtime_version'] and
                distinct==set(manifest['files'])|{'SOURCE_MANIFEST.json'} and
                archive.read('THIRD_PARTY_LICENSES.txt')==notices,'Invalid OXENFREE corresponding-source closure')
        fingerprint = hashlib.sha256()
        for name,pin in sorted(manifest['files'].items()):
            require(evidence(archive.read(name))==pin,'OXENFREE corresponding-source member changed')
            if name!='THIRD_PARTY_LICENSES.txt':
                fingerprint.update(name.encode()+b'\0'+bytes.fromhex(pin['sha256'])+b'\n')
        require(fingerprint.hexdigest()==manifest['source_fingerprint']==receipt['source_fingerprint'],
                'OXENFREE corresponding-source fingerprint differs')
    return {'runtime_version':receipt['runtime_version'],'executable':OXENFREE_REFLECTION_PATCHER_DIRECTORY+receipt['executable'],
            'source_archive':OXENFREE_REFLECTION_PATCHER_DIRECTORY+receipt['source_bundle'],
            'source_sha256':binding['qualified_source_sha256'],'source_fingerprint':binding['source_fingerprint'],
            'delivery':'same-archive-and-embedded-in-executable','extraction':'--extract-source OUTPUT.zip'}


def check_oxenfree_map(hashes, read):
    from release_materials import frozen_resources

    present = {name for name in hashes if name.startswith(OXENFREE_MAP_PATCHER_DIRECTORY)}
    if not present:
        require(OXENFREE_MAP_PATCHER_BINDING not in hashes,'OXENFREE companion binding has no runtime')
        return None
    require(present==OXENFREE_MAP_PATCHER_RESOURCES and OXENFREE_MAP_PATCHER_BINDING in hashes,
            'Incomplete OXENFREE companion material')
    binding = json.loads(read(OXENFREE_MAP_PATCHER_BINDING,16384))
    require(set(binding)=={'receipt_sha256','qualified_source_sha256','source_fingerprint','selector'} and
            binding['selector']=='steam-388880-exact-windows-english-coordinated-map-stock-only',
            'Unexpected OXENFREE companion selector')
    def resource(name,maximum):
        return read(OXENFREE_MAP_PATCHER_DIRECTORY+name,maximum)
    raw = resource('runtime.json',16384)
    require(hashlib.sha256(raw).hexdigest()==binding['receipt_sha256'],'OXENFREE runtime receipt changed')
    receipt = json.loads(raw)
    require(receipt['schema_version']==1 and receipt['runtime_version']=='1.20.0' and
            receipt['platform']=='windows-x86_64' and receipt['executable']=='ScriptNekoPatcher.exe' and
            receipt['source_bundle']=='ScriptNekoPatcher-source.zip' and
            receipt['source_bundle_sha256']==binding['qualified_source_sha256'] and
            receipt['source_fingerprint']==binding['source_fingerprint'],'Unexpected OXENFREE runtime identity')
    source = resource(receipt['source_bundle'],MAX_SOURCE)
    executable = resource(receipt['executable'],MAX_EXECUTABLE)
    notices = resource('THIRD_PARTY_LICENSES.txt',MAX_NOTICE)
    for data,prefix in ((source,'source_bundle_'),(notices,'license_'),(executable,'')):
        require(evidence(data)=={field:receipt[prefix+field] for field in ('size','sha256')},'OXENFREE companion byte drift')
    member = 'scriptneko-source/'+receipt['source_bundle']
    embedded = frozen_resources(executable,{member:MAX_SOURCE,'scriptneko-source/source.json':4096})
    require(embedded[member]==source and json.loads(embedded['scriptneko-source/source.json'])==
            dict(format=1,runtime_version=receipt['runtime_version'],**evidence(source)),
            'OXENFREE executable source differs from its paired archive')
    with ZipFile(BytesIO(source)) as archive:
        rows = archive.infolist()
        distinct = {row.filename for row in rows}
        require(len(distinct)==len(rows) and sum(row.file_size for row in rows)<=16*1024**2 and
                all(0<row.file_size<=MAX_SOURCE and not row.is_dir() and not row.flag_bits&1 for row in rows),
                'Invalid OXENFREE corresponding-source ZIP')
        manifest = json.loads(archive.read('SOURCE_MANIFEST.json'))
        require(manifest['format']==1 and manifest['runtime_version']==receipt['runtime_version'] and
                distinct==set(manifest['files'])|{'SOURCE_MANIFEST.json'} and
                archive.read('THIRD_PARTY_LICENSES.txt')==notices,'Invalid OXENFREE corresponding-source closure')
        fingerprint = hashlib.sha256()
        for name,pin in sorted(manifest['files'].items()):
            require(evidence(archive.read(name))==pin,'OXENFREE corresponding-source member changed')
            if name!='THIRD_PARTY_LICENSES.txt':
                fingerprint.update(name.encode()+b'\0'+bytes.fromhex(pin['sha256'])+b'\n')
        require(fingerprint.hexdigest()==manifest['source_fingerprint']==receipt['source_fingerprint'],
                'OXENFREE corresponding-source fingerprint differs')
    return {'runtime_version':receipt['runtime_version'],'executable':OXENFREE_MAP_PATCHER_DIRECTORY+receipt['executable'],
            'source_archive':OXENFREE_MAP_PATCHER_DIRECTORY+receipt['source_bundle'],
            'source_sha256':binding['qualified_source_sha256'],'source_fingerprint':binding['source_fingerprint'],
            'delivery':'same-archive-and-embedded-in-executable','extraction':'--extract-source OUTPUT.zip'}


ELIZA_SHRINK_SOURCE = 'src/scriptneko/game_patches/short_stock_large_growth.py'


def check_eliza_large_shrink(hashes, read):
    return verify(hashes, read, ELIZA_SHRINK_DIRECTORY, ELIZA_SHRINK_RESOURCES, ELIZA_SHRINK_BINDING,
                  '1.22.0', ELIZA_SHRINK_SOURCE, 'steam-716500-exact-eliza-stock-tex-growth-shrink',
                  archive_member=ELIZA_SHRINK_SOURCE,
                  extra_members=(MIDBLOCK_SHRINK_SOURCE, MIDBLOCK_SOURCE, SHORT_RESIZE_SOURCE, 'src/scriptneko/game_patches/large_texture_shrink_transport.py'))


CHRONO_SOURCE = 'src/scriptneko/game_patches/chrono_exact_delta.py'
LMRR_SOURCES = tuple('src/scriptneko/game_patches/' + name + '.py' for name in
                     ('lmrr_csv_derived', 'lmrr_csv_hash', 'lmrr_csv_lz4', 'lmrr_csv_native'))


def check_chrono(hashes, read):
    return verify(hashes, read, CHRONO_PATCHER_DIRECTORY, CHRONO_PATCHER_RESOURCES,
                  CHRONO_PATCHER_BINDING, '1.10.0', CHRONO_SOURCE, 'chrono-exact-stock-only')


def check_lmrr(hashes, read):
    return verify(hashes, read, LMRR_PATCHER_DIRECTORY, LMRR_PATCHER_RESOURCES,
                  LMRR_PATCHER_BINDING, '1.14.0', LMRR_SOURCES[0], 'lmrr-english-two-csv',
                  archive_member=LMRR_SOURCES[0], extra_members=LMRR_SOURCES[1:])


ADDITIONAL_PATCHERS = (
    ('chrono_stock_copy_patcher', check_chrono, CHRONO_SOURCE, CHRONO_PATCHER_BINDING, CHRONO_PATCHER_RESOURCES),
    ('lmrr_english_csv_patcher', check_lmrr, LMRR_SOURCES, LMRR_PATCHER_BINDING, LMRR_PATCHER_RESOURCES),
    ('oxenfree_reflection_patcher', check_oxenfree_reflections, ('src/scriptneko/game_patches/oxenfree_reflection_resource.py', 'src/scriptneko/game_patches/oxenfree_reflection_author.py', 'src/scriptneko/game_patches/oxenfree_reflection_projection.py', 'src/scriptneko/game_patches/oxenfree_reflection_roster.py'),
     OXENFREE_REFLECTION_PATCHER_BINDING, OXENFREE_REFLECTION_PATCHER_RESOURCES),
    ('eliza_large_shrink_patcher', check_eliza_large_shrink, ELIZA_SHRINK_SOURCE,
     ELIZA_SHRINK_BINDING, ELIZA_SHRINK_RESOURCES),
    ('oxenfree_map_stock_patcher', check_oxenfree_map,
     ('src/scriptneko/game_patches/oxenfree_map_stock_resource.py', 'src/scriptneko/game_patches/oxenfree_map_patch_author.py',
      'src/scriptneko/game_patches/oxenfree_map_projection.py', 'src/scriptneko/game_patches/oxenfree_map_stock_roster.py'),
     OXENFREE_MAP_PATCHER_BINDING, OXENFREE_MAP_PATCHER_RESOURCES),
    ('midblock_shrink_patcher', check_midblock_shrink, (MIDBLOCK_SHRINK_SOURCE, MIDBLOCK_SOURCE, SHORT_RESIZE_SOURCE),
     MIDBLOCK_SHRINK_PATCHER_BINDING, MIDBLOCK_SHRINK_PATCHER_RESOURCES),
    ('midblock_growth_patcher', check_midblock_growth, (MIDBLOCK_SOURCE, SHORT_RESIZE_SOURCE),
     MIDBLOCK_PATCHER_BINDING, MIDBLOCK_PATCHER_RESOURCES),
    ('short_resize_stock_patcher', check_short_resize, SHORT_RESIZE_SOURCE,
     SHORT_RESIZE_PATCHER_BINDING, SHORT_RESIZE_PATCHER_RESOURCES),
    ('clockwork_stock_copy_patcher', check_clockwork, CLOCKWORK_SOURCE, CLOCKWORK_PATCHER_BINDING, CLOCKWORK_PATCHER_RESOURCES),
    ('bustafellows_stock_copy_patcher', check_bustafellows, BUSTAFELLOWS_SOURCE,
     BUSTAFELLOWS_PATCHER_BINDING, BUSTAFELLOWS_PATCHER_RESOURCES),
)


def verify(hashes, read, directory, resources, binding_name, version, added_source, selector, *, archive_member=ADDED, extra_members=()):
    from release_materials import _constants, frozen_resources

    present = {name for name in hashes if name.startswith(directory)}
    if not present:
        require(binding_name not in hashes, 'Optional installer binding has no bundled resources')
        return None
    require(present == resources and binding_name in hashes, 'Incomplete or unexpected optional installer files')
    wrapper = lambda short, limit: read(directory + short, limit)
    binding = json.loads(read(binding_name, 16 * 1024))
    source_key = 'qualified_source_sha256'
    modified = {}
    if binding_name == LMRR_PATCHER_BINDING:
        source_key = 'source_bundle_sha256'
        modified = binding.get('modified_source_members', {})
        require(set(binding) == {'receipt_sha256', source_key, 'source_fingerprint', 'modified_source_members'}
                and type(modified) is dict
                and set(modified) == PRIVATE_VARIANTS | {'src/scriptneko/game_application/native.py'},
                'Invalid LMRR installer source binding')
    receipt = wrapper('runtime.json', 16 * 1024)
    require(hashlib.sha256(receipt).hexdigest() == binding['receipt_sha256'],
            f'Installer {version} build receipt differs from its selector binding')
    receipt = json.loads(receipt)
    require(receipt['schema_version'] == 1 and receipt['runtime_version'] == version
            and receipt['platform'] == 'windows-x86_64'
            and receipt['executable'] == 'ScriptNekoPatcher.exe'
            and receipt['source_bundle'] == 'ScriptNekoPatcher-source.zip'
            and receipt['source_bundle_sha256'] == binding[source_key]
            and receipt['source_fingerprint'] == binding['source_fingerprint'],
            f'Incorrect optional installer {version} identity')
    source = wrapper(receipt['source_bundle'], MAX_SOURCE)
    executable = wrapper(receipt['executable'], MAX_EXECUTABLE)
    notices = wrapper('THIRD_PARTY_LICENSES.txt', MAX_NOTICE)
    for raw, sha_name, size_name in ((source, 'source_bundle_sha256', 'source_bundle_size'),
                                     (executable, 'sha256', 'size'), (notices, 'license_sha256', 'license_size')):
        require(evidence(raw) == {'sha256':receipt[sha_name], 'size':receipt[size_name]},
                f'Optional installer {version} executable, source, or notices changed')
    require(bool(notices), f'Missing optional installer {version} notices')

    closure = _constants(read('src/scriptneko/game_patches/source_delivery.py', 1024**2))['SOURCE_FILES']
    require(isinstance(closure, tuple) and set(PRIVATE_VARIANTS) <= set(closure) and archive_member not in closure,
            f'Unexpected existing patcher closure for optional installer {version}')
    require(not set(extra_members) & (set(closure) | {archive_member}),
            f'Optional installer {version} has duplicate corresponding-source dependencies')
    names = set(closure) | {archive_member, *extra_members}
    expected = names | {'SOURCE_MANIFEST.json', 'THIRD_PARTY_LICENSES.txt'}
    reviewed = _reviewed_dependencies(hashes, read, receipt['source_fingerprint'])
    manifest_fingerprint = hashlib.sha256()
    with ZipFile(BytesIO(source)) as archive:
        rows = archive.infolist()
        require(len(rows) == len(expected) and {item.filename for item in rows} == expected
                and sum(item.file_size for item in rows) <= 16*1024**2
                and all(not item.is_dir() and item.file_size <= MAX_SOURCE and not item.flag_bits & 1
                        for item in rows), f'Unexpected source entries in optional installer {version}')
        manifest = json.loads(archive.read('SOURCE_MANIFEST.json'))
        contents = manifest['files']
        require(manifest['format'] == 1 and manifest['runtime_version'] == version
                and set(contents) == expected - {'SOURCE_MANIFEST.json'},
                f'Optional installer {version} corresponding-source manifest differs')
        require(archive.read('THIRD_PARTY_LICENSES.txt') == notices
                and contents['THIRD_PARTY_LICENSES.txt'] == evidence(notices),
                f'Optional installer {version} notice differs from embedded corresponding source')
        for name in sorted(names):
            raw = archive.read(name)
            record = evidence(raw)
            require(record == contents[name], f'Optional installer {version} corresponding-source member changed')
            if name in modified:
                require(record == modified[name], 'LMRR installer source revision changed')
            elif name not in PRIVATE_VARIANTS:
                host = read(added_source if name == archive_member else name, MAX_SOURCE)
                require(_matches_dependency(reviewed, name, raw, host),
                        'Optional installer source dependency differs from application')
            manifest_fingerprint.update(name.encode('utf8') + b'\0' + bytes.fromhex(record['sha256']) + b'\n')
    require(manifest_fingerprint.hexdigest() == manifest['source_fingerprint'] == receipt['source_fingerprint'],
            f'Optional installer {version} corresponding-source fingerprint differs')
    resource = 'scriptneko-source/' + receipt['source_bundle']
    meta_key = 'scriptneko-source/source.json'
    embedded = frozen_resources(executable, {resource: MAX_SOURCE, meta_key: 4096})
    require(embedded[resource] == source and
            json.loads(embedded[meta_key]) == {'format': 1, 'runtime_version': version, **evidence(source)},
            f'Optional installer {version} EXE does not embed its exact corresponding source')
    return {'runtime_version': version, 'executable': directory + receipt['executable'],
            'source_archive': directory + receipt['source_bundle'],
            'source_sha256': receipt['source_bundle_sha256'], 'source_fingerprint': receipt['source_fingerprint'],
            'delivery': 'same-archive-and-embedded-in-executable', 'extraction': '--extract-source OUTPUT.zip',
            'selector': selector}
