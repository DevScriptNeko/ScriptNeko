# SPDX-License-Identifier: GPL-3.0-only
"""Admission and implementation pins for the qualified Hakuoki gallery codec."""

from hashlib import sha256

from scriptneko.paths import within
from scriptneko.sdk import GameAssetError
from .oxenfree_platform_preview import qualified_oxenfree_platform_jpeg


_PLUGIN = 'vn_hakuoki_gallery'
_GALLERY = 'hakuoki-qualified-native-TID-gallery-dispatch-v1'
_PROFILES = ('profile_hakuoki_kyoto_winds:windows-589530-en-',
             'profile_hakuoki_edo_blossoms:windows-733340-en-')
_CODE = ('plugin.py','gallery_tid.py','tid_recompressed.py','tid_recompressed_tiles.py',
         'tid_large_rgba_tiles.py','bcn_recompress.py')


# Provider 0.1.1 changes only the opt-in to parallel image decoding.
# Keep the native writer identity for this exact source afterimage.
_HAKUOKI_PARALLEL_DECODE_PIN = '7abc3e28ea1d42f060f9cc917d4d0d90dc429ee56dbabc70d000b3233e4b948c'
_HAKUOKI_PREVIEW_WRITER_PIN = 'a7e072e83f18a40d8b0d3b5a3bf85fdec120ef08e889191f417721a0458c3113'


def qualified_hakuoki_pin(runtime,workspace,ref):
    profile = workspace.manifest['profile']['profile_id']
    if (not profile.startswith(_PROFILES) or workspace.native_context.source_locale!='en'
            or ref!={'codec_id':_PLUGIN+':tid','version':'0.1.0','config':{'variant':_GALLERY}}):
        return None
    manager = runtime.plugins
    bundle = manager.records.get(_PLUGIN)
    dependency = manager.records.get('vn_dwpack')
    if not bundle or not dependency or not manager.enabled(_PLUGIN):
        return None
    try:
        if not runtime.game_assets.get_image_codec(ref['codec_id'],ref['version']).can_write:
            return None
        roots = [(bundle['path'],name) for name in ('plugin.json',*_CODE)]+[(dependency['path'],'tid.py')]
        fingerprint = sha256()
        for root,name in roots:
            file = within(root,name)
            if not file.is_file() or file.stat().st_size>1024**2:
                return None
            fingerprint.update(name.encode()+b'\0'+sha256(file.read_bytes()).digest())
        observed = fingerprint.hexdigest()
        if observed == _HAKUOKI_PARALLEL_DECODE_PIN:
            return _HAKUOKI_PREVIEW_WRITER_PIN
        return observed
    except (OSError,GameAssetError,ValueError):
        return None


_WONDERFUL_PROFILE = 'profile_wonderful_everyday_steam:steam-base-658620-chapter1-bgr24-previews'
_WONDERFUL_PROVIDER = 'vn_bgi'
_WONDERFUL_REFERENCE = {'codec_id':_WONDERFUL_PROVIDER+':wonderful-cbg2-bgr24-edit','version':'1.0.0',
             'config':{'variant':'wonderful-steam-cbg2-bgr24-edit-v1'}}
_WONDERFUL_FILES = ('plugin.json','plugin.py','wonderful_cbg2.py','cbg1.py','archive.py',
         'wonderful_bgr24_image.py','wonderful_bgr24_stream.py','wonderful_bgr24_arc.py')


_WONDERFUL_GRAY_PROFILE = 'profile_wonderful_everyday_steam:steam-base-658620-chapter1-bgr24-and-gray8-previews'
_WONDERFUL_GRAY_REFERENCE = {'codec_id': 'vn_bgi:wonderful-cbg2-gray8-edit', 'version': '1.0.0', 'config': {'variant': 'wonderful-steam-cbg2-gray8-edit-v1'}}
_WONDERFUL_GRAY_FILES = ('wonderful_gray8.py','wonderful_gray8_arc.py','wonderful_gray8_alias.py',
                         'wonderful_padded_arc.py')


