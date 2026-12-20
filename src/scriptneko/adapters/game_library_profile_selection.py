"""Resolve explicitly superseded matches without changing saved recipes."""

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.catalog import ProfileCatalogError, read_profile_catalog


from .wee1_mp4_contract import DEFAULT as wee1_base, PROFILE as wee1_prepared, SLOTS as wee1_slots
from .wee2_mp4_contract import DEFAULT as wee2_base, PROFILE as wee2_prepared, SLOTS as wee2_slots
from . import seabed_ending_mp4, edo_logo_release
from . import psychedelica_ending_media
from . import ztd_opening_slots
from .game_patch_lunaria_openings import (
    CREDIT_MOTION_PROFILE as lunaria_credit_motion, CREDIT_PROFILE as lunaria_credits,
    DEFAULT as lunaria_default, PROFILE as lunaria_openings, UNIFIED_OPENINGS_PROFILE as lunaria_unified,
    SIX_OPENING_WINDOWS_PROFILE as lunaria_six_windows,
)
from .lunaria_opening_webm import OPENINGS as lunaria_opening_sources


def declared_successor(catalog, prior, plugin, validated):
    """Return a direct successor only when its entire declared chain is valid."""
    pending = set()
    current = prior
    while current not in validated:
        if current in pending:
            valid = False
            break
        pending.add(current)
        edge = catalog[current].get('superseded_for_detection_by')
        if edge is None:
            valid = True
            break
        identity = edge['profile_id']
        target = catalog.get(identity)
        if identity.partition(':')[0] != plugin or target is None or target['version'] != edge['version']:
            valid = False
            break
        current = identity
    else:
        valid = validated[current]
    validated.update(dict.fromkeys(pending,valid))
    edge = catalog[prior].get('superseded_for_detection_by')
    return (edge['profile_id'],edge['version']) if valid and edge else None


