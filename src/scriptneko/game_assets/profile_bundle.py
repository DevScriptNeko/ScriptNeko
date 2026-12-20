"""Bounded data-only packages of the existing canonical GameProfile contract."""
from collections import OrderedDict
from hashlib import sha256
import json
import os
import threading

from scriptneko.game_library.paths import open_readonly
from .contracts import GamePackage, GameSource, LEGACY_GAME_SOURCES, member_name, profile_from_dict

MAX_PROFILE_BUNDLE_BYTES = 16 * 1024**2
MAX_BUNDLE_PROFILES = 100000

# Profiles and their nested configuration are immutable contract values. Reuse
# their structural validation, never a pathname/stat result or an authorization
# decision. Every read below still opens the pinned path and hashes fresh bytes.
_CACHE_BYTES = 8 * 1024**2
_CACHE_ENTRIES = 32
_validated = OrderedDict()
_validated_bytes = 0
_cache_lock = threading.RLock()


class ProfileBundleError(ValueError):
    """Safe diagnostic without descriptor content or local paths."""
    def __init__(self, code='profile_bundle_invalid'):
        self.code = code
        super().__init__('Game profile data package is unavailable or invalid')


def _object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ProfileBundleError()
        value[key] = item
    return value


def _constant(_):
    raise ProfileBundleError()


def validate_profile_sdk(profiles, minimum):
    """Declared profile features require an explicit compatible host floor."""
    profiles = tuple(profiles)
    if (tuple(map(int, minimum.split('.'))) < (2, 26, 0)
            and any(type(source) is GamePackage and len(source.files) == 1
                    for profile in profiles for source in profile.sources)):
        raise ProfileBundleError('profile_bundle_sdk')
    if (any(sum(1 if type(source) is GameSource else len(source.files)
                for source in profile.sources) > LEGACY_GAME_SOURCES for profile in profiles)
            and tuple(map(int, minimum.split('.'))) < (2, 21, 0)):
        raise ProfileBundleError('profile_bundle_sdk')
    if (any(profile.source_locales is not None for profile in profiles)
            and tuple(map(int, minimum.split('.'))) < (2, 24, 0)):
        raise ProfileBundleError('profile_bundle_sdk')
    if (tuple(map(int, minimum.split('.'))) < (2, 26, 1)
            and any(rule.kind == 'dialogue' and rule.codec is not None
                    and (rule.codec.codec_id, rule.codec.version) == ('vn_unity_wee_xml:hd-native-display-text', '1.0.0')
                    for profile in profiles for source in profile.sources for rule in source.rules)):
        raise ProfileBundleError('profile_bundle_sdk')
    reconstructed_formats = {
        ('vn_hakuoki_fixed_controls:dialogue', '2.0.0'),
        ('vn_hakuoki_system_text:english', '1.0.0'),
        ('vn_unity_wee_xml:hd-locale-rows', '1.0.0'),
        ('vn_unity_wee_xml:hd-numeric-percent-rows', '1.0.0'),
        ('vn_unity_wee_xml:scene-option-label', '1.0.0'),
        ('vn_narcissu_native:complete-script-literals', '1.0.0'),
        ('vn_narcissu_native:complete-script-literals', '1.1.0'),
        ('vn_narcissu_native:complete-script-literals', '1.1.1'),
        ('vn_narcissu_native:timed-subtitle-literals', '1.0.0'),
        ('vn_narcissu_native:timed-subtitle-literals', '1.0.1'),
        ('vn_drv3:stx', '1.0.0'),
        ('vn_drv3:wrd-inline-text', '1.0.0'),
        ('vn_mgscript:interface', '1.0.0'),
        ('vn_circus_crx:nightshade-mes-choices', '1.0.0'),
        ('vn_circus_crx:nightshade-mes-menu', '1.0.0'),
        ('vn_circus_crx:dal-segno-source-ui-and-choices', '1.0.0'),
        ('vn_renpy_container:sekimeiya-tips-speaker-names', '1.0.0'),
        ('vn_renpy_container:sekimeiya-story-speaker-names', '1.0.0'),
        ('vn_renpy_container:kindred-native-speakers', '1.0.0'),
        ('vn_renpy_container:arcade-named-story-ui', '1.0.0'),
        ('vn_renpy_container:arcade-continuation-speaker', '1.0.0'),
        ('vn_renpy_container:arcade-named-image-text', '1.0.0'),
        ('vn_renpy_container:highway-blossoms-authored-ui', '1.0.0'),
        ('vn_renpy_container:starnova-source-names', '1.0.0'),
        ('vn_renpy_container:fault-one-local-character-labels', '1.0.0'),
        ('vn_renpy_container:fault-two-local-character-labels', '1.0.0'),
        ('vn_renpy_container:fault-two-local-actor-ui', '1.0.0'),
        ('vn_renpy_container:everlasting-locale-actor', '1.0.0'),
        ('vn_renpy_container:shinrai-local-character-labels', '1.0.0'),
        ('vn_renpy_container:sound-drop-local-character-labels', '1.0.0'),
        ('vn_renpy_container:fault-one-local-actor-ui', '1.0.0'),
        ('vn_renpy_container:fatal-twelve-authored-speakers', '1.0.0'),
        ('vn_renpy_container:rpyc-display-text', '1.0.0'),
        ('vn_renpy_container:sona-encyclopedia-body', '1.0.0'),
        ('vn_kirikiri:chrono-jotter-anonymous-kag', '1.0.0'),
        ('vn_kirikiri:seven-days-en-choice-literals', '1.0.0'),
        ('vn_gamemaker_red_strings:source-name-display-aliases', '1.0.0'),
        ('vn_gamemaker_red_strings:name-protected-linked-table', '1.0.0'),
        ('vn_gamemaker_red_strings:raw-name-control-speakers', '1.0.0'),
        ('vn_unity_container:silver-case-chapter-text-json', '1.0.0'),
        ('vn_unity_container:grasshopper-quiz-json', '1.0.0'),
        ('vn_unity_container:silver-case-contact-json', '1.0.0'),
        ('vn_unity_container:silver-case-ui-text', '1.0.0'),
        ('vn_hunex_pc:hese-dialogue', '1.0.0'),
        ('vn_nosleep_msgpack:somnium2-character-ids', '1.0.0'),
        ('vn_somnium2_typed:somnium2-character-ids', '1.0.0'),
        ('vn_somnium2_typed:typed-speaker-text', '1.0.0'),
        ('vn_somnium2_typed:scene-choice-text', '1.0.0'),
        ('vn_somnium2_typed:metadata-labels', '1.0.0'),
        ('vn_hunex_pc:hese-ui-tables', '1.0.0'),
        ('vn_hunex_pc:hese-name-entry-labels', '1.0.0'),
    }
    if (tuple(map(int, minimum.split('.'))) < (2, 25, 1)
            and any(rule.kind == 'dialogue' and rule.codec is not None
                    and (rule.codec.codec_id, rule.codec.version) in reconstructed_formats
                    for profile in profiles for source in profile.sources for rule in source.rules)):
        raise ProfileBundleError('profile_bundle_sdk')