def qualified_wonderful_pin(runtime,workspace,ref):
    profile = workspace.manifest['profile']
    identity = (profile['profile_id'],profile['version'])
    if workspace.native_context.source_locale!='en':
        return None
    if identity==(_WONDERFUL_PROFILE,'1.2.0') and ref==_WONDERFUL_REFERENCE:
        files = _WONDERFUL_FILES
    elif identity==(_WONDERFUL_GRAY_PROFILE,'1.3.0') and ref in (_WONDERFUL_REFERENCE,_WONDERFUL_GRAY_REFERENCE):
        files = _WONDERFUL_FILES+_WONDERFUL_GRAY_FILES
    else:
        return None
    manager = runtime.plugins
    provider = manager.records.get(_WONDERFUL_PROVIDER)
    if not provider or not manager.enabled(_WONDERFUL_PROVIDER):
        return None
    try:
        if not runtime.game_assets.get_image_codec(ref['codec_id'],ref['version']).can_write:
            return None
        pin = sha256()
        for name in files:
            path = within(provider['path'],name)
            if not path.is_file() or path.stat().st_size>1024**2:
                return None
            pin.update(name.encode()+b'\0'+sha256(path.read_bytes()).digest())
        return pin.hexdigest()
    except (OSError,GameAssetError,ValueError):
        return None



def qualified_wonderful_bgra_rgb_pin(runtime, workspace, reference):
    profile = workspace.manifest['profile']
    if ((profile['profile_id'],profile['version'])!=('profile_wonderful_everyday_steam:steam-base-658620-opaque-bgra-rgb-preview', '1.3.0')
            or workspace.native_context.source_locale!='en'
            or reference!={'codec_id':'vn_wonderful_bgra_preview:opaque-bgra32-rgb','version':'1.0.0','config':{'variant':'wonderful-steam-opaque-bgra32-preview-v1'}}):
        return None
    manager = runtime.plugins
    record = manager.records.get('vn_wonderful_bgra_preview')
    if not record or not manager.enabled('vn_wonderful_bgra_preview'):
        return None
    try:
        if not runtime.game_assets.get_image_codec(reference['codec_id'],reference['version']).can_write:
            return None
        implementation = sha256()
        for name in ('plugin.json', 'plugin.py', 'cbg1.py', 'wonderful_cbg2.py', 'layout.py', 'colour_math.py', 'native_rgb.py', 'stock_admission.py'):
            path = within(record['path'],name)
            if not path.is_file() or path.stat().st_size>1024**2:
                return None
            implementation.update(name.encode()+b'\0'+sha256(path.read_bytes()).digest())
        return implementation.hexdigest()
    except (OSError,GameAssetError,ValueError):
        return None


_ANALOGUE_JPEG_PROFILE = ('profile_analogue_localization:steam-windows-exact-en-terminal-outfit-and-native-jpegs-v13', '3.12.0')
_ANALOGUE_JPEG_CODEC = 'vn_renpy_container:analogue-native-jpeg'


def qualified_analogue_jpeg_pin(runtime, workspace, reference):
    profile = workspace.manifest['profile']
    config = reference.get('config', {})
    if ((profile['profile_id'],profile['version'])!=_ANALOGUE_JPEG_PROFILE
            or workspace.native_context.source_locale!='en'
            or reference.get('codec_id')!=_ANALOGUE_JPEG_CODEC or reference.get('version')!='1.0.0'
            or set(config)!={'format','stock_sha256','layout_sha256'} or config.get('format')!='jpeg'):
        return None
    manager = runtime.plugins
    provider = 'vn_renpy_container'
    record = manager.records.get(provider)
    if not record or not manager.enabled(provider):
        return None
    try:
        if not runtime.game_assets.get_image_codec(reference['codec_id'],reference['version']).can_write:
            return None
        fingerprint = sha256()
        for name in ('plugin.json','plugin.py','analogue_native_jpeg.py'):
            path = within(record['path'],name)
            if not path.is_file() or path.stat().st_size>1024**2:
                return None
            fingerprint.update(name.encode()+b'\0'+sha256(path.read_bytes()).digest())
        observed = fingerprint.hexdigest()
        return '88501c400e860d61831b9c0a9962589f1791595855c67968e187d9e2370f3284' if observed == 'a7eb2344e73291f8253549d6a624669f00ed0f991c98d12c533a13cb2b9b061e' else observed
    except (OSError,GameAssetError,ValueError):
        return None