def superseded_selections(matches, plugin_records):
    """Return IDs superseded by a confirmed source superset at the same root.

    Matches contain only the fingerprinted candidates in this detection. The
    catalog links exact versions within one plugin. Unavailable or invalid
    declarations leave the legacy candidate in the result.
    """
    by_identity = {}
    for selection, candidate in matches.items():
        identity, version, _root, _pins = candidate
        by_identity.setdefault((identity, version), []).append(selection)

    identity_counts = {}
    for identity, _version in by_identity:
        plugin = identity.partition(':')[0]
        identity_counts[plugin] = identity_counts.get(plugin, 0) + 1

    suppressed = set()
    for plugin, count in identity_counts.items():
        if count < 2:
            continue
        record = plugin_records.get(plugin)
        if record is None or 'game_profile_catalog' not in record['manifest']:
            continue
        try:
            catalog = read_profile_catalog(record) or {}
        except ProfileCatalogError:
            continue
        validated = {}
        for prior, header in catalog.items():
            if prior.partition(':')[0] != plugin:
                continue
            successor = declared_successor(catalog, prior, plugin, validated)
            if successor is None:
                continue
            eligible = by_identity.get(successor, ())
            for old in by_identity.get((prior, header['version']), ()):
                _, _, old_root, old_pins = matches[old]
                if (prior, header['version']) == ('profile_making_lovers_localization:windows-steam-1200720-cbg1-and-literals-v1', '1.4.0') and successor == ('profile_making_lovers_localization:windows-steam-1200720-paired-glyphs-v1', '1.9.0'):
                    # The selector and system program must also match this exact edition.
                    from hashlib import sha256
                    prefix = old_root.casefold() + '/' if old_root else ''
                    required = old_pins | {(prefix + 'sysprg.arc', '5a409b0f8fedae4c7beb273db39413d1e81c6c04e7bfdb69707f30bccd07565e'),
                                            (prefix + 'archive/data01200.arc', 'f25a776e0dcb51f72843eb1e4c76a13bf9537d6aad49a1c97278007102b988e0')}
                    if len(old_pins) == 30 and len(required) == 32 and all(path.startswith(prefix) for path, _ in required):
                        names = tuple(sorted((path[len(prefix):], pin) for path, pin in required))
                        if (sha256(repr(names).encode()).hexdigest() == '17451d5c606c1a4fd8305ac10e6082ee3e4d6a5c0be5542c188dc2bbd86449e1'
                                and any(matches[new][2] == old_root and matches[new][3] == required for new in eligible)):
                            suppressed.add(old)
                    continue
                ending = psychedelica_ending_media.slot({'profile_id': prior, 'version': header['version']})
                if ending is not None:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extra = (prefix + ending['name'].casefold(), ending['stock_sha256'])
                    if successor[1] == '2.0.0' and extra in old_pins and any(
                            matches[new][2] == old_root and old_pins - {extra} == matches[new][3]
                            for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_sekimeiya_tips:windows-steam-1432500-en-lossless-jpeg-displays-and-devbook', '1.12.0') and successor == ('profile_sekimeiya_tips:windows-steam-1432500-en-localized-choice-captions', '1.9.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    proof_files = (('lib/windows-x86_64/librenpython.dll', '5460aa3e3e298ea9f7f47f3545c0faedb74d6463df36286426e4c1f7122997ff'), ('lib/windows-x86_64/libpython2.7.dll', '069f6cf64e8651db47d4a75953e2d7e49a59559ba207d1597fe591255baf1dc8'), ('renpy/display/pgrender.pyo', 'cae8fc8c4a065fe9f093204bce9fa10b8a664d1edef95ba0c4d21f3e6dd5a7cd'), ('renpy/display/im.pyo', '84f6e2029ac80241b39097ae4e3d680f0237da8a139a7639ecc6d8e6c32703b6'), ('renpy/loader.pyo', '932b3f00dddecf63a32ece3d1a0158524e3f914cdff7f89ced93e37b7143d03e'), ('renpy/vc_version.pyo', '2ad3112e9bea0c4c83c9e0b0abcb2c471bfde358f50e3155300da54f35ba46fb'), ('developmentbook.pdf', '6f71892deb90122e0df0e45eb73fd1b814e26324c663f168fc7bbfeb48f9afb1'))
                    extras = {(prefix + name, pin) for name, pin in proof_files}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extras for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == edo_logo_release.OPTION and successor == edo_logo_release.DEFAULT:
                    if any(matches[new][2] == old_root and edo_logo_release.same_root_addition(
                            old_root, matches[new][3], old_pins) for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == wee1_prepared and successor == wee1_base:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    movie_inputs = {(prefix + name.casefold(), slot.pin) for name,slot in wee1_slots.items()}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | movie_inputs
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == wee2_prepared and successor == wee2_base:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    movie_inputs = {(prefix + name.casefold(), slot.pin) for name,slot in wee2_slots.items()}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | movie_inputs
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == seabed_ending_mp4.PROFILE and successor == seabed_ending_mp4.DEFAULT:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    movie = {(prefix + seabed_ending_mp4.ENDING.casefold(), seabed_ending_mp4.PIN)}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | movie for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ztd_opening_slots.PROFILE and successor == ztd_opening_slots.DEFAULT:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    opening = {(prefix + row['name'].casefold(), row['sha256']) for row in ztd_opening_slots.catalogue().values()}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | opening for new in eligible):
                        suppressed.add(old)
                    continue
                seven_shell = ((prior, header['version']) == ('profile_seven_days_en:local-exact-english-with-windows-shell-icon', '1.7.9')
                               and successor == ('profile_seven_days_en:local-exact-english-speaker-captions-and-movie-carrier', '1.7.8'))
                if seven_shell:
                    extra = {('seven days.exe', '4f43942b559b08fffe72b1e24e486f5329e656c055def8362529243f75341164')}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                optional_launcher = ((prior, header['version']) in (('profile_nosleep_native_assets:en-native-linked-launcher-v4', '1.4.0'), ('profile_nosleep_native_assets:en-native-linked-launcher-display-v5', '1.5.0'))
                                     and successor == ('profile_nosleep_native_assets:en-native-linked-avc-v3', '1.3.0'))
                if optional_launcher:
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extras = {(prefix + name, pin) for name, pin in (('launcher.exe', '3c1bb32fa429862187056d8d627335beef9d52a614764b7c74c9e051cd2e8a5d'), ('nosleepforkanamedate.exe', '7623486dab20ff6b65a1d47319cd4f16a0860e31bfcfa78d8d903358318dbfa6'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extras
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) in (lunaria_openings, lunaria_credits, lunaria_credit_motion, lunaria_unified, lunaria_six_windows) and successor == lunaria_default:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    opening_pins = {(prefix + name.casefold(), pin) for name, (pin, _, _) in lunaria_opening_sources.items()}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | opening_pins
                           for new in eligible):
                        suppressed.add(old)
                    continue
                lunaria_boot = ((prior, header['version']) == ('profile_lunaria:windows-local-native-authored-boot-en-v5', '1.5.0')
                                and successor == ('profile_lunaria:windows-local-native-authored-en-mvt-v4', '1.4.0'))
                if lunaria_boot:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    name, pin = ('lunaria.exe', '9743e6ac7713bdac04e4fd0b23e3352a972782e4bdc38ff0b72ee69922e529ce')
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | {(prefix + name, pin)}
                           for new in eligible):
                        suppressed.add(old)
                    continue
                ciconia_icons = ((prior, header['version']) == ('profile_ciconia_phase1_localization:cross-platform-launcher-icons', '1.7.0')
                                 and successor == ('profile_ciconia_phase1_localization:four-source-bilingual-continuation-speakers-fixed-slot-mpeg-v7', '1.6.0'))
                if ciconia_icons:
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extras = {(prefix + name, pin) for name, pin in (('ciconia_phase1.exe', 'c9024dec9a974ad178a1d0ef0d6d8e5f42840a874bfb4841b5e3990911146092'), ('ciconiaphase1.app/contents/resources/icon.icns', '40e37ece2f4031f57d49b538942643b1d12c6c076cc24de86b1c72bcce024961'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extras
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) == ('profile_trails_sky_1st:steam-windows-26315989-en-prepared-webm', '1.1.0') and successor == ('profile_trails_sky_1st:steam-windows-26315989-en', '1.0.0'):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extra = {(prefix + name, pin) for name, pin in (('pac/steam/movie.pac', '4087144aa6fefd48bedd71032b96e1ef63c8d5fa573f7cd2e65fd339736f0fc2'), ('pac/steam/movie_en.pac', 'c364631fd9e0be3e628124a5ea9ba2b709580104adbcf3de9498f1d8c31e12d8'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) in (('profile_rose_guns_days_s2_graphics:steam-4514210-scene-ui-ja', '1.3.0'), ('profile_rose_guns_days_s2_graphics:steam-4514210-scene-ui-zh-cn', '1.3.0'), ('profile_rose_guns_days_s2_graphics:steam-4514210-scene-ui-zh-tw', '1.3.0')) and successor == ('profile_rose_guns_days_s2_graphics:local-exact-raster-v1', '1.1.0'):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extra = {(prefix + name, pin) for name, pin in (('rosegunsdays2_data/globalgamemanagers.assets', 'd25e02c7d1491f7f6998de22569965321c7ad40c2fa177152f9aac4a3132e754'), ('rosegunsdays2_data/level0', '2467aa815c22bd807e4b36c9df8048f12c71e4ac6e16b1a6e6a8411e113f64ff'), ('rosegunsdays2_data/managed/nscriptengine.dll', '06dceca81fd098a039cc29619303708358758612e19ed80b95495ebbd1d71c24'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_tokyo_dark_combined:en-windows-credit-video-v9', '1.8.0') and successor == ('profile_tokyo_dark_combined:en-windows-tv-choice-v7', '1.6.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extras = {(prefix + name, digest) for name, digest in (('package.nw/finalcredits6.webm', 'c3a9297ba49f14134af8385267532dfed62db89dfc10dd59419a76f7eb222474'), ('package.nw/tempcredits2.webm', '10f10a72402dd329ac8afb82c55dd13f66d70c8a83be145086e529250304b21b'), ('package.nw/logomixsound.webm', '393300da0deea4ac7b6d074dd4171aa829416683dc9b5f90e63ce8d16834ab22'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extras
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) in (('profile_will_names_en:windows-native-five-prepared-caption-groups-v2', '1.1.0'), ('profile_will_names_en:windows-native-two-staff-a-caption-groups', '1.2.0')) and successor == ('profile_will_names_en:windows-native-v1', '1.0.0'):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    will_movies = {(prefix + name, pin) for name, pin in (('will_data/streamingassets/data/opening.mp4', '4a1656bcd3f3c3a9f58d2d4a263a7b505a94cd33141e6c62df03c3b4cfc2da14'), ('will_data/streamingassets/data/opening_en.mp4', '3401d983ed0fac13dcd8d1578ee8b0c573e803c23809ebf98b70d63f33e45ccb'), ('will_data/streamingassets/data/opening_jp.mp4', 'c9934731a29b437a7f1976326259c75a845cb244dfd48515e1f034c09beb7681'), ('will_data/streamingassets/data/staff_a.mp4', '7c27f46a643b46f6a767de24e41d5a02e473b322eb294392ac059725f0484748'), ('will_data/streamingassets/data/staff_b.mp4', '3260b8696ba6a32de4b9d87c825cbaebc15b743e41b37254039176a714619bc7'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | will_movies
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) == ('profile_loopers:windows-1811500-en-loose-openings-v5', '1.4.0') and successor == ('profile_loopers:windows-1811500-en-atlases-prepared-mvt-v4', '1.3.0'):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extra = {(prefix + name, pin) for name, pin in (('files/movie/1stop.webm', '4ef7200c5e6f7dd53743597f069a73e9c71e0abedd188855ee030c8059c544cc'), ('files/movie/2ndop.webm', '80498b931e1af6b957ff85a334470f5afe3ab71e19dce85dbce4b6c062c828e4'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) == ('profile_rose_guns_days_s2_graphics:steam-4514210-scene-ui-en-textures', '1.5.0') and successor == ('profile_rose_guns_days_s2_graphics:local-exact-raster-v1', '1.1.0'):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extra = {(prefix + name, pin) for name, pin in (('rosegunsdays2_data/globalgamemanagers.assets', 'd25e02c7d1491f7f6998de22569965321c7ad40c2fa177152f9aac4a3132e754'), ('rosegunsdays2_data/globalgamemanagers.assets.ress', '39dd38fcd8dd95d41d6d55fe16a448d29fe2c31d9a162c825c24c6d99a893d7a'), ('rosegunsdays2_data/level0', '2467aa815c22bd807e4b36c9df8048f12c71e4ac6e16b1a6e6a8411e113f64ff'), ('rosegunsdays2_data/managed/nscriptengine.dll', '06dceca81fd098a039cc29619303708358758612e19ed80b95495ebbd1d71c24'), ('rosegunsdays2_data/resources.assets', '10f773fb4abc9ebee7f44d71d4188e474a7d371658968232d94b68ed6941ff3b'), ('rosegunsdays2_data/resources.assets.ress', '9a57b1b30c0847e8e65c29961c04360c216f4b99c22f64017be9fe07cb83a53f'), ('rosegunsdays2_data/sharedassets0.assets', '90fabc3fcc65229e94887808c541cf8d9677735003ca76cc099e0b879cde070f'), ('rosegunsdays2_data/sharedassets0.assets.ress', '66855618bc2481b7cc87044830c75551cbdf281ededcc99a36a0442f5b273ed1'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if header['version'] == '1.3.0' and successor[1] == '1.1.0':
                    raging_loop_movies = {'profile_raging_loop_combined:steam-windows-648100-4422698-en-mixed-hdr-reflection': ('profile_raging_loop_combined:steam-windows-648100-4422698-en-mixed-v1', (('ragingloop_data/streamingassets/en/movies/ed.mp4', 'c2cfd123f94ecac70744a0110ac3467e9933cc83eee30c6067cf006a6f215ceb'), ('ragingloop_data/streamingassets/en/movies/op.mp4', '64f15107db366451ed8f8ee6f68d646f76d1473225144b69717e8a17b918a937'), ('ragingloop_data/streamingassets/en/movies/loop.mp4', '6f78242b8876c9491a300d3e30faee41007a4d71f03c19f9673a82d1b14b3751'), ('ragingloop_data/level1', 'df962faedde486c4bca5b5a1c9d15490740c13bcec6c4e4b6fd1327049f6bc36'), ('ragingloop_data/level1.ress', '5da9c56e0e70b38e558e0e824366fbecf1a9f58cc0bc4f89bb8353cf7116a71e'))), 'profile_raging_loop_combined:steam-windows-648100-4422698-ja-mixed-hdr-reflection': ('profile_raging_loop_combined:steam-windows-648100-4422698-ja-mixed-v1', (('ragingloop_data/streamingassets/movies/ed.mp4', 'ea3757733c094f15e19e4b4a45c870e5789b347807efef0e308b05f118091a1e'), ('ragingloop_data/streamingassets/movies/op.mp4', '443ca4c7b51a10034a9e4e8079cdcbcdd4dd1b2a60c461553f307069abd1aa25'), ('ragingloop_data/level1', 'df962faedde486c4bca5b5a1c9d15490740c13bcec6c4e4b6fd1327049f6bc36'), ('ragingloop_data/level1.ress', '5da9c56e0e70b38e558e0e824366fbecf1a9f58cc0bc4f89bb8353cf7116a71e')))}.get(prior)
                    if raging_loop_movies is not None and successor[0] == raging_loop_movies[0]:
                        prefix = old_root.casefold() + '/' if old_root else ''
                        extra = {(prefix + name,digest) for name,digest in raging_loop_movies[1]}
                        if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                               for new in eligible):
                            suppressed.add(old)
                        continue
                if (prior, header['version']) == ('profile_slay_princess_localization:windows-polish-gallery-local-fallbacks-and-prepared-fonts', '1.8.0') and successor == ('profile_slay_princess_localization:windows-english-rpyc-raster-v1-wide-atlas', '1.1.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    font_sources = {(prefix + name, pin) for name, pin in (
                        ('game/gui/fonts/eastseadokdo-regular.ttf', '0ef905eb6995c8ce7b39e6c89b59eaf41f558c3996eb16d2c883972baa07437b'),
                        ('game/gui/fonts/kelmscottromannf.ttf', '5d10a7e7b89c6269ca062726167757bb1ead0ae1706ac0aa7c7d745823d0675d'),
                    )}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | font_sources
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_wonderful_everyday_steam:steam-base-658620-exact-mixed-sprite-alpha', '1.2.0') and successor == ('profile_wonderful_everyday_steam:steam-base-658620-chapter1-all-dsc1-padded-alpha', '1.1.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extra = {(prefix + 'data02920.arc', '8ee43a06b09b7c6563177e673cfba91c4127ebc99956454c0b9afc080a2f6721')}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) in (('profile_wonderful_everyday_steam:steam-base-658620-chapter1-bgr24-previews', '1.2.0'), ('profile_wonderful_everyday_steam:steam-base-658620-chapter1-bgr24-and-gray8-previews', '1.3.0')) and successor == ('profile_wonderful_everyday_steam:steam-base-658620-chapter1-all-dsc1-padded-alpha', '1.1.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extra = {(prefix + name, pin) for name, pin in (
                        ('data02910.arc', '7281496a32901dc3e87e8082c5ee667e5f833ca82961a4557e42ae18819df098'),
                        ('data02930.arc', '234834ce15a1cd94e2dafe5d795c4646d53bdf96de5f2245b931258f797de430'),
                        ('data02940.arc', '230acddf092f5c1aaeb66d9b36c6274fea15c86a664b7b4c8b9a9e196e516cc1'),
                        ('data02996.arc', 'd26ef058137a1bd1d030d11e5d1b1180e8165a06f4bdbe5c393ac582388260f0'),
                        ('data02999.arc', '89cb6ea0cf5f66001f39663a20d259ea59d0ac5f7412ec8771fc24fcfb621e7b'),
                    )}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_wonderful_everyday_steam:steam-base-658620-opaque-bgra-rgb-preview', '1.3.0') and successor == ('profile_wonderful_everyday_steam:steam-base-658620-chapter1-all-dsc1-padded-alpha', '1.1.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extras = {(prefix + name,pin) for name,pin in (('data02920.arc', '8ee43a06b09b7c6563177e673cfba91c4127ebc99956454c0b9afc080a2f6721'), ('data02996.arc', 'd26ef058137a1bd1d030d11e5d1b1180e8165a06f4bdbe5c393ac582388260f0'), ('data02999.arc', '89cb6ea0cf5f66001f39663a20d259ea59d0ac5f7412ec8771fc24fcfb621e7b'))}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extras
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_rose_guns_days_s2_shared_script:steam-4514210-en-missions-and-prepared-openings', '1.8.0') and successor == ('profile_rose_guns_days_s2_shared_script:steam-4514210-en-prepared-baseline-openings', '1.7.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    mission = {(prefix + 'rgd/script/compiled/_mission.nsp', '5d4711354d814578345638601e7410f6af342d74699f72327930213e40241527')}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | mission
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_summer_pockets_rb_cinema:steam-regional-prepared-credits-22108909', '1.11.0') and successor == ('profile_summer_pockets_rb_cinema:steam-english-prepared-credits-22108909', '1.10.0'):
                    from .summer_rb_cinema import catalogue, regional_catalogue
                    prefix = old_root.casefold() + '/' if old_root else ''
                    def cinema_pins(slots):
                        return {(prefix + row['destination'].casefold(),row['stock_sha256']) for row in slots.values()}
                    regional_pins, english_pins = cinema_pins(regional_catalogue()), cinema_pins(catalogue())
                    if regional_pins <= old_pins and any(
                        matches[new][2] == old_root and english_pins <= matches[new][3]
                        and old_pins - regional_pins == matches[new][3] - english_pins for new in eligible
                    ):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) in (('vn_dal_segno_base_crm:en-native-paired-mpeg-opening-qa', '1.6.0'), ('vn_dal_segno_base_crm:en-native-prepared-mpeg-title-windows', '1.7.0')) and successor == ('vn_dal_segno_base_crm:en-native-shared-base-sprites', '1.5.0'):
                    from .dal_segno_prepared import MOVIES, SCOPE
                    prefix = old_root.casefold() + '/' if old_root else ''
                    movie_extra = {(prefix + (MOVIES + name).casefold(), row['sha256'])
                                   for name, row in SCOPE.items()}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | movie_extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) == ('profile_da_capo_3_r:windows-steam-en-circus-and-shot008-prepared-avc', '1.7.0') and successor == ('profile_da_capo_3_r:windows-steam-en-circus-and-eleven-prepared-avc', '1.6.0'):
                    from .game_patch_dacapo3r_movies import PATH, SHOT008, catalogue
                    prefix = old_root.casefold() + "/" if old_root else ""
                    film = 'shot008_1.mp4'
                    extra = {(prefix + (PATH + "/" + film).casefold(), catalogue(SHOT008)[film]["source_sha256"])}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) == ('profile_da_capo_3_r:windows-steam-en-circus-and-alphabet-graphics', '1.8.0') and successor == ('profile_da_capo_3_r:windows-steam-en-circus-and-shot008-prepared-avc', '1.7.0'):
                    from .game_patch_dacapo3r_movies import ALPHABET_GROUPS, PATH, catalogue
                    prefix = old_root.casefold() + "/" if old_root else ""
                    films = ('shot001_2.mp4', 'shot003all.mp4', 'shot007_1.mp4')
                    slots = catalogue(ALPHABET_GROUPS)
                    extra = {(prefix + (PATH + "/" + name).casefold(), slots[name]["source_sha256"]) for name in films}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | extra
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) in (('profile_da_capo_3_r:windows-steam-en-circus-startup-and-menu', '1.9.0'), ('profile_da_capo_3_r:windows-steam-en-circus-startup-with-polish-font', '1.10.0')) and successor == (
                        'profile_da_capo_3_r:windows-steam-en-circus-dialogue-graphics-v3', '1.2.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    startup = {(prefix + 'dc3_data/level0', 'c6f746e1bc1861253dd92230b811f14f08b6815e66a7adfcafe5754346cbd344')}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | startup for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_norco_en_locale:windows-local-english-optional-transition-caption', '1.8.2') and successor == ('profile_norco_en_locale:windows-local-english-exact-room-roles-v1', '1.5.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    known = {(prefix + name, pin) for name, pin in (
                        ('norco_data/level19', '8d12b049dbd8af1e66f217953faa332454b9c5ed80c1e3f49577b3468a530e53'),
                        ('norco_data/streamingassets/saveicon.png', 'f21f2b32416fc74adac096ef04b64481b86785c1ebe21da460d02cd96b200f52'),
                        ('norco_data/level129', '58f6324295243698f09794310c9feccc611df508d47de6e4798f4b024634535a'),
                    )}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | known
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_norco_en_locale:windows-local-english-with-save-logo-and-authored-credit-roles', '1.8.1') and successor == ('profile_norco_en_locale:windows-local-english-exact-room-roles-v1', '1.5.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    known = {(prefix + name, pin) for name, pin in (
                        ('norco_data/level19', '8d12b049dbd8af1e66f217953faa332454b9c5ed80c1e3f49577b3468a530e53'),
                        ('norco_data/streamingassets/saveicon.png', 'f21f2b32416fc74adac096ef04b64481b86785c1ebe21da460d02cd96b200f52'),
                    )}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | known
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_norco_en_locale:windows-local-english-reviewed-text-and-loose-logo', '1.7.0') and successor == ('profile_norco_en_locale:windows-local-english-exact-room-roles-v1', '1.5.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    known = {(prefix + 'norco_data/streamingassets/saveicon.png','f21f2b32416fc74adac096ef04b64481b86785c1ebe21da460d02cd96b200f52')}
                    if any(matches[new][2] == old_root and old_pins == matches[new][3] | known
                           for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_fureraba_localization:windows-steam-822760-native-menu-and-story-choices', '1.14.0') and successor == ('profile_fureraba_localization:windows-steam-822760-strict-line-feed-v1', '1.4.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extra = (prefix + 'archive/data01210.arc', '5b45ec1452b9afc41a29792f0af57afe1d2f047cea2172af96e00d054603137a')
                    if extra in old_pins and any(
                            matches[new][2] == old_root and old_pins - {extra} <= matches[new][3]
                            for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header["version"]) in (
                        ('profile_fureraba_localization:windows-steam-822760-prepared-music-credit', '1.12.0'),
                        ('profile_fureraba_localization:windows-steam-822760-prepared-three-opening-captions', '1.16.0'),
                        ('profile_fureraba_localization:windows-steam-822760-prepared-initial-title-and-three-captions', '1.18.0')):
                    prefix = old_root.casefold() + "/" if old_root else ""
                    extra = (prefix + 'archive/data02900.arc', '49654cfb066326d6967500ae768bf507ed9573ee53c4cef4ea5842ed2b303f6e')
                    if extra in old_pins and len(old_pins) == 3 and any(
                            matches[new][2] == old_root and old_pins - {extra} <= matches[new][3]
                            for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_fureraba_localization:windows-steam-822760-static-en-and-window-caption', '1.19.0') and successor == ('profile_fureraba_localization:windows-steam-822760-strict-line-feed-v1', '1.4.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extras = {
                        (prefix + 'archive/data01200.arc', 'a410bd5afce9884a380e2e6dc35cfefb794da1eec2594ae8e1c13ca1ca8df69a'),
                        (prefix + 'archive/data01210.arc', '5b45ec1452b9afc41a29792f0af57afe1d2f047cea2172af96e00d054603137a'),
                        (prefix + 'archive/data01300.arc', '6b67dd8c09616e58cec08cf3e99c02321232779d315a4f35555be08c18658aa2'),
                    }
                    if extras <= old_pins and any(matches[new][2] == old_root and
                            old_pins - extras == matches[new][3] for new in eligible):
                        suppressed.add(old)
                    continue
                if ((prior, header['version']) in (('profile_fureraba_localization:windows-steam-822760-full-story-choices-labels-and-cbg1', '1.15.0'), ('profile_fureraba_localization:windows-steam-822760-locked-menu-separator', '1.17.0'))
                        and successor == ('profile_fureraba_localization:windows-steam-822760-strict-line-feed-v1', '1.4.0')):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extras = {(prefix + name, pin) for name, pin in (('archive/data01200.arc', 'a410bd5afce9884a380e2e6dc35cfefb794da1eec2594ae8e1c13ca1ca8df69a'), ('archive/data01210.arc', '5b45ec1452b9afc41a29792f0af57afe1d2f047cea2172af96e00d054603137a'))}
                    if extras <= old_pins and any(
                            matches[new][2] == old_root and old_pins - extras <= matches[new][3]
                            for new in eligible):
                        suppressed.add(old)
                    continue
                if ((canonical_profile_id(prior), header["version"]) in (
                        ('profile_highway_blossoms_graphics:steam-windows-exact-en-speakers-boot-and-launcher', '1.15.0'),
                        ('profile_highway_blossoms_graphics:steam-windows-exact-en-lossless-jpeg-and-verified-launcher', '1.16.0'))
                        and (canonical_profile_id(successor[0]), successor[1]) ==
                        ('profile_highway_blossoms_graphics:steam-windows-exact-en-boot-stock-v12', '1.13.0')):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    launcher = (prefix + 'highwayblossoms.exe', '4fa5c6246e6104aab3e9765832ff508d5974071b21e8bd4d8dffb6fc7912f5a2')
                    if launcher in old_pins and any(matches[new][2] == old_root and
                            old_pins - {launcher} == matches[new][3] for new in eligible):
                        suppressed.add(old)
                    continue
                if (prior, header['version']) == ('profile_making_lovers_localization:windows-steam-1200720-native-confirmation-ui-v1', '1.8.0') and successor == ('profile_making_lovers_localization:windows-steam-1200720-cbg1-and-literals-v1', '1.4.0'):
                    prefix = old_root.casefold() + '/' if old_root else ''
                    extra = (prefix + 'sysprg.arc', '5a409b0f8fedae4c7beb273db39413d1e81c6c04e7bfdb69707f30bccd07565e')
                    if extra in old_pins and any(matches[new][2] == old_root and
                            old_pins - {extra} == matches[new][3] for new in eligible):
                        suppressed.add(old)
                    continue
                if any(matches[new][2] == old_root and old_pins <= matches[new][3] for new in eligible):
                    suppressed.add(old)
    tokyo_profile = ('profile_tokyo_dark_short_png:en-windows-native-short-png-previews', '1.13.0')
    tokyo_default = ('profile_tokyo_dark_combined:en-windows-tv-choice-v7', '1.6.0')
    for option in by_identity.get(tokyo_profile, ()):
        _, _, folder, pins = matches[option]
        if len(pins) == 787 and any(
            matches[old][2] == folder and pins <= matches[old][3]
            for old in by_identity.get(tokyo_default, ())
        ):
            suppressed.add(option)
    for option in by_identity.get(('profile_tokyo_dark_static:en-windows-cumulative-stock-static', '1.14.0'), ()):
        _, _, folder, pins = matches[option]
        if len(pins) == 1799 and any(
            matches[old][2] == folder and pins <= matches[old][3]
            for old in by_identity.get(tokyo_default, ())
        ):
            suppressed.add(option)
    # Both Nanairo plugins describe the same installation. Retain the old
    # recipe whenever the richer one is disabled or its exact inputs differ.
    legacy = ('profile_nanairo_en:steam-751450-english-art', '1.0.0')
    indexed = ('profile_nanairo_named:steam-751450-indexed-en', '1.1.0')
    for option in by_identity.get(legacy, ()):
        _, _, folder, pins = matches[option]
        if len(pins) == 2 and any(matches[new][2:] == (folder, pins) for new in by_identity.get(indexed, ())):
            suppressed.add(option)
    # Keep the separate HD recipes for saved projects and installations
    # where any of the additional English script or texture pins fail.
    for app, slug, size, counts in (
        ('2097740', 'akaiito', 3150, (608, 875, 342)),
        ('2097750', 'aoishiro', 6841, (903, 2817, 208)),
    ):
        combined = (f'profile_{slug}_combined:steam-{app}-combined', '1.0.0')
        options = by_identity.get(combined, ())
        if not options:
            continue
        parts = (('en', 'english'), ('art', 'raw'), ('sprites', 'sprites'))
        for (part, suffix), count in zip(parts, counts, strict=True):
            legacy = (f'profile_{slug}_{part}:steam-{app}-{suffix}', '1.0.0')
            for opt in by_identity.get(legacy, ()):
                _, _, folder, pins = matches[opt]
                if len(pins) == count and any(
                    matches[new][2] == folder and len(matches[new][3]) == size and pins < matches[new][3]
                    for new in options
                ):
                    suppressed.add(opt)
    # The original texture-only package reader cannot write streamed pixels.
    # Only prefer the new variant when both exact native files match.
    for prior, updated in (
        ('profile_gnosia_graphics:windows-steam-build-20264817-native-ui-v1',
         'profile_gnosia_tables:windows-20264817-en'),
        ('profile_paranormasight_graphics:windows-steam-build-20284335-native-ui-v1',
         'profile_paranormasight_stream:windows-20284335'),
    ):
        for opt in by_identity.get((prior, '1.0.0'), ()):
            _, _, folder, pins = matches[opt]
            if len(pins) == 2 and any(
                matches[new][2:] == (folder, pins) for new in by_identity.get((updated, '1.0.0'), ())
            ):
                suppressed.add(opt)
    # Retain Season 1 legacy entries unless the English script set adds
    # script.nsp on top of the exact previously matched files.
    expanded = ('profile_rose_guns_days_s1_english:en-exact-steam', '1.0.0')
    for prior, count in (
        (('profile_rose_guns_days_s1_graphics:local-exact-png-v1', '1.1.0'), 2618),
        (('profile_rose_guns_days_s1_unity:en-exact-steam', '1.0.0'), 2628),
    ):
        for opt in by_identity.get(prior, ()):
            _, _, folder, pins = matches[opt]
            if len(pins) == count and any(
                matches[new][2] == folder and len(matches[new][3]) == 2629 and pins < matches[new][3]
                for new in by_identity.get(expanded, ())
            ):
                suppressed.add(opt)
    # Season 2 has additional language choices. Only supersede known
    # English and base matches for the exact installation.
    rose2 = ('profile_rose_guns_days_s2_english:en-exact-steam', '1.0.0')
    for prior, count in (
        (('profile_rose_guns_days_s2_graphics:local-exact-raster-v1', '1.1.0'), 4929),
        (('profile_rose_guns_days_s2_graphics:steam-4514210-scene-ui-en-textures', '1.5.0'), 4937),
        (('profile_rose_guns_days_s2_shared_script:steam-4514210-en-native-textures-and-shared-23', '1.6.0'), 4939),
        (('profile_rose_guns_days_s2_shared_script:steam-4514210-en-prepared-baseline-openings', '1.7.0'), 4941),
        (('profile_rose_guns_days_s2_shared_script:steam-4514210-en-missions-and-prepared-openings', '1.8.0'), 4942),
    ):
        for opt in by_identity.get(prior, ()):
            _, _, folder, pins = matches[opt]
            if len(pins) == count and any(
                matches[new][2] == folder and len(matches[new][3]) == 4943 and pins < matches[new][3]
                for new in by_identity.get(rose2, ())
            ):
                suppressed.add(opt)
    for opt in by_identity.get(('profile_cupid_pair:steam-4245590-en', '1.0.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 22 and any(
            matches[new][2] == folder and len(matches[new][3]) == 70 and pins < matches[new][3]
            for new in by_identity.get(('profile_cupid_reviewed:steam-4245590-en', '1.0.0'), ())
        ):
            suppressed.add(opt)
    cupid = ('profile_cupid_expanded:steam-4245590-en', '1.0.0')
    for prior, count in (
        (('profile_cupid_pair:steam-4245590-en', '1.0.0'), 22),
        (('profile_cupid_reviewed:steam-4245590-en', '1.0.0'), 70),
    ):
        for opt in by_identity.get(prior, ()):
            _, _, folder, pins = matches[opt]
            if len(pins) == count and any(
                matches[new][2] == folder and len(matches[new][3]) == 105 and pins < matches[new][3]
                for new in by_identity.get(cupid, ())
            ):
                suppressed.add(opt)
    for opt in by_identity.get(('profile_danganronpa1_scripts:fixed-build-1312478', '1.0.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 1 and any(
            matches[new][2] == folder and len(matches[new][3]) == 4 and pins < matches[new][3]
            for version in ('1.0.0', '1.1.0', '1.2.0', '1.3.0')
            for new in by_identity.get(('profile_danganronpa1_combined:fixed-1312478-lin-pak-and-static-art', version), ())
        ):
            suppressed.add(opt)
    for opt in by_identity.get(('profile_gaa_ui:loose-gmd-build-11420760', '1.0.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 121 and any(
            matches[new][2] == folder and len(matches[new][3]) == 1912 and pins < matches[new][3]
            for new in by_identity.get(('profile_gaa_chronicles:en-11420760', '1.0.0'), ())
        ):
            suppressed.add(opt)
    for opt in by_identity.get(('profile_sugar_style_en:steam-1540220-en', '1.0.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 20 and any(
            matches[new][2] == folder and len(matches[new][3]) == 26 and pins < matches[new][3]
            for new in by_identity.get(('profile_sugar_expanded:steam-1540220-en', '1.0.0'), ())
        ):
            suppressed.add(opt)
    for opt in by_identity.get(('profile_iroseka_en:steam-2591380-en', '1.0.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 4 and any(
            matches[new][2] == folder and len(matches[new][3]) == 9 and pins < matches[new][3]
            for new in by_identity.get(('profile_iroseka_layers:steam-2591380-en', '1.0.0'), ())
        ):
            suppressed.add(opt)
    # Both DR2 profiles must describe the very same four native archives.
    for opt in by_identity.get(('profile_danganronpa2_en:windows-1312489-en-verified-lin-graphics', '1.5.0'), ()):
        _, _, folder, pins = matches[opt]
        if len(pins) == 4 and any(
            matches[new][2] == folder and pins == matches[new][3]
            for new in by_identity.get(('profile_danganronpa2_expanded:steam-413420-en', '1.0.0'), ())
        ):
            suppressed.add(opt)
    return suppressed
