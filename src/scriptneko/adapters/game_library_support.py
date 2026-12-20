"""Metadata-only lookup of shipped profiles on any supported store."""

# Build-time supplemental codec requirements used by build_folder_discovery.py.
# This legacy table is not an installation match or a runtime activation list.
STEAM_SUPPORT = {
    '1129190': ('vn_our_life_shell', 'vn_renpy_container', 'profile_our_life_graphics'),
    '1148760': ('vn_unity_container', 'vn_exoscript', 'profile_exocolonist_en'),
    '1158850': ('vn_gaa_chronicles', 'vn_mt_gmd', 'profile_gaa_chronicles'),
    '1162560': ('vn_nknoevl_extra', 'vn_ponscripter', 'profile_ciconia_phase1_localization'),
    '1200720': ('vn_bgi', 'profile_making_lovers_localization'),
    '1201270': ('vn_unity_container', 'profile_unbound_en'),
    '1221250': ('vn_unity_container', 'profile_norco_en_locale'),
    '1238730': ('vn_innocent_grey', 'profile_flowers_automne_localization'),
    '1277940': ('vn_unity_container', 'profile_kinkoi_graphics'),
    '1340480': ('vn_cosmic_wheel', 'profile_cosmic_wheel_english'),
    '1372300': ('vn_cri_iwaihime', 'profile_iwaihime'),
    '1392820': ('vn_renpy_container', 'profile_milk_inside_graphics'),
    '1394930': ('vn_tyrano_electron', 'profile_mamiya_localization'),
    '1414250': ('vn_unity_container', 'profile_corpse_factory'),
    '1443200': ('vn_renpy_container', 'profile_class09_1443200'),
    '1460490': ('vn_majikoi', 'vn_nexas', 'vn_renpy_container', 'profile_majikoi_steam'),
    '1496180': ('vn_renpy_container', 'profile_renpy_1496180'),
    '1504500': ('vn_unity_container', 'profile_opus_starsong_graphics'),
    '1540220': ('vn_bgi', 'vn_sugar_cbg', 'vn_sugar_text', 'profile_sugar_expanded'),
    '1574270': ('vn_sfl', 'profile_sfl_english'),
    '1604000': ('vn_renpy_container', 'profile_milk_outside_a_bag_localization'),
    '1608290': ('vn_unity_container', 'vn_gnosia_tables', 'profile_gnosia_tables'),
    '1609230': ('vn_renpy_container', 'vn_scarlet_wide', 'profile_scarlet_authored'),
    '1663220': ('vn_unity_container', 'vn_coffee2_localization', 'profile_coffee_talk2_localization'),
    '1680000': ('vn_reallive', 'profile_rewrite_plus_graphics'),
    '1688580': ('vn_renpy_container', 'profile_renpy_1688580'),
    '1708110': ('vn_renpy_container', 'vn_renpy_fresh', 'profile_renpy_1708110'),
    '1764390': ('vn_renpy_container', 'profile_renpy_1764390'),
    '1769320': ('vn_renpy_container', 'vn_renpy_fresh', 'profile_renpy_1769320'),
    '1815970': ('vn_ley_rank', 'vn_ponscripter', 'vn_softpal', 'profile_ley_line_1815970'),
    '1875950': ('vn_renpy_container', 'profile_renpy_1875950'),
    '1921560': ('vn_flowers_msk', 'vn_innocent_grey', 'profile_flowers_hiver_localization'),
    '1989270': ('vn_renpy_container', 'vn_slay_gif', 'vn_slay_princess_atlas', 'profile_slay_english_gif'),
    '206440': ('vn_moon_locale', 'profile_moon_locales'),
    '2067780': ('vn_yttd_mv', 'profile_yttd_ja'),
    '2076140': ('vn_unity_container', 'vn_tavern_talk', 'profile_tavern_talk'),
    '2106840': ('vn_unity_container', 'vn_paranormasight_stream', 'profile_paranormasight_stream'),
    '211340': ('vn_renpy_container', 'profile_renpy_211340'),
    '2138010': ('vn_ley_rank', 'vn_ponscripter', 'vn_softpal', 'profile_ley_line_2138010'),
    '2206340': ('vn_unity_container', 'profile_aokana_extra2_graphics'),
    '2249450': ('vn_butterfly_pak', 'vn_luca', 'profile_butterfly_native'),
    '2314820': ('vn_unity_container', 'vn_hihiru_pack', 'vn_verified_ress', 'profile_hihiru_pair'),
    '2318310': ('vn_renpy_container', 'profile_class09_2318310'),
    '2401970': ('vn_unity_container', 'profile_ace_attorney_investigations_graphics'),
    '2415010': ('vn_renpy_container', 'profile_renpy_2415010'),
    '251990': ('vn_renpy_container', 'profile_renpy_251990'),
    '2591380': ('vn_fvp_plain', 'vn_iro_tlg', 'vn_iroseka_native', 'vn_kirikiri', 'profile_iroseka_layers'),
    '2593370': ('vn_unity_container', 'vn_hungry_lamb', 'profile_hungry_lamb_english'),
    '2614070': ('vn_artemis_pf6_plain', 'profile_nukitashi2_pf6'),
    '264380': ('vn_narcissu_native', 'vn_nknoevl_extra', 'vn_ponscripter', 'profile_narcissu_voices_en'),
    '2656690': ('vn_renpy_container', 'profile_sona_nyl_graphics'),
    '2701440': ('vn_unity_container', 'profile_mermaid_native'),
    '2752180': ('vn_unity_container', 'vn_nosleep_avc_capture', 'vn_nosleep_msgpack', 'profile_nosleep_english_ui'),
    '2757330': ('vn_renpy_container', 'profile_class09_2757330'),
    '2795270': ('vn_unity_container', 'vn_everlasting_flowers', 'profile_everlasting_flowers'),
    '2873080': ('vn_unity_container', 'vn_noexist', 'profile_noexist'),
    '2983250': ('vn_luca', 'profile_air_steam'),
    '3014080': ('vn_unity_container', 'vn_hundred_art', 'vn_hundred_line', 'profile_hundred_line_en'),
    '3094010': ('vn_artemis_pf6_plain', 'profile_henpri_pf6'),
    '3101040': ('vn_unity_container', 'vn_manosaba', 'profile_manosaba'),
    '311240': ('vn_unity_container', 'vn_zero_escape_cfsi', 'profile_zero_time_dilemma'),
    '324160': ('vn_reallive', 'profile_clannad_graphics'),
    '326480': ('vn_advhd_plain', 'profile_imhhw_layered'),
    '3344960': ('vn_unity_container', 'vn_natsume', 'profile_natsume'),
    '3375780': ('vn_falcom_trails', 'profile_trails_sky_1st'),
    '337930': ('vn_nameless', 'profile_nameless_english'),
    '3418570': ('vn_luca', 'vn_summer_rb_locale_stills', 'profile_summer_rb_ordinal'),
    '402620': ('vn_renpy_container', 'profile_kindred_spirits_graphics'),
    '406550': ('vn_ponscripter', 'profile_umineko_questions'),
    '413410': ('vn_agar', 'vn_agar_dr1', 'profile_danganronpa1_combined'),
    '413420': ('vn_agar', 'vn_agar_dr2', 'profile_danganronpa2_expanded'),
    '421660': ('vn_reallive', 'profile_harmonia_graphics'),
    '438130': ('vn_cri_root_double', 'vn_yeti_regista', 'vn_yeti_regista_complete_text', 'vn_yeti_regista_inline_text', 'vn_yeti_regista_rare_actors', 'vn_yeti_regista_voice86', 'profile_root_double_native'),
    '447530': ('vn_gamemaker', 'vn_va11_locales', 'profile_va11_locales'),
    '4483830': ('vn_unity_container', 'vn_tempest', 'vn_tempest_en', 'vn_verified_ress', 'profile_tempest_en'),
    '452440': ('vn_innocent_grey', 'profile_flowers_printemps_localization'),
    '462990': ('vn_reallive', 'profile_tomoyo_after_graphics'),
    '485040': ('vn_hypack_local', 'profile_nurse_love_addiction_en'),
    '499910': ('vn_renpy_container', 'profile_shinrai_localization'),
    '567640': ('vn_drv3', 'profile_danganronpa3_base'),
    '568770': ('vn_cinderella_shell_icons', 'vn_renpy_container', 'profile_cinderella_localization'),
    '571880': ('vn_renpy_container', 'profile_renpy_571880'),
    '583090': ('vn_unity_container', 'vn_kirikiri', 'profile_seabed_sample'),
    '623080': ('vn_reallive', 'profile_planetarian_hd_es_graphics'),
    '629650': ('vn_hypack_local', 'profile_symphonic_rain_complete_en'),
    '632710': ('vn_exhibit_clear', 'profile_exhibit_wh_clear'),
    '635940': ('vn_luca', 'profile_little_busters_en'),
    '658620': ('vn_bgi', 'vn_wonderful_bgra_preview', 'profile_wonderful_everyday_steam'),
    '675240': ('vn_nknoevl_extra', 'vn_renpy_container', 'profile_shining_song_starnova_graphics'),
    '698780': ('vn_renpy_container', 'profile_ddlc_characters'),
    '741140': ('vn_nexas', 'vn_nexas_baldr_fnt', 'vn_nexas_baldr_rows', 'profile_baldr_sky'),
    '745960': ('vn_advhd_plain', 'profile_a_sky_full_of_stars_graphics'),
    '751450': ('vn_nana_named', 'vn_silky_nana', 'profile_nanairo_named'),
    '812560': ('vn_advhd_plain', 'profile_cross_channel_graphics'),
    '822760': ('vn_bgi', 'profile_fureraba_localization'),
    '825630': ('vn_mages_container', 'vn_mages_sc3', 'profile_steins_gate0_graphics'),
    '844660': ('vn_renpy_container', 'profile_renpy_844660'),
    '857450': ('vn_island_settings', 'profile_island_settings'),
    '858940': ('vn_innocent_grey', 'profile_flowers_ete_localization'),
    '910630': ('vn_renpy_container', 'profile_arcade_spirits_localization'),
    '912450': ('vn_yuno_clear', 'profile_yuno_clear'),
    '914800': ('vn_unity_container', 'vn_coffee2_localization', 'profile_coffee_talk_localization'),
    '970570': ('vn_falcom_trails', 'vn_mages_container', 'vn_mages_sc3', 'profile_chaos_child_stock_en'),
    '977460': ('vn_prison', 'vn_renpy_container', 'profile_steam_prison_en'),
    '980830': ('vn_death_mark_exgr', 'profile_death_mark_pc'),
}


def published_anchors(runtime):
    from .folder_discovery import anchors
    manager = getattr(runtime, 'plugins', None)
    if not manager:
        return {}
    return {item['profile_id']: item['anchor'].casefold() for item in anchors(manager)['items']}


def matching_bundles(runtime, inventory, check):
    """Resolve inert profile metadata only when the installation has its anchor."""
    from .folder_discovery import bundled_profiles
    by_id = published_anchors(runtime)
    remaining = set(by_id.values())
    if not remaining:
        return {}
    for name in inventory:
        check()
        parts = name.split('/')
        for offset in range(len(parts)):
            remaining.discard('/'.join(parts[offset:]).casefold())
        if not remaining:
            break
    ids = [pid for pid, anchor in by_id.items() if anchor not in remaining]
    if not ids:
        return {}
    check()
    profiles = bundled_profiles(runtime.plugins, ids, check=check)
    check()
    return {profile.profile_id: profile for profile in profiles}