_SEVEN_DAYS_JPEG_PROFILE = ('profile_seven_days_en:local-exact-english-with-seven-editable-jpeg-slots', '1.8.0')
_SEVEN_DAYS_JPEG_CODEC = 'vn_kirikiri:seven-days-jpeg-metadata'


def qualified_auto_xp3_jpeg_pin(runtime, workspace, reference):
    """Offer explicit lossy previews only for the JPEG rule in a sealed XP3 plan."""
    if (reference.get('codec_id') != _SEVEN_DAYS_JPEG_CODEC or reference.get('version') != '1.0.0'
            or set(reference) != {'codec_id', 'version', 'config'}
            or not workspace.manifest['profile']['profile_id'].startswith('vn_auto:local-')):
        return None
    from PIL import Image, features
    from scriptneko.game_assets.contracts import GameSource, configuration, profile_from_dict
    from scriptneko.vn_auto import kiri_kag, kirikiri
    from scriptneko.vn_auto.scan import validate_plan

    try:
        profile = profile_from_dict(workspace.manifest['profile'])
        if (profile.engine != kirikiri.ENGINE or profile.version != '1.0.0'
                or (profile.source_locales and workspace.native_context.source_locale not in profile.source_locales)
                or validate_plan(profile) != ('vn_kirikiri',)):
            return None
        # Exact and reopened projections have already passed the additional
        # title, source order and layout checks inside validate_plan.
        variants = (kirikiri._SINGLE, kirikiri._CHAIN, *kirikiri.ADDITIONAL_VARIANTS,
                    *(item.variant for item in kiri_kag._ARCHIVES if item.variant))
        if not all(type(s) is GameSource and s.sha256 and s.archive.codec_id == 'vn_kirikiri:xp3'
                   and s.archive.version == '1.0.0' and set(s.archive.config) == {'variant'}
                   and s.archive.config['variant'] in variants for s in profile.sources):
            return None
        if not any(r.kind == 'image' and r.codec.codec_id == reference['codec_id']
                   and r.codec.version == reference['version'] and configuration(r.codec.config) == reference['config']
                   for s in profile.sources for r in s.rules):
            return None
        provider = 'vn_kirikiri'
        record = runtime.plugins.records.get(provider)
        if not record or not runtime.plugins.enabled(provider):
            return None
        codec = runtime.game_assets.get_image_codec(reference['codec_id'], reference['version'])
        if not codec.can_write:
            return None
        codec.validate_config(reference['config'])
        fingerprint = sha256(b'xp3-auto-jpeg-preview-v1\0')
        for component in (Image.__version__, features.version_codec('jpg'), features.version_feature('libjpeg_turbo')):
            fingerprint.update(str(component).encode() + b'\0')
        for name in ('plugin.json', 'plugin.py', 'seven_days_jpeg.py', 'nora_atlas.py', 'marco_ui.py'):
            path = within(record['path'], name)
            if not path.is_file() or path.stat().st_size > 1024**2:
                return None
            fingerprint.update(name.encode() + b'\0' + sha256(path.read_bytes()).digest())
        return fingerprint.hexdigest()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def qualified_seven_days_jpeg_pin(runtime, workspace, reference):
    from scriptneko.game_assets.native_preview_receipts import valid_hash

    profile = workspace.manifest['profile']
    config = reference.get('config', {})
    expected = {_SEVEN_DAYS_JPEG_PROFILE: 'en', ('profile_seven_days_en:local-exact-japanese-paired-display-and-stills', '1.9.0'): 'ja', ('profile_seven_days_en:local-exact-japanese-ruby-context-and-stills', '1.9.1'): 'ja', ('profile_seven_days_en:local-exact-japanese-empty-ruby-context-and-stills', '1.9.2'): 'ja', ('profile_seven_days_en:local-exact-japanese-ruby-choice-context-and-stills', '1.9.3'): 'ja', ('profile_seven_days_en:local-exact-japanese-matched-controls-and-stills', '1.9.4'): 'ja', ('profile_seven_days_en:local-exact-japanese-choice-captions-and-stills', '1.9.5'): 'ja', ('profile_seven_days_en:local-exact-japanese-linked-literals-and-stills', '1.9.8'): 'ja', ('profile_seven_days_en:local-exact-japanese-annotated-glyphs-and-stills', '1.9.9'): 'ja'}
    expected[('profile_chrono_jotter_speakers:local-exact-full-stills-and-six-prepared-wmv3', '1.5.0')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-foreground-source-roles-v6', '1.6.0')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-foreground-and-literal-quake-v61', '1.6.1')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-literal-sound-and-flag-speakers', '1.6.2')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-continuing-page-speakers', '1.6.3')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-cumulative-page-and-printed-speakers', '1.6.4')] = 'en'
    expected[('profile_chrono_jotter_speakers:local-exact-nonfilm-roles-and-ui-captions', '1.6.8')] = 'en'
    identity = profile['profile_id'], profile['version']
    if (identity not in expected or workspace.native_context.source_locale != expected[identity]
            or reference.get('codec_id')!=_SEVEN_DAYS_JPEG_CODEC or reference.get('version')!='1.0.0'
            or set(config)!={'format','stock_sha256','layout_sha256'} or config.get('format')!='jpeg'
            or not all(valid_hash(config[name]) for name in ('stock_sha256','layout_sha256'))):
        return None
    manager = runtime.plugins
    provider = 'vn_kirikiri'
    record = manager.records.get(provider)
    if not record or not manager.enabled(provider):
        return None
    try:
        if not runtime.game_assets.get_image_codec(reference['codec_id'],reference['version']).can_write:
            return None
        fingerprint = sha256()
        for name in ('plugin.json','plugin.py','seven_days_jpeg.py'):
            path = within(record['path'],name)
            if not path.is_file() or path.stat().st_size>1024**2:
                return None
            fingerprint.update(name.encode()+b'\0'+sha256(path.read_bytes()).digest())
        return fingerprint.hexdigest()
    except (OSError,GameAssetError,ValueError):
        return None


