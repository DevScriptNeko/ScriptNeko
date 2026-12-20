"""Build a two-file ZIP: self-contained patch EXE and README with licenses."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path

from scriptneko.game_assets.profile_ids import canonical_profile_id, legacy_profile_id
from scriptneko.adapters import prepared_kb2j
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from scriptneko.game_library.paths import open_readonly, GameLibraryPathError
from . import RUNTIME_VERSION, delta_sekimeiya_devbook, sekimeiya_jpeg_stock
from ..adapters.trails_vp9_media import delta_applies as trails_vp9_matches, write_delta as encode_trails_vp9
from . import lunaria_opening_stock_delta, lunaria_prepared_stock_delta, until_then_presenter_stock_delta
from . import katawa_native_stock
from . import katawa_ui_stock
from . import va11_stock_transport
from . import loopers_manual_alpha_stock
from ..adapters.loopers_opening_vp9 import delta_applies as loopers_opening_matches, write_delta as encode_loopers_opening
from ..adapters.slay_cabin_final_picture import COPY_FIELD as SLAY_CABIN_RANGES, route as slay_cabin_matches
from .branding import normalize_branding
from .shifted_stock_delta import encode as encode_nirvana_stock
from ..adapters.game_patch_nirvana_hdr import delta_matches as nirvana_hdr_matches
from ..adapters import game_patch_nirvana_lighting as nirvana_lighting
from ..adapters import game_patch_nirvana_lighting_cohort as cohort_lighting
from . import nirvana_character_text_stock
from .tokyo_pe_author import applies as tokyo_pe_applies, encode as encode_tokyo_pe
from .tokyo_pe_tabs import selected as tokyo_pe_tabs_selected
from . import tokyo_babel_large_icons_stock
from .nightshade_author_pe import QUIT_PROFILE as NIGHTSHADE_QUIT_PROFILE, SHELL_PROFILE as NIGHTSHADE_SHELL_PROFILE, STATIC_LABEL_PROFILE as NIGHTSHADE_STATIC_LABEL_PROFILE, applies as nightshade_pe_applies, encode as encode_nightshade_pe
from .delta import ALGORITHM, BLOCK, encode, CHUNK, MAX_BYTES
from .delta_copy_ranges import encode_copy_ranges
from . import caffeine_camera_rpa_stock
from . import raging_loop_avc_delta
from ..adapters import raging_reflection_route
from . import tokyo_dark_webm_delta
from . import tokyo_dark_text_stock_delta, tokyo_dark_short_png_delta
from . import summer_rb_cinema_delta
from . import amrilato_practice_rpa_delta, fpac_stock_delta
from . import prepared_mpk_delta
from scriptneko.adapters import trails_polish_font_release
from . import higurashi4_scene_stock_delta as higu4_stock_delta
from . import higurashi4_unity_texture_stock as higu4_unity_textures
from . import higurashi_stock_comments_transport as higu_comments_stock
from .higurashi_later_stock import bridge as higu56_menu_stock
from . import higurashi4_bc_streams_delta as higu4_bc_delta
from . import steins_steam_full_mpk_delta
from . import ever17_raw_mpk_stock
from . import ever17_sc3_mpk_stock
from . import ever17_localized_mpk_stock
from scriptneko.adapters import steins_original_prepared_credits
from scriptneko.adapters import steins_original_op2_credits
from scriptneko.adapters import narcissu_prepared_mpeg as narcissu_final_i
from . import root_letter_sharedassets2_stock
from . import oxenfree_sharedassets7_stock
from . import narcissu_himeko_stock
from . import root_double_inline_stock
from . import root_double_stock
from . import evenicle_joint_ain_stock as evenicle_four_stock
from . import midblock_shrink, midblock_window
from . import evenicle_map_stock
from . import narcissu_shell_stock
from . import hou_plus_shell_stock
from . import oxenfree_platform_raster_stock
from . import higurashi5_windows_setup_stock
from . import dacapo3r_windows_setup_stock
from . import ephemeral_config_stock
from . import ephemeral_gameplay_full_stock
from . import ephemeral_shell_stock
from . import eliza_shell_stock
from . import birth_title_icons_stock
from . import love_money_launcher_icons_stock
from . import root_double_shell_stock
from . import root_double_shell_caption_stock
from . import chrono_shell_stock
from . import wee3_title_icons_stock
from . import baldr_ascii_stock
from scriptneko.adapters import rose2_prepared_openings as rose2_openings
from scriptneko.adapters import chrono_combined_cx
from . import everlasting_jpeg_stock
from . import wee1_movie_delta
from . import wee2_movie_delta
from . import seabed_ending_stock_delta
from . import ztd_opening_stock_delta
from . import ztd_cfsi_stock_delta
from . import fatal_twelve_jpeg_stock, moon_polish_zip_delta
from . import moon_expanded_zip_delta
from . import moon_menu_delta
from . import wee3_hd_stock_delta
from . import silver_polish_font_delta
from . import silver_film2_delta
from . import norco_full_stock_delta
from . import norco_midblock_runtime
from . import nightshade_name_box_stock, nightshade_shrink_runtime
from . import norco_resource_stock_delta
from . import dal_segno_mes_stock
from . import nosleep_paired_talk_stock, short_resize_runtime_resource
from . import nosleep_font_project_release as font_route
from . import tokyo_dark_resize_png_stock
from . import fault_one_jpeg_stock
from ..adapters import dal_segno_title_windows
from ..adapters import dal_segno_prepared
from . import dal_segno_crm_delta, dal_segno_mixed_crm as mixed_crm_stock
from . import fureraba_static_delta
from . import making_confirmation_stock_delta
from . import fureraba_arc20_stock_policy
from ..adapters import fureraba_prepared_credit
from . import wonderful_gray8_stock_policy
from . import wonderful_bgr24_stock_policy
from . import wonderful_standalone_bgra_stock
from . import chaos_child_stock_policy
from . import analogue_rpa_stock_delta
from . import will_compact_gallery_stock
from . import birth_stock_delta
from . import birth_control_title_stock_delta
from . import birth_dual_title_stock_delta
from . import wonderful_sprite_stock_policy
from . import nosleep_finale_avc_delta, spirit_hunter_ng_credit_delta
from . import hou_plus_opening_policy
from . import hou_plus_multi_opening_policy
from .ciconia_fixed_nsa_delta import applies as ciconia_nsa_applies, encode as encode_ciconia_nsa
from . import ciconia_reviewed_ui_stock
from . import ciconia_full_static_gallery
from . import delta_dr2_movie
from .delta_kunado_append import applies as kunado_append_applies, encode as encode_kunado_append
from . import delta_kunado_chinese_append
from scriptneko.adapters import kunado_ofl_release
from .delta_residual_blocks import encode_residual_blocks
from .silver_case_managed_delta import encode_silver_case_managed_delta, requires_silver_case_managed_delta
from . import distant_exact_delta, distant_runtime_resource, shell_resource_delta, short_stock_delta
from . import highway_composed_stock
from . import rose2_shell_delta
from . import rose2_website_prompt_stock
from . import shell_clear_pf6_delta
from . import lunaria_shell_delta
from . import clockwork_exact_delta, clockwork_runtime_resource
from . import clockwork_shell_delta
from . import chrono_exact_delta, chrono_runtime_resource
from . import bustafellows_exact_delta, bustafellows_runtime_resource
from . import death_mark_font_stock, exf1_polish_release
from . import hatoful_menu_stock
from . import eliza_chapter_stock
from . import nosleep_launcher_delta
from . import seven_days_shell_delta
from . import seven_days_jpeg_xp3_delta
from .cinderella_shell_delta import (
    requires_cinderella_shell_delta, encode_cinderella_shell_delta,
)
from .ward_placebo_delta import encode_ward_mask_delta, requires_mask_delta
from . import gahkthun_delta, future_radio_opening_delta, dacapo3r_movie_delta
from scriptneko.adapters import psychedelica_ending_media
from . import psychedelica_english_ending_stock
from . import gahkthun_wcg_mask_wire
from . import gahkthun_static_xfl_stock
from .lucy_shell_delta import encode_lucy_shell_delta, requires_lucy_shell_delta
from . import mamiya_shell_delta
from .ward_managed_display_delta import encode_ward_managed_delta, requires_ward_managed_delta
from . import ward29_stock
from . import ward28_stock
from . import ward27_stock
from . import ward26_stock
from . import ward_scene_cubemap_stock
from . import silver_scene_cubemap_stock
from . import joint_silver_scene_stock
from . import tokyo_babel_authored_stock
from . import tokyo_babel_compact_mgr_full_stock
from . import tokyo_babel_cumulative_mgr_vix_stock
from . import tokyo_babel_chapter_titles_stock
from . import tokyo_babel_vix_catalog_stock
from .errors import PatchError
from .embedded import write_executable
from .localization import language, readme, source_instructions
from .reader import validate_manifest, hash_stream, require, MAX_FILES, MAX_JSON, strict_json
from .source_delivery import (SOURCE_FILES, SOURCE_NAME, MAX_SOURCE_BYTES,
                              source_fingerprint, validate_source_bundle)


def runtime_resource():
    root = Path(__file__).resolve().parents[3]
    directory = root / 'static/runtime/game-patcher'
    try:
        receipt = strict_json((directory / 'runtime.json').read_bytes())
        require(type(receipt) is dict and receipt.get('schema_version') == 1
                and receipt.get('runtime_version') == RUNTIME_VERSION
                and receipt.get('platform') == 'windows-x86_64'
                and receipt.get('executable') == 'ScriptNekoPatcher.exe'
                and receipt.get('source_fingerprint') == source_fingerprint(root), 'runtime_unavailable')
        executable = directory / receipt['executable']
        with open_readonly(directory, executable.name, prevent_changes=True, writable_parents=True) as stream:
            actual = hash_stream(stream, 100 * 1024**2)
        require(actual == {k: receipt[k] for k in ('size', 'sha256')}, 'runtime_unavailable')
        _runtime_notice(executable)
        require(receipt.get('source_bundle') == SOURCE_NAME, 'runtime_unavailable')
        with open_readonly(directory, SOURCE_NAME, prevent_changes=True, writable_parents=True) as stream:
            source_raw = stream.read(MAX_SOURCE_BYTES + 1)
        source_manifest = validate_source_bundle(source_raw, {
            'size': receipt['source_bundle_size'], 'sha256': receipt['source_bundle_sha256']})
        require(source_manifest['source_fingerprint'] == receipt['source_fingerprint']
                and source_manifest['files']['THIRD_PARTY_LICENSES.txt'] == {
                    'size': receipt['license_size'], 'sha256': receipt['license_sha256']}, 'runtime_unavailable')
        return executable, actual
    except (OSError, ValueError, KeyError, GameLibraryPathError) as error:
        if isinstance(error, PatchError) and error.code == 'runtime_unavailable':
            raise
        raise PatchError('runtime_unavailable') from error


def _runtime_notice(executable):
    directory = executable.parent
    try:
        with open_readonly(directory, 'runtime.json', prevent_changes=True, writable_parents=True) as stream:
            raw = stream.read(16385)
        require(len(raw) <= 16384, 'runtime_unavailable')
        receipt = strict_json(raw)
        expected = {'size': receipt['license_size'], 'sha256': receipt['license_sha256']}
        require(type(expected['size']) is int and 0 < expected['size'] <= 2 * 1024**2
                and type(expected['sha256']) is str and re.fullmatch('[a-f0-9]{64}', expected['sha256']), 'runtime_unavailable')
        with open_readonly(directory, 'THIRD_PARTY_LICENSES.txt', prevent_changes=True, writable_parents=True) as stream:
            raw = stream.read(expected['size'] + 1)
        require({'size': len(raw), 'sha256': sha256(raw).hexdigest()} == expected, 'runtime_unavailable')
        return raw
    except (OSError, ValueError, KeyError, GameLibraryPathError) as error:
        raise PatchError('runtime_unavailable') from error


def _profile(value):
    require(type(value) is dict, 'invalid_profile')
    codecs = set()

    def visit(node, depth=0):
        require(depth < 32, 'invalid_profile')
        if type(node) is dict:
            if type(node.get('codec_id')) is str and type(node.get('version')) is str:
                codecs.add((node['codec_id'], node['version']))
            for child in node.values():
                visit(child, depth + 1)
        elif type(node) is list:
            for child in node:
                visit(child, depth + 1)
    visit(value)
    # Configuration/options are deliberately excluded; profiles can carry
    # private plugin settings which do not belong in public releases.
    return {'profile_id': value.get('profile_id', value.get('id', 'native')),
            'profile_version': value.get('version', value.get('profile_version', '1.0.0')),
            'engine': value.get('engine') or 'Native', 'title': value.get('name', value.get('title', 'Native game')),
            'codecs': [{'id': identity, 'version': version} for identity, version in sorted(codecs)]}


class _BudgetFile:
    def __init__(self, stream, directory, maximum, checkpoint):
        self.stream, self.directory, self.maximum, self.checkpoint = stream, directory, maximum, checkpoint

    def write(self, raw):
        if self.checkpoint:
            self.checkpoint()
        require(self.stream.tell() + len(raw) <= self.maximum, 'limit')
        require(shutil.disk_usage(self.directory).free >= 128 * 1024**2 + len(raw), 'disk_space')
        return self.stream.write(raw)

    def __getattr__(self, key):
        return getattr(self.stream, key)


def create_package(destination, *, plan, outputs, originals, profile, locale, branding,
                   checkpoint=None, on_progress=None, extras=None, font_notice=None, kunado_ofl_notice=None, rei_ui_formats=None, shell_pf6_registry=None, lunaria_shell_registry=None, exhibit_ui_formats=None, fixed_gyu_registry=None):
    branding = normalize_branding(branding)
    destination = Path(destination)
    require(destination.is_absolute() and not destination.exists(), 'invalid_output')
    require(type(outputs) is list and type(originals) is dict and len(outputs) == len(plan.get('files', [])), 'invalid_outputs')
    answer_icon_transport = None
    if (profile.get('profile_id'), profile.get('version')) == ('profile_umineko_answer_arcs_shell:windows-steam-639490-four-launcher-icons', '1.0.0'):
        from . import umineko_answer_arcs_shell_stock as answer_icon_transport
        answer_icon_transport.validate_plan(profile,plan,extras)
    by_name = {item['name']: item for item in outputs}
    require(len(by_name) == len(outputs) and set(by_name) == set(originals)
            == {item['name'] for item in plan['files']}, 'invalid_outputs')
    answer_arcs_static_issuer = None
    if (profile.get('profile_id'), profile.get('version')) == ('profile_umineko_answers_localization:windows-en-dialogue-graphics-and-exact-menus', '1.3.0'):
        from . import umineko_answer_arcs_static_stock as answer_arcs_static_issuer
        answer_arcs_static_issuer.selected(profile, plan, by_name)
    oxenfree_sharedassets7 = oxenfree_sharedassets7_stock.selected(profile, plan, by_name)
    ever17_localized_stock = ever17_localized_mpk_stock.selected(profile, plan, extras)
    ephemeral_full = ephemeral_gameplay_full_stock.selected(profile, plan, by_name)
    ever17_sc3_stock = ever17_sc3_mpk_stock.selected(profile, plan, extras)
    ward29_stock.validate_plan(profile, plan, outputs, extras)
    ward28_stock.validate_plan(profile, plan, outputs, extras)
    ward27_stock.validate_plan(profile, plan, outputs, extras)
    ward26_stock.validate_plan(profile, plan, outputs, extras)
    tokyo_babel_large_icons_stock.validate_plan(profile, plan, extras)
    ward_scene_cubemap = ward_scene_cubemap_stock.selected(profile, plan, by_name, extras)
    joint_silver_scene = joint_silver_scene_stock.selected(profile, plan, by_name, extras)
    silver_scene_cubemap = silver_scene_cubemap_stock.selected(profile, plan, by_name, extras)
    tokyo_babel_authored_stock.validate_plan(profile, plan)
    tokyo_babel_compact_mgr_full_stock.validate_plan(profile, plan, extras)
    tokyo_babel_cumulative_mgr_vix_stock.validate_plan(profile, plan, extras)
    tokyo_babel_chapter_titles_stock.validate_plan(profile, plan, extras)
    tokyo_babel_vix_catalog_stock.validate_plan(profile,plan,extras)
    gahkthun_static = gahkthun_static_xfl_stock.validate_plan(profile, plan, extras)
    gahkthun_compact = None
    if profile.get('profile_id') == 'profile_gahkthun_localization:windows-steam-458380-cumulative-english-static-compact':
        from . import gahkthun_compact_stock_policy, gahkthun_compact_stock_wire
        gahkthun_compact = gahkthun_compact_stock_policy.validate_plan(profile, plan, extras)
    moon_expanded_slot = moon_expanded_zip_delta.selected(profile, plan)
    moon_menu_slot = moon_menu_delta.selected(profile, plan)
    from . import future_radio_language_menu_stock
    future_radio_menu = future_radio_language_menu_stock.selected(profile, plan, extras)
    from . import ashen_hawk_ko_stock
    ashen_korean = ashen_hawk_ko_stock.selected(profile, plan, outputs, extras, locale)
    from . import ashen_hawk_zh_hans_stock
    ashen_chinese = ashen_hawk_zh_hans_stock.selected(profile, plan, outputs, extras, locale)
    from . import black_butterfly_ko_stock
    black_korean = black_butterfly_ko_stock.selected(profile, plan, outputs, extras, locale)
    from . import black_butterfly_zh_hans_stock
    black_chinese = black_butterfly_zh_hans_stock.selected(profile, plan, outputs, extras, locale)
    from . import edo_system_mask_stock
    edo_masks = edo_system_mask_stock.selected(profile, plan, outputs, extras)
    from . import kyoto_system_mask_stock
    kyoto_masks = kyoto_system_mask_stock.selected(profile, plan, outputs, extras)
    from . import edo_game6_gallery103_stock
    edo_game6 = edo_game6_gallery103_stock.selected(profile, plan, outputs, extras)
    from . import edo_game6_full_stock
    full_edo_game6 = edo_game6_full_stock.selected(profile, plan, outputs, extras)
    from . import edo_game45_grouped_stock
    grouped_edo_game45 = edo_game45_grouped_stock.selected(profile, plan, outputs, extras)
    from . import edo_game01_grouped_stock, edo_game_final_stock
    grouped_edo_game01 = edo_game01_grouped_stock.selected(profile, plan, outputs, extras)
    final_edo_gallery = edo_game_final_stock.selected(profile, plan, outputs, extras)
    from . import kyoto_game2_stock
    kyoto_game2 = kyoto_game2_stock.selected(profile, plan, outputs, extras)
    from . import kyoto_cumulative_stock
    kyoto_cumulative = kyoto_cumulative_stock.selected(profile, plan, outputs, extras)
    from . import kyoto_companion_stock
    kyoto_system_en = kyoto_companion_stock.selected(profile, plan, outputs, extras)
    from . import edo_full_story_stock
    from . import edo_full_story_gallery_stock
    full_edo_story_gallery = edo_full_story_gallery_stock.selected(profile, plan, outputs, extras)
    full_edo_story = edo_full_story_stock.selected(profile, plan, outputs, extras)
    from . import edo_inline_branch_mixed_stock
    edo_inline_branches = edo_inline_branch_mixed_stock.selected(profile, plan, outputs, extras)
    from . import edo_cumulative_stock
    edo_cumulative = edo_cumulative_stock.selected(profile, plan, outputs, extras)
    english_ending_stock = psychedelica_english_ending_stock.selected(profile, plan, outputs, extras)
    from . import rei_fixed_ui_issuer
    rei_ui_locale = rei_fixed_ui_issuer.selected(profile)
    if rei_ui_locale is not None:
        rei_fixed_ui_issuer.validate(plan, outputs, extras, rei_ui_formats)
    from . import ng_exf1_stock
    ng_exf1 = ng_exf1_stock.selected(profile, plan, extras)
    from . import ng_clear_event_stock
    ng_clear_event = ng_clear_event_stock.selected(profile, plan, extras)
    narcissu_himeko_stock.validate_manifest_inputs(profile, plan, extras)
    narcissu_shell_stock.validate_plan(profile, plan, extras)
    hou_plus_shell_stock.validate_plan(profile, plan, extras)
    oxenfree_platform_raster_stock.validate_plan(profile, plan, extras)
    oxenfree_rasters = oxenfree_platform_raster_stock.matches(profile)
    higurashi5_windows_setup_stock.validate_plan(profile, plan)
    dacapo3r_windows_setup_stock.validate_plan(profile, plan, extras)
    ephemeral_config_stock.validate_plan(profile, plan, extras)
    ephemeral_shell_stock.validate_plan(profile, plan, extras)
    eliza_shell_stock.validate_plan(profile, plan, extras)
    birth_title_icons_stock.validate_plan(profile, plan, extras)
    love_money_launcher_icons_stock.validate_plan(profile, plan, extras)
    from . import silver_case_title_icons_stock
    silver_case_title_icons_stock.validate_plan(profile, plan, extras)
    from . import silver_case_face_contact_stock
    silver_case_face_contact_stock.validate_plan(profile, plan, extras)
    from . import wee3_legacy_menu_stock
    wee3_legacy_menu_stock.validate_plan(profile, plan, extras)
    from . import wee3_legacy_display_stock
    wee3_legacy_display_stock.validate_plan(profile, plan, extras)
    root_double_shell_stock.validate_plan(profile, plan, extras)
    root_double_shell_caption_stock.validate_plan(profile, plan, extras)
    chrono_shell_stock.validate_plan(profile, plan, extras)
    wee3_title_icons_stock.validate_plan(profile, plan, extras)
    baldr_ascii_stock.validate_plan(profile, plan, extras)
    rose2_shell_delta.validate_plan(profile, plan, extras)
    rose2_website_prompt = rose2_website_prompt_stock.selected(profile, plan, by_name, extras)
    pf6_scope = shell_clear_pf6_delta.validate_plan(profile, plan, extras, shell_pf6_registry)
    exhibit_ui = None
    if (profile.get('profile_id'), profile.get('version')) == ('profile_exhibit_wh_clear:windows-steam-632710-ui-en-v1', '1.0.0'):
        from . import exhibit_ui_stock as exhibit_ui
        exhibit_ui.validate_plan(plan, extras, exhibit_ui_formats)
    from . import fixed_gyu_patch
    fixed_gyu_app = fixed_gyu_patch.selected(profile)
    if fixed_gyu_app is not None:
        fixed_gyu_patch.validate_plan(fixed_gyu_app, plan, extras, fixed_gyu_registry)
    lunaria_shell = lunaria_shell_delta.validate_plan(profile, plan, extras, lunaria_shell_registry)
    until_then_pck = until_then_presenter_stock_delta.selected_source(profile, plan)
    higu56 = higu56_menu_stock.prepare(profile, plan, by_name, originals, extras, checkpoint or (lambda: None))
    higu_comments, higu_comments_dialects = higu_comments_stock.selected(profile, plan, by_name, enabled_apps=('410890', '472870', '526490'))
    highway_composed_stock.validate_plan(profile, plan, by_name, extras)
    distant = distant_runtime_resource.selected(profile, plan, by_name)
    clockwork = clockwork_runtime_resource.selected(profile, plan, by_name)
    bustafellows = bustafellows_runtime_resource.selected(profile, plan, by_name)
    chrono = chrono_runtime_resource.selected(profile, plan, by_name)
    nirvana_text_dialects = nirvana_character_text_stock.selected(profile, plan, by_name)
    nosleep_paired = nosleep_paired_talk_stock.applies(profile)
    from . import nosleep_fixed_stock
    nosleep_fixed = nosleep_fixed_stock.supports(profile)
    if nosleep_fixed:
        nosleep_fixed_stock.catalog_check(plan,by_name,originals)
    nosleep_font = font_route.matches(profile)
    death_mark_polish = exf1_polish_release.matches(profile)
    font_recipe = nosleep_font or death_mark_polish
    require(font_recipe == (font_notice is not None) and (not font_recipe or not extras), 'invalid_outputs')
    fureraba_static = fureraba_static_delta.validate_plan(profile, plan)
    making_confirmation = making_confirmation_stock_delta.validate_plan(profile, plan)
    dal_mes = dal_segno_mes_stock.wanted(profile, plan, by_name)
    norco_full = norco_full_stock_delta.resource(profile, plan)
    nightshade_names = nightshade_name_box_stock.applies(profile)
    require(not nightshade_names or not extras, 'invalid_outputs')
    name_box_shrink = nightshade_names and nightshade_name_box_stock.needs_shrink(profile, plan, by_name)
    from . import death_mark_palette_stock
    death_mark_palette = death_mark_palette_stock.selected(profile, plan, extras)
    death_mark_fonts = death_mark_font_stock.selected(profile, plan, extras)
    hatoful_menu = hatoful_menu_stock.selected(profile, plan, extras)
    from . import (eliza_frja_cumulative_stock, eliza_full_typed_scope, large_texture_shrink_runtime,
                   large_texture_shrink_transport, short_resize_stock_delta, short_stock_large_growth)
    eliza_typed = eliza_full_typed_scope.select(profile, plan, outputs, extras)
    eliza_typed_dialects = eliza_full_typed_scope.dialects(eliza_typed, plan, by_name) if eliza_typed else set()
    eliza_frja = None if eliza_typed else eliza_frja_cumulative_stock.selected(profile, plan, outputs, extras)
    eliza_menu = eliza_chapter_stock.selected(profile, plan, extras)
    higu4_unity_spans = {}
    from . import mermaid_credit_delta
    from . import mermaid_full_delta
    from . import dacapo_startup_stock as circus_stock
    circus = circus_stock.selected(profile, plan, by_name)
    mermaid_full = mermaid_full_delta.selected(profile, plan)
    mermaid_language = mermaid_full_delta.language_for(profile) if mermaid_full else None
    mermaid_dialects = mermaid_full_delta.dialects(plan, by_name, mermaid_language) if mermaid_full else set()
    mermaid_credit_locale = mermaid_credit_delta.selected(profile, plan, extras)
    from . import musicus_direct_ui_stock
    from . import clockwork_static_stock
    from . import ztd_static_stock
    from . import ztd_flow_static_stock
    ztd_flow_static_stock.validate_plan(profile, plan, extras)
    from . import tokyo_dark_cumulative_static
    tokyo_cumulative = tokyo_dark_cumulative_static.selected(profile, plan, extras)
    katawa_ui_needs_resize = katawa_ui_stock.resize_required(profile, plan, by_name)
    tokyo_resize_png = tokyo_dark_resize_png_stock.applies(profile)
    require(not tokyo_resize_png or not extras, 'invalid_outputs')
    tokyo_changes_length = tokyo_resize_png and tokyo_dark_resize_png_stock.needs_resize(profile, plan, by_name)
    require(distant + clockwork + bustafellows + chrono + nosleep_paired + nosleep_font + dal_mes + norco_full + death_mark_fonts + death_mark_polish + death_mark_palette + hatoful_menu + nightshade_names + bool(eliza_menu) + tokyo_resize_png + tokyo_cumulative + bool(higu56) + bool(until_then_pck) <= 1, 'invalid_outputs')
    va11_dialects = va11_stock_transport.dialects(profile, plan, by_name)
    va11_stock = bool(va11_dialects)
    evenicle_four_dialects = evenicle_four_stock.required_dialects(profile, plan, by_name)
    exact_delta = None
    if higu56 is not None:
        runtime, runtime_evidence, verify_manifest = higu56_menu_stock.runtime(
            higu56, Path(__file__).resolve().parents[3], runtime_resource, validate_manifest)
        release_version = higu56.runtime
    elif chrono:
        runtime, runtime_evidence = chrono_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = chrono_exact_delta.RUNTIME
        verify_manifest = chrono_runtime_resource.validate_companion_manifest
        exact_delta, exact_field = chrono_exact_delta, 'chrono_stock_exact_extents'
    elif bustafellows:
        runtime, runtime_evidence = bustafellows_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = bustafellows_exact_delta.RUNTIME
        verify_manifest = bustafellows_runtime_resource.validate_companion_manifest
        exact_delta, exact_field = bustafellows_exact_delta, 'bustafellows_stock_exact_extents'
    elif clockwork:
        runtime, runtime_evidence = clockwork_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = clockwork_exact_delta.RUNTIME
        verify_manifest = clockwork_runtime_resource.validate_companion_manifest
        exact_delta, exact_field = clockwork_exact_delta, 'clockwork_stock_exact_extents'
    elif distant:
        exact_delta, exact_field = distant_exact_delta, 'stock_exact_extents'
        runtime, runtime_evidence = distant_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = distant_exact_delta.RUNTIME
        verify_manifest = distant_runtime_resource.validate_companion_manifest
    elif {large_texture_shrink_transport.ALGORITHM, short_stock_large_growth.ALGORITHM} & eliza_typed_dialects:
        runtime, runtime_evidence = large_texture_shrink_runtime.resource(Path(__file__).resolve().parents[3])
        release_version = large_texture_shrink_runtime.RUNTIME
        verify_manifest = large_texture_shrink_runtime.validate_companion_manifest
    elif (name_box_shrink or midblock_shrink.ALGORITHM in eliza_typed_dialects
            or midblock_shrink.ALGORITHM in evenicle_four_dialects
            or midblock_shrink.ALGORITHM in higu_comments_dialects
            or midblock_shrink.ALGORITHM in va11_dialects):
        runtime, runtime_evidence = nightshade_shrink_runtime.resource(Path(__file__).resolve().parents[3])
        release_version = nightshade_shrink_runtime.RUNTIME
        verify_manifest = nightshade_shrink_runtime.validate_companion_manifest
    elif (midblock_window.ALGORITHM in mermaid_dialects or norco_full or nightshade_names or fureraba_static or tokyo_cumulative
            or midblock_window.ALGORITHM in eliza_typed_dialects
            or midblock_window.ALGORITHM in evenicle_four_dialects
            or midblock_window.ALGORITHM in higu_comments_dialects
            or midblock_window.ALGORITHM in va11_dialects):
        runtime, runtime_evidence = norco_midblock_runtime.resource(Path(__file__).resolve().parents[3])
        release_version = norco_midblock_runtime.RUNTIME
        verify_manifest = norco_midblock_runtime.validate_companion_manifest
    elif circus and by_name[circus_stock.START]['sha256'] != circus_stock.START_HASH:
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif (mermaid_full_delta.resize.ALGORITHM in mermaid_dialects
          or making_confirmation and making_confirmation_stock_delta.SELECTOR in by_name
          or short_resize_stock_delta.ALGORITHM in eliza_typed_dialects
            or eliza_frja and eliza_frja_cumulative_stock.needs_resize(plan, by_name)):
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif nirvana_character_text_stock.resize.ALGORITHM in nirvana_text_dialects.values():
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif katawa_ui_needs_resize:
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif joint_silver_scene and joint_silver_scene_stock.needs_midblock(plan, by_name):
        runtime, runtime_evidence = norco_midblock_runtime.resource(Path(__file__).resolve().parents[3])
        release_version = norco_midblock_runtime.RUNTIME
        verify_manifest = norco_midblock_runtime.validate_companion_manifest
    elif joint_silver_scene and joint_silver_scene_stock.needs_short(plan, by_name):
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif nosleep_fixed:
        runtime, runtime_evidence = norco_midblock_runtime.resource(Path(__file__).resolve().parents[3])
        release_version = norco_midblock_runtime.RUNTIME
        verify_manifest = norco_midblock_runtime.validate_companion_manifest
    elif silver_scene_cubemap and silver_scene_cubemap_stock.needs_short(plan, by_name):
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    elif (oxenfree_rasters or nosleep_paired or nosleep_font or dal_mes or tokyo_changes_length or death_mark_palette
            or rose2_website_prompt
            or evenicle_four_stock.short_resize_stock_delta.ALGORITHM in evenicle_four_dialects
            or higu_comments_stock.short_resize_stock_delta.ALGORITHM in higu_comments_dialects
            or va11_stock_transport.short_resize_stock_delta.ALGORITHM in va11_dialects):
        runtime, runtime_evidence = short_resize_runtime_resource.resource(Path(__file__).resolve().parents[3])
        release_version = short_resize_runtime_resource.RUNTIME
        verify_manifest = short_resize_runtime_resource.validate_companion_manifest
    else:
        runtime, runtime_evidence = runtime_resource()
        release_version = RUNTIME_VERSION
        verify_manifest = validate_manifest
    notice = _runtime_notice(runtime)
    if circus and by_name['DC3_Data/sharedassets0.assets']['sha256'] != circus_stock.STOCK['DC3_Data/sharedassets0.assets'][1]:
        circus_notice = circus_stock.font_notice()
        notice += b'\n\nNoto Sans - SIL Open Font License 1.1\n\n' + circus_notice
    notice = trails_polish_font_release.notices(profile, by_name, notice)
    kunado_ofl = kunado_ofl_release.authorize(profile, locale, plan, outputs, extras, kunado_ofl_notice)
    if kunado_ofl is not None:
        notice += b'\n\nKunado bilingual fonts - SIL Open Font License 1.1\n\n' + kunado_ofl_notice
    if font_recipe:
        notice_pin = (exf1_polish_release.native.NOTICE_SHA if death_mark_polish
                      else font_route.graph.DONORS[font_route.graph.FONT_NOTICE][1])
        require(sha256(font_notice).hexdigest() == notice_pin, 'invalid_outputs')
        notice += b'\n\nNoto Sans - SIL Open Font License 1.1\n\n' + font_notice
    extras = [] if extras is None else extras
    require(type(extras) is list and len(extras) + len(outputs) <= MAX_FILES, 'invalid_outputs')
    copied_branding = dict(branding, banner=None)
    banner = base64.b64decode(branding['banner']['data']) if branding['banner'] else None
    if banner:
        copied_branding['banner'] = {'path': 'assets/banner.png', 'size': len(banner), 'sha256': sha256(banner).hexdigest()}
    icon = base64.b64decode(branding['icon']['data']) if branding.get('icon') else None
    icon_images = None
    if 'icon' in copied_branding:
        copied_branding['icon'] = None
    if icon:
        from io import BytesIO
        from PIL import Image
        from .pe_icon import SIZES
        copied_branding['icon'] = {'path': 'assets/icon.png', 'size': len(icon), 'sha256': sha256(icon).hexdigest()}
        generated = []
        with Image.open(BytesIO(icon)) as source:
            for dimension in SIZES:
                with source.resize((dimension, dimension), Image.Resampling.LANCZOS) as image:
                    output = BytesIO()
                    image.save(output, 'PNG')
                    generated.append(output.getvalue())
        icon_images = tuple(generated)
    manifest = {'schema_version': 1, 'runtime_version': release_version, 'release_id': uuid4().hex,
                'branding': copied_branding, 'locale': locale, 'profile': _profile(profile), 'plan': plan, 'files': []}
    if distant:
        # The signed-off stock-copy v1.8 installer validates the original IDs.
        # Translate its private wire copy only, never the saved project.
        manifest['profile']['profile_id'] = legacy_profile_id(manifest['profile']['profile_id'])
    # Validate plan and metadata before reading any large source. Populate a
    # temporary matching file set to reuse the offline manifest validator.
    for index, source in enumerate(plan['files']):
        output = by_name[source['name']]
        original = {k: source[k] for k in ('size', 'sha256')}
        result = {k: output[k] for k in ('size', 'sha256')}
        short = (higu4_bc_delta.short_applies(profile, source['name'], source['path'])
                 or shell_resource_delta.requires_short_delta(profile, source['name'], source['path'])
                 or tokyo_dark_short_png_delta.applies(profile, source['name'], source['path'])
                 or exhibit_ui is not None)
        exact = exact_delta is not None and exact_field in output
        require(not (exact and short), 'invalid_outputs')
        if fixed_gyu_app is not None:
            require(not (exact or short), 'invalid_outputs')
            algorithm = fixed_gyu_patch.algorithm(fixed_gyu_app, source['name'], original, result)
        elif higu_comments and higu_comments_stock.lane(higu_comments, source['name']):
            require(not (exact or short), 'invalid_outputs')
            algorithm = higu_comments_stock.algorithm(higu_comments, source['name'], original, result)
        elif higu56 is not None:
            require(not (exact or short), 'invalid_outputs')
            algorithm = higu56_menu_stock.algorithm(higu56, source['name'], original != result)
        elif eliza_typed:
            require(not (exact or short), 'invalid_outputs')
            algorithm = eliza_full_typed_scope.algorithm(eliza_typed, source['name'], original, result)
        elif eliza_frja:
            require(not (exact or short), 'invalid_outputs')
            algorithm = eliza_frja_cumulative_stock.algorithm(source['name'], original, result)
        elif katawa_ui_stock.ui_item(profile, source):
            require(not (exact or short), "invalid_outputs")
            algorithm = katawa_ui_stock.dialect(original, result)
        elif tokyo_resize_png:
            require(not (exact or short), 'invalid_outputs')
            algorithm = tokyo_dark_resize_png_stock.select(profile, source['name'], source['path'], original, result)
        elif tokyo_cumulative:
            require(not (exact or short), 'invalid_outputs')
            algorithm = tokyo_dark_cumulative_static.algorithm(source['name'], source['path'], original, result)
        elif joint_silver_scene:
            require(not (exact or short), 'invalid_outputs')
            algorithm = joint_silver_scene_stock.algorithm(source['name'], original, result)
        elif silver_scene_cubemap:
            require(not (exact or short), 'invalid_outputs')
            algorithm = silver_scene_cubemap_stock.algorithm(source['name'], original, result)
        elif death_mark_palette:
            require(not (exact or short), 'invalid_outputs')
            algorithm = death_mark_palette_stock.algorithm(source['name'], source['path'], original, result)
        elif nosleep_font:
            require(not (exact or short), 'invalid_outputs')
            algorithm = font_route.algorithm(source['name'], source['path'], original, result, profile=profile)
        elif rose2_website_prompt:
            require(not (exact or short), 'invalid_outputs')
            algorithm = rose2_website_prompt_stock.algorithm(source['name'], source['path'], original, result)
        elif oxenfree_rasters:
            require(not (exact or short), 'invalid_outputs')
            algorithm = oxenfree_platform_raster_stock.dialect(original, result).ALGORITHM
        elif source['name'] in nirvana_text_dialects:
            require(not (exact or short), 'invalid_outputs')
            algorithm = nirvana_text_dialects[source['name']]
        elif nosleep_paired:
            require(not (exact or short), 'invalid_outputs')
            algorithm = nosleep_paired_talk_stock.select_algorithm(profile,source['name'],source['path'],original,result)
        elif nightshade_names:
            require(not (exact or short), 'invalid_outputs')
            algorithm = nightshade_name_box_stock.choose(profile,source['name'],source['path'],original,result)
        elif making_confirmation and source['name'] == making_confirmation_stock_delta.SELECTOR:
            require(not (exact or short), 'invalid_outputs')
            algorithm = ALGORITHM
            if original != result:
                require(short_resize_stock_delta.valid_sizes(original['size'], result['size']), 'invalid_outputs')
                algorithm = short_resize_stock_delta.ALGORITHM
        elif fureraba_static:
            require(not (exact or short), 'invalid_outputs')
            algorithm = fureraba_static_delta.algorithm(source['name'], original, result)
        elif circus:
            require(not (exact or short), 'invalid_outputs')
            algorithm = circus_stock.algorithm(source['name'], source['path'], original, result)
        elif mermaid_full:
            require(not (exact or short), 'invalid_outputs')
            algorithm = mermaid_full_delta.dialect(source['name'], source['path'], original, result, mermaid_language)
        elif norco_full:
            require(not (exact or short), 'invalid_outputs')
            algorithm = norco_full_stock_delta.dialect(profile, source['name'], source['path'], original, result)
        elif va11_stock:
            require(not (exact or short), 'invalid_outputs')
            algorithm = va11_stock_transport.algorithm(source['name'], source['path'], original, result)
        elif root_double_inline_stock.owns(profile):
            require(not (exact or short), 'invalid_outputs')
            algorithm = root_double_inline_stock.approved(profile, source, original, result)
        elif root_double_stock.owns(profile):
            require(not (exact or short), 'invalid_outputs')
            algorithm = root_double_stock.approved(profile, source, original, result)
        elif evenicle_four_stock.applies(profile, source):
            require(not (exact or short), 'invalid_outputs')
            algorithm = evenicle_four_stock.algorithm(profile, source['name'], source['path'], original, result)
        elif dal_segno_mes_stock.requires(profile, source['name'], source['path']):
            require(not (exact or short), 'invalid_outputs')
            algorithm = dal_segno_mes_stock.select(profile, source['name'], source['path'], original, result)
        else:
            algorithm = (exact_delta.ALGORITHM if exact else
                         short_stock_delta.ALGORITHM if short else ALGORITHM)
        payload = None if original == result else {'path': f'payload/{index:04d}.snd', 'algorithm': algorithm,
                                                   'size': 0, 'sha256': '0' * 64}
        manifest['files'].append({'name': source['name'], 'path': source['path'], 'original': original,
                                  'output': result, 'payload': payload})
    from scriptneko.adapters import amnesia_prepared_mpeg, amnesia_prepared_release, edo_logo_release
    amnesia_prepared_release.validate_package(profile, manifest['files'], by_name, extras)
    from scriptneko.adapters import clockwork_logo_prepared
    clockwork_logo_prepared.validate_package(profile, manifest['files'], by_name, extras, clockwork_logo_prepared.RANGES)
    edo_logo_release.validate_package(profile, manifest['files'], by_name, extras)
    silver_polish_font_delta.validate_family(profile, manifest['files'])
    silver_film2 = silver_film2_delta.prepare(profile, manifest['files'], originals, by_name, extras)
    if extras:
        manifest['extras'] = []
        for index, item in enumerate(extras):
            require(type(item) is dict and set(item) == {'path', 'source', 'size', 'sha256'}
                    and isinstance(item['source'], Path) and item['source'].is_absolute(), 'invalid_outputs')
            result = {key: item[key] for key in ('size', 'sha256')}
            manifest['extras'].append({'path': item['path'], 'output': result,
                'payload': {'path': f'extras/{index:04d}.bin', **result}})
    if clockwork or bustafellows or chrono:
        verify_manifest(manifest, provisional=True)
    else:
        verify_manifest(manifest)
    changed = sum(item['payload'] is not None for item in manifest['files']) + len(extras)
    require(changed > 0, 'no_changes')
    maximum = MAX_BYTES + runtime_evidence['size'] + 32 * 1024**2
    payload_size = 0
    success, created = False, False
    try:
        with TemporaryDirectory(prefix='.sn-patch-', dir=destination.parent) as temporary:
            directory = Path(temporary)
            ephemeral_spans = ephemeral_gameplay_full_stock.prepare(
                ephemeral_full, originals, by_name, locale, directory, checkpoint or (lambda: None)) if ephemeral_full else None
            for index, item in enumerate(manifest['files']):
                if checkpoint:
                    checkpoint()
                source, output = originals[item['name']], by_name[item['name']]['path']
                require(isinstance(source, Path) and source.is_absolute() and isinstance(output, Path)
                        and output.is_absolute(), 'invalid_outputs')
                with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as original, open_readonly(
                        output.parent, output.name, prevent_changes=True, writable_parents=True) as target:
                    if item['payload'] is None:
                        require(hash_stream(original, MAX_BYTES, checkpoint) == item['original'], 'source_changed')
                        require(hash_stream(target, MAX_BYTES, checkpoint) == item['output'], 'output_changed')
                        continue
                    target_delta = directory / f'{index}.snd'
                    with target_delta.open('xb') as stream:
                        budget = _BudgetFile(stream, directory, MAX_BYTES + MAX_JSON, checkpoint)

                        def report(done):
                            if on_progress:
                                on_progress({'phase': 'delta', 'done': done, 'total': item['output']['size']})
                        ranges = by_name[item['name']].get('copy_ranges', ())
                        residuals = by_name[item['name']].get('residual_blocks', ())
                        if residuals:
                            everlasting = (item['name'] == item['path'] == 'game/video/opening.ogv'
                                and item['original']['sha256'] == '2fc8bfb324e858b716bbe331c11d93eeb31e8807d52c7c55912f8318606dab80'
                                and canonical_profile_id(profile['profile_id']).startswith('profile_everlasting_summer_'))
                            splash = (item['name'] == item['path'] == 'OXENFREE_Data/sharedassets0.resource'
                                and item['original']['sha256'] == '42a5adbc2a9e366da3dab5c072be5b1e8e6a5ffc4b805d8153d5b1f06d71f760'
                                and (profile['profile_id'], profile['version']) == ('profile_oxenfree:windows-388880-desktop-locales-v7-splash', '1.7.0'))
                            if splash:
                                total = item['output']['size']
                                require(total % BLOCK == 0 and 0 < total <= item['original']['size']
                                        and residuals == tuple((i, i) for i in range(0, total, BLOCK)), 'invalid_outputs')
                            require(not ranges and (everlasting or splash), 'invalid_outputs')
                        movie = by_name[item['name']].get('dr2_movie_slice')
                        if highway_composed_stock.applies(profile,item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = highway_composed_stock.write(item,original,target,budget,
                                by_name[item['name']].get(highway_composed_stock.FIELD),checkpoint or (lambda: None),report)
                        elif (scope := higu4_unity_textures.selected(profile, item)) is not None:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = higu4_unity_textures.write(scope, item, original, target, budget, originals, by_name,
                                directory, checkpoint or (lambda: None), higu4_unity_spans)
                            report(item['output']['size'])
                        elif higu_comments and higu_comments_stock.lane(higu_comments, item['name']):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = higu_comments_stock.write(higu_comments, item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif ng_clear_event:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = ng_clear_event_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif ng_exf1:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = ng_exf1_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif clockwork_logo_prepared.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = clockwork_logo_prepared.write_delta(item, original, target, budget,
                                clockwork_logo_prepared.RANGES, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif rei_ui_locale is not None:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = rei_fixed_ui_issuer.write(item, original, target, budget,
                                                               rei_ui_formats, rei_ui_locale, checkpoint, report)
                        elif amnesia_prepared_mpeg.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = amnesia_prepared_mpeg.write_delta(amnesia_prepared_mpeg.SLOTS[item['name']],
                                original, target, budget, by_name[item['name']].get(amnesia_prepared_release.SPANS),
                                checkpoint or (lambda: None))
                        elif edo_logo_release.applies(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = edo_logo_release.encode(item, original, target, budget,
                                by_name[item['name']].get(edo_logo_release.SPANS), checkpoint or (lambda: None))
                        elif until_then_pck is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            prepared_members = by_name[item['name']].get(until_then_presenter_stock_delta.PREPARED_FIELD, {})
                            result = until_then_presenter_stock_delta.write(
                                item, original, target, budget, until_then_pck, prepared_members,
                                checkpoint or (lambda: None), report)
                        elif higu56 is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = higu56_menu_stock.write(higu56, profile, item, original, target, budget,
                                                                checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif eliza_typed:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = eliza_full_typed_scope.write(
                                eliza_typed, item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif eliza_frja:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = eliza_frja_cumulative_stock.write(
                                item, original, target, budget, eliza_frja, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif eliza_menu:
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = eliza_chapter_stock.write(item, original, target, budget, eliza_menu,
                                                               checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif hatoful_menu and item['name']==hatoful_menu_stock.SCENE:
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = hatoful_menu_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif death_mark_polish:
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = exf1_polish_release.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif death_mark_palette:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = death_mark_palette_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif death_mark_fonts:
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = death_mark_font_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif silver_film2 is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            if item['name'] == silver_film2_delta.CARRIER:
                                result = encode_silver_case_managed_delta(original, target, budget,
                                    original_size=item['original']['size'], output_size=item['output']['size'],
                                    checkpoint=checkpoint, progress=report)
                            else:
                                result = silver_film2_delta.write(original, target, budget, item,
                                    silver_film2[item['name']], checkpoint, report)
                        elif tokyo_resize_png:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_dark_resize_png_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif musicus_direct_ui_stock.applies(profile,item['name'],item['path']):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = musicus_direct_ui_stock.write(item,original,target,budget,checkpoint,report)
                        elif tokyo_cumulative:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_dark_cumulative_static.write(item,original,target,budget,checkpoint,report)
                        elif nosleep_font:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = font_route.encode(item, original, target, budget,
                                                       by_name[item['name']].get(font_route.COPY_FIELD), checkpoint, profile=profile)
                        elif rose2_website_prompt:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = rose2_website_prompt_stock.write(item, original, target, budget, checkpoint, report)
                        elif oxenfree_rasters:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = oxenfree_platform_raster_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif item['name'] in nirvana_text_dialects:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = nirvana_character_text_stock.write(nirvana_text_dialects[item['name']],
                                item, original, target, budget, checkpoint, report)
                        elif nosleep_paired:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = nosleep_paired_talk_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif nightshade_names:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = nightshade_name_box_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif fureraba_static:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = fureraba_static_delta.write(item, original, target, budget, checkpoint, report)
                        elif norco_full:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = norco_full_stock_delta.write(profile, item, original, target, budget, checkpoint, report)
                        elif dal_segno_mes_stock.requires(profile, item['name'], item['path']):
                            require(not ranges and not residuals and movie is None and dal_mes, 'invalid_outputs')
                            result = dal_segno_mes_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif answer_icon_transport is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = answer_icon_transport.write(profile,item,original,target,budget,checkpoint,report)
                        elif answer_arcs_static_issuer is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = answer_arcs_static_issuer.write(item, original, target, budget, checkpoint, report)
                        elif circus:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = circus_stock.write(original,target,budget,item,checkpoint,report)
                        elif mermaid_full:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = mermaid_full_delta.write(original,target,budget,item,checkpoint,report, mermaid_language)
                        elif mermaid_credit_locale is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = mermaid_credit_delta.write(item, original, target, budget, mermaid_credit_locale, checkpoint, report)
                        elif (profile['profile_id'], profile['version']) in (('profile_mermaid_native:en-native-v6-compact-stock', '1.6.0'), ('profile_mermaid_native:en-native-v7-compact-introductions', '1.7.0')):
                            from .mermaid_compact_delta import write as encode_mermaid_compact
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = encode_mermaid_compact(original, target, budget, item, checkpoint, report)
                        elif va11_stock:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = va11_stock_transport.write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif movie is not None:
                            require(not ranges and not residuals and
                                    delta_dr2_movie.applies(profile,item['name'],item['path']), 'invalid_outputs')
                            result = delta_dr2_movie.encode(original,target,budget,item['original']['size'],
                                item['output']['size'],movie,checkpoint,report)
                        elif (item['payload']['algorithm'] == short_stock_delta.ALGORITHM
                              and higu4_bc_delta.short_applies(profile, item['name'], item['path'])):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = higu4_bc_delta.write(item, original, target, budget, originals, by_name,
                                                         checkpoint or (lambda: None), short=True)
                            report(item['output']['size'])
                        elif (item['payload']['algorithm'] == short_stock_delta.ALGORITHM
                              and tokyo_dark_short_png_delta.applies(profile, item['name'], item['path'])):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = tokyo_dark_short_png_delta.write(profile, item, original, target, budget)
                            report(item['output']['size'])
                        elif fixed_gyu_app is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = fixed_gyu_patch.encode(fixed_gyu_app, item, original, target, budget,
                                                            fixed_gyu_registry, checkpoint, report)
                        elif exhibit_ui is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = exhibit_ui.encode(item, original, target, budget, exhibit_ui_formats,
                                                       checkpoint=checkpoint, progress=report)
                        elif item['payload']['algorithm'] == short_stock_delta.ALGORITHM:
                            require(not ranges, 'invalid_outputs')
                            result = shell_resource_delta.encode(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif exact_delta is not None and item['payload']['algorithm'] == exact_delta.ALGORITHM:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = exact_delta.encode(original, target, budget,
                                item['original']['size'], item['output']['size'],
                                by_name[item['name']][exact_field], checkpoint, report)
                        elif lunaria_shell:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = lunaria_shell_delta.encode(lunaria_shell_registry, item, original, target,
                                budget, checkpoint=checkpoint, progress=report)
                        elif pf6_scope is not None:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = shell_clear_pf6_delta.encode(pf6_scope, shell_pf6_registry, item, original,
                                target, budget, checkpoint=checkpoint, progress=report)
                        elif rose2_shell_delta.selected(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = rose2_shell_delta.encode(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif clockwork_static_stock.applies(profile,item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = clockwork_static_stock.write(item,original,target,budget,checkpoint,report)
                        elif ztd_flow_static_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ztd_flow_static_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif ztd_static_stock.applies(profile,item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ztd_static_stock.write(item,original,target,budget,checkpoint,report)
                        elif clockwork_shell_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = clockwork_shell_delta.encode(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif seven_days_jpeg_xp3_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = seven_days_jpeg_xp3_delta.write(original,target,budget,
                                source=item['original'],output=item['output'],checkpoint=checkpoint)
                        elif seven_days_shell_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = seven_days_shell_delta.encode(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif nosleep_launcher_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = nosleep_launcher_delta.encode(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report,
                                display=(profile.get('profile_id'),profile.get('version'))==nosleep_launcher_delta.DISPLAY_PROFILE)
                        elif nightshade_pe_applies(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_nightshade_pe(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report,
                                quit_prompt=(profile['profile_id'], profile['version'])
                                    in (NIGHTSHADE_QUIT_PROFILE, NIGHTSHADE_SHELL_PROFILE, NIGHTSHADE_STATIC_LABEL_PROFILE),
                                shell_pictures=(profile['profile_id'], profile['version'])
                                    in (NIGHTSHADE_SHELL_PROFILE, NIGHTSHADE_STATIC_LABEL_PROFILE),
                                extended_labels=(profile['profile_id'], profile['version'])
                                    == NIGHTSHADE_STATIC_LABEL_PROFILE)
                        elif tokyo_babel_large_icons_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_babel_large_icons_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif tokyo_pe_applies(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_tokyo_pe(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report, allow_tabs=tokyo_pe_tabs_selected(profile))
                        elif requires_cinderella_shell_delta(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_cinderella_shell_delta(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif ward29_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ward29_stock.write(original, target, budget, item, checkpoint, report)
                        elif ward28_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ward28_stock.write(original, target, budget, item, checkpoint, report)
                        elif ward27_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ward27_stock.write(original, target, budget, item, checkpoint, report)
                        elif ward26_stock.matches(profile):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = ward26_stock.write(original, target, budget, item, checkpoint, report)
                        elif requires_ward_managed_delta(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_ward_managed_delta(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif requires_mask_delta(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_ward_mask_delta(original, target, budget,
                                item['original']['size'], item['output']['size'], checkpoint, report)
                        elif joint_silver_scene and joint_silver_scene_stock.is_standalone(item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = joint_silver_scene_stock.write_standalone(item, original, target, budget, checkpoint, report)
                        elif requires_silver_case_managed_delta(profile, item['name'], item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_silver_case_managed_delta(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif tokyo_dark_webm_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = tokyo_dark_webm_delta.write(original, target, budget, name=item['name'],
                                source=item['original'], output=item['output'], checkpoint=checkpoint,
                                copies=by_name[item['name']].get('tokyo_dark_stock_ranges'))
                        elif tokyo_dark_text_stock_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = tokyo_dark_text_stock_delta.write(original,target,budget,name=item['name'],
                                source=item['original'],output=item['output'],checkpoint=checkpoint)
                        elif lunaria_opening_stock_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = lunaria_opening_stock_delta.write(original, target, budget, name=item['name'],
                                source=item['original'], result=item['output'], checkpoint=checkpoint, profile=profile)
                        elif lunaria_prepared_stock_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = lunaria_prepared_stock_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif loopers_manual_alpha_stock.applies(profile,item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = loopers_manual_alpha_stock.write(item,original,target,budget,originals.get('files/PARAM.PAK'),checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif loopers_opening_matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = encode_loopers_opening(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint, profile=profile)
                        elif raging_reflection_route.applies(profile,item["name"],item["path"],item["original"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = raging_reflection_route.write_delta(original,target,budget,
                                item["original"],item["output"],checkpoint or (lambda: None))
                        elif (raging_movie := raging_loop_avc_delta.slot(profile,item['name'],item['path'])) is not None:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = raging_loop_avc_delta.write(original,target,budget,raging_movie,
                                before=item['original'],after=item['output'],
                                spans=by_name[item['name']].get('raging_loop_avc_stock_spans'),checkpoint=checkpoint)
                        elif ((profile['profile_id'], profile['version']) == ('profile_summer_pockets_rb_cinema:steam-regional-prepared-credits-22108909', '1.11.0')
                                and item['name'] == item['path'] and item['name'] in ('files/SCRIPT.PAK', 'files/image/PARTS.PAK')):
                            require(not ranges and not residuals, 'invalid_outputs')
                            from .summer_rb_regional_companions import write_item as write_summer_regional_companion
                            result = write_summer_regional_companion(profile, item, originals, original, target, budget, checkpoint, report)
                        elif summer_rb_cinema_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = summer_rb_cinema_delta.write(original, target, budget, name=item['name'],
                                source=item['original'], output=item['output'], checkpoint=checkpoint,
                                copies=by_name[item['name']].get('summer_rb_stock_ranges'))
                        elif prepared_kb2j.matches_output(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = prepared_kb2j.encode_output(profile, item['name'], original, target, budget,
                                item['original']['size'], item['output']['size'],
                                by_name[item['name']].get('kb2j_stock_ranges'), checkpoint or (lambda: None))
                        elif fault_one_jpeg_stock.matches(profile,item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = fault_one_jpeg_stock.write(item,original,target,budget,checkpoint,report)
                        elif seabed_ending_stock_delta.applies(profile, item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = seabed_ending_stock_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif wee2_movie_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wee2_movie_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif wee1_movie_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wee1_movie_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif silver_polish_font_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = silver_polish_font_delta.write(original, target, budget, item, checkpoint, report)
                        elif moon_menu_slot is not None:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = moon_menu_delta.write(moon_menu_slot, item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif moon_expanded_slot is not None:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = moon_expanded_zip_delta.write(moon_expanded_slot, item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif moon_polish_zip_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = moon_polish_zip_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif ztd_opening_stock_delta.applies(profile, item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ztd_opening_stock_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif ztd_cfsi_stock_delta.applies(profile, item) or (
                                (profile.get('profile_id'), profile.get('version'))
                                == ztd_opening_stock_delta.slots.PROFILE
                                and item['name'] == item['path'] == ztd_cfsi_stock_delta.SOURCE):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = ztd_cfsi_stock_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None))
                        elif fatal_twelve_jpeg_stock.matches(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = fatal_twelve_jpeg_stock.write(item, original, target, budget, checkpoint, report)
                        elif everlasting_jpeg_stock.matches(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = everlasting_jpeg_stock.write(item, original, target, budget, checkpoint, report)
                        elif chrono_combined_cx.matches(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = chrono_combined_cx.write(item, original, target, budget,
                                by_name[item['name']].get(chrono_combined_cx.FIELD), checkpoint or (lambda: None))
                        elif rose2_openings.transport_matches(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = rose2_openings.write(item, original, target, budget,
                                by_name[item['name']].get(rose2_openings.FIELD), checkpoint or (lambda: None))
                        elif root_double_inline_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = root_double_inline_stock.write(profile, item, original, target, budget,
                                checkpoint or (lambda: None), report)
                        elif root_double_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = root_double_stock.write(profile, item, original, target, budget,
                                checkpoint or (lambda: None), report)
                        elif evenicle_four_stock.applies(profile, item):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = evenicle_four_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif evenicle_map_stock.applies(evenicle_four_stock.static_identity(profile), item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = evenicle_map_stock.write(evenicle_four_stock.static_identity(profile), item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif root_double_shell_caption_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = root_double_shell_caption_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif root_double_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = root_double_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif chrono_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = chrono_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif wee3_title_icons_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = wee3_title_icons_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif baldr_ascii_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = baldr_ascii_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif wee3_legacy_menu_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = wee3_legacy_menu_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item["output"]["size"])
                        elif wee3_legacy_display_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = wee3_legacy_display_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item["output"]["size"])
                        elif silver_case_face_contact_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = silver_case_face_contact_stock.write_release(item, original, target, budget, checkpoint, report)
                        elif silver_case_title_icons_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = silver_case_title_icons_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item["output"]["size"])
                        elif love_money_launcher_icons_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = love_money_launcher_icons_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif birth_title_icons_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = birth_title_icons_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif ephemeral_full:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = ephemeral_gameplay_full_stock.write(ephemeral_full, ephemeral_spans, item, original,
                                target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif eliza_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = eliza_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif ephemeral_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ephemeral_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif ephemeral_config_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = ephemeral_config_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif higurashi5_windows_setup_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = higurashi5_windows_setup_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif dacapo3r_windows_setup_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = dacapo3r_windows_setup_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif hou_plus_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and item["payload"]["algorithm"]==ALGORITHM,"invalid_outputs")
                            result = hou_plus_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item["output"]["size"])
                        elif narcissu_shell_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = narcissu_shell_stock.write(profile, item, original, target, budget, checkpoint)
                            report(item['output']['size'])
                        elif narcissu_himeko_stock.applies(profile,item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm']==ALGORITHM, 'invalid_outputs')
                            result = narcissu_himeko_stock.write(item,original,target,budget,checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif narcissu_final_i.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = narcissu_final_i.write(item, original, target, budget,
                                by_name[item['name']].get('narcissu_final_stock_copies'), checkpoint or (lambda: None))
                        elif narcissu_final_i.compact_applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = narcissu_final_i.write_compact(item, original, target, budget,
                                by_name[item['name']].get('narcissu_compact_stock_copies'), checkpoint or (lambda: None))
                        elif steins_original_op2_credits.matches(profile):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = steins_original_op2_credits.write(profile, item, original, target, budget,
                                by_name[item['name']].get('steins_credit_stock_spans'), checkpoint or (lambda: None), report)
                        elif steins_original_prepared_credits.matches(profile):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = steins_original_prepared_credits.write(profile, item, original, target, budget,
                                by_name[item['name']].get('steins_credit_stock_spans'), checkpoint or (lambda: None), report)
                        elif ever17_localized_stock:
                            require(not ranges and not residuals and movie is None
                                    and item["payload"]["algorithm"] == ALGORITHM, "invalid_outputs")
                            result = ever17_localized_mpk_stock.write(original, target, budget, item, ever17_localized_stock,
                                checkpoint or (lambda: None), report)
                        elif ever17_sc3_stock:
                            require(not ranges and not residuals and movie is None
                                    and item["payload"]["algorithm"] == ALGORITHM, "invalid_outputs")
                            result = ever17_sc3_mpk_stock.write(original, target, budget, item,
                                checkpoint or (lambda: None), report)
                        elif ever17_raw_mpk_stock.matches(profile):
                            require(not ranges and not residuals and movie is None and not extras
                                    and item["payload"]["algorithm"] == ALGORITHM, "invalid_outputs")
                            result = ever17_raw_mpk_stock.write(original, target, budget, profile, item,
                                checkpoint or (lambda: None), report)
                        elif steins_steam_full_mpk_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = steins_steam_full_mpk_delta.write(original, target, budget, profile, item,
                                checkpoint or (lambda: None), report)
                        elif higu4_bc_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = higu4_bc_delta.write(item, original, target, budget, originals, by_name,
                                checkpoint or (lambda: None))
                        elif higu4_stock_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = higu4_stock_delta.write(item, original, target, budget, checkpoint or (lambda: None))
                        elif trails_polish_font_release.applies(profile, item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = trails_polish_font_release.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif prepared_mpk_delta.matches(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = prepared_mpk_delta.write(original, target, budget, profile, item,
                                checkpoint or (lambda: None), report)
                        elif trails_vp9_matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = encode_trails_vp9(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint)
                        elif dacapo3r_movie_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = dacapo3r_movie_delta.write(original, target, budget, profile=profile, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint,
                                shifted_stock_extents=by_name[item['name']].get('dacapo_shifted_stock_extents'))
                        elif cohort_lighting.RANGES in by_name[item['name']]:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = cohort_lighting.delta(profile,item,by_name[item['name']],original,
                                target,budget,checkpoint,report)
                        elif nirvana_lighting.RANGES in by_name[item['name']]:
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = nirvana_lighting.delta(profile,item,by_name[item['name']],original,
                                target,budget,checkpoint,report)
                        elif 'nirvana_material_copy_ranges' in by_name[item['name']]:
                            require(not ranges and not residuals and nirvana_hdr_matches(
                                profile, item['name'], item['path'], item['original']), 'invalid_outputs')
                            result = encode_nirvana_stock(original,target,budget,item['original']['size'],
                                item['output']['size'],by_name[item['name']]['nirvana_material_copy_ranges'],checkpoint)
                            report(item['output']['size'])
                        elif ashen_korean:
                            require(not ranges and not residuals and movie is None
                                    and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = ashen_hawk_ko_stock.write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif ashen_chinese:
                            require(not ranges and not residuals and movie is None
                                    and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = ashen_hawk_zh_hans_stock.write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif black_korean:
                            require(not ranges and not residuals and movie is None
                                    and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = black_butterfly_ko_stock.write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif black_chinese:
                            require(not ranges and not residuals and movie is None
                                    and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = black_butterfly_zh_hans_stock.write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif full_edo_story_gallery:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_full_story_gallery_stock.write(
                                item, original, target, budget, full_edo_story_gallery, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif katawa_ui_stock.admits(profile, item):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = katawa_ui_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item["output"]["size"])
                        elif katawa_native_stock.admitted(profile, item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = katawa_native_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif edo_cumulative:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_cumulative_stock.write(item, original, target, budget, edo_cumulative, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif edo_inline_branches:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_inline_branch_mixed_stock.package_write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif full_edo_story:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_full_story_stock.package_write(
                                item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif grouped_edo_game01:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_game01_grouped_stock.write(item, original, target, budget, grouped_edo_game01, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif kyoto_system_en:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = kyoto_companion_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif kyoto_cumulative:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = kyoto_cumulative_stock.write(item, original, target, budget, kyoto_cumulative, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif kyoto_game2:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = kyoto_game2_stock.write(item, original, target, budget, kyoto_game2, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif final_edo_gallery:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_game_final_stock.write(item, original, target, budget, final_edo_gallery, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif grouped_edo_game45:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_game45_grouped_stock.write(item, original, target, budget, grouped_edo_game45, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif full_edo_game6:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_game6_full_stock.write(item, original, target, budget, full_edo_game6, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif edo_game6:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_game6_gallery103_stock.write(item, original, target, budget, edo_game6, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif kyoto_masks:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = kyoto_system_mask_stock.write(kyoto_masks, item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif edo_masks:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = edo_system_mask_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif future_radio_menu:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = future_radio_language_menu_stock.write(item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif psychedelica_ending_media.matches(profile, item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = psychedelica_ending_media.write(profile, item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif english_ending_stock and item['name'] in english_ending_stock['native']:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = psychedelica_english_ending_stock.write(english_ending_stock, item, original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif future_radio_opening_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = future_radio_opening_delta.write(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint)
                        elif spirit_hunter_ng_credit_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = spirit_hunter_ng_credit_delta.write(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint)
                        elif gahkthun_compact:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = gahkthun_compact_stock_wire.write(gahkthun_compact[item['name']], original, target, budget,
                                target_sha256=item['output']['sha256'], checkpoint=checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif gahkthun_static:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = gahkthun_static_xfl_stock.write(item, original, target, budget, checkpoint or (lambda: None), scopes=gahkthun_static)
                            report(item['output']['size'])
                        elif gahkthun_wcg_mask_wire.applies(profile, item, original, target):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = gahkthun_wcg_mask_wire.write(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif gahkthun_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = gahkthun_delta.write(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'], checkpoint=checkpoint)
                        elif dal_segno_title_windows.matches(profile) and item['name'].startswith(dal_segno_title_windows.MOVIES):
                            require(not ranges and not residuals and
                                    by_name[item['name']].get('dal_segno_title_window') is True, 'invalid_outputs')
                            result = dal_segno_title_windows.write(profile, item, original, target, budget, checkpoint)
                        elif dal_segno_prepared.matches(profile) and item['name'].startswith(dal_segno_prepared.MOVIES):
                            require(not ranges and not residuals and
                                    by_name[item['name']].get('dal_segno_prepared_mpeg') is True, 'invalid_outputs')
                            result = dal_segno_prepared.write(profile, item, original, target, budget, checkpoint)
                        elif (dal_segno_prepared.matches(profile) or dal_segno_title_windows.matches(profile)) and dal_segno_crm_delta.applies(
                                dict(profile, profile_id=dal_segno_crm_delta.PROFILE[0],
                                     version=dal_segno_crm_delta.PROFILE[1]), item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            crm_profile = dict(profile, profile_id=dal_segno_crm_delta.PROFILE[0],
                                               version=dal_segno_crm_delta.PROFILE[1])
                            result = dal_segno_crm_delta.write(original, target, budget, profile=crm_profile,
                                name=item['name'], path=item['path'], source=item['original'],
                                output=item['output'], checkpoint=checkpoint)
                        elif mixed_crm_stock.applies(profile, item):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = mixed_crm_stock.write_item(profile, item, original, target, budget, checkpoint)
                        elif dal_segno_crm_delta.applies(profile, item["name"], item["path"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = dal_segno_crm_delta.write(original, target, budget, profile=profile,
                                name=item["name"], path=item["path"], source=item["original"],
                                output=item["output"], checkpoint=checkpoint)
                        elif mamiya_shell_delta.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = mamiya_shell_delta.encode(original, target, budget,
                                item['original']['size'], item['output']['size'], checkpoint, report)
                        elif residuals:
                            result = encode_residual_blocks(original, target, budget, item['original']['size'],
                                                            item['output']['size'], residuals, checkpoint, report)
                        elif requires_lucy_shell_delta(profile,item['name'],item['path']):
                            require(not ranges, 'invalid_outputs')
                            result = encode_lucy_shell_delta(original,target,budget,item['original']['size'],
                                                             item['output']['size'],checkpoint,report)
                        elif sekimeiya_jpeg_stock.matches(profile,item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = sekimeiya_jpeg_stock.write(item,original,target,budget,checkpoint,report)
                        elif delta_sekimeiya_devbook.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = delta_sekimeiya_devbook.encode(original, target, budget,
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif kunado_ofl is not None and item['name'] == item['path'] == kunado_ofl_release.DATA:
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = kunado_ofl_release.encode(original, target, budget, kunado_ofl, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif delta_kunado_chinese_append.applies(profile, item):
                            require(not ranges and not residuals and movie is None and
                                    item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = delta_kunado_chinese_append.write(profile, item, original, target, budget,
                                checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif kunado_append_applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = encode_kunado_append(original, target, budget, item['original']['size'],
                                item['output']['size'], checkpoint, report)
                        elif hou_plus_multi_opening_policy.matches(profile, item["name"], item["path"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = hou_plus_multi_opening_policy.encode(original, target, budget,
                                item["original"], item["output"], checkpoint, report, name=item["name"])
                        elif hou_plus_opening_policy.matches(profile, item["name"], item["path"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = hou_plus_opening_policy.encode(original, target, budget,
                                item["original"], item["output"], checkpoint, report, name=item["name"])
                        elif SLAY_CABIN_RANGES in by_name[item['name']]:
                            require(not ranges and not residuals and slay_cabin_matches(profile, item), 'invalid_outputs')
                            from .caffeine_kikai_delta import encode as encode_shifted_stock
                            result = encode_shifted_stock(original, target, budget, item['original']['size'],
                                item['output']['size'], by_name[item['name']][SLAY_CABIN_RANGES], checkpoint)
                        elif 'caffeine_kikai_copy_ranges' in by_name[item['name']]:
                            require(item['name'] == item['path'] == 'game/video.rpa'
                                    and (canonical_profile_id(profile['profile_id']), profile['version']) == ('profile_caffeine_victorias_legacy_graphics:windows-base-kikai-wordmark', '1.13.0')
                                    and not ranges and not residuals, 'invalid_outputs')
                            from .caffeine_kikai_delta import encode as encode_caffeine_kikai
                            result = encode_caffeine_kikai(original, target, budget,
                                item['original']['size'], item['output']['size'],
                                by_name[item['name']]['caffeine_kikai_copy_ranges'], checkpoint)
                        elif 'musicus_ending_ranges' in by_name[item['name']]:
                            from scriptneko.adapters.musicus_ending_media import approved_new_transport
                            reviewed_musicus_ranges = by_name[item['name']]['musicus_ending_ranges']
                            previous_musicus = ((profile['profile_id'], profile['version']) == ('profile_musicus_localization:windows-steam-1418180-yox-en-prepared-ending-credits', '1.6.0')
                                                and item['name'] == item['path'] and item['name'].startswith('base/movie/'))
                            require((previous_musicus or approved_new_transport(profile, item, reviewed_musicus_ranges))
                                    and not ranges and not residuals, 'invalid_outputs')
                            from .delta_fixed_ranges import encode as encode_musicus_ending
                            result = encode_musicus_ending(original, target, budget, item['original']['size'],
                                by_name[item['name']]['musicus_ending_ranges'], checkpoint)
                        elif 'if_found_font_copy_ranges' in by_name[item['name']]:
                            require((profile['profile_id'], profile['version']) == ('profile_if_found_native:windows-steam-1041920-polish-speaker-labels', '1.5.0')
                                    and item['name'] == item['path'] == 'iffound_Data/resources.assets'
                                    and item['original']['sha256'] == '034937c0b4a552445dfaa0c29062fe73e2845af75d53058e17f430557948a750'
                                    and locale == 'pl' and not ranges and not residuals, 'invalid_outputs')
                            from .delta_shifted_xor import encode as encode_if_found_font
                            result = encode_if_found_font(original, target, budget,
                                item['original']['size'], item['output']['size'],
                                by_name[item['name']]['if_found_font_copy_ranges'], checkpoint)
                        elif ((profile['profile_id'], profile['version']) == ('profile_will_names_en:windows-native-compact-retail-gallery', '1.3.0')
                              and item['name'] == item['path'] == 'WILL_Data/StreamingAssets/AssetBundles/cg-retail.bundle'):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = will_compact_gallery_stock.write(item, original, target, budget, checkpoint)
                        elif 'will_caption_stock_copy_ranges' in by_name[item['name']]:
                            require((profile['profile_id'], profile['version']) in (('profile_will_names_en:windows-native-five-prepared-caption-groups-v2', '1.1.0'), ('profile_will_names_en:windows-native-two-staff-a-caption-groups', '1.2.0'))
                                    and item['name'] == item['path'] and item['name'].startswith('WILL_Data/StreamingAssets/Data/')
                                    and not ranges and not residuals, 'invalid_outputs')
                            from .delta_shifted_xor import encode as encode_will_caption
                            result = encode_will_caption(original, target, budget, item['original']['size'],
                                item['output']['size'], by_name[item['name']]['will_caption_stock_copy_ranges'], checkpoint)
                        elif nosleep_finale_avc_delta.matches(profile, item["name"], item["path"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = nosleep_finale_avc_delta.encode_build(original, target, budget,
                                item["original"], item["output"], checkpoint, report, name=item["name"], profile=profile)
                        elif (profile["profile_id"],profile["version"]) in (('profile_ciconia_phase1_localization:manual-english-warning247-user-prepared-window', '1.10.1'), ('profile_ciconia_phase1_localization:manual-english-five-user-prepared-warning-windows', '1.11.0'), ('profile_ciconia_phase1_localization:manual-english-arc2-opening-and-prologue-title-windows', '1.12.0')):
                            require(not ranges and not residuals and item["name"] == item["path"], "invalid_outputs")
                            from .ciconia_fixed_nsa_delta import encode_warning_stock
                            result = encode_warning_stock(original, target, budget, name=item["name"],
                                original_size=item["original"]["size"], output_size=item["output"]["size"],
                                checkpoint=checkpoint)
                        elif (profile["profile_id"],profile["version"]) == ('profile_ciconia_phase1_localization:manual-english-arc-director-and-japanese-title-windows', '1.13.0'):
                            require(not ranges and not residuals and item["name"] == item["path"], "invalid_outputs")
                            from .ciconia_fixed_nsa_delta import encode_warning_stock
                            result = encode_warning_stock(original, target, budget, name=item["name"],
                                original_size=item["original"]["size"], output_size=item["output"]["size"],
                                checkpoint=checkpoint, arc_titles=True)
                        elif ((profile["profile_id"],profile["version"]) == ('profile_ciconia_phase1_localization:manual-english-nine-prepared-warnings-and-titles', '1.14.0')
                              or ciconia_reviewed_ui_stock.combined_archive(profile, item["name"])):
                            require(not ranges and not residuals and movie is None and item["name"] == item["path"], "invalid_outputs")
                            from .ciconia_fixed_nsa_delta import encode_warning_stock
                            result = encode_warning_stock(original, target, budget, name=item["name"],
                                original_size=item["original"]["size"], output_size=item["output"]["size"],
                                checkpoint=checkpoint, arc_titles=item["name"] == "arc.nsa")
                        elif ciconia_full_static_gallery.applies(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = ciconia_full_static_gallery.write(profile, item, original, target, budget, checkpoint)
                        elif ciconia_reviewed_ui_stock.matches(profile):
                            require(not ranges and not residuals and movie is None, "invalid_outputs")
                            result = ciconia_reviewed_ui_stock.write(profile, item, original, target, budget, checkpoint)
                        elif ciconia_nsa_applies(profile, item["name"], item["path"]):
                            require(not ranges and not residuals, "invalid_outputs")
                            result = encode_ciconia_nsa(original, target, budget, name=item["name"],
                                original_size=item["original"]["size"], output_size=item["output"]["size"],
                                checkpoint=checkpoint, progress=report)
                        elif birth_control_title_stock_delta.matches_timed(profile, item['name'], item['path']):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = birth_control_title_stock_delta.write_timed(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif birth_control_title_stock_delta.matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = birth_control_title_stock_delta.write(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif birth_dual_title_stock_delta.matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = birth_dual_title_stock_delta.write(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif birth_stock_delta.matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = birth_stock_delta.write(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif analogue_rpa_stock_delta.matches(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = analogue_rpa_stock_delta.write(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif chaos_child_stock_policy.applies(profile, item):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = chaos_child_stock_policy.write(original, target, budget, item, checkpoint, report)
                        elif fpac_stock_delta.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = fpac_stock_delta.encode(original, target, budget, item['original']['size'],
                                                               item['output']['size'], checkpoint)
                        elif amrilato_practice_rpa_delta.applies(profile, item['name'], item['path'], item['original']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = amrilato_practice_rpa_delta.encode(original, target, budget, name=item['name'],
                                original_size=item['original']['size'], output_size=item['output']['size'],
                                checkpoint=checkpoint, progress=report)
                        elif wonderful_sprite_stock_policy.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wonderful_sprite_stock_policy.encode(original, target, budget,
                                item['original'], item['output'], checkpoint, report)
                        elif wonderful_bgr24_stock_policy.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wonderful_bgr24_stock_policy.encode(original, target, budget, item['name'], item['original'], item['output'], checkpoint, report)
                        elif wonderful_gray8_stock_policy.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wonderful_gray8_stock_policy.encode(original, target, budget, item['name'], item['original'], item['output'], checkpoint, report)
                        elif wonderful_standalone_bgra_stock.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = wonderful_standalone_bgra_stock.encode(original, target, budget, item['name'],
                                item['original'], item['output'], checkpoint, report)
                        elif fureraba_prepared_credit.matches(profile):
                            require(by_name[item['name']].get(fureraba_prepared_credit.FIELD) is True, 'invalid_outputs')
                            result = fureraba_prepared_credit.write(profile, item, original, target, budget, checkpoint)
                        elif making_confirmation:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = making_confirmation_stock_delta.write(item, original, target, budget, checkpoint, report)
                        elif fureraba_arc20_stock_policy.applies(profile, item['name'], item['path']):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = fureraba_arc20_stock_policy.encode(original, target, budget, item['name'], item['original'], item['output'], checkpoint, report)
                        elif norco_resource_stock_delta.applies(profile):
                            require(not ranges and not residuals, 'invalid_outputs')
                            result = norco_resource_stock_delta.write(item, original, target, budget,
                                checkpoint or (lambda: None), report)
                        elif joint_silver_scene and item['name'] in joint_silver_scene_stock.FILES:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            companion = joint_silver_scene_stock.other(item['name'])
                            stock_companion, output_companion = originals[companion], by_name[companion]
                            require(isinstance(stock_companion, Path) and isinstance(output_companion['path'], Path), 'invalid_outputs')
                            with open_readonly(stock_companion.parent, stock_companion.name, prevent_changes=True, writable_parents=True) as identity, open_readonly(
                                    output_companion['path'].parent, output_companion['path'].name, prevent_changes=True, writable_parents=True) as identity_output:
                                result = joint_silver_scene_stock.write(profile, item, original, target, identity,
                                    identity_output, {key:output_companion[key] for key in ('size','sha256')}, budget, checkpoint)
                            report(item['output']['size'])
                        elif silver_scene_cubemap and item['name'] in silver_scene_cubemap_stock.STOCK:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            companion = silver_scene_cubemap_stock.other(item['name'])
                            stock_companion, output_companion = originals[companion], by_name[companion]
                            require(isinstance(stock_companion, Path) and isinstance(output_companion['path'], Path), 'invalid_outputs')
                            with open_readonly(stock_companion.parent, stock_companion.name, prevent_changes=True, writable_parents=True) as identity, open_readonly(
                                    output_companion['path'].parent, output_companion['path'].name, prevent_changes=True, writable_parents=True) as identity_output:
                                result = silver_scene_cubemap_stock.write(profile, item, original, target, identity,
                                    identity_output, {key:output_companion[key] for key in ('size','sha256')}, budget, checkpoint)
                            report(item['output']['size'])
                        elif ward_scene_cubemap and item['name'] in ward_scene_cubemap_stock.STOCK:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            companion = ward_scene_cubemap_stock.other(item['name'])
                            stock_companion, output_companion = originals[companion], by_name[companion]
                            require(isinstance(stock_companion, Path) and isinstance(output_companion['path'], Path), 'invalid_outputs')
                            with open_readonly(stock_companion.parent, stock_companion.name, prevent_changes=True, writable_parents=True) as identity, open_readonly(
                                    output_companion['path'].parent, output_companion['path'].name, prevent_changes=True, writable_parents=True) as identity_output:
                                result = ward_scene_cubemap_stock.write(profile, item, original, target, identity,
                                    identity_output, {key:output_companion[key] for key in ('size','sha256')}, budget, checkpoint)
                            report(item['output']['size'])
                        elif oxenfree_sharedassets7 and item['name'] in oxenfree_sharedassets7_stock.STOCK:
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            companion = oxenfree_sharedassets7_stock.other(item['name'])
                            stock_companion, output_companion = originals[companion], by_name[companion]
                            require(isinstance(stock_companion, Path) and isinstance(output_companion['path'], Path), 'invalid_outputs')
                            with open_readonly(stock_companion.parent, stock_companion.name, prevent_changes=True, writable_parents=True) as identity, open_readonly(
                                    output_companion['path'].parent, output_companion['path'].name, prevent_changes=True, writable_parents=True) as identity_output:
                                result = oxenfree_sharedassets7_stock.write(profile, item, original, target, identity,
                                    identity_output, {key:output_companion[key] for key in ('size','sha256')}, budget, checkpoint)
                            report(item['output']['size'])
                        elif root_letter_sharedassets2_stock.applies(profile, item):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            companion = originals.get(root_letter_sharedassets2_stock.ASSET)
                            companion_output = by_name.get(root_letter_sharedassets2_stock.ASSET, {}).get('path')
                            require(isinstance(companion, Path) and isinstance(companion_output, Path), 'invalid_outputs')
                            with open_readonly(companion.parent, companion.name, prevent_changes=True, writable_parents=True) as identity, open_readonly(
                                    companion_output.parent, companion_output.name, prevent_changes=True, writable_parents=True) as identity_output:
                                result = root_letter_sharedassets2_stock.write(profile, item, original, target, identity,
                                    identity_output, budget, checkpoint)
                            report(item['output']['size'])
                        elif caffeine_camera_rpa_stock.matches(profile) and item['name'] == caffeine_camera_rpa_stock.SOURCE:
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = caffeine_camera_rpa_stock.write(profile, item, by_name[item['name']],
                                original, target, budget, checkpoint or (lambda: None))
                            report(item['output']['size'])
                        elif ranges:
                            result = encode_copy_ranges(original, target, budget, item['original']['size'],
                                                        item['output']['size'], ranges, checkpoint, report)
                        elif tokyo_babel_vix_catalog_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_babel_vix_catalog_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif tokyo_babel_chapter_titles_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_babel_chapter_titles_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif tokyo_babel_cumulative_mgr_vix_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_babel_cumulative_mgr_vix_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif tokyo_babel_compact_mgr_full_stock.owns(profile):
                            require(not ranges and not residuals and movie is None, 'invalid_outputs')
                            result = tokyo_babel_compact_mgr_full_stock.write(profile,item,original,target,budget,checkpoint,report)
                        elif tokyo_babel_authored_stock.applies(profile):
                            require(not ranges and not residuals and movie is None and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
                            result = tokyo_babel_authored_stock.write(profile, item, original, target, budget, checkpoint, report)
                        elif wee3_hd_stock_delta.matches(profile, item):
                            result = wee3_hd_stock_delta.write(item, original, target, budget, checkpoint, report)
                        else:
                            result = encode(original, target, budget, original_size=item['original']['size'],
                                            output_size=item['output']['size'], checkpoint=checkpoint, progress=report)
                    require(result['original_sha256'] == item['original']['sha256'], 'source_changed')
                    require(result['output_sha256'] == item['output']['sha256'], 'output_changed')
                    with target_delta.open('rb') as stream:
                        item['payload'].update(hash_stream(stream, MAX_BYTES + MAX_JSON, checkpoint))
                    payload_size += item['payload']['size']
            for index, item in enumerate(extras):
                # Freeze opaque user files before constructing the EXE. File
                # extensions never select commands or executable callbacks.
                source = item['source']
                digest, size = sha256(), 0
                with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as original, (
                        directory / f'extra-{index}.bin').open('xb') as target:
                    budget = _BudgetFile(target, directory, item['size'], checkpoint)
                    while raw := original.read(CHUNK):
                        digest.update(raw)
                        size += len(raw)
                        budget.write(raw)
                        if on_progress:
                            on_progress({'phase': 'extras', 'done': size, 'total': item['size']})
                    require({'size': size, 'sha256': digest.hexdigest()} ==
                            manifest['extras'][index]['output'], 'output_changed')
                    target.flush()
                    os.fsync(target.fileno())
                payload_size += size
            verify_manifest(manifest)
            raw_manifest = json.dumps(manifest, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2).encode('utf-8')
            require(len(raw_manifest) <= MAX_JSON, 'limit')
            manifest_path = directory / 'patch.json'
            manifest_path.write_bytes(raw_manifest)
            entries = {'patch.json': manifest_path}
            if banner:
                banner_path = directory / 'banner.png'
                banner_path.write_bytes(banner)
                entries['assets/banner.png'] = banner_path
            if icon:
                icon_path = directory / 'icon.png'
                icon_path.write_bytes(icon)
                entries['assets/icon.png'] = icon_path
            for index, item in enumerate(manifest['files']):
                if item['payload']:
                    entries[item['payload']['path']] = directory / f'{index}.snd'
            for index, item in enumerate(manifest.get('extras', [])):
                entries[item['payload']['path']] = directory / f'extra-{index}.bin'
            embedded_executable = directory / 'ScriptNekoPatcher.exe'
            def report_embedded(done, total):
                if on_progress:
                    on_progress({'phase': 'embedding', 'done': done, 'total': total or 0})
            executable_evidence = write_executable(runtime, entries, embedded_executable,
                expected_runtime=runtime_evidence, checkpoint=checkpoint, progress=report_embedded,
                **({'icon_images': icon_images} if icon_images is not None else {}))
            with destination.open('xb') as stream:
                created = True
                budget = _BudgetFile(stream, destination.parent, maximum, checkpoint)
                with ZipFile(budget, 'w', compression=ZIP_STORED, allowZip64=True) as archive:
                    def add(name, source, expected):
                        entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                        entry.compress_type = ZIP_STORED
                        entry.create_system = 3
                        entry.external_attr = 0o100644 << 16
                        digest, size = sha256(), 0
                        with archive.open(entry, 'w', force_zip64=True) as target:
                            while raw := source.read(CHUNK):
                                digest.update(raw); size += len(raw)
                                require(size <= expected['size'], 'output_changed')
                                target.write(raw)
                        require({'size': size, 'sha256': digest.hexdigest()} == expected, 'output_changed')
                    from io import BytesIO
                    for name, raw in [('README.txt', _readme(manifest, notice))]:
                        add(name, BytesIO(raw), {'size': len(raw), 'sha256': sha256(raw).hexdigest()})
                    with open_readonly(embedded_executable.parent, embedded_executable.name,
                                       prevent_changes=True, writable_parents=True) as executable:
                        add('ScriptNekoPatcher.exe', executable, executable_evidence)
                stream.flush(); os.fsync(stream.fileno())
            with destination.open('rb') as stream:
                result = hash_stream(stream, maximum, checkpoint)
            success = True
            return result | {'changed_files': changed, 'payload_size': payload_size, 'runtime_version': release_version}
    except (OSError, GameLibraryPathError) as error:
        raise PatchError('filesystem_error') from error
    finally:
        if created and not success:
            destination.unlink(missing_ok=True)


def _readme(manifest, notices):
    require(type(notices) is bytes and 0 < len(notices) <= 2 * 1024**2, 'runtime_unavailable')
    heading = ('LICENCJE I INFORMACJE O KOMPONENTACH' if language(manifest.get('locale')) == 'pl'
               else 'LICENSES AND THIRD-PARTY NOTICES')
    return (readme(manifest).rstrip() + b'\n\n' + source_instructions(manifest.get('locale'))
            + ('\n' + '=' * 72 + '\n' + heading + '\n\n').encode('utf-8') + notices)
