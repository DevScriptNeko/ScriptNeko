"""Loopback-only VN discovery. No client-supplied paths, codecs or profile JSON."""
from pathlib import Path
import secrets
from threading import RLock
from time import monotonic

from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict, profile_to_dict
from scriptneko.game_assets.registry import GameAssetRegistry
from scriptneko.game_assets.packages import profile_files
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.game_library.inventory import list_relative_files
from scriptneko.game_library.paths import GameLibraryPathError, assert_unchanged, validated_local_root
from scriptneko.sdk import Cancellation, Invocation, PluginError
from scriptneko.sdk._scope import invocation_scope
from scriptneko.services.accounts import AccountError
from scriptneko.vn_auto.scan import PREFIX, layout_digest, scan, validate_plan
from .folder_discovery import _bundled, _source, profile_kinds


def _providers(manager, resources):
    """Inspect only pinned, stateless, bundled engines in private registries."""
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for pid in resources:
        record = _bundled(manager, pid, verify=True)
        if (manager.config().get('PLUGINS', {}).get(pid, {}).get('enabled') is False
                or any(record['manifest'].get(key) for key in ('settings', 'settings_version', 'data_version'))):
            raise GameAssetError('plugin_unavailable', 'Engine unavailable')
        context = manager.load(pid)
        if context.startup or context.shutdown:
            raise GameAssetError('plugin_unavailable', 'Engine unavailable')
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.package_codecs.values():
            assets.register_package_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        for codec in context.formats.values():
            formats.register(codec)
    return assets, formats


