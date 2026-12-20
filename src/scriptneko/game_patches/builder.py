"""Build host-owned patch delivery from attested native exports."""
from .branding import normalize_branding
from .errors import PatchError


def create_package(destination, **options):
    from . import oxenfree_reflection_resource as reflections
    if reflections.selected(options['profile']):
        return reflections.build(destination, **options)
    from . import oxenfree_map_stock_resource as oxenfree_map
    if oxenfree_map.selected(options['profile']):
        return oxenfree_map.build(destination, **options)
    if options['profile'].get('profile_id') == 'profile_love_money_english_fallback_supplement:windows-steam-615530-english-key-repair-and-empty-value':
        from . import game_patch_lmrr_author as lmrr_author
        return lmrr_author.build(destination, **options)
    from .package_build import create_package as build
    if (options['profile'].get('profile_id'), options['profile'].get('version')) in (('profile_nosleep_native_assets:en-native-polish-font-catalogue-v11', '1.11.0'), ('profile_nosleep_native_assets:en-native-polish-font-catalogue-v12', '1.12.0')):
        from pathlib import Path
        from .nosleep_font_project_release import prepare
        with prepare(Path(destination).parent, profile=options['profile'], plan=options['plan'],
                     outputs=options['outputs'], originals=options['originals'], locale=options['locale'],
                     extras=options.get('extras', ()), checkpoint=options['checkpoint']) as (outputs, notice):
            return build(destination, **dict(options, outputs=outputs, extras=[], font_notice=notice))
    from . import exf1_polish_release as death_mark_font
    if death_mark_font.matches(options['profile']):
        from pathlib import Path
        with death_mark_font.prepare(Path(destination).parent, profile=options['profile'], plan=options['plan'],
                                     outputs=options['outputs'], originals=options['originals'], locale=options['locale'],
                                     extras=options.get('extras', ()), checkpoint=options['checkpoint']) as (outputs, notice):
            return build(destination, **dict(options, outputs=outputs, extras=[], font_notice=notice))
    return build(destination, **options)
