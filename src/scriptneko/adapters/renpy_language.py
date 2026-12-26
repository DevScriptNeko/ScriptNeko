"""Local-only, additive export from a verified native delivery."""
from hashlib import sha256
from threading import BoundedSemaphore

from scriptneko.formats import FormatError
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.workspace import _format_pin
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly, validated_local_root
from scriptneko.paths import within
from scriptneko.sdk import Cancellation, Invocation
from scriptneko.sdk._scope import invocation_scope
from scriptneko.vn_auto import renpy
from scriptneko.vn_auto.renpy_language import FORMAT, MAX_SCRIPT, MAX_TOTAL, build_language_pack
from .game_library import GameLibrary
from .vn_intake import check_dependencies, job_profile

_admission = BoundedSemaphore(1)


def _scripts(exports, job, plan, prefix, guard):
    """Read only changed scripts. Never spool unrelated image archives."""
    outputs, _ = exports._bundle_outputs(job)
    receipts = {item['name']: item for item in outputs}
    if set(receipts) != {item['name'] for item in plan['files']}:
        raise GameAssetError('lineage', 'Native delivery does not match the project.')
    directory = within(exports.imports._directory(job['import_id']), 'delivery')
    scripts, total = {}, 0
    for source in plan['files']:
        guard()
        name = source['name']
        output = receipts[name]
        if source['path'] != prefix + name:
            raise GameAssetError('lineage', 'Unexpected source location.')
        if source['sha256'] == output['sha256'] and source['size'] == output['size']:
            continue
        if not name.startswith('game/') or not name.endswith('.rpy') or renpy.language_variant(name):
            raise GameAssetError('renpy_mixed', 'Only edits to loose base dialogue and choices are supported.')
        total += output['size']
        if output['size'] > MAX_SCRIPT or total > MAX_TOTAL:
            raise GameAssetError('limit', 'The edited Ren’Py scripts exceed the language export limit.')
        with open_readonly(directory, name, prevent_changes=True) as stream:
            raw = stream.read(output['size'] + 1)
        if len(raw) != output['size'] or sha256(raw).hexdigest() != output['sha256']:
            raise GameAssetError('output_changed', 'The exported scripts changed. Prepare another export.')
        scripts[name] = raw
    if not scripts:
        raise GameAssetError('renpy_empty', 'Translate a line and prepare a new native export first.')
    return scripts


def language_export(runtime, actor_id, project_id, operation_id):
    exports = runtime.game_asset_exports
    job = exports._ready_job(actor_id, project_id, operation_id)
    if not _admission.acquire(blocking=False):
        raise GameAssetError('conflict', 'Another language export is in progress.')
    try:
        _, plan = exports._source_and_plan(actor_id, project_id)
        if job['source_import_id'] != plan['source_import_id']:
            raise GameAssetError('lineage', 'Prepare a new export for the current import.')
        original = exports.imports._load(plan['source_import_id'])
        if (original.get('source_transport') != 'library'
                or not original.get('intent', {}).get('profile_id', '').startswith('vn_auto:')):
            raise GameAssetError('renpy_unsupported', 'Use local experimental detection on the original game folder.')
        local = GameLibrary.validate_source(original)
        profile = job_profile(runtime, original)
        if (profile.engine != renpy.ENGINE or profile.source_locales
                or any(rule.kind == 'dialogue' and rule.codec.codec_id != FORMAT
                       for src in profile.sources for rule in src.rules)):
            raise GameAssetError('renpy_unsupported', 'Choose the loose base scripts in the original game folder.')
        guard = exports.imports._guard(job)
        check_dependencies(local, check=guard)
        root = validated_local_root(local['root'])
        prefix = ''
        if local.get('vn_subroot'):
            prefix = local['vn_subroot'] + '/'
            root = validated_local_root(within(root, local['vn_subroot']))
        scripts = _scripts(exports, job, plan, prefix, guard)
        for item in plan['files']:
            if item['name'] not in scripts:
                continue
            with open_readonly(root, item['name'], prevent_changes=True) as stream:
                if item['size'] > MAX_SCRIPT:
                    raise GameAssetError('limit', 'Original script exceeds 16 MiB.')
                raw = stream.read(item['size'] + 1)
            if len(raw) != item['size'] or sha256(raw).hexdigest() != item['sha256']:
                raise GameAssetError('source_changed', 'Original scripts changed. Scan the game again.')
        target = local['vn_target']
        caption = next((lang['native_name'] for lang in runtime.localization.snapshot()['languages']
                        if lang['language'] == target), target)
        with invocation_scope(Invocation(surface='game_asset', readonly=True, cancellation=Cancellation(guard))):
            for source in profile.sources:
                for rule in source.rules:
                    if rule.kind == 'dialogue':
                        _format_pin(runtime.templates.registry, rule.codec)
            codec = runtime.templates.registry.get(FORMAT)
            result = build_language_pack(root, scripts, target, codec=codec, caption=caption, check=guard)
        check_dependencies(local, check=guard)
        current = exports._ready_job(actor_id, project_id, operation_id)
        if (current['outputs'] != job['outputs']
                or exports.application_plan(actor_id, project_id)['fingerprint'] != plan['fingerprint']):
            raise GameAssetError('lineage', 'The project or the native export changed.')
        return result
    except GameLibraryPathError:
        raise GameAssetError('source_changed', 'Game or export files changed.') from None
    except FormatError:
        raise GameAssetError('plugin_unavailable', 'The original Ren’Py codec is unavailable.') from None
    finally:
        _admission.release()
