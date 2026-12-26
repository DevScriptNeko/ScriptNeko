"""Local library selection is a transport into the canonical native importer.

Private roots never leave this adapter. Discovery cannot grant authority to read
arbitrary paths: short-lived, actor-owned selections pin the registered profile,
source identity and every byte digest before the existing import job is begun.
"""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
from threading import Condition, Event, RLock
from time import monotonic

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.contracts import GameAssetError, MAX_GAME_SOURCES, profile_to_dict
from scriptneko.game_assets.packages import profile_files
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.paths import components
from scriptneko.services.projects import ProjectError
from scriptneko.services.edits import EditError
from .game_library_support import matching_bundles, published_anchors
from .game_library_profile_selection import superseded_selections
from .game_library_content import catalog_candidates, inspect_content, validate_video_files
from .native_game_uploads import PART_SIZE, MAX_UPLOAD_BYTES

_TOKEN = re.compile(r'[a-f0-9]{32}\Z')
_HASH = re.compile(r'[a-f0-9]{64}\Z')
_TTL = 30 * 60
_CHUNK = 1024 * 1024
_ROSE2_PAIRED_WEBSITE_MANUAL = ('profile_rose_guns_days_s2_paired_website:windows-steam-4514210-shared-website-prompt', '1.0.0')
_NOSLEEP_E4_MANUAL = (('profile_nosleep_english_ui:en-optional-e4', '1.22.0'), ('profile_nosleep_english_ui:ja-optional-e4', '1.22.0'), ('profile_nosleep_english_ui:zh-cn-optional-e4', '1.22.0'), ('profile_nosleep_english_ui:zh-tw-optional-e4', '1.22.0'))
_NOSLEEP_TIMELINE_MANUAL = (('profile_nosleep_english_ui:en-timeline-roles', '1.21.0'), ('profile_nosleep_english_ui:ja-timeline-roles', '1.21.0'), ('profile_nosleep_english_ui:zh-cn-timeline-roles', '1.21.0'), ('profile_nosleep_english_ui:zh-tw-timeline-roles', '1.21.0'))
_NOSLEEP_FIXED_MANUAL = (('profile_nosleep_english_ui:en-fixed-textures', '1.20.0'), ('profile_nosleep_english_ui:ja-fixed-textures', '1.20.0'), ('profile_nosleep_english_ui:zh-cn-fixed-textures', '1.20.0'), ('profile_nosleep_english_ui:zh-tw-fixed-textures', '1.20.0'))
_NOSLEEP_CUBES_MANUAL = (('profile_nosleep_english_ui:en-cubemaps', '1.19.0'), ('profile_nosleep_english_ui:ja-cubemaps', '1.19.0'), ('profile_nosleep_english_ui:zh-cn-cubemaps', '1.19.0'), ('profile_nosleep_english_ui:zh-tw-cubemaps', '1.19.0'))
_NOSLEEP_SAFE_MANUAL = (('profile_nosleep_english_ui:en-safe-roles', '1.18.0'), ('profile_nosleep_english_ui:ja-safe-roles', '1.18.0'), ('profile_nosleep_english_ui:zh-cn-safe-roles', '1.18.0'), ('profile_nosleep_english_ui:zh-tw-safe-roles', '1.18.0'))
_NOSLEEP_UNITS_MANUAL = (('profile_nosleep_english_ui:ja-measured-labels', '1.17.0'), ('profile_nosleep_english_ui:zh-cn-measured-labels', '1.17.0'), ('profile_nosleep_english_ui:zh-tw-measured-labels', '1.17.0'))
_NOSLEEP_LOC_MANUAL = (('profile_nosleep_english_ui:ja-auxiliary-labels', '1.16.0'), ('profile_nosleep_english_ui:zh-cn-auxiliary-labels', '1.16.0'), ('profile_nosleep_english_ui:zh-tw-auxiliary-labels', '1.16.0'))
_NOSLEEP_AUX_MANUAL = ('profile_nosleep_english_ui:english-auxiliary-labels', '1.15.0')
_NOSLEEP_LOCKS_MANUAL = ('profile_nosleep_english_ui:english-mental-locks', '1.14.0')
_NOSLEEP_ENGLISH_UI_MANUAL = ('profile_nosleep_english_ui:english-native-ui-and-paired-dialogue', '1.13.0')
_REI_MANUAL_UI = frozenset(('profile_higurashi_rei_fixed_ui:steam-1941110-en-fixed-ui', 'profile_higurashi_rei_fixed_ui:steam-1941110-ja-fixed-ui') + (
    'profile_higurashi_rei_exact_remaining:steam-1941110-en-full',
    'profile_higurashi_rei_exact_remaining:steam-1941110-ja-full',
))
_EXHIBIT_MANUAL_PROFILES = frozenset({
    ('profile_exhibit_clear_gyu:windows-steam-344630-plain-indexed-gyu', '1.0.0'),
    ('profile_exhibit_clear_gyu:windows-steam-632710-plain-indexed-gyu', '1.0.0'),
    ('profile_exhibit_wh_clear:windows-steam-632710-ui-en-v1', '1.0.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-en-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-hu-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-ru-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-de-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-fr-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-ja-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-es-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-it-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-zh-typed-roles-visibility', '1.3.0'),
    ('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-pt-typed-roles-visibility', '1.3.0'),
    ('profile_amrilato_macos_icon:steam-1044490-exact-macos-jp2-icns', '1.0.0'),
})
_ASHEN_HAWK_KOREAN_MANUAL = ('profile_psychedelica_ashen_hawk_cjk:windows-steam-865830-ko-v1', '1.2.0')
_ASHEN_HAWK_CHINESE_MANUAL = ('profile_psychedelica_ashen_hawk_cjk:windows-steam-865830-zh-hans-v1', '1.1.0')
_BLACK_BUTTERFLY_KOREAN_MANUAL = ('profile_psychedelica_black_butterfly_cjk:windows-steam-865820-ko-v1', '1.2.0')
_BLACK_BUTTERFLY_CHINESE_MANUAL = ('profile_psychedelica_black_butterfly_cjk:windows-steam-865820-zh-hans-v1', '1.1.0')
_CICONIA_MANUAL_SCRIPT = ('profile_ciconia_phase1_localization:manual-english-pscript-display-cues-v9', '1.9.0')
_ROOT_DOUBLE_SHELL_110_MANUAL = ('profile_root_double_shell:windows-steam-438130-rwxe-icons-and-window-title', '1.1.0')
_ROOT_DOUBLE_SHELL_MANUAL = ('profile_root_double_shell:windows-steam-438130-rwxe-shell-icons', '1.0.0')
_SILVER_CASE_CUMULATIVE_MANUAL = ('profile_the_silver_case:windows-steam-476650-full-static-scene-corpus', '2.15.0')
_SILVER_CASE_CUBEMAPS_MANUAL = ('profile_silver_case_cubemap:windows-steam-476650-material-scene-cubemaps', '1.0.0')
_SILVER_CASE_FACE_CONTACT_MANUAL = ('profile_silver_case_face_names:windows-steam-476650-contact-labels', '1.0.0')
_SILVER_CASE_TITLE_ICONS_MANUAL = (('profile_silver_case_title_icons:windows-steam-476650-shell-icons', '1.0.0'), ('profile_silver_case_title_icons:windows-steam-697650-shell-icons', '1.0.0'))
_WEE3_LEGACY_MENU_MANUAL = ('profile_wee3_legacy_menu:windows-steam-527190-original-english-and-system-menu', '1.0.0')
_WEE3_ORIGINAL_DISPLAY_MANUAL = ('profile_wee3_original_display:windows-steam-527190-original-english-and-display-names', '1.0.0')
_CHRONO_SHELL_MANUAL = ('profile_chrono_jotter_shell:windows-steam-1398740-mainicon', '1.0.0')
_BIRTH_TITLE_ICONS_MANUAL = ('profile_birth_title_icons:windows-steam-1249260-launcher-icons', '1.0.0')
_WEE3_SHELL_MANUAL = (('profile_wee3_title_icons:windows-steam-527190-original-shell-icons', '1.0.0'), ('profile_wee3_title_icons:windows-steam-527190-hd-shell-icons', '1.0.0'))
_ROOT_DOUBLE_170_MANUAL = ('profile_root_double_native:windows-steam-438130-en-paired-display-and-static-art', '1.7.0')
_ROOT_DOUBLE_160_MANUAL = ('profile_root_double_native:windows-steam-438130-en-display-channels-and-static-art', '1.6.0')
_ROOT_DOUBLE_150_MANUAL = ('profile_root_double_native:windows-steam-438130-en-full-static-art-and-source-labels', '1.5.0')
_ROOT_DOUBLE_140_MANUAL = ('profile_root_double_native:windows-steam-438130-en-full-static-art-and-exact-rare-actors', '1.4.0')
_ROOT_DOUBLE_130_MANUAL = ('profile_root_double_native:windows-steam-438130-en-full-scenario-static-art-and-inline', '1.3.0')
_EVENICLE_ALL_BRANCHES_MANUAL = ('profile_evenicle_msg1_percent:explicit-actors-and-physical-branches', '1.2.0')
_EVENICLE_OPTIONAL_LOG_MANUAL = ('profile_evenicle_msg1_percent:battle-log-templates', '1.1.0')
_EVENICLE_GUARDED_PERCENT_MANUAL = ('profile_evenicle_msg1_percent:windows-steam-955560-protected-percent-and-static-art', '1.0.0')
_ROOT_DOUBLE_120_MANUAL = ('profile_root_double_native:windows-steam-438130-en-full-scenario-and-static-art', '1.2.0')
_EVER17_EN_STATIC_MANUAL = frozenset((('profile_ever17_graphics:english-dialogue-and-static-art-build-18121027', '1.1.0'), ('profile_ever17_graphics:english-expanded-glyphs-and-static-art-build-18121027', '1.2.0'), ('profile_ever17_japanese:japanese-dialogue-and-static-art-build-18121027', '1.0.0'), ('profile_ever17_sc3:supplemental-sc3-ui-build-18121027', '1.0.0'), ('profile_ever17_traditional:traditional-chinese-dialogue-and-static-art-build-18121027', '1.0.0')))
_KYOTO_EN_COMPANION_MANUAL = ('profile_hakuoki_kyoto_winds:windows-589530-en-dictionary-and-five-companion-tables', '2.14.0')
_TOKYO_BABEL_VIX_CATALOGS_MANUAL = ('profile_tokyo_babel_localization:windows-steam-443380-vix-catalog-stock-v1', '1.12.0')
_TOKYO_BABEL_CHAPTER_TITLES_MANUAL = ('profile_tokyo_babel_localization:windows-steam-443380-cumulative-chapter-titles-v1', '1.14.0')
_TOKYO_BABEL_VISIBLE_LABELS_MANUAL = ('profile_tokyo_babel_localization:windows-steam-443380-cumulative-visible-labels-v1', '1.15.0')
_TOKYO_BABEL_CUMULATIVE_MGR_VIX_MANUAL = ('profile_tokyo_babel_localization:windows-steam-443380-cumulative-mgr-vix-stock-v1', '1.13.0')
_TOKYO_BABEL_COMPACT_MGR_MANUAL = ('profile_tokyo_babel_localization:windows-steam-443380-compact-graphics-stock-v1', '1.11.0')
_TOKYO_BABEL_LARGE_ICONS_MANUAL = ('profile_tokyo_babel_large_icons:windows-steam-443380-48-and-256-shell-icons', '1.0.0')
_LOVE_MONEY_ICONS_MANUAL = ('profile_love_money_launcher_icons:windows-steam-615530-launcher-icons', '1.0.0')
_WARD_CUBEMAPS_MANUAL = ('profile_ward_scene_cubemaps:windows-steam-697650-native-title-and-scene-cubemaps', '1.0.0')
_CAFFEINE_CHINESE_ACTOR_MANUAL = (('profile_caffeine_zh_continuations:windows-zh-hans-localized-actors', '1.5.0'), ('profile_caffeine_zh_continuations:windows-zh-hant-localized-actors', '1.5.0')) + (('profile_caffeine_zh_continuations:windows-zh-hans-fallback-actors', '1.6.0'), ('profile_caffeine_zh_continuations:windows-zh-hant-fallback-actors', '1.6.0'))
_OXENFREE_MAP_MANUAL = ('profile_oxenfree_map:windows-steam-388880-coordinated-map', '1.0.0')
_ELIZA_FRJA_CUMULATIVE_MANUAL = (('profile_eliza_localized_fonts:windows-steam-716500-fr-cumulative-frja-story-ui-fonts', '1.5.0'), ('profile_eliza_localized_fonts:windows-steam-716500-ja-cumulative-frja-story-ui-fonts', '1.5.0'), ('profile_eliza_held_voice:windows-steam-716500-fr-held-voice', '1.6.0'), ('profile_eliza_held_voice:windows-steam-716500-ja-held-voice', '1.6.0'))
_ELIZA_RESIDUAL_COMBINED_MANUAL = (('profile_eliza_residual_combined:windows-steam-716500-en-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-hu-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-ru-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-de-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-es-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-it-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-zh-typed-story-graphics', '1.0.0'), ('profile_eliza_residual_combined:windows-steam-716500-pt-typed-story-graphics', '1.0.0'))
_VA11_MANUAL_ATLAS = ('profile_va11_en:windows-steam-447530-en-atlases-and-update-scripts', '1.1.0')
_NARCISSU_MANUAL_SHELL = ('profile_narcissu_voices_en:windows-steam-static-indexed-shell-icon', '1.4.0')
_HOU_PLUS_EXTENDED_MANUAL = (('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-en-menu-chapters-and-openings', '1.5.0'), ('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-ja-menu-chapters-and-openings', '1.5.0'), ('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-en-full-static', '1.6.0'), ('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-ja-full-static', '1.6.0'))
_UNTIL_THEN_ACTORS_MANUAL = (('profile_until_then_localization:windows-steam-1574820-pck-en-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v12', '1.11.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v12', '1.11.0')) + (('profile_until_then_localization:windows-steam-1574820-pck-en-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v16', '1.15.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v16', '1.15.0')) + (('profile_until_then_localization:windows-steam-1574820-pck-en-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v17', '1.16.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v17', '1.16.0')) + (('profile_until_then_localization:windows-steam-1574820-pck-en-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v18', '1.17.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v18', '1.17.0')) + (('profile_until_then_localization:windows-steam-1574820-pck-en-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v19', '1.18.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v19', '1.18.0'))
_UNTIL_THEN_STABLE_NAMES_MANUAL = (('profile_until_then_localization:windows-steam-1574820-pck-en-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-de-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-es-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fil-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-fr-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-it-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-ja-v11', '1.10.0'), ('profile_until_then_localization:windows-steam-1574820-pck-zh-cn-v11', '1.10.0'))
_TRAILS_JAPANESE_MANUAL = ('profile_trails_sky_1st:steam-windows-26315989-ja-native-localized-graphics', '1.0.0')
_CICONIA_MANUAL_UI = frozenset((('profile_ciconia_phase1_localization:manual-en-reviewed-ui-pscript', '1.15.0'), ('profile_ciconia_phase1_localization:manual-ja-reviewed-ui-pscript', '1.15.0')))
_NIRVANA_CHARACTER_NAMES_MANUAL = frozenset({
    ('profile_somnium2_typed:manual-en-typed-roles', '1.0.0'),
    ('profile_somnium2_typed:manual-ja-typed-roles', '1.0.0'),
    ('profile_somnium2_typed:manual-zh-hans-typed-roles', '1.0.0'),
    ('profile_somnium2_typed:manual-zh-hant-typed-roles', '1.0.0'),
    ('profile_somnium2_typed:manual-en-ai-sight', '1.4.0'),
    ('profile_somnium2_typed:manual-ja-ai-sight', '1.4.0'),
    ('profile_somnium2_typed:manual-zh-hans-ai-sight', '1.4.0'),
    ('profile_somnium2_typed:manual-zh-hant-ai-sight', '1.4.0'),
    ('profile_somnium2_typed:manual-en-variable-roles', '1.3.0'),
    ('profile_somnium2_typed:manual-ja-variable-roles', '1.3.0'),
    ('profile_somnium2_typed:manual-zh-hans-variable-roles', '1.3.0'),
    ('profile_somnium2_typed:manual-zh-hant-variable-roles', '1.3.0'),
    ('profile_somnium2_typed:manual-en-scene-choices', '1.2.0'),
    ('profile_somnium2_typed:manual-ja-scene-choices', '1.2.0'),
    ('profile_somnium2_typed:manual-zh-hans-scene-choices', '1.2.0'),
    ('profile_somnium2_typed:manual-zh-hant-scene-choices', '1.2.0'),
    ('profile_somnium2_typed:manual-en-metadata-labels', '1.1.0'),
    ('profile_somnium2_typed:manual-ja-metadata-labels', '1.1.0'),
    ('profile_somnium2_typed:manual-zh-hans-metadata-labels', '1.1.0'),
    ('profile_somnium2_typed:manual-zh-hant-metadata-labels', '1.1.0'),
    ('profile_somnium2_character_names:en-native-character-ids-and-lighting', '1.3.0'),
    ('profile_somnium2_character_names:ja-native-character-ids', '1.3.0'),
    ('profile_somnium2_character_names:zh-hans-native-character-ids', '1.3.0'),
    ('profile_somnium2_character_names:zh-hant-native-character-ids', '1.3.0'),
})
_MAX_CANDIDATES = 512
MAX_COPY_JOBS = 4
_RETRYABLE_COPY_ERRORS = frozenset({'disk_space', 'unavailable'})
_MESSAGES = {
    'source_changed': 'The selected installation changed; scan and select it again',
    'profile_changed': 'The selected game profile changed; detect this installation again',
    'cancelled': 'Local detection was cancelled',
    'limit': 'Local discovery or detection exceeds its bounded resource limit',
    'unavailable': 'Local game metadata is unavailable',
    'disk_space': 'Not enough free space for the selected native source; free space and retry this operation',
    'forbidden': 'Local library access is no longer allowed',
}