def _parse_profiles(raw):
    global _validated_bytes
    key = (sha256(raw).digest(), MAX_BUNDLE_PROFILES)
    with _cache_lock:
        if key in _validated:
            _validated.move_to_end(key)
            return _validated[key][1]
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=_object, parse_constant=_constant)
    if (type(value) is not dict or set(value) != {'schema_version', 'profiles'}
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or type(value['profiles']) is not list or not 1 <= len(value['profiles']) <= MAX_BUNDLE_PROFILES):
        raise ProfileBundleError()
    profiles = tuple(profile_from_dict(item) for item in value['profiles'])
    if len(raw) <= _CACHE_BYTES:
        with _cache_lock:
            if key not in _validated:
                _validated[key] = (len(raw), profiles)
                _validated_bytes += len(raw)
                while len(_validated) > _CACHE_ENTRIES or _validated_bytes > _CACHE_BYTES:
                    _, (size, _) = _validated.popitem(last=False)
                    _validated_bytes -= size
    return profiles


def validate_bundled_discovery(root, manifest):
    # This never returns a profile. Activation and all installs still parse it.
    _read_profile_bundle(root, manifest, discovery=True)


def read_profile_bundle(root, manifest):
    return _read_profile_bundle(root, manifest, discovery=False)


def _read_profile_bundle(root, manifest, *, discovery):
    """Read current bytes and validate immutable profiles without importing code.

    The file is opened beneath pinned local handles, with links/reparse points
    rejected throughout. Discovery/install and setup use this same validation.
    Codec references retain their original namespaced identity/version/config.
    """
    try:
        name = manifest['game_profiles_file']
        member_name(name)
        if not name.endswith('.json'):
            raise ProfileBundleError()
        with open_readonly(root, name) as stream:
            size = os.fstat(stream.fileno()).st_size
            if not 0 <= size <= MAX_PROFILE_BUNDLE_BYTES:
                raise ProfileBundleError('profile_bundle_limit')
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise ProfileBundleError()
        if discovery:
            from .discovery_pins import PINS
            expected = PINS.get(manifest['id'])
            if expected:
                header = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
                digest = sha256(header + b'\0')
                digest.update(raw)
                if digest.hexdigest() == expected:
                    return None
        profiles = _parse_profiles(raw)
        validate_profile_sdk(profiles, manifest.get('min_sdk', '2.0.0'))
        identities = {profile.profile_id for profile in profiles}
        if (len(identities) != len(profiles) or identities != set(manifest['game_profiles'])
                or any(not identity.startswith(manifest['id'] + ':') for identity in identities)):
            raise ProfileBundleError()
        return profiles
    except ProfileBundleError:
        raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
        raise ProfileBundleError() from None