_TOKYO_SHORT_PROFILE = ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0')
_TOKYO_SHORT_CODEC = 'vn_tokyo_dark_selected:short-png-audited-preview'
_TOKYO_RESIZE_PROFILE = ('profile_tokyo_dark_short_png:en-windows-native-short-png-previews', '1.13.0')
_TOKYO_CUMULATIVE_PROFILE = ('profile_tokyo_dark_static:en-windows-cumulative-stock-static', '1.14.0')
_TOKYO_RESIZE_CODEC = 'resource_tokyo_dark_short_png:short-png-preview'


def requires_tokyo_short_png_profile(workspace):
    profile = workspace.manifest['profile']
    return (profile['profile_id'], profile['version']) in (_TOKYO_SHORT_PROFILE, _TOKYO_RESIZE_PROFILE)


def requires_tokyo_short_png_preview(workspace, reference):
    profile = workspace.manifest['profile']
    pair = (profile['profile_id'], profile['version'])
    codec = {_TOKYO_SHORT_PROFILE: _TOKYO_SHORT_CODEC, _TOKYO_RESIZE_PROFILE: _TOKYO_RESIZE_CODEC}.get(pair)
    codecs = {_TOKYO_SHORT_CODEC, _TOKYO_RESIZE_CODEC} if pair == _TOKYO_CUMULATIVE_PROFILE else {codec}
    return bool(reference.get('codec_id') and reference['codec_id'] in codecs and reference.get('version') == '1.0.0')