def _error(code):
    return GameAssetError(code, _MESSAGES.get(code, _MESSAGES['unavailable']))


def _canonical_name(value):
    try:
        if type(value) is not str or '/'.join(components(value)) != value:
            raise ValueError
    except (ValueError, UnicodeError):
        raise _error('source_changed') from None
    return value


def _witness(value):
    """Only JSON primitives may enter the durable local source witness."""
    return json.loads(json.dumps(dict(value), ensure_ascii=False, allow_nan=False))


class GameLibrary:
    def __init__(self, runtime, *, discover=None):
        self.runtime = runtime
        self.discover = discover
        uploads = runtime.game_asset_projects.uploads
        self.lock = uploads.library_lock
        self.changed = Condition(self.lock)
        self.pool = runtime.executor(1)
        # A different pool from native assembly: a producer may enqueue sealing
        # without holding the only native codec worker or an HTTP request open.
        self.copy_pool = runtime.executor(1)
        self.installations = {}
        self.detections = {}
        self.selections = {}
        self.copying = uploads.library_copying

    def authorize(self, actor_id):
        self.runtime.game_asset_projects.authorize(actor_id)
        if self.runtime.closing.is_set():
            raise _error('unavailable')

    def available(self):
        return os.name == 'nt' or self.discover is not None

    def stop(self):
        with self.changed:
            for value in self.detections.values():
                value['cancel'].set()
                if value.get('picker'):
                    value['picker'].cancel()
            self.changed.notify_all()

    def _prune(self):
        now = monotonic()
        for records in (self.installations, self.selections):
            for key in tuple(records):
                if records[key]['expires'] <= now:
                    records.pop(key, None)
        for key in tuple(self.detections):
            value = self.detections[key]
            if value['expires'] <= now:
                value['cancel'].set()
                if value.get('picker'):
                    value['picker'].cancel()
                self.detections.pop(key, None)

    def _owned(self, records, actor_id, identity):
        if type(identity) is not str or not _TOKEN.fullmatch(identity):
            raise GameAssetError('not_found', 'Local selection not found')
        self._prune()
        value = records.get(identity)
        if value is None or value['actor_id'] != actor_id:
            raise GameAssetError('not_found', 'Local selection expired or is unavailable')
        return value

    def scan(self, actor_id):
        self.authorize(actor_id)
        if not self.available():
            raise _error('unavailable')
        if self.discover is None:
            from scriptneko.game_library import discover
            result = discover()
        else:
            result = self.discover()
        from .game_library_hints import recipe_hints
        installations = tuple(result.installations[:4096])
        discoverable = tuple(profile for profile in self.runtime.game_assets.list_profiles()
                             if profile.profile_id not in _REI_MANUAL_UI
                             and (profile.profile_id, profile.version) not in _NIRVANA_CHARACTER_NAMES_MANUAL
                             and (profile.profile_id, profile.version) not in _EXHIBIT_MANUAL_PROFILES
                             and (profile.profile_id, profile.version) != _ASHEN_HAWK_KOREAN_MANUAL
                             and (profile.profile_id, profile.version) != _ASHEN_HAWK_CHINESE_MANUAL
                             and (profile.profile_id, profile.version) != _BLACK_BUTTERFLY_KOREAN_MANUAL
                             and (profile.profile_id, profile.version) != _BLACK_BUTTERFLY_CHINESE_MANUAL
                             and (profile.profile_id, profile.version) != _CICONIA_MANUAL_SCRIPT
                             and (profile.profile_id, profile.version) != _NARCISSU_MANUAL_SHELL
                             and (profile.profile_id, profile.version) != ('profile_umineko_answer_arcs_shell:windows-steam-639490-four-launcher-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_higurashi5_player_setup_exact:windows-577480-player-setup-and-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_dacapo3r_player_setup_exact:windows-542290-player-setup-and-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_ephemeral_config_exact:windows-886730-standalone-settings', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_ephemeral_exact_shell:windows-886730-stock-icon-group', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_eliza_windows_shell:windows-steam-716500-stock-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != _VA11_MANUAL_ATLAS
                             and (profile.profile_id, profile.version) not in _ELIZA_FRJA_CUMULATIVE_MANUAL
                             and (profile.profile_id, profile.version) not in _ELIZA_RESIDUAL_COMBINED_MANUAL
                             and (profile.profile_id, profile.version) != _OXENFREE_MAP_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_bustafellows_localization:windows-1494470-en-static-phone-v9', '1.9.0')
                             and (profile.profile_id, profile.version) != ('profile_oxenfree_mirrors:windows-steam-388880-synchronized-reflections', '1.0.0')
                             and (profile.profile_id, profile.version) not in _CAFFEINE_CHINESE_ACTOR_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_oxenfree_loose_platform_rasters:windows-steam-388880-platform-images', '1.0.0')
                             and (canonical_profile_id(profile.profile_id), profile.version) != ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-camera-continuation-speakers', '1.14.0')
                             and (profile.profile_id, profile.version) != _WARD_CUBEMAPS_MANUAL
                             and (profile.profile_id, profile.version) != _LOVE_MONEY_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_love_money_rock_n_roll:windows-615530-en-restored-cells-catalog', '1.9.0')
                             and (profile.profile_id, profile.version) != ('profile_love_money_rock_n_roll:windows-615530-zh-hans-restored-cells-catalog', '1.8.0')
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_LARGE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_COMPACT_MGR_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_CUMULATIVE_MGR_VIX_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_CHAPTER_TITLES_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_VISIBLE_LABELS_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_VIX_CATALOGS_MANUAL
                             and (profile.profile_id, profile.version) != _KYOTO_EN_COMPANION_MANUAL
                             and (profile.profile_id, profile.version) not in (('profile_hakuoki_kyoto_ffu:windows-589530-en-system_common', '1.0.0'), ('profile_hakuoki_kyoto_ffu:windows-589530-en-system_en', '1.0.0'))
                             and (profile.profile_id, profile.version) not in _EVER17_EN_STATIC_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_120_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_GUARDED_PERCENT_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_OPTIONAL_LOG_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_ALL_BRANCHES_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_130_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_140_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_170_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_160_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_150_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_SHELL_110_MANUAL
                             and (profile.profile_id, profile.version) != _CHRONO_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _WEE3_LEGACY_MENU_MANUAL
                             and (profile.profile_id, profile.version) != _WEE3_ORIGINAL_DISPLAY_MANUAL
                             and (profile.profile_id, profile.version) not in _SILVER_CASE_TITLE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _SILVER_CASE_FACE_CONTACT_MANUAL
                             and (profile.profile_id, profile.version) != _SILVER_CASE_CUBEMAPS_MANUAL
                             and (profile.profile_id, profile.version) not in (_SILVER_CASE_CUMULATIVE_MANUAL, ('profile_the_silver_case:windows-steam-476650-full-static-scenes-and-localized-portraits', '2.16.0'))
                             and (profile.profile_id, profile.version) not in _WEE3_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _BIRTH_TITLE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _ROSE2_PAIRED_WEBSITE_MANUAL
                             and (profile.profile_id, profile.version) not in (_NOSLEEP_ENGLISH_UI_MANUAL, _NOSLEEP_LOCKS_MANUAL, _NOSLEEP_AUX_MANUAL, *_NOSLEEP_LOC_MANUAL, *_NOSLEEP_UNITS_MANUAL, *_NOSLEEP_SAFE_MANUAL, *_NOSLEEP_CUBES_MANUAL, *_NOSLEEP_FIXED_MANUAL, *_NOSLEEP_TIMELINE_MANUAL, *_NOSLEEP_E4_MANUAL)
                             and (profile.profile_id, profile.version) not in _CICONIA_MANUAL_UI
                             and (profile.profile_id, profile.version) != _TRAILS_JAPANESE_MANUAL
                             and (profile.profile_id, profile.version) not in _UNTIL_THEN_STABLE_NAMES_MANUAL
                             and (profile.profile_id, profile.version) not in _UNTIL_THEN_ACTORS_MANUAL
                             and (profile.profile_id, profile.version) not in _HOU_PLUS_EXTENDED_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_higurashi_hou_plus_shell:windows-steam-2491040-unsigned-x64-launcher-icons', '1.0.0'))
        hints = recipe_hints(installations, discoverable, anchors=published_anchors(self.runtime).values(),
                             authorize=lambda: self.authorize(actor_id))
        items = []
        with self.lock:
            self._prune()
            for installation, hint in zip(installations, hints, strict=True):
                identity = secrets.token_hex(16)
                self.installations[identity] = {'actor_id': actor_id, 'expires': monotonic() + _TTL,
                                               'installation': installation}
                items.append({'installation_id': identity, 'store': installation.store,
                              'store_id': installation.store_id, 'name': installation.name,
                              'directory_name': installation.root.name, 'recipe_hint': hint,
                              'cover_available': bool(getattr(installation, 'covers', ()))})
            # Repeated scans must not make token storage unbounded.
            if len(self.installations) > 8192:
                for key in tuple(self.installations)[:-8192]:
                    self.installations.pop(key, None)
        diagnostics = []
        for item in result.diagnostics[:200]:
            if isinstance(item, dict):
                diagnostics.append({key: item[key] for key in ('store', 'code') if key in item})
            else:
                diagnostics.append({'store': item.store, 'code': item.code})
        return {'success': True, 'items': items, 'diagnostics': diagnostics}

    def cover(self, actor_id, installation_id):
        """Read only a store-discovered cover through its actor-owned opaque ID."""
        from scriptneko.game_library.covers import MAX_COVER_BYTES, MAX_COVER_SOURCES
        from scriptneko.game_library.metadata import READ_ERRORS
        from scriptneko.game_library.paths import open_readonly, file_identity, assert_unchanged
        from .image_validation import image_type
        self.authorize(actor_id)
        with self.lock:
            installation = self._owned(self.installations, actor_id, installation_id)['installation']
        for source in getattr(installation, 'covers', ())[:MAX_COVER_SOURCES]:
            try:
                with open_readonly(source.root, source.relative, prevent_changes=True) as stream:
                    before = file_identity(stream)
                    size = before['size']
                    if not 0 < size <= MAX_COVER_BYTES:
                        continue
                    data = stream.read(size + 1)
                    if len(data) != size or file_identity(stream) != before:
                        continue
                assert_unchanged(source.root, source.relative, before)
                if source.sha256 is not None and sha256(data).hexdigest() != source.sha256:
                    continue
                if image_type(data) not in {'image/png', 'image/jpeg', 'image/webp'}:
                    continue
                result = self.runtime.image_derivatives.thumbnail(data, 'cover')
            except (*READ_ERRORS, EditError):
                continue
            # Revocation or expiry while decoding must still prevent disclosure.
            self.authorize(actor_id)
            with self.lock:
                self._owned(self.installations, actor_id, installation_id)
            return result
        raise GameAssetError('not_found', 'Local cover is unavailable')

    @staticmethod
    def _public(value):
        return {'success': True, **json.loads(json.dumps(value['snapshot']))}

    def detect(self, actor_id, installation_id, *, vn_target=None, vn_source=None, amaterasu_latin=False,
               renpy_base=False, kag_unicode=False, kunado_shared_picker=False, wee3_music_metadata=False):
        self.authorize(actor_id)
        with self.changed:
            self._prune()
            picker = None
            if vn_target is not None and installation_id is None:
                from .local_game_native import WindowsDirectoryPicker
                if not self.available() or any(v.get('picker') and v['snapshot']['state'] == 'detecting'
                                               for v in self.detections.values()):
                    raise _error('unavailable')
                picker = WindowsDirectoryPicker()
                installation = None
                installation_id = secrets.token_hex(16)
            else:
                installation = self._owned(self.installations, actor_id, installation_id)['installation']
            if sum(value['snapshot']['state'] == 'detecting' for value in self.detections.values()) >= 2:
                raise _error('limit')
            if len(self.detections) >= 64:
                raise _error('limit')
            identity = secrets.token_hex(16)
            value = {'actor_id': actor_id, 'expires': monotonic() + _TTL, 'cancel': Event(),
                     'installation': installation, 'selection_ids': [],
                     'snapshot': {'detection_id': identity, 'installation_id': installation_id,
                                  'name': installation.name if installation else 'VN folder', 'state': 'detecting', 'revision': 1,
                                  'progress': {'phase': 'matching', 'done': 0, 'total': 0}}}
            if vn_target is not None:
                value['vn_target'] = vn_target
                value['vn_source'] = vn_source
                value['renpy_base'] = renpy_base
                value['kag_unicode'] = kag_unicode
                value['kunado_shared_picker'] = kunado_shared_picker
                value['wee3_music_metadata'] = wee3_music_metadata
                value['amaterasu_latin'] = amaterasu_latin
            if picker:
                value.update(picker=picker, picker_context=picker.capture_context())
            self.detections[identity] = value
            self.pool.submit(self._detect, identity)
            return self._public(value)

    def _check(self, value):
        if value['cancel'].is_set() or self.runtime.closing.is_set():
            raise _error('cancelled')
        now = monotonic()
        if now >= value['expires']:
            raise _error('cancelled')
        if now - value.get('last_authorized', 0) >= .5:
            self.authorize(value['actor_id'])
            value['last_authorized'] = now

    def _update(self, value, **updates):
        with self.changed:
            if value['cancel'].is_set() and updates.get('state') != 'cancelled':
                raise _error('cancelled')
            value['snapshot'].update(updates)
            value['snapshot']['revision'] += 1
            self.changed.notify_all()

    def _detect(self, identity):
        from scriptneko.game_library.inventory import list_relative_files
        from scriptneko.game_library.paths import (validated_local_root,
                                                  open_readonly, file_identity, assert_unchanged)
        with self.lock:
            value = self.detections.get(identity)
        if value is None:
            return
        try:
            self._check(value)
            if 'vn_target' in value:
                from .vn_intake import detect
                return detect(self, value)
            root = validated_local_root(value['installation'].root)
            inventory = list_relative_files(root, check=lambda: self._check(value))
            index = {}
            for relative in inventory:
                relative = _canonical_name(relative)
                key = relative.casefold()
                if key in index:
                    raise _error('source_changed')
                index[key] = relative
            bundled = matching_bundles(self.runtime, index, lambda: self._check(value))
            active = {p.profile_id: p for p in self.runtime.game_assets.list_profiles()}
            # Keep all existing opt-in/manual exclusions and supersession rules.
            # An active registration takes precedence over bundled metadata.
            profiles = tuple((profile, profile_files(profile))
                             for profile in (bundled | active).values()
                             if profile.profile_id not in _REI_MANUAL_UI
                             and (profile.profile_id, profile.version) not in _NIRVANA_CHARACTER_NAMES_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_death_mark_pc:steam-980830-exf1-font-masks', '1.3.0')
                             and (profile.profile_id, profile.version) != ('profile_rose_guns_days_s2_shell:steam-4514210-windows-shell-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_lunaria_windows_shell:steam-2983260-exact-windows-icons', '1.0.0')
                             and (profile.profile_id, profile.version) not in (
                                 ('profile_mermaid_credit_headings:windows-steam-2701440-en', '1.0.0'), ('profile_mermaid_credit_headings:windows-steam-2701440-ja', '1.0.0'))
                             and (profile.profile_id, profile.version) not in _EXHIBIT_MANUAL_PROFILES
                             and (profile.profile_id, profile.version) != _ASHEN_HAWK_KOREAN_MANUAL
                             and (profile.profile_id, profile.version) != _ASHEN_HAWK_CHINESE_MANUAL
                             and (profile.profile_id, profile.version) != _BLACK_BUTTERFLY_KOREAN_MANUAL
                             and (profile.profile_id, profile.version) != _BLACK_BUTTERFLY_CHINESE_MANUAL
                             and (profile.profile_id, profile.version) != _CICONIA_MANUAL_SCRIPT
                             and (profile.profile_id, profile.version) != _NARCISSU_MANUAL_SHELL
                             and (profile.profile_id, profile.version) != ('profile_umineko_answer_arcs_shell:windows-steam-639490-four-launcher-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_higurashi5_player_setup_exact:windows-577480-player-setup-and-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_dacapo3r_player_setup_exact:windows-542290-player-setup-and-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_ephemeral_config_exact:windows-886730-standalone-settings', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_ephemeral_exact_shell:windows-886730-stock-icon-group', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_eliza_windows_shell:windows-steam-716500-stock-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != _VA11_MANUAL_ATLAS
                             and (profile.profile_id, profile.version) not in _ELIZA_FRJA_CUMULATIVE_MANUAL
                             and (profile.profile_id, profile.version) not in _ELIZA_RESIDUAL_COMBINED_MANUAL
                             and (profile.profile_id, profile.version) != _OXENFREE_MAP_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_bustafellows_localization:windows-1494470-en-static-phone-v9', '1.9.0')
                             and (profile.profile_id, profile.version) != ('profile_oxenfree_mirrors:windows-steam-388880-synchronized-reflections', '1.0.0')
                             and (profile.profile_id, profile.version) not in _CAFFEINE_CHINESE_ACTOR_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_oxenfree_loose_platform_rasters:windows-steam-388880-platform-images', '1.0.0')
                             and (canonical_profile_id(profile.profile_id), profile.version) != ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-camera-continuation-speakers', '1.14.0')
                             and (profile.profile_id, profile.version) != _WARD_CUBEMAPS_MANUAL
                             and (profile.profile_id, profile.version) != _LOVE_MONEY_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_love_money_rock_n_roll:windows-615530-en-restored-cells-catalog', '1.9.0')
                             and (profile.profile_id, profile.version) != ('profile_love_money_rock_n_roll:windows-615530-zh-hans-restored-cells-catalog', '1.8.0')
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_LARGE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_COMPACT_MGR_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_CUMULATIVE_MGR_VIX_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_CHAPTER_TITLES_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_VISIBLE_LABELS_MANUAL
                             and (profile.profile_id, profile.version) != _TOKYO_BABEL_VIX_CATALOGS_MANUAL
                             and (profile.profile_id, profile.version) != _KYOTO_EN_COMPANION_MANUAL
                             and (profile.profile_id, profile.version) not in (('profile_hakuoki_kyoto_ffu:windows-589530-en-system_common', '1.0.0'), ('profile_hakuoki_kyoto_ffu:windows-589530-en-system_en', '1.0.0'))
                             and (profile.profile_id, profile.version) not in _EVER17_EN_STATIC_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_120_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_GUARDED_PERCENT_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_OPTIONAL_LOG_MANUAL
                             and (profile.profile_id, profile.version) != _EVENICLE_ALL_BRANCHES_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_130_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_140_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_170_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_160_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_150_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _ROOT_DOUBLE_SHELL_110_MANUAL
                             and (profile.profile_id, profile.version) != _CHRONO_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _WEE3_LEGACY_MENU_MANUAL
                             and (profile.profile_id, profile.version) != _WEE3_ORIGINAL_DISPLAY_MANUAL
                             and (profile.profile_id, profile.version) not in _SILVER_CASE_TITLE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _SILVER_CASE_FACE_CONTACT_MANUAL
                             and (profile.profile_id, profile.version) != _SILVER_CASE_CUBEMAPS_MANUAL
                             and (profile.profile_id, profile.version) not in (_SILVER_CASE_CUMULATIVE_MANUAL, ('profile_the_silver_case:windows-steam-476650-full-static-scenes-and-localized-portraits', '2.16.0'))
                             and (profile.profile_id, profile.version) not in _WEE3_SHELL_MANUAL
                             and (profile.profile_id, profile.version) != _BIRTH_TITLE_ICONS_MANUAL
                             and (profile.profile_id, profile.version) != _ROSE2_PAIRED_WEBSITE_MANUAL
                             and (profile.profile_id, profile.version) not in (_NOSLEEP_ENGLISH_UI_MANUAL, _NOSLEEP_LOCKS_MANUAL, _NOSLEEP_AUX_MANUAL, *_NOSLEEP_LOC_MANUAL, *_NOSLEEP_UNITS_MANUAL, *_NOSLEEP_SAFE_MANUAL, *_NOSLEEP_CUBES_MANUAL, *_NOSLEEP_FIXED_MANUAL, *_NOSLEEP_TIMELINE_MANUAL, *_NOSLEEP_E4_MANUAL)
                             and (profile.profile_id, profile.version) not in _CICONIA_MANUAL_UI
                             and (profile.profile_id, profile.version) != _TRAILS_JAPANESE_MANUAL
                             and (profile.profile_id, profile.version) not in _UNTIL_THEN_STABLE_NAMES_MANUAL
                             and (profile.profile_id, profile.version) not in _UNTIL_THEN_ACTORS_MANUAL
                             and (profile.profile_id, profile.version) not in _HOU_PLUS_EXTENDED_MANUAL
                             and (profile.profile_id, profile.version) != ('profile_higurashi_hou_plus_shell:windows-steam-2491040-unsigned-x64-launcher-icons', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_amnesia_memories_mpeg:windows-steam-359390-prepared-two-final-pictures', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_clockwork_ley_line_logo:windows-steam-620080-prepared-mpeg1-logo', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_future_radio_language_menu:steam-2156620-four-language-selector-labels', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_kyoto_winds:windows-589530-en-game2-character-gallery-and-selected-story', '2.8.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_kyoto_winds:windows-589530-en-complete-admitted-story-and-five-game-banks', '2.13.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_kyoto_winds:windows-589530-en-complete-inline-branches', '2.16.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_kyoto_winds:windows-589530-en-combined-punctuation-actors', '2.15.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game6-exact-gallery-103', '2.12.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game6-exact-gallery-all', '2.13.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game4-game5-gallery-and-selected-story', '2.14.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game0-game1-gallery-and-selected-story', '2.15.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game2-game3-gallery-and-selected-story', '2.16.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-game7-gallery-and-selected-story', '2.17.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-story-and-game-galleries', '2.20.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-story', '2.19.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-and-inline-branches', '2.21.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-inline-game-and-dictionary', '2.23.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-combined-punctuation-actors', '2.24.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-quoted-reactions', '2.25.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_blossoms:windows-733340-en-inline-branch-roles', '2.26.0')
                             and (profile.profile_id, profile.version) != ('profile_hakuoki_edo_font_masks:windows-steam-733340-en-system-lang-font-masks', '1.0.0')
                             and (profile.profile_id, profile.version) != ('profile_spirit_hunter_ng_fonts:windows-1100430-en-verified-alpha-masks', '1.0.1')
                             and (profile.profile_id, profile.version) != ('profile_spirit_hunter_ng_fonts:windows-1100430-ja-verified-alpha-masks', '1.0.1')
                             and (profile.profile_id, profile.version) not in (('profile_spirit_hunter_ng_clear_event_qa:windows-1100430-en-clear-system-text', '1.0.0'), ('profile_spirit_hunter_ng_clear_event_qa:windows-1100430-ja-clear-system-text', '1.0.0'))
                             and (profile.profile_id, profile.version) != ('profile_death_mark_pc:steam-980830-exf1-polish-fonts', '1.4.0')
                             and (profile.profile_id, profile.version) != ('profile_nosleep_native_assets:en-native-polish-font-catalogue-v11', '1.11.0')
                             and (profile.profile_id, profile.version) != ('profile_nosleep_native_assets:en-native-polish-font-catalogue-v12', '1.12.0')
                             and (profile.profile_id, profile.version) != ('profile_hatoful_boyfriend_dialogues:windows-steam-native-title-menu-labels', '2.3.0')
                             and (profile.profile_id, profile.version) != ('profile_hatoful_boyfriend_dialogues:windows-steam-native-language-title-menu', '2.4.0')
                             and (profile.profile_id, profile.version) != ('profile_hatoful_boyfriend_dialogues:windows-steam-native-language-title-menu-reviewed-scene-controls', '2.5.0')
                             and not (profile.version == '1.1.0'
                                 and profile.profile_id.startswith('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-'))
                             and not (profile.version == '1.2.0'
                                 and profile.profile_id.startswith('profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-')
                                 and profile.profile_id.endswith('-typed-roles'))
                             and not (profile.version == '1.0.0'
                                 and profile.profile_id.startswith('profile_higurashi_later_scene_labels:stock-'))
                             and (self.runtime.config.get("LARGE_GRAPHIC_PROJECTS") is True
                             or (profile.profile_id, profile.version) != ('profile_trails_sky_1st:steam-windows-26315989-en-world-ui-common-graphics', '1.1.0')))
            candidates = []
            needs_activation = set()
            required = {item.name.casefold() for _, sources in profiles for item in sources}
            roots_by_source = {}
            for relative in inventory:
                parts = relative.split('/')
                for offset in range(len(parts)):
                    suffix = '/'.join(parts[offset:]).casefold()
                    if suffix in required:
                        roots_by_source.setdefault(suffix, set()).add('/'.join(parts[:offset]))
            # Metadata matching precedes source byte access. The executable
            # filename and store title are not evidence of an exact edition.
            for profile, sources in profiles:
                self._check(value)
                roots = roots_by_source.get(sources[0].name.casefold(), ())
                complete = []
                for prefix in sorted(roots):
                    paths = {source.name: index.get((((prefix + '/') if prefix else '') + source.name).casefold())
                             for source in sources}
                    if any(path is None for path in paths.values()):
                        continue
                    complete.append((prefix, paths))
                if not complete:
                    continue
                # Inactive, pinned bundles can be verified without initializing
                # codecs. Their capabilities are checked at atomic activation.
                if profile.profile_id in active:
                    capability = profile_capabilities(profile, self.runtime.game_assets, self.runtime.templates.registry)
                    if not capability['read'] or not capability['write']:
                        if bundled.get(profile.profile_id) != profile:
                            continue
                        needs_activation.add(profile.profile_id)
                else:
                    needs_activation.add(profile.profile_id)
                if profile.profile_id in needs_activation and any(not item.sha256 for item in sources):
                    continue
                for prefix, paths in complete:
                    candidates.append((profile, sources, prefix, paths))
                    if len(candidates) > _MAX_CANDIDATES:
                        raise _error('limit')
            video_candidates = catalog_candidates(value['installation'], index)
            cache, public, matches = {}, [], {}
            total_metadata = 0
            # One progress range for the whole selection, even with shared archives.
            # Only inspect handles belonging to complete, preflighted candidates.
            sizes = {}
            for _, _, _, paths in candidates:
                for relative in paths.values():
                    if relative not in sizes:
                        self._check(value)
                        with open_readonly(root, relative) as stream:
                            sizes[relative] = _witness(file_identity(stream))['size']
            hash_total = sum(sizes.values())
            hashed = 0
            last = 0
            for profile, sources, prefix, paths in candidates:
                files, witnesses = [], []
                matching = True
                for source in sources:
                    relative = paths[source.name]
                    self._check(value)
                    if relative not in cache:
                        with open_readonly(root, relative) as stream:
                            before = _witness(file_identity(stream))
                            size = before['size']
                            if not 1 <= size <= MAX_UPLOAD_BYTES:
                                raise _error('limit')
                            if size != sizes[relative]:
                                raise _error('source_changed')
                            digest, done = sha256(), 0
                            while raw := stream.read(_CHUNK):
                                self._check(value)
                                done += len(raw)
                                if done > size:
                                    raise _error('source_changed')
                                digest.update(raw)
                                if monotonic() - last >= .2:
                                    # A union of alternate recipes can exceed the per-plan limit.
                                    scale = max(1, (hash_total + MAX_UPLOAD_BYTES - 1) // MAX_UPLOAD_BYTES)
                                    self._update(value, progress={'phase': 'hashing', 'done': (hashed + done) // scale,
                                                                  'total': (hash_total + scale - 1) // scale})
                                    last = monotonic()
                            if done != size or _witness(file_identity(stream)) != before:
                                raise _error('source_changed')
                        assert_unchanged(root, relative, before)
                        hashed += size
                        cache[relative] = {'name': source.name, 'relative_path': relative, 'identity': before,
                                           'size': size, 'sha256': digest.hexdigest()}
                    witness = dict(cache[relative], name=source.name)
                    assert_unchanged(root, relative, witness['identity'])
                    matching = matching and (source.sha256 is None or witness['sha256'] == source.sha256)
                    witnesses.append(witness)
                    files.append({'name': source.name, 'size': witness['size'],
                                  'last_modified': witness['identity']['mtime_ns'] // 1_000_000})
                    total_metadata += len(source.name.encode('utf-8')) + 128
                    if total_metadata > 8 * 1024**2:
                        raise _error('limit')
                if sum(item['size'] for item in files) > MAX_UPLOAD_BYTES:
                    raise _error('limit')
                confirmed = matching and all(source.sha256 is not None for source in sources)
                candidate = {'profile_id': profile.profile_id, 'version': profile.version, 'name': profile.name,
                             'edition': profile.edition, 'confirmed': confirmed, 'files': files}
                if matching:
                    selection_id = secrets.token_hex(16)
                    selection = {'actor_id': value['actor_id'], 'expires': value['expires'],
                                 'video_candidates': video_candidates, 'cancel': value['cancel'], 'content_lock': RLock(),
                                 'profile': profile_to_dict(profile), 'source': {
                                     'api_version': 1, 'selection_id': selection_id, 'root': str(root),
                                     'store': value['installation'].store, 'store_id': value['installation'].store_id,
                                     'files': witnesses}}
                    with self.lock:
                        self._check(value)
                        self.selections[selection_id] = selection
                        value['selection_ids'].append(selection_id)
                    candidate['selection_id'] = selection_id
                    if confirmed:
                        if profile.profile_id in needs_activation:
                            candidate['auto_enable'] = True
                            selection['activation'] = (profile.profile_id, profile.version)
                        pins = frozenset((item['relative_path'].casefold(), item['sha256']) for item in witnesses)
                        matches[selection_id] = (profile.profile_id, profile.version, prefix, pins)
                public.append(candidate)
            self._check(value)
            if len(matches) > 1:
                plugin_manager = getattr(self.runtime, 'plugins', None)
                suppressed = superseded_selections(matches, getattr(plugin_manager, 'records', {}))
                if suppressed:
                    public = [item for item in public if item.get('selection_id') not in suppressed]
                    with self.lock:
                        self._check(value)
                        for identity in suppressed:
                            self.selections.pop(identity, None)
                        value['selection_ids'] = [identity for identity in value['selection_ids']
                                                  if identity not in suppressed]
            confirmed = [item for item in public if item['confirmed']]
            status = ('confirmed' if len(confirmed) == 1 else 'ambiguous' if len(confirmed) > 1
                      else 'unverified' if any('selection_id' in item for item in public) else 'no_match')
            self._update(value, state='ready', status=status, matched=len(confirmed) == 1, candidates=public,
                         progress={'phase': 'hashing', 'done': 0, 'total': 0})
        except Exception as error:
            from scriptneko.game_library.paths import GameLibraryPathError
            code = getattr(error, 'code', 'unavailable')
            if value['cancel'].is_set():
                code = 'cancelled'
            elif isinstance(error, GameLibraryPathError):
                code = 'limit' if code in ('file_count_limit', 'path_depth') else 'source_changed'
            code = code if code in _MESSAGES else 'unavailable'
            with self.changed:
                for key in value['selection_ids']:
                    self.selections.pop(key, None)
                self._update(value, state='cancelled' if code == 'cancelled' else 'failed',
                             error={'code': code, 'message': _MESSAGES[code]})

    def status(self, actor_id, identity):
        self.authorize(actor_id)
        with self.lock:
            return self._public(self._owned(self.detections, actor_id, identity))

    def cancel(self, actor_id, identity):
        self.authorize(actor_id)
        with self.changed:
            value = self._owned(self.detections, actor_id, identity)
            value['cancel'].set()
            if value.get('picker'):
                value['picker'].cancel()
            for key in value['selection_ids']:
                self.selections.pop(key, None)
            self._update(value, state='cancelled', candidates=[], matched=False)
            return self._public(value)

    def events(self, actor_id, identity):
        revision = -1
        while not self.runtime.closing.is_set():
            try:
                value = self.status(actor_id, identity)
                if value['revision'] != revision:
                    revision = value['revision']
                    yield 'event: progress\ndata: ' + json.dumps(value, ensure_ascii=False) + '\n\n'
                if value['state'] in ('ready', 'failed', 'cancelled'):
                    return
                with self.changed:
                    record = self.detections.get(identity)
                    if record is None or record['snapshot']['revision'] != revision:
                        continue
                    self.changed.wait(timeout=15)
            except (GameAssetError, ProjectError) as error:
                yield 'event: revoked\ndata: ' + json.dumps({'code': error.code}) + '\n\n'
                return
            yield ': heartbeat\n\n'

    def activate(self, identity, selection_id):
        """Enable only the pinned bundle of this owner's exact, live selection."""
        from .folder_discovery import activate
        from scriptneko.game_library.paths import GameLibraryPathError, assert_unchanged
        actor_id = identity[0]
        self.authorize(actor_id)
        with self.lock:
            selected = self._owned(self.selections, actor_id, selection_id)
            if 'activation' not in selected:
                raise GameAssetError('invalid', 'No confirmed bundled support for this selection')
        with selected['content_lock']:
            self._check(selected)
            pid, version = selected['activation']
            source = selected['source']
            root = Path(source['root'])
            try:
                for item in source['files']:
                    self._check(selected)
                    assert_unchanged(root, item['relative_path'], item['identity'])
            except (GameLibraryPathError, OSError):
                raise _error('source_changed') from None
            with self.lock:
                self._owned(self.selections, actor_id, selection_id)
                self._check(selected)
            # No library-global lock is held during setup. The plugin service
            # rechecks this exact administrator session at publication.
            activate(self.runtime, identity, {'profile_id': pid, 'profile_version': version})
            return {'success': True, 'selection_id': selection_id}

    def _content(self, selected):
        # Never hold the library lock during potentially long media hashing.
        with selected['content_lock']:
            self._check(selected)
            if 'content' not in selected:
                selected['content'] = inspect_content(selected, lambda: self._check(selected))
            self.authorize(selected['actor_id'])
            with self.lock:
                self._owned(self.selections, selected['actor_id'], selected['source']['selection_id'])
            return selected['content']

    def media_progress(self, actor_id, selection_id):
        self.authorize(actor_id)
        with self.lock:
            selected = self._owned(self.selections, actor_id, selection_id)
            total = len(selected.get('video_candidates', ()))
            done = total if 'content' in selected else selected.get('videos_checked', 0)
        return {'success': True, 'done': done, 'total': total}

    def content(self, actor_id, selection_id):
        self.authorize(actor_id)
        with self.lock:
            selected = self._owned(self.selections, actor_id, selection_id)
        counts, _ = self._content(selected)
        return {'success': True, 'counts': dict(counts)}

    def start_import(self, actor_id, values):
        self.authorize(actor_id)
        fields = {'selection_id', 'operation_id', 'name', 'folder', 'source_locale', 'target_locale', 'import_kinds'}
        if (type(values) is not dict or set(values) - {'videos'} != fields
                or ('videos' in values and type(values['videos']) is not bool)):
            raise GameAssetError('invalid', 'Supply the selected local installation and canonical native plan')
        owner = self.runtime.game_asset_projects
        identity = values['operation_id']
        directory = owner._directory(identity)
        # Lost ACK/restart replay needs only its already accepted opaque token.
        # It never resolves an expired token to a new filesystem capability.
        if directory.exists():
            job = owner._owned(actor_id, identity)
            if job['state'] in ('cancelling', 'cancelled'):
                raise GameAssetError('cancelled', 'Native import was cancelled; start a new operation')
            source = self.validate_source(job)
            if source['selection_id'] != values['selection_id']:
                raise GameAssetError('conflict', 'Operation belongs to a different local selection')
            if job['intent'].get('videos') is not values.get('videos'):
                raise GameAssetError('conflict', 'The local video choice is frozen')
            for key in fields - {'selection_id', 'operation_id'}:
                if job['intent'].get(key) != values[key]:
                    raise GameAssetError('conflict', 'The local import plan is frozen')
            with owner.lock:
                job = owner._owned(actor_id, identity)
                if (job['state'] == 'failed' and not job.get('project')
                        and job.get('error', {}).get('code') in _RETRYABLE_COPY_ERRORS):
                    # The same owner->library lock order as status/finalization
                    # makes admission and failed->receiving atomic. Reuse a
                    # finishing producer's slot; otherwise reserve capacity
                    # BEFORE canonical begin resets the journal.
                    with self.lock:
                        existing = identity in self.copying
                        if not existing and len(self.copying) >= MAX_COPY_JOBS:
                            raise _error('limit')
                        self.copying.add(identity)
                        manifest = {key: job['intent'][key] for key in (
                            'name', 'folder', 'profile_id', 'profile_version', 'files',
                            'source_locale', 'target_locale', 'import_kinds')}
                        if 'videos' in job['intent']:
                            manifest['videos'] = job['intent']['videos']
                        try:
                            # Only explicit replay retries a transient failure.
                            # Canonical begin preserves immutable part receipts;
                            # status/SSE never reopen a failed operation.
                            owner.uploads.begin(actor_id, manifest | {'operation_id': identity}, local_source=source,
                                                local_profile=job['profile'])
                            if not existing:
                                self.copy_pool.submit(self._copy, identity)
                        except BaseException:
                            if not existing:
                                self.copying.discard(identity)
                            raise
                    job = owner._owned(actor_id, identity)
            self.recover(job)
            return owner._public(owner._load(identity))
        with self.lock:
            selected = self._owned(self.selections, actor_id, values['selection_id'])
            source, profile = selected['source'], selected['profile']
        from .vn_intake import selected_profile
        current = selected_profile(self.runtime, selected, values['target_locale'])
        if profile_to_dict(current) != profile:
            raise _error('profile_changed')
        if values.get('videos'):
            _, videos = self._content(selected)
            if videos:
                # Private verified references, independent of copied native inputs.
                source = dict(source, video_files=videos)
        from scriptneko.game_library.paths import GameLibraryPathError, validated_local_root, assert_unchanged
        try:
            root = validated_local_root(source['root'])
            for item in source['files'] + source.get('video_files', []):
                assert_unchanged(root, item['relative_path'], item['identity'])
        except (GameLibraryPathError, OSError):
            raise _error('source_changed') from None
        manifest = {key: value for key, value in values.items() if key != 'selection_id'}
        manifest.update(profile_id=profile['profile_id'], profile_version=profile['version'],
                        files=[{'name': item['name'], 'size': item['size']} for item in source['files']])
        # Reserve admission before allocating a durable job, without holding
        # this lock while taking the native owner's lock (status does the
        # opposite). The executor queues at most these four admitted jobs.
        with self.lock:
            if identity in self.copying:
                raise GameAssetError('conflict', 'Local operation is being accepted; inspect the same operation')
            if len(self.copying) >= MAX_COPY_JOBS:
                raise _error('limit')
            self.copying.add(identity)
        try:
            owner.uploads.begin(actor_id, manifest, local_source=source, local_profile=profile)
            self.copy_pool.submit(self._copy, identity)
        except BaseException:
            with self.lock:
                self.copying.discard(identity)
            raise
        return owner._public(owner._load(identity))

    @staticmethod
    def validate_source(job):
        source = job.get('local_source')
        vn = str(job.get('intent', {}).get('profile_id', '')).startswith('vn_auto:')
        fields = {'api_version', 'selection_id', 'root', 'store', 'store_id', 'files'}
        if vn:
            fields.update(('vn_dependencies', 'vn_target', 'vn_layout'))
            if isinstance(source, dict) and 'vn_subroot' in source:
                fields.add('vn_subroot')
        if (job.get('source_transport') != 'library' or type(source) is not dict
                or set(source) - {'video_files'} != fields
                or source['api_version'] != 1 or type(source['root']) is not str
                or not Path(source['root']).is_absolute() or type(source['selection_id']) is not str
                or not _TOKEN.fullmatch(source['selection_id']) or source['store'] not in ('steam', 'gog', 'epic', 'folder')
                or (source['store'] == 'folder' and not vn)
                or type(source['store_id']) is not str or not 1 <= len(source['store_id']) <= 500
                or type(source['files']) is not list or not 1 <= len(source['files']) <= MAX_GAME_SOURCES):
            raise GameAssetError('lineage', 'Local source evidence is unavailable')
        if vn:
            from scriptneko.vn_auto import catalogue, roots
            from scriptneko.vn_auto.scan import ENGINES, renpy
            prefix = ''
            if 'vn_subroot' in source:
                prefix = _canonical_name(source['vn_subroot']) + '/'
                if prefix.count('/') > roots.MAX_DEPTH:
                    raise GameAssetError('lineage', 'Invalid local VN scan scope')
            dependencies = source['vn_dependencies']
            profile = job.get('profile')
            if type(profile) is not dict:
                raise GameAssetError('lineage', 'Invalid local VN scan evidence')
            metadata = next((getattr(engine, 'METADATA', ()) for engine in ENGINES
                             if engine.ENGINE == profile.get('engine')), ())
            renpy_source = profile.get('engine') == renpy.ENGINE
            native = str(profile.get('engine')).startswith('Native · ')
            extra = catalogue.MAX_SECONDARY_FILES + 2 if native else roots.MAX_PROBES
            if (source['vn_target'] != job['intent']['target_locale'] or type(dependencies) is not dict
                    or type(source['vn_layout']) is not str or not _HASH.fullmatch(source['vn_layout'])
                    or len(dependencies) > len(metadata) + extra + (renpy.MAX_TRACK_FILES if renpy_source else 0)
                    or any(type(k) is not str or type(v) is not dict
                           or not (k.casefold() in metadata or renpy_source and renpy.dependency_path(k)
                                   or native and catalogue.dependency_path(k)
                                   or roots.competitor(k))
                           for k, v in dependencies.items())):
                raise GameAssetError('lineage', 'Invalid local VN scan evidence')
            for name in dependencies:
                _canonical_name(prefix + name)
        validate_video_files(source, job['intent'])
        names = set()
        for item in source['files']:
            if (type(item) is not dict or set(item) != {'name', 'relative_path', 'identity', 'size', 'sha256'}
                    or type(item['sha256']) is not str or not _HASH.fullmatch(item['sha256'])
                    or type(item['size']) is not int or not 1 <= item['size'] <= MAX_UPLOAD_BYTES
                    or type(item['identity']) is not dict or item['identity'].get('size') != item['size']
                    or type(item['identity'].get('mtime_ns')) is not int):
                raise GameAssetError('lineage', 'Local source evidence is invalid')
            _canonical_name(item['name'])
            _canonical_name(item['relative_path'])
            if vn and item['relative_path'] != prefix + item['name']:
                raise GameAssetError('lineage', 'Invalid local VN file scope')
            if item['name'].casefold() in names:
                raise GameAssetError('lineage', 'Local source names are ambiguous')
            names.add(item['name'].casefold())
        declared = sorted([{'name': item['name'], 'size': item['size']} for item in source['files']], key=lambda item: item['name'])
        if declared != job['intent']['files'] or sum(item['size'] for item in source['files']) > MAX_UPLOAD_BYTES:
            raise GameAssetError('lineage', 'Local sources differ from the native import plan')
        fingerprints = job.get('input_fingerprints', {})
        expected = {item['name']: {'size': item['size'], 'sha256': item['sha256']} for item in source['files']}
        if fingerprints and fingerprints != expected:
            raise GameAssetError('lineage', 'Staged local bytes differ from the frozen selection')
        return source

    def is_copying(self, identity):
        with self.lock:
            return identity in self.copying

    def recover(self, job):
        if job.get('source_transport') != 'library' or job['state'] != 'receiving' or job['upload']['sealed']:
            return
        self.validate_source(job)
        owner = self.runtime.game_asset_projects
        with owner.lock:
            job = owner._load(job['import_id'])
            if job['state'] != 'receiving' or job['upload']['sealed']:
                return
            if job['import_id'] in owner.running:
                return
            with self.lock:
                if job['import_id'] in self.copying or self.runtime.closing.is_set():
                    return
                # Bound queued copy jobs, not merely the executor thread count.
                if len(self.copying) >= MAX_COPY_JOBS:
                    return
                self.copying.add(job['import_id'])
                try:
                    self.copy_pool.submit(self._copy, job['import_id'])
                except BaseException:
                    self.copying.discard(job['import_id'])
                    raise

    def _seal(self, job):
        owner = self.runtime.game_asset_projects
        guard = owner._guard(job)
        while True:
            guard()
            try:
                owner.uploads.seal(job['actor_id'], job['import_id'], local=True)
                return
            except GameAssetError as error:
                if error.code != 'limit':
                    raise
                # Native processing has its own bounded two-job admission.
                # Wait without a WSGI thread or parallel import pipeline.
                with owner.changed:
                    owner.changed.wait(timeout=.5)

    def _copy(self, identity):
        from scriptneko.game_library.paths import validated_local_root, open_readonly, file_identity, assert_unchanged
        owner = self.runtime.game_asset_projects
        try:
            job = owner._load(identity)
            if job['state'] != 'receiving':
                return
            source = self.validate_source(job)
            guard = owner._guard(job)
            guard()
            from .vn_intake import job_profile
            current = job_profile(self.runtime, job)
            if profile_to_dict(current) != job['profile']:
                raise _error('profile_changed')
            if owner.uploads.can_resume_seal(job):
                # A previous explicit seal already captured immutable private
                # bytes. Let the canonical sealer revalidate that snapshot;
                # the installed game may have legitimately changed since.
                self._seal(job)
                return
            root = validated_local_root(source['root'])
            local_vn = 'vn_dependencies' in source
            if local_vn:
                from .vn_intake import check_dependencies
                check_dependencies(source, check=guard)
            batch = owner.uploads.library_batch(job, guard, sequential=True)
            with ExitStack() as handles:
                handles.callback(batch.close)
                streams = {}
                if not local_vn:
                    for item in source['files']:
                        guard()
                        stream = handles.enter_context(open_readonly(root, item['relative_path']))
                        if _witness(file_identity(stream)) != item['identity']:
                            raise _error('source_changed')
                        streams[item['name']] = stream

                def copy_one(item, stream):
                    digest, received = sha256(), 0
                    for position in range(0, item['size'], PART_SIZE):
                        guard()
                        raw = stream.read(min(PART_SIZE, item['size'] - position))
                        if len(raw) != min(PART_SIZE, item['size'] - position):
                            raise _error('source_changed')
                        digest.update(raw)
                        received += len(raw)
                        owner.uploads.part(job['actor_id'], identity, item['name'], position, raw,
                                           None, local=True, batch=batch)
                    if stream.read(1) or received != item['size'] or digest.hexdigest() != item['sha256']:
                        raise _error('source_changed')
                    if _witness(file_identity(stream)) != item['identity']:
                        raise _error('source_changed')
                    assert_unchanged(root, item['relative_path'], item['identity'])

                for item in source['files']:
                    if local_vn:
                        # Loose VN projects may contain thousands of files.
                        # Preserve the frozen digest and both identity checks
                        # without retaining a Windows handle per source.
                        guard()
                        with open_readonly(root, item['relative_path']) as stream:
                            if _witness(file_identity(stream)) != item['identity']:
                                raise _error('source_changed')
                            copy_one(item, stream)
                    else:
                        copy_one(item, streams[item['name']])
                if local_vn:
                    check_dependencies(source, check=guard)
                    for item in source['files']:
                        guard()
                        assert_unchanged(root, item['relative_path'], item['identity'])
            # Close every live game handle before accepting the durable seal.
            # A close failure cannot race already-started native publication.
            # Every copied source has matched its frozen selection digest.
            self._seal(job)
        except BaseException as error:
            try:
                current = owner._load(identity)
            except (GameAssetError, OSError):
                # A damaged private journal cannot retain an admission slot or
                # turn into an unobserved executor exception with private paths.
                self.runtime.error_logger.error('local_library_journal_unavailable')
                return
            code = getattr(error, 'code', 'unavailable')
            if not owner._pause_for_shutdown(current, error, 'receiving'):
                code = code if code in _MESSAGES else 'source_changed'
                # The copy producer does not own a sealer/decoder admission
                # slot. In particular a lost seal ACK must not release a
                # still-running native worker before cancellation cleanup.
                owner._failed(current, _error(code), native_worker=False)
        finally:
            # An explicit replay can reset failed->receiving after the failure
            # receipt was saved but just before this producer released its
            # admission slot. Inspect and retain that slot atomically in the
            # same owner->library lock order as status/recovery. A concurrent
            # new job cannot steal an already accepted retry's bounded slot.
            with owner.changed:
                try:
                    latest = owner._load(identity)
                except (GameAssetError, OSError):
                    latest = None
                retry = (not self.runtime.closing.is_set() and latest is not None
                         and latest['state'] == 'receiving' and not latest['upload']['sealed']
                         and identity not in owner.running)
                with self.lock:
                    if retry:
                        try:
                            self.copy_pool.submit(self._copy, identity)
                        except RuntimeError:
                            self.copying.discard(identity)
                    else:
                        self.copying.discard(identity)
                owner.changed.notify_all()
                if latest is not None:
                    latest = owner._settle_cancel(latest)
            if latest is not None:
                owner._cleanup_cancelled(latest)
