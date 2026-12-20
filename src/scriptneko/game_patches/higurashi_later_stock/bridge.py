# SPDX-License-Identifier: GPL-3.0-only
"""Private composition of verified Unity and MGSC installer carrier scopes."""

from dataclasses import dataclass
from pathlib import Path

from plugins.vn_higurashi5_direct.plugin import DirectTurn
from plugins.vn_mgscript.compiled import MGScriptCompiled
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta, nightshade_shrink_runtime, norco_midblock_runtime, short_resize_runtime_resource
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require

from . import script_stock as scripts, unity_stock as unity
from . import interface_stock as interfaces

FORMATS = {kind.format_id: kind() for kind in (DirectTurn, MGScriptCompiled)}
RUNTIMES = {'1.11.0': short_resize_runtime_resource, '1.12.0': norco_midblock_runtime,
            '1.13.0': nightshade_shrink_runtime}


OPAQUE_PROFILE_SCOPES = {'profile_higurashi_later_scene_labels:stock-1034940-en-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-1034940-en-bilingual-menu',
 'profile_higurashi_later_scene_labels:stock-1034940-ja-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-1034940-ja-bilingual-menu',
 'profile_higurashi_later_scene_labels:stock-668350-en-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-668350-en-bilingual-menu',
 'profile_higurashi_later_scene_labels:stock-668350-ja-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-668350-ja-bilingual-menu'}


OPAQUE_PROFILE_SCOPES.update({'profile_higurashi_later_scene_labels:stock-1243670-en-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-1243670-en-bilingual-menu',
 'profile_higurashi_later_scene_labels:stock-1243670-ja-bilingual-menu-expanded-turns-opaque-bc1': 'profile_higurashi_later_scene_labels:stock-1243670-ja-bilingual-menu'})

def native_scope(profile):
    if profile.get("version") == "1.0.0":
        scope = OPAQUE_PROFILE_SCOPES.get(profile.get("profile_id"))
        if scope is not None:
            return {**profile, "profile_id": scope}
    return profile


@dataclass(frozen=True, slots=True)
class ReleaseScope:
    runtime: str
    scripts: dict
    unity: frozenset
    tables: dict


def _streams(rows, originals, outputs):
    for item in rows:
        original, output = originals[item['name']], outputs[item['name']]['path']
        require(isinstance(original, Path) and original.is_absolute() and isinstance(output, Path)
                and output.is_absolute(), 'invalid_outputs')
        with (open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as old,
                open_readonly(output.parent, output.name, prevent_changes=True, writable_parents=True) as new):
            yield item, old, new


def prepare(profile, plan, by_name, originals, extras, checkpoint=lambda: None):
    from scriptneko.game_patches import hou_plus_gameplay_stock

    if hou_plus_gameplay_stock.locale_of(profile) is not None:
        runtime, changes = hou_plus_gameplay_stock.prepare(profile, plan, by_name, originals, extras, checkpoint)
        return ReleaseScope(runtime, changes, frozenset(), {})
    from scriptneko.game_patches import rei_combined_stock

    if rei_combined_stock.locale_of(profile) is not None:
        runtime, changes = rei_combined_stock.prepare(plan, by_name, extras, checkpoint)
        return ReleaseScope(runtime, changes, frozenset(), {})
    profile = native_scope(profile)
    if profile.get('version') != '1.0.0' or profile.get('profile_id') not in scripts.IDENTITIES:
        return None
    require(not extras, 'patch_scope')
    unity_files, script_files, table_files = set(), [], []
    sources = {row['name']: row for row in plan['files']}
    for name, source in sources.items():
        checkpoint()
        previous = {key: source[key] for key in ('size', 'sha256')}
        changed = {key: by_name[name][key] for key in ('size', 'sha256')}
        if previous == changed:
            continue
        item = dict(name=name, path=source['path'], original=previous, output=changed)
        if interfaces.select(profile, item) is not None:
            table_files.append(item)
            continue
        kind = unity.select(profile, item)
        if kind is None:
            require(name.endswith('.mg'), 'patch_scope')
            scripts.decide(profile, item)
            script_files.append(item)
            continue

        app, _, sidecar = kind
        asset = f'HigurashiEp0{unity.EDITIONS[app].chapter}_Data/sharedassets0.assets'
        _, size, pin, resource_size, resource_pin = unity.PINS[app]
        for physical, expected_size, expected_sha in ((asset, size, pin), (asset+'.resS', resource_size, resource_pin)):
            stock = sources.get(physical, {})
            require(stock.get('path') == physical and stock.get('size') == expected_size
                    and stock.get('sha256') == expected_sha, 'source_changed')
        require(previous['size'] < changed['size'] <= previous['size'] + unity.MAX_GROWTH, 'invalid_outputs')
        unity_files.add(name)
        if sidecar:
            pinned = sources[asset]
            rendered = by_name[asset]
            require((pinned['size'], pinned['sha256']) != (rendered['size'], rendered['sha256']), 'patch_scope')
    if not script_files and not unity_files and not table_files:
        return ReleaseScope('1.7.0', {}, frozenset(), {})
    tables = {}
    for item, original, target in _streams(table_files, originals, by_name):
        checkpoint()
        algorithm, _ = _table_wire(profile, item, original, target)
        tables[item['name']] = algorithm
    algorithms = tuple(tables.values()) + ((delta.ALGORITHM,) if unity_files else ())
    version, admitted = scripts.plan_group(profile, _streams(script_files, originals, by_name), FORMATS,
                                            other_algorithms=algorithms, checkpoint=checkpoint)
    return ReleaseScope(version, {row.name: row for row in admitted}, frozenset(unity_files), tables)