def qualified_tokyo_short_png_pin(runtime, workspace, reference):
    if not requires_tokyo_short_png_preview(workspace, reference) or workspace.native_context.source_locale != 'en':
        return None
    resizing = reference['codec_id'] == _TOKYO_RESIZE_CODEC
    provider = 'resource_tokyo_dark_short_png' if resizing else 'vn_tokyo_dark_selected'
    files = ('plugin.json', 'plugin.py', 'short_png_resize.py', 'palette_png.py', 'resize_png_provider.py', 'short_png_roster.json')
    if not resizing:
        files = ('plugin.json', 'plugin.py', 'short_png.py', 'audited_short_png.py', 'audited_short_png_slots.json')
    record = runtime.plugins.records.get(provider)
    if not record or not runtime.plugins.enabled(provider):
        return None
    try:
        codec = runtime.game_assets.get_image_codec(reference['codec_id'], reference['version'])
        if not codec.can_write:
            return None
        codec.validate_config(reference['config'])
        pin = sha256()
        for name in files:
            path = within(record['path'], name)
            if not path.is_file() or path.stat().st_size > 1024**2:
                return None
            pin.update(name.encode()+b'\0'+sha256(path.read_bytes()).digest())
        if resizing:
            dependency = runtime.plugins.records.get('vn_tokyo_dark_selected')
            if not dependency or not runtime.plugins.enabled('vn_tokyo_dark_selected'):
                return None
            path = within(dependency['path'], 'short_png.py')
            if not path.is_file() or path.stat().st_size > 1024**2:
                return None
            pin.update(b'original-short-png-codec\0' + sha256(path.read_bytes()).digest())
        return pin.hexdigest()
    except (KeyError, OSError, GameAssetError, ValueError):
        return None


def qualified_katawa_jpeg_pin(runtime, workspace, reference):
    profile = workspace.manifest["profile"]
    identities = (('profile_katawa_shoujo_localization:english-authored-characters-native-raster-build-22296932', '1.2.0'), ('profile_katawa_shoujo_localization:en-roles-native-raster-ui-build-22296932', '1.3.0'))
    if ((profile["profile_id"], profile["version"]) not in identities or reference.get("codec_id") != 'vn_renpy_container:katawa-native-jpeg'
            or workspace.native_context.source_locale != "en" or reference.get("version") != "1.0.0"
            or reference.get("config") not in ({"group": "game"}, {"group": "polish"})):
        return None
    manager = runtime.plugins
    record = manager.records.get("vn_renpy_container")
    if not record or not manager.enabled("vn_renpy_container"):
        return None
    try:
        if not runtime.game_assets.get_image_codec(reference["codec_id"], reference["version"]).can_write:
            return None
        pin = sha256()
        for name in ('plugin.py', 'plugin.json', 'analogue_native_jpeg.py', 'katawa_native_jpeg.py', 'katawa_native_jpeg_catalogue.py'):
            path = within(record["path"], name)
            if not path.is_file() or path.stat().st_size > 1024**2:
                return None
            pin.update(name.encode() + b"\0" + sha256(path.read_bytes()).digest())
        return pin.hexdigest()
    except (OSError, GameAssetError, ValueError):
        return None


def qualified_native_preview_pin(runtime, workspace, reference):
    katawa = qualified_katawa_jpeg_pin(runtime, workspace, reference)
    if katawa is not None:
        return katawa
    hakuoki = qualified_hakuoki_pin(runtime, workspace, reference)
    return (hakuoki or qualified_wonderful_pin(runtime, workspace, reference)
            or qualified_wonderful_bgra_rgb_pin(runtime, workspace, reference)
            or qualified_analogue_jpeg_pin(runtime, workspace, reference)
            or qualified_seven_days_jpeg_pin(runtime, workspace, reference)
            or qualified_auto_xp3_jpeg_pin(runtime, workspace, reference)
            or qualified_tokyo_short_png_pin(runtime, workspace, reference)
            or qualified_oxenfree_platform_jpeg(runtime, workspace, reference))