def detect(library, value):
    def check():
        library._check(value)

    last = 0

    def progress(done, total):
        nonlocal last
        if monotonic() - last >= .25:
            library._update(value, progress={'phase': 'matching', 'done': done, 'total': total})
            last = monotonic()

    installation = value['installation']
    if installation is None:
        picked = value['picker'](context=value['picker_context'])
        check()
        if not picked:
            raise GameAssetError('cancelled', 'Folder selection cancelled')
        root = validated_local_root(picked)
        store, store_id, name = 'folder', value['snapshot']['installation_id'], root.name
    else:
        root = installation.root
        store, store_id, name = installation.store, installation.store_id, installation.name
    try:
        cancellation = Cancellation(lambda: value['cancel'].is_set() or library.runtime.closing.is_set()
                                    or monotonic() >= value['expires'])
        with invocation_scope(Invocation(surface='game_asset', readonly=True, cancellation=cancellation)):
            result = scan(root, lambda ids: _providers(library.runtime.plugins, ids), name=name,
                          source_locale=value.get('vn_source'), target_locale=value['vn_target'],
                          check=check, progress=progress,
                          amaterasu_latin=value.get('amaterasu_latin', False),
                          renpy_base=value.get('renpy_base', False),
                          kag_unicode=value.get('kag_unicode', False),
                          kunado_shared_picker=value.get('kunado_shared_picker', False),
                          wee3_music_metadata=value.get('wee3_music_metadata', False))
    except (GameAssetError, PluginError) as error:
        code = getattr(error, 'code', 'plugin_unavailable')
        if code not in ('plugin_unavailable', 'codec_unavailable', 'limit'):
            raise
        from scriptneko.vn_auto.scan import Result
        result = Result()
        result.issues['limit' if code == 'limit' else 'codec_unavailable'] = 1
    check()
    candidates = []
    with library.changed:
        check()
        if result.profile:
            profile = result.profile
            token = secrets.token_hex(16)
            source = dict(api_version=1, selection_id=token, root=str(root), store=store, store_id=store_id,
                          files=result.witnesses, vn_dependencies=result.dependencies, vn_target=value['vn_target'],
                          vn_layout=result.layout)
            if result.subroot:
                source['vn_subroot'] = result.subroot
                source['files'] = [dict(item, relative_path=result.subroot + '/' + item['relative_path'])
                                   for item in result.witnesses]
            library.selections[token] = dict(actor_id=value['actor_id'], expires=value['expires'],
                cancel=value['cancel'], content_lock=RLock(), video_candidates=(), profile=profile_to_dict(profile),
                source=source, vn_activated=False)
            value['selection_ids'].append(token)
            files = [dict(name=item['name'], size=item['size'], last_modified=item['identity']['mtime_ns'] // 1000000)
                     for item in result.witnesses]
            candidates.append(dict(profile_id=profile.profile_id, version=profile.version, name=profile.name,
                                   edition=profile.edition, confirmed=False, files=files, selection_id=token))
        library._update(value, state='ready', status='unverified' if candidates else 'no_match',
                        matched=False, candidates=candidates, vn=result.public(),
                        progress={'phase': 'matching', 'done': 0, 'total': 0})


def check_dependencies(source, *, check=None):
    try:
        root = validated_local_root(source['root'])
        if layout_digest(list_relative_files(root, check=check)) != source['vn_layout']:
            raise GameAssetError('source_changed', 'Game layout changed. Scan again.')
        for name, identity in source['vn_dependencies'].items():
            prefix = source.get('vn_subroot', '')
            assert_unchanged(root, prefix + '/' + name if prefix else name, identity)
    except (OSError, GameLibraryPathError):
        raise GameAssetError('source_changed', 'Game metadata changed. Scan again.') from None


def activate(library, identity, token):
    runtime = library.runtime
    library.authorize(identity[0])
    with library.lock:
        selected = library._owned(library.selections, identity[0], token)
        if 'vn_activated' not in selected:
            raise GameAssetError('invalid', 'Expected a local VN scan')
    with selected['content_lock']:
        library._check(selected)
        check_dependencies(selected['source'], check=lambda: library._check(selected))
        profile = profile_from_dict(selected['profile'])
        resources = validate_plan(profile)
        try:
            root = Path(selected['source']['root'])
            for item in selected['source']['files']:
                library._check(selected)
                assert_unchanged(root, item['relative_path'], item['identity'])
        except (OSError, GameLibraryPathError):
            raise GameAssetError('source_changed', 'Local VN files changed') from None
        for pid in resources:
            _bundled(runtime.plugins, pid, verify=True)
        try:
            runtime.plugin_administration.enable_bundled(identity, resources, profile=profile)
        except (PluginError, AccountError):
            raise GameAssetError('plugin_unavailable', 'Cannot enable the detected engine') from None
        availability = profile_capabilities(profile, runtime.game_assets, runtime.templates.registry)
        if not availability['write'] or not availability['read']:
            raise GameAssetError('plugin_unavailable', 'Detected codecs are unavailable')
        with library.lock:
            library._owned(library.selections, identity[0], token)
            library._check(selected)
            selected['vn_activated'] = True
        item = {key: selected['profile'][key] for key in
                ('profile_id', 'version', 'name', 'engine', 'edition', 'description')}
        item.update(sources=[_source(src) for src in profile.sources],
                    import_kinds=profile_kinds(profile), availability=availability)
        if profile.source_locales:
            item['source_locales'] = list(profile.source_locales)
        return {'success': True, 'items': [item]}


def selected_profile(runtime, selected, target_locale):
    snapshot = selected['profile']
    if 'vn_activated' not in selected:
        return runtime.game_assets.get_profile(snapshot['profile_id'], snapshot['version'])
    if not selected.get('vn_activated'):
        raise GameAssetError('invalid', 'Accept the experimental VN scan before importing')
    if target_locale != selected['source']['vn_target']:
        raise GameAssetError('source_changed', 'Scan again for the selected target language')
    check_dependencies(selected['source'])
    profile = profile_from_dict(snapshot)
    validate_plan(profile)
    return profile


def import_profile(runtime, intent, *, snapshot=None, local=False):
    """Only a host-generated selection or its own private journal may carry a plan."""
    if not intent['profile_id'].startswith(PREFIX):
        return runtime.game_assets.get_profile(intent['profile_id'], intent['profile_version'])
    if not local or snapshot is None:
        raise GameAssetError('invalid', 'VN plans require a local selection')
    profile = profile_from_dict(snapshot)
    validate_plan(profile)
    if (profile.profile_id != intent['profile_id'] or profile.version != intent['profile_version']
            or {s.name for s in profile_files(profile)} != set(intent['sources'])):
        raise GameAssetError('lineage', 'Local VN selection changed')
    return profile


def job_profile(runtime, job):
    return import_profile(runtime, job['intent'], snapshot=job['profile'],
                          local=job.get('source_transport') == 'library')
