# SPDX-License-Identifier: GPL-3.0-only
from .manual_map import WithManualPackage, WithManual
from .somnium2_character_ids import CharacterIds
from .somnium2_mixed import Somnium2MixedText

def setup(context):
    host=context.host
    check=(lambda: host.invocation.cancellation.check()) if host is not None else (lambda:None)
    text=Somnium2MixedText()
    text.base=WithManual()
    context.register_format(text)
    context.register_format(CharacterIds())
    context.register_package_codec(WithManualPackage(check))
    from .metadata_labels import MetadataLabels
    context.register_format(MetadataLabels())
    from .scene_choices import SceneText, ScenePackage
    context.register_format(SceneText())
    context.register_package_codec(ScenePackage(check))
    from .variants import ConditionalPackage
    context.register_package_codec(ConditionalPackage(check))