def _table_wire(profile, item, original, target):
    before, after = item['original'], item['output']
    chosen = interfaces.select(profile, item)
    require(chosen is not None, 'patch_scope')
    _, (_, size, pin) = chosen
    require(before == {'size': size, 'sha256': pin}, 'source_changed')
    require(type(after['size']) is int and 0 < after['size'] <= interfaces.short_resize_stock_delta.MAX_TARGET_BYTES,
            'unsupported_script_size')
    old = scripts.authenticated_bytes(original, before['size'], before['sha256'], 'source_changed')
    revised = scripts.authenticated_bytes(target, after['size'], after['sha256'], 'output_changed')
    return interfaces.encode(profile, item, old, revised)


def algorithm(scope, name, changed):
    if not changed or name in scope.unity:
        return delta.ALGORITHM
    if name in scope.tables:
        return scope.tables[name]
    require(name in scope.scripts, 'patch_scope')
    return scope.scripts[name].algorithm


def runtime(scope, root, default_resource, default_manifest):
    if scope.runtime == '1.22.0':
        from scriptneko.game_patches import large_texture_shrink_runtime

        executable, proof = large_texture_shrink_runtime.resource(root)
        return executable, proof, large_texture_shrink_runtime.validate_companion_manifest
    if scope.runtime == '1.7.0':
        executable, proof = default_resource()
        return executable, proof, default_manifest
    selected = RUNTIMES.get(scope.runtime)
    if selected is None:
        raise PatchError('unsupported_script_dialect')
    executable, proof = selected.resource(root)
    return executable, proof, selected.validate_companion_manifest


def write(scope, profile, item, original, target, output, checkpoint=lambda: None):
    from scriptneko.game_patches import hou_plus_gameplay_stock

    if hou_plus_gameplay_stock.locale_of(profile) is not None:
        require(item["name"] in scope.scripts, "invalid_outputs")
        return hou_plus_gameplay_stock.write(scope.scripts[item["name"]], profile, item, original, target, output, checkpoint)
    from scriptneko.game_patches import rei_combined_stock

    locale = rei_combined_stock.locale_of(profile)
    if locale is not None:
        require(item["name"] in scope.scripts, "invalid_outputs")
        return rei_combined_stock.write(scope.scripts[item["name"]], item, original, target, output, locale, checkpoint)
    profile = native_scope(profile)
    if item['name'] in scope.unity:
        require(item['payload']['algorithm'] == delta.ALGORITHM, 'invalid_outputs')
        return unity.write(profile, item, original, target, output, checkpoint)
    table = scope.tables.get(item['name'])
    if table is not None:
        checkpoint()
        algorithm, wire = _table_wire(profile, item, original, target)
        require(table == algorithm == item['payload']['algorithm'], 'invalid_outputs')
        require(output.write(wire) == len(wire), 'invalid_outputs')
        return {'literal_bytes': 0, 'original_sha256': item['original']['sha256'],
                'output_sha256': item['output']['sha256']}
    planned = scope.scripts.get(item['name'])
    require(planned is not None and item['payload']['algorithm'] == planned.algorithm, 'patch_scope')
    return scripts.write(profile, planned, item, original, target, output, FORMATS, check=checkpoint)
