"""Pure source-language admission before native input or restored data is used."""
from .contracts import GameAssetError, GameProfile
from .context import native_context_to_dict
from .import_scope import selected_import_kinds
from .packages import selected_containers


def validate_source_locale(profile, context, *, selected_sources=None, import_kinds=None):
    native_context_to_dict(context)
    if type(profile) is not GameProfile:
        raise GameAssetError('profile', 'A validated game profile is required')
    kinds = selected_import_kinds(import_kinds)
    selected = selected_containers(profile, selected_sources)
    if (profile.source_locales is not None and 'dialogue' in kinds
            and any(rule.kind == 'dialogue' for source in selected for rule in source.rules)
            and context.source_locale not in profile.source_locales):
        raise GameAssetError('source_locale', 'Selected game profile does not admit this source language')
    return selected
